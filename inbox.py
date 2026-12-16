"""Pull an append-only private event inbox. Never check out or execute remote files."""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path

from model import CHECKS, SPORTS, UNITS, TZ, day_key, integer, numeric, require, today

LANES = {"algo", "interview", "mock", "hub", "bass", "life", "n2", "reading"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,63}")
FILE = re.compile(r"events/([A-Za-z0-9][A-Za-z0-9_-]{7,63})\.json")
LIMIT = 2048


def decode(name, raw):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs))
        return dict(pairs)

    require(len(raw) <= LIMIT)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(type(data) is dict and type(data.get("v")) is int and data["v"] == 1)
    require(ID.fullmatch(name) and data.get("id") == name)
    lane = data["lane"]
    require(lane in LANES)
    kind = data["kind"]
    if kind == "probe":
        require(set(data) == {"v", "id", "lane", "kind"})
        return None

    date = day_key(data["date"])
    require(date <= today())
    pid = data.get("practice_id", name)
    require(ID.fullmatch(pid))
    common = {"v", "id", "date", "kind", "lane", "practice_id", "repeat_of"}
    repeat = data.get("repeat_of", "")
    require(repeat == "" or (ID.fullmatch(repeat) and pid != repeat))
    e = dict(id=name, practice_id=pid, date=date, timezone=TZ, source="chatgpt-" + lane,
             kind=kind, minutes=0, question_id="", stage=0)
    require(not repeat or kind in ("minutes", "practice"))
    require(kind in {"bass": ("minutes", "resource", "bass"), "life": ("outside", "sport"),
                     "n2": ("n2",), "reading": ("resource",)}.get(lane, ("practice", "check", "minutes")))
    if kind == "practice":
        require(set(data) <= common | {"question_id", "minutes", "stage", "verified", "mistake"})
        qid = data["question_id"]
        require(isinstance(qid, str) and re.fullmatch(r"q-[0-9a-f]{20}", qid))
        stage = integer(data["stage"], 1, 4)
        verified, mistake = data.get("verified", False), data.get("mistake", False)
        require(type(verified) is bool and type(mistake) is bool)
        require(verified == (stage >= 3))
        e.update(question_id=qid, stage=stage, minutes=integer(data["minutes"]),
                 data=dict(verified=verified, mistake=mistake))
    elif kind == "check":
        require(set(data) <= common | {"module", "item", "verified"} and not repeat)
        i = integer(data["module"], 1, 5)
        j = integer(data["item"], 0, len(CHECKS[i]) - 1)
        require(data["verified"] is True)
        e["data"] = dict(module=i, item=j, value=True, verified=True)
    elif kind == "minutes":
        require(set(data) <= common | {"minutes"})
        activity = "bass" if lane == "bass" else "study"
        e.update(minutes=integer(data["minutes"], 1), data=dict(activity=activity, mode="add"))
    elif kind == "outside":
        require(set(data) <= common)
        e["data"] = dict(value=True)
    elif kind == "sport":
        require(set(data) <= common | {"activity", "unit", "actual"})
        require(data["activity"] in SPORTS and data["unit"] in UNITS)
        e["data"] = dict(activity=data["activity"], unit=data["unit"], actual=numeric(data["actual"]))
    elif kind == "n2":
        require(set(data) <= common | {"scores", "official"})
        require(type(data["official"]) is bool and type(data["scores"]) is list and len(data["scores"]) == 3)
        e["data"] = dict(scores=[integer(n, 0, 60) for n in data["scores"]], official=data["official"])
    elif kind == "resource":
        code = data["code"]
        require(re.fullmatch((r"B" if lane == "reading" else r"[CS]") + r"[0-9]{3,5}", code))
        require(set(data) <= common | {"code", "total", "done", "verified"})
        require(type(data["verified"]) is bool and (data["verified"] or data["done"] == 0))
        total = integer(data["total"], 1, 9999) if code.startswith("C") else 1
        require(("total" in data) == code.startswith("C"))
        e["data"] = dict(code=code, done=integer(data["done"], 0, total), verified=data["verified"])
        if code.startswith("C"):
            e["data"]["total"] = total
    elif kind == "bass":
        require(set(data) <= common | {"index", "level", "evidence", "verified", "code"})
        require(data["verified"] is True)
        evidence = {"test":"自测","take":"完整录音","retest":"复测","band":"合奏"}[data["evidence"]]
        code = data.get("code", "")
        require(not code or re.fullmatch(r"[CS][0-9]{3,5}", code))
        e["data"] = dict(index=integer(data["index"],0,4),level=integer(data["level"],0,5),
                         evidence=(evidence+" "+code).strip())
    return e, repeat


class Pending(Exception):
    pass


