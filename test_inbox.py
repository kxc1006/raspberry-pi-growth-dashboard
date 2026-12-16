import hashlib
import json
import threading
import unittest
from functools import partial

from inbox import consume, database, decode, local, Pending, submit
from model import key_for, today
from server import Store, listener


class Files(dict):
    def files(self, _):
        self.blobs = {}
        for name, event in self.items():
            raw = json.dumps(event).encode()
            oid = hashlib.sha256(raw).hexdigest()
            self.blobs[oid] = raw
            yield name, oid, len(raw)

    def read(self, oid):
        return self.blobs[oid]


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        s = listener(self.store)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.call = partial(local, port=s.server_port)
        self.db = database(":memory:")
        self.addCleanup(self.db.close)
        self.addCleanup(self.store.db.close)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.algo = dict(v=1, lane="algo", id="algorithm01", date=today(), kind="practice",
                         question_id=key_for("Merge Sort"), stage=3, minutes=25, verified=True)

    def pull(self, *events, call=None):
        mirror = Files((e["id"], e) for e in events)
        return consume(mirror, "main", self.db, self.store.uid, call or self.call)

    def test_lanes_and_probes(self):
        probes = [dict(v=1, kind="probe", lane=k, id="testprobe"+k)
                  for k in ("algo","mock","interview","hub")]
        status = self.pull(*probes)
        self.assertEqual(self.store.read()["revision"], 0)
        self.call("inbox", dict(status, online=True))
        self.assertEqual(len(self.call("version")["inbox"]["probes"]), 4)
        self.pull(self.algo)
        self.assertEqual(self.store.read()["scores"][1], .126)
        first = dict(v=1, lane="interview", id="reading01", date=today(),
                     kind="check", module=2, item=1, verified=True)
        second = dict(first, id="mocktrial01", lane="mock", module=4)
        self.assertEqual(self.pull(first,second)["added"], 2)
        self.assertAlmostEqual(self.store.read()["scores"][1], 4.126)
        self.assertEqual(self.store.read()["day"]["study"], 25)
        self.assertEqual(self.pull(first,second,self.algo)["added"], 0)

    def test_resolve_only_ids_from_active_bank(self):
        key = key_for("Local title")
        self.store.candidates = {key: ("Local title", 1)}
        self.assertEqual(self.pull(self.algo)["pending"], 1)
        record = dict(self.algo, id="localtest01", question_id=key)
        self.assertEqual(self.pull(record)["added"], 1)
        self.assertEqual(self.store.read()["questions"][key]["stage"], 3)
        self.assertEqual(self.pull(record)["added"], 0)

    def test_lost_ack_and_retry(self):
        def drop(route, body=None):
            data = self.call(route, body)
            if route == "events":
                raise OSError("lost receipt")
            return data
        with self.assertRaises(OSError):
            self.pull(self.algo, call=drop)
        self.assertEqual(self.pull(self.algo)["added"],0)
        self.assertEqual(self.store.read()["day"]["study"], 25)
        self.assertEqual(self.pull(dict(self.algo, minutes=2))["pending"], 1)
        self.assertEqual(self.pull(dict(self.algo, lane="hub", id="another01",
                                        practice_id="algorithm01"))["added"], 0)
        self.assertEqual(self.store.read()["revision"], 1)

    def test_repeat_and_correction(self):
        self.pull(self.algo)
        other = dict(self.algo, id="another02", lane="mock")
        self.assertEqual(self.pull(other)["pending"], 1)
        self.assertEqual(self.pull(dict(other, repeat_of="algorithm01"))["added"], 1)
        self.assertEqual(self.store.read()["day"]["study"], 50)
        self.assertEqual(self.store.read()["scores"][1], .126)
        self.assertEqual(self.pull(dict(other, id="another03", repeat_of="another02",
                                        stage=4))["pending"],1)
        self.assertEqual(self.store.read()["revision"],2)

    def test_bad_input(self):
        for bad in (dict(chat="text"), dict(verified=False), dict(question_id="bad"),
                    dict(minutes=-1), dict(minutes=True), dict(stage=0), dict(kind="undo"),
                    dict(kind="snapshot"), dict(lane="demo"), dict(date="2099-01-01"),
                    dict(source="other"), dict(confirmed=True), dict(id="../testdemo"),
                    dict(kind="config")):
            self.assertEqual(self.pull(dict(self.algo, **bad))["pending"], 1)
        with self.assertRaises(ValueError):
            decode("badinput01", b'{"v":1,"v":1}')
        self.assertEqual(self.store.read()["revision"],0)

    def test_minutes_and_dataset(self):
        ev = dict(id="minutes01", date=today(), v=1, kind="minutes", lane="hub", minutes=9)
        parsed = decode(ev["id"],json.dumps(ev).encode())
        with self.assertRaises(ValueError):
            submit(*parsed,"wrong", self.call)
        self.assertEqual(self.pull(ev)["added"], 1)
        self.assertEqual(self.pull(dict(ev, id="minutes02"))["pending"], 1)
        self.assertEqual(self.store.read()["day"]["study"],9)
        self.assertFalse(self.store.read()["passed"])

    def test_independent_tracks_and_later_books(self):
        course = dict(v=1,id="course001",lane="bass",date=today(),kind="resource",
                      code="C001",total=12,done=12,verified=True)
        self.pull(course,dict(course,id="course002",code="C002",done=0))
        self.assertEqual(self.store.read()["scores"][2],25)
        song = dict(v=1,id="song00001",lane="bass",date=today(),kind="resource",
                    code="S001",done=1,verified=True)
        self.pull(song)
        self.assertEqual(self.store.read()["scores"][2],25)
        self.store.submit(dict(id="cfg",practice_id="cfg",source="pi",kind="config",date=today(),
                               timezone="Asia/Shanghai",minutes=0,stage=0,question_id="",
                               data=dict(tracks=["S001"],courses=["C001","C002"])))
        self.assertEqual(self.store.read()["scores"][2],47.5)
        self.pull(dict(course,id="course003",code="C002"))
        self.pull(*[dict(v=1,lane="bass",id="level000"+str(i),date=today(),kind="bass",
                         index=i,level=5,evidence="retest",verified=True) for i in range(5)])
        self.assertEqual(self.store.read()["scores"][2],100)
        self.assertEqual(self.store.read()["personal"][2]["value"],100)
        self.assertEqual(self.store.read()["versions"][-2]["config"]["courses"],["C001"])
        self.assertEqual(self.pull(dict(song,id="song00002",title="not authorized"))["pending"],1)

    def test_life_and_reading(self):
        ev = dict(v=1,id="reading001",lane="reading",date=today(),kind="resource",
                  code="B001",done=1,verified=True)
        self.pull(ev,dict(ev,id="reading002"))
        self.assertEqual(self.store.read()["reading"],[1,1])
        self.assertEqual(self.store.read()["outings"],[0,0])
        out = dict(v=1,id="outing001",lane="life",kind="outside",date=today())
        self.pull(dict(out,kind="sport",activity="ride",unit="km",actual=5,id="sport0001"))
        self.assertIsNone(self.store.read()["personal"][3]["value"])
        self.assertEqual(self.store.read()["scores"][0],0)
        self.pull(out,dict(out,id="outing002"))
        self.assertEqual(self.store.read()["outings"],[1,1])
        mins = dict(v=1,id="minutes011",lane="bass",kind="minutes",minutes=10,date=today())
        self.pull(mins,dict(mins,id="minutes012",lane="algo",minutes=25))
        self.assertEqual(self.store.read()["scores"],[100,0,None])
        self.assertEqual(self.pull(dict(out,id="outside03",location="private"))["pending"],1)

    def test_n2(self):
        ev = dict(v=1,id="n2-00001",lane="n2",kind="n2",date=today(),scores=[18,42,50],official=False)
        self.pull(ev)
        self.assertFalse(self.store.read()["exam"]["passed"])
        self.assertAlmostEqual(self.store.read()["personal"][4]["value"],1800/19)
        self.pull(dict(ev,id="n2-00002",scores=[30,30,30]))
        self.assertTrue(self.store.read()["exam"]["passed"])
        self.assertFalse(self.store.read()["exam"]["official"])
        self.assertEqual(self.pull(dict(ev,id="n2-00003",scores=[100,100,100]))["pending"],1)
