import json
import http.client
import ipaddress
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from model import CANDIDATES, CHECKS, Conflict, TZ, key_for
from server import Store, listener


def event(kind, payload, *, day="2026-01-01", stage=0, minutes=0, q="", source="pi"):
    eid = uuid.uuid4().hex
    return dict(id=eid, date=day, source=source, timezone=TZ, practice_id=eid,
                question_id=q, minutes=minutes, stage=stage, kind=kind, data=payload)


def attempt(name="Merge Sort", stage=3, minutes=0, **kw):
    return event("practice", dict(name=name, verified=True), stage=stage, minutes=minutes, **kw)


def preview():
    return dict(days={"2026-01-01":dict(study=25, bass=10, out=True)},
                tasks=[dict(name="Merge Sort", s=2), dict(name="Quick Sort", topic=3, s=3),
                       dict(name="Quiz: Largest SubArray Sum", s=4)],
                checks=[[False]*len(a) for a in CHECKS], bass=[None, 0, 1, 3, 5])


class Growth(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.add = self.store.submit
        self.state = lambda: self.store.read("2026-01-01")
        self.undo = lambda e: self.add(event("undo", dict(target=e["id"])))

    def test_first_pass_and_retest(self):
        self.assertEqual(self.state()["scores"], [0, 0, None])
        first = attempt()
        self.add(first)
        self.assertEqual("%.4f" % self.state()["scores"][1], "0.1260")
        result = self.add(attempt(minutes=8))
        self.assertEqual(result["delta"]["reviews"], 1)
        self.assertEqual(result["delta"]["study"], 8)
        self.assertEqual(self.state()["scores"][1], .126)
        with self.assertRaises(ValueError):
            self.add(attempt(stage=4))
        self.assertEqual(self.state()["revision"], 2)
        self.add(attempt(stage=4, day="2026-01-02"))
        self.assertEqual("%.4f" % self.state()["scores"][1], "0.1800")
        self.assertEqual(self.state()["passed"], 1)

    def test_topic_mean_and_review(self):
        self.add(attempt())
        self.add(attempt("Quick Sort", 1))
        self.assertEqual(self.state()["topics"][0]["value"], 40)
        self.add(attempt(stage=4, day="2026-01-03"))
        self.add(attempt(stage=1, day="2026-01-04"))
        row = self.state()["topics"][0]
        self.assertEqual([row[k] for k in ("value","passed","n","retested")], [55,1,2,1])
        self.assertTrue(self.state()["questions"][key_for("Merge Sort")]["review"])
        self.assertAlmostEqual(row["coverage"], 200/4)

    def test_cross_date_and_minutes(self):
        self.add(attempt(minutes=50))
        self.add(event("minutes", dict(activity="study",mode="set"),minutes=25))
        self.add(event("minutes", dict(activity="bass",mode="add"),minutes=10))
        self.add(event("outside",dict(value=True)))
        self.assertEqual(self.state()["scores"], [100,.126,None])
        self.add(event("bass",dict(index=0,level=3,evidence="take 2")))
        self.assertEqual(self.state()["bassParts"][2],15)
        self.assertEqual(self.store.read("2026-01-02")["scores"], [0,.126,6])
        self.assertEqual(self.state()["personal"][5]["done"], 1)
        self.add(event("minutes", dict(activity="study",mode="add"),minutes=30))
        self.assertEqual(self.state()["day"]["study"],55)
        self.assertEqual(self.state()["scores"][0],100)

    def test_idempotency(self):
        a=attempt(minutes=4)
        self.add(a)
        self.assertTrue(self.add(a)["duplicate"])
        self.assertTrue(self.add(dict(a, id="retry",source="phone"))["duplicate"])
        with self.assertRaises(Conflict):
            self.add(dict(a,minutes=14))
        with self.assertRaises(Conflict):
            self.add(attempt(source="phone"))
        self.add(attempt(source="phone"),confirmed=True)
        self.assertEqual(self.state()["day"]["study"],4)
        self.assertEqual(self.state()["dayPassed"],1)
        self.assertEqual(self.state()["dayCount"],1)

    def test_undo_reversible(self):
        a=attempt(minutes=9)
        self.add(a)
        u=self.undo(a)
        self.assertEqual(self.state()["scores"],[0,0,None])
        self.assertTrue(self.add(a)["duplicate"])
        self.undo(u)
        self.assertEqual(self.state()["day"]["study"],9)

    def test_correction_recalculates_without_inventing_an_attempt(self):
        a = attempt(minutes=5)
        self.add(a)
        edit = event("correct", dict(target=a["id"], verified=False, mistake=True),
                     q=key_for("Merge Sort"), stage=1, minutes=2)
        self.add(edit)
        state = self.state()
        self.assertEqual(state["passed"], 0)
        self.assertEqual(state["day"]["study"], 2)
        self.assertEqual(state["questions"][key_for("Merge Sort")]["attempts"], 1)
        self.assertEqual(state["history"][0]["stage"], 1)
        self.undo(edit)
        self.assertEqual(self.state()["scores"][1], .126)
        self.assertEqual(self.state()["day"]["study"], 5)

    def test_invalid_retest_rejected_and_stale_overwrite_blocked(self):
        with self.assertRaises(ValueError):
            self.add(attempt(stage=4))
        self.add(attempt())
        with self.assertRaises(Conflict):
            self.add(event("minutes", dict(mode="set", activity="study"), minutes=9), base=0)
        self.assertEqual(self.state()["revision"],1)

    def test_undo_does_not_orphan_retest(self):
        a=attempt()
        self.add(a)
        self.add(attempt(stage=4,day="2026-01-02"))
        with self.assertRaises(ValueError):
            self.undo(a)
        self.assertEqual(self.state()["revision"],2)

    def test_bank_aliases(self):
        self.assertEqual(len(CANDIDATES),21)
        self.assertEqual([x["total"] for x in self.state()["topics"]],[4,3,3,3,3,5])
        for name in ("Closet In Sorted Array","Closest   in sorted Array","Max Product of Cutting a Rope",
                     "Max Product Of Cutting Rope","Largest SubArray Sum","Quiz: Largest SubArray Sum"):
            self.add(attempt(name))
        self.assertEqual(self.state()["passed"],4)

    def test_unknown_moves_and_merges(self):
        self.add(attempt("Z1",minutes=5))
        self.assertEqual(sum(t["n"] for t in self.state()["topics"]),0)
        self.assertEqual(self.state()["scores"][1],.126)
        for i in [1,2]:
            self.add(event("assign",dict(name="Z1",topic=i)))
        self.assertEqual([t["total"] for t in self.state()["topics"]][1:3],[3,4])
        self.add(attempt("Merge Sort",minutes=8))
        self.add(event("merge",dict(into=key_for("Merge Sort")),q=key_for("Z1")))
        self.assertEqual(self.state()["passed"],1)
        self.assertEqual(self.state()["day"]["study"],13)
        self.assertEqual(self.state()["questions"][key_for("Merge Sort")]["attempts"],2)
        self.add(attempt("Z1"))
        self.assertEqual(self.state()["passed"],1)

    def test_change_candidate_topic(self):
        self.add(attempt())
        m=event("assign",dict(name="Merge Sort",topic=4,number="123",tags=["a"]))
        self.add(m)
        self.assertEqual([t["total"] for t in self.state()["topics"]],[3,3,3,3,4,5])
        with self.assertRaises(ValueError):
            self.add(event("assign",dict(name="Quick Sort",number="123")))
        self.assertEqual(self.state()["topics"][4]["n"],1)
        self.undo(m)
        self.assertEqual(self.state()["topics"][0]["n"],1)

    def test_verified_number_as_title_maps_to_bound_question(self):
        self.add(event("assign",dict(name="Merge Sort",number="123")))
        self.add(attempt())
        with self.assertRaises(Conflict):
            self.add(attempt("123",source="phone"))
        self.add(attempt("123"))
        self.assertEqual(self.state()["passed"],1)
        self.assertEqual(self.state()["questions"][key_for("Merge Sort")]["attempts"],2)

    def test_goals_zero_and_version(self):
        self.assertTrue(all(x["value"] is None for x in self.state()["personal"]))
        self.add(event("bass",dict(index=0,level=0)))
        self.assertEqual(self.state()["scores"][2],0)
        self.assertIsNone(self.state()["personal"][3]["goal"])
        self.add(event("goal",dict(index=0,actual=0,confirmed=True,
                                   goal=dict(name="运动",note="步行",goal=5,unit="公里"))))
        self.assertEqual(self.state()["personal"][3]["value"],0)
        g=dict(index=1,goal=dict(name="口语",unit="秒",goal=60,note="连续对话"),actual=45)
        with self.assertRaises(ValueError):
            self.add(event("goal",g))
        self.add(event("goal",dict(g,confirmed=True)))
        self.assertEqual(self.state()["personal"][4]["value"],75)
        self.add(event("config",dict(questions=100,minutes=[15,30])))
        self.assertEqual(self.state()["versions"][0]["config"]["questions"],250)
        self.assertEqual(len(self.state()["versions"]),5)
        self.assertEqual(self.state()["config"]["questions"],100)

    def test_require_evidence(self):
        e=attempt()
        e["data"].pop("verified")
        with self.assertRaises(ValueError):
            self.add(e)
        with self.assertRaises(ValueError):
            self.add(event("check",dict(module=5,item=2,value=True)))
        for i, group in enumerate(CHECKS):
            for j in range(len(group)):
                self.add(event("check",dict(module=i,item=j,value=True,verified=True)))
        self.assertEqual(self.state()["scores"][1],55)
        self.assertEqual(self.state()["personal"][1]["value"],100)

    def test_tracklist_is_one_reversible_target_change(self):
        items = [dict(code=f"S{i:03}", title=f"Song {i}") for i in range(1, 33)]
        targets = event("tracklist", dict(tracks=items))
        self.add(targets)
        self.assertTrue(self.add(targets)["duplicate"])
        self.assertTrue(self.state()["canMigrate"])
        self.assertEqual(self.state()["days"], {})
        self.assertEqual(self.state()["levels"], [None]*5)
        self.assertEqual(self.state()["completedTracks"], 0)
        self.assertEqual(self.state()["revision"], 1)
        self.assertEqual(self.state()["versions"][-2]["config"]["tracks"], [])
        self.assertEqual(self.state()["config"]["tracks"], [i["code"] for i in items])
        self.add(event("resource", dict(code="S002", done=1, verified=True)))
        self.assertEqual(self.state()["scores"][2], 35/32)
        self.assertEqual(self.state()["resources"]["S002"]["title"], "Song 2")
        self.assertFalse(self.state()["canMigrate"])
        self.undo(targets)
        self.assertEqual(self.state()["config"]["tracks"], [])
        self.assertEqual(self.state()["resources"]["S002"]["done"], 1)

    def test_tracklist_is_atomic_and_accepts_no_progress(self):
        one = dict(code="S001", title="One")
        self.add(event("resource", dict(one, done=1, verified=True)))
        two = dict(code="S002", title="Two")
        for invalid in [dict(one,title="Different"), dict(one,code="S003"),
                        dict(one,code="B001"), dict(one,done=1), two]:
            with self.assertRaises(ValueError):
                self.add(event("tracklist", dict(tracks=[two,invalid])))
            self.assertNotIn("S002", self.state()["resources"])
            self.assertEqual(self.state()["revision"], 1)
        self.add(event("tracklist", dict(tracks=[two,one])))
        self.assertEqual(self.state()["scores"][2], 17.5)
        with self.assertRaises(ValueError):
            self.add(event("snapshot",preview()))

    def test_tracklist_does_not_block_first_snapshot(self):
        self.add(event("tracklist", dict(tracks=[dict(code="S001",title="One")])))
        self.add(event("snapshot", preview()))
        self.assertFalse(self.state()["canMigrate"])
        self.assertEqual(self.state()["config"]["tracks"], ["S001"])
        self.assertTrue(self.add(event("snapshot", preview()))["duplicate"])

    def test_snapshot(self):
        d=preview()
        self.add(event("snapshot",d))
        self.assertTrue(self.add(event("snapshot",d))["duplicate"])
        qs=self.state()["questions"]
        self.assertEqual(qs[key_for("Merge Sort")]["topic"],0)
        self.assertEqual(qs[key_for("Quick Sort")]["topic"],3)
        self.assertEqual(qs[key_for("Quick Sort")]["pending"],3)
        self.assertEqual(self.state()["passed"],0)
        self.assertEqual(self.state()["day"]["study"],25)
        with self.assertRaises(ValueError):
            self.add(event("snapshot",dict(d,tasks=[])))
        with self.assertRaises(ValueError):
            self.add(dict(attempt(),chat="private"))

    def test_bank_is_scoped_to_personal_data_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.sqlite3"
            bank = path.with_name("bank.private.json")
            bank.write_text(json.dumps([[], [], ["Local title"], [], [], []]), encoding="utf-8")
            live, demo = Store(path), Store(path, demo=True)
            try:
                key = key_for("Local title")
                self.assertEqual(set(live.read()["questions"]), {key})
                self.assertEqual(live.read()["questions"][key]["topic"], 2)
                self.assertNotIn(key, demo.read()["questions"])
                self.assertEqual(set(demo.read()["questions"]), set(CANDIDATES))
                self.assertEqual(set(self.state()["questions"]), set(CANDIDATES))
            finally:
                live.db.close()
                demo.db.close()
            bank.write_text(json.dumps([["One"], ["one"], [], [], [], []]), encoding="utf-8")
            with self.assertRaises(ValueError):
                Store(path)

    def test_persistence_and_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"db"
            live=Store(path)
            demo=Store(path,True)
            self.assertNotEqual(live.uid,demo.uid)
            self.assertEqual(live.read()["revision"],0)
            live.submit(attempt())
            live.db.close()
            reopened=Store(path)
            self.assertEqual(reopened.read()["passed"],1)
            self.assertEqual(reopened.uid,live.uid)
            reopened.db.close()
            demo.db.close()

    def test_lost_receipt_after_restart_and_concurrent_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.sqlite3"
            item = attempt(minutes=12, source="phone-1")
            first = Store(path)
            try:
                first.submit(item, base=0)  # Commit succeeds, but the phone misses the receipt.
            finally:
                first.db.close()

            recovered = Store(path)
            try:
                recovered.submit(event("outside", {"value": True}), base=1)
                receipt = recovered.submit(item, base=0)
                self.assertTrue(receipt["duplicate"])
                self.assertEqual(receipt["revision"], 2)
                self.assertEqual(receipt["id"], item["id"])
                with self.assertRaises(Conflict):
                    recovered.submit(dict(item, minutes=20), base=0)
                state = recovered.read(item["date"])
                self.assertEqual(state["revision"], 2)
                self.assertEqual(state["day"]["study"], 12)
                self.assertTrue(state["day"]["out"])
                self.assertEqual(state["dayCount"], 1)
            finally:
                recovered.db.close()

    def test_pairing(self):
        pin=self.store.pairing()
        self.assertIsNone(self.store.authorize("invalid"))
        self.assertTrue(self.store.valid(self.store.authorize(pin)))
        self.assertIsNone(self.store.authorize(pin))

    def test_same_api_from_kiosk_and_paired_client(self):
        local = listener(self.store)
        phone = listener(self.store, network=ipaddress.ip_network("127.0.0.0/8"))
        local.phone = dict(url="test", fingerprint="test")
        for endpoint in [local, phone]:
            threading.Thread(target=endpoint.serve_forever, daemon=True).start()
            self.addCleanup(endpoint.server_close)
            self.addCleanup(endpoint.shutdown)

        def call(server, route, body=None, extra=None):
            client = http.client.HTTPConnection(*server.server_address, timeout=3)
            headers = {"X-Growth": "1", "Content-Type": "application/json", **(extra or {})}
            client.request("POST" if body is not None else "GET", "/api/"+route,
                           None if body is None else json.dumps(body), headers)
            res = client.getresponse()
            content = json.loads(res.read())
            client.close()
            return res.status, content, res.getheader("Set-Cookie")

        self.assertEqual(call(phone,"state")[0],401)
        self.assertEqual(call(phone,"pin",{})[0],401)
        self.assertEqual(call(local,"pin",{},{"Origin":"https://example.invalid"})[0],403)
        pin = call(local, "pin", {})[1]["pin"]
        code, _, cookie = call(phone, "pair", dict(pin=pin))
        self.assertEqual(code,200)
        self.assertIn("HttpOnly",cookie)
        self.assertIn("Secure",cookie)
        auth = {"Cookie":cookie.split(";")[0]}
        ev = attempt(minutes=25,source="phone-test")
        body = dict(event=ev,base=0,store=self.store.uid)
        self.assertEqual(call(phone,"events",body,auth)[0],200)
        self.assertTrue(call(phone,"events",body,auth)[1]["duplicate"])
        self.assertEqual(call(local,"state")[1]["scores"][1],.126)
        self.assertEqual(call(local,"events",dict(event=attempt(minutes=25)))[0],409)
        self.assertEqual(call(local,"events",dict(event=attempt("Quick Sort",1)))[0],200)
        self.assertEqual(call(phone,"state",None,auth)[1]["topics"][0]["value"],40)
        self.assertEqual(call(phone,"pair",dict(pin=pin))[0],401)

    def test_summary_and_history_pagination(self):
        first = attempt(minutes=4)
        self.add(first)
        for n in range(61):
            self.add(event("minutes", dict(activity="study", mode="add"), minutes=n))
        summary = self.store.summary()
        self.assertEqual((len(summary["history"]), summary["before"]), (30, 32))
        middle = self.store.history_page(62, 32)
        oldest = self.store.history_page(62, middle["before"])
        self.assertEqual(oldest["history"] + middle["history"] + summary["history"],
                         self.store.read()["history"])
        self.assertEqual(oldest["before"], 0)
        by_question = self.store.history_page(62, 32, key_for("Merge Sort"))
        self.assertEqual([h["id"] for h in by_question["history"]], [first["id"]])
        self.undo(first)
        with self.assertRaises(Conflict):
            self.store.history_page(62, 32)
        self.assertTrue(self.store.history_page(63, 1)["history"][0]["disabled"])

    def test_projection_matches_cold_replay(self):
        first = attempt(minutes=4, day="2026-01-02")
        edits = [first, attempt(stage=1, day="2026-01-01"),
                 attempt(stage=4, day="2026-01-03"),
                 event("minutes", dict(activity="study", mode="set"), minutes=9),
                 event("outside", dict(value=True)), event("bass", dict(index=0, level=3)),
                 event("check", dict(module=1, item=0, value=True)),
                 event("undo", dict(target=first["id"]))]
        # Undo the retest before undoing its prerequisite.
        edits.insert(-1, event("undo", dict(target=edits[2]["id"])))
        for item in edits:
            self.add(item, base=self.store.read()["revision"])
            snapshot = self.store.read("2026-01-03")
            self.store.cache = None
            self.assertEqual(snapshot, self.store.read("2026-01-03"))

    def test_common_writes_skip_full_journal_query(self):
        self.store.read()
        queries = []
        self.store.db.set_trace_callback(queries.append)
        self.add(attempt())
        self.add(event("minutes", dict(activity="bass", mode="add"), minutes=10))
        self.store.read("2026-01-02")
        self.assertFalse(any("ORDER BY seq" in q for q in queries))

    def test_concurrent_retries(self):
        e = attempt(minutes=10)
        gate = threading.Barrier(5, timeout=10)

        def retry():
            gate.wait()
            return self.add(e)

        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = [pool.submit(retry) for _ in range(5)]
            receipts = [job.result() for job in jobs]
        self.assertEqual(sum(r["duplicate"] for r in receipts), 4)
        self.assertEqual({r["revision"] for r in receipts}, {1})
        self.assertEqual({r["id"] for r in receipts}, {e["id"]})
        self.assertEqual(self.state()["day"]["study"], 10)


if __name__=="__main__":
    unittest.main()