def local(route, body=None, port=8787):
    conn = HTTPConnection("127.0.0.1", port, timeout=12)
    try:
        conn.request("POST" if body else "GET", "/api/" + route,
                     json.dumps(body) if body else None,
                     {"X-Growth": "1", "Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status in (400, 409):
            raise Pending("请核对记录或复测日期")
        if res.status != 200:
            raise OSError("dashboard unavailable")
        return json.loads(res.read())
    finally:
        conn.close()


def submit(e, repeat, store, call=local):
    state = call("state")
    require(not state["demo"] and state["store"] == store)
    # Resolve IDs against the active journal, never a second copy of the private bank.
    if e["kind"] == "practice":
        question = state["questions"].get(e["question_id"])
        if not question or not question["candidate"]:
            raise Pending("请核对题库编号")
        e = dict(e, data=dict(e["data"], name=question["name"]))
    history = state["history"]
    existing = any(h["id"] == e["id"] or h["practice_id"] == e["practice_id"] for h in history)
    confirmed = False
    if not existing and e["kind"] in ("practice", "minutes"):
        # Even different devices in one chat can have the same source label.
        def target(qid):
            while qid in state["aliases"]:
                qid = state["aliases"][qid]
            return qid
        for h in reversed(history):
            if h["disabled"] or h["date"] != e["date"] or h["kind"] != e["kind"]:
                continue
            if e["kind"] == "practice" and target(h["question_id"]) != target(e["question_id"]):
                continue
            if e["kind"] == "minutes" and h["data"]["activity"] != e["data"]["activity"]:
                continue
            if h["practice_id"] != repeat:
                raise Pending("疑似重复，核对 " + h["practice_id"])
            confirmed = True
            break
        if repeat and not confirmed:
            raise Pending("未找到对应的前次练习")
    # Recheck the revision atomically even for a user-confirmed repeat.
    result = call("events", {"event": e, "store": store, "base": state["revision"],
                             "repeat": confirmed})
    if not result.get("id") or type(result.get("revision")) is not int:
        raise OSError("no receipt")
    return result


class Mirror:
    def __init__(self, path, repo):
        require(re.fullmatch(r"[A-Za-z0-9-]+/growth-inbox", repo))
        self.path = path
        self.url = "ssh://git@ssh.github.com:443/" + repo + ".git"
        self.git("init", "--bare", "--quiet")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null",
                                        "-c", "fetch.fsckObjects=true", *args],
                                       cwd=self.path, timeout=45, stdin=subprocess.DEVNULL)

    def fetch(self):
        self.git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
                 self.url, "refs/heads/main:refs/heads/inbox")
        return self.git("rev-parse", "refs/heads/inbox").decode().strip()

    def files(self, commit):
        rows = self.git("ls-tree", "-rlz", commit, "--", "events/").split(b"\0")
        for row in rows:
            if not row:
                continue
            info, path = row.split(b"\t", 1)
            mode, kind, oid, size = info.split()
            match = FILE.fullmatch(path.decode("ascii", "replace"))
            if not match or mode != b"100644" or kind != b"blob" or int(size) > LIMIT:
                yield None, None, None
                continue
            yield match[1], oid.decode(), int(size)

    def read(self, oid):
        return self.git("cat-file", "blob", oid)


def database(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, blob TEXT, kind TEXT, lane TEXT)")
    return db


def consume(mirror, commit, db, store, call=local):
    pending, items, count = [], [], 0
    for name, oid, size in mirror.files(commit):
        if not name:
            pending.append("文件名、类型或大小错误")
            continue
        receipt = db.execute("SELECT blob FROM receipts WHERE id=?", (name,)).fetchone()
        if receipt:
            if receipt[0] != oid:
                pending.append(name + " · 已确认文件被修改")
            continue
        try:
            raw = mirror.read(oid)
            require(len(raw) == size)
            item = decode(name, raw)
            if item:
                e, repeat = item
                items.append((e["date"], e["stage"], name, oid, e, repeat))
            else:
                with db:
                    db.execute("INSERT INTO receipts VALUES(?,?,?,?)",
                               (name, oid, "probe", json.loads(raw)["lane"]))
        except (ValueError, KeyError, TypeError, RecursionError):
            pending.append(name + " · 格式或字段待核对")
    for _, _, name, oid, e, repeat in sorted(items):
        try:
            result = submit(e, repeat, store, call)
        except Pending as exc:
            pending.append(name + " · " + str(exc))
            continue
        with db:
            db.execute("INSERT INTO receipts VALUES(?,?,?,?)", (name, oid, e["kind"], e["source"][8:]))
        count += int(not result["duplicate"])
    probes = [r[0] for r in db.execute("SELECT DISTINCT lane FROM receipts WHERE kind='probe'")]
    accepted = db.execute("SELECT count(*) FROM receipts WHERE kind!='probe'").fetchone()[0]
    return dict(accepted=accepted, added=count, pending=len(pending), errors=pending[:5], probes=probes)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(repo, store, once):
    root = Path(os.environ["STATE_DIRECTORY"])
    credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
    os.environ["GIT_SSH_COMMAND"] = (
        "ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes "
        "-o ConnectTimeout=15 -o UserKnownHostsFile=/opt/growth-dashboard/github_known_hosts "
        "-i " + str(credentials / "reader"))
    db = database(root / "receipts.sqlite3")
    mirror = Mirror(root, repo)
    status = dict(last=None, accepted=0, pending=0, errors=[], probes=[])
    previous = None
    while True:
        try:
            head = mirror.fetch()
            version = local("version")
            require(version["store"] == store)
            if previous != head or status["pending"]:
                status.update(consume(mirror, head, db, store))
                previous = head
            status.update(last=stamp(), online=True, head=head[:10])
        except (OSError, subprocess.SubprocessError, sqlite3.Error, ValueError) as exc:
            print("Inbox retry:", type(exc).__name__, flush=True)
            status.update(online=False)
        try:
            local("inbox", dict(status, checked=stamp()))
        except (OSError, Pending):
            print("Dashboard not reachable", flush=True)
        if once:
            print(json.dumps(status))
            return
        time.sleep(45 if status["online"] else 25)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--store", required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run(args.repo, args.store, args.once)
