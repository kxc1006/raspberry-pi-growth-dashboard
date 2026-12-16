#!/usr/bin/env python3
"""Send structured events over the user's existing trusted SSH connection."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

from model import TZ, envelope, key_for, today


def request(host, path, obj=None):
    cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=10", "--", host,
           "curl -sS --max-time 15 -H 'X-Growth: 1' -H 'Content-Type: application/json' " +
           ("--data-binary @- " if obj is not None else "") + "http://127.0.0.1:8787/api/" + path]
    out = subprocess.run(cmd, input=json.dumps(obj).encode() if obj is not None else b"",
                         stdout=subprocess.PIPE, check=True, timeout=40)
    return json.loads(out.stdout)


def practice_event(args):
    return dict(id=uuid.uuid4().hex, practice_id=args.practice_id or uuid.uuid4().hex,
                date=args.date, timezone=TZ, source="desktop-codex", kind="practice",
                question_id=key_for(args.title), minutes=args.minutes, stage=args.stage,
                data=dict(name=args.title, verified=args.verified))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("GROWTH_SSH", "pi@raspberrypi.local"))
    cmd = parser.add_subparsers(dest="cmd", required=True)
    cmd.add_parser("status")
    cmd.add_parser("flush")
    cmd.add_parser("send", help="read one complete JSON event from standard input")
    p = cmd.add_parser("practice")
    p.add_argument("title")
    p.add_argument("--stage", type=int, choices=range(1,5), required=True)
    p.add_argument("--verified", action="store_true")
    p.add_argument("--minutes", type=int, default=0)
    p.add_argument("--date", default=today())
    p.add_argument("--practice-id")
    cmd.add_parser("pending")
    resolve = cmd.add_parser("resolve", help="resolve one queued conflict after review")
    resolve.add_argument("id")
    resolve.add_argument("decision", choices=["separate","cancel"])
    args = parser.parse_args()
    if args.cmd == "status":
        print(json.dumps(request(args.host, "version")))
        return
    os.umask(0o077)
    folder = Path.home()/".local"/"share"/"growth-desktop"
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder/"outbox.sqlite3")
    db.execute("CREATE TABLE IF NOT EXISTS queue(host TEXT,id TEXT,payload TEXT,confirmed INTEGER, PRIMARY KEY(host,id))")
    if args.cmd in ("send", "practice"):
        ev = practice_event(args) if args.cmd == "practice" else json.load(sys.stdin)
        envelope(ev)
        if ev["stage"] >= 3 and ev["data"].get("verified") is not True:
            raise SystemExit("Independent passes require explicit --verified.")
        with db:
            db.execute("INSERT INTO queue VALUES(?,?,?,0)", (args.host, ev["id"],json.dumps(ev)))
        print("queued", ev["id"], "practice", ev["practice_id"])
    if args.cmd == "resolve":
        with db:
            db.execute(("DELETE FROM queue" if args.decision=="cancel" else "UPDATE queue SET confirmed=1")+
                       " WHERE host=? AND id=?", (args.host,args.id))
    for eid, payload, confirmed in db.execute(
            "SELECT id,payload,confirmed FROM queue WHERE host=? ORDER BY rowid",(args.host,)).fetchall():
        ev=json.loads(payload)
        if args.cmd=="pending":
            print(eid, ev["date"], ev["kind"], ev["practice_id"], ev["minutes"], ev["stage"])
            continue
        try:
            result=request(args.host,"events",dict(event=ev,confirmed=bool(confirmed)))
        except (subprocess.SubprocessError, OSError, ValueError):
            raise SystemExit("Offline or no receipt. Still queued. Use flush to retry.")
        if "error" in result or "revision" not in result:
            raise SystemExit(f"Pending {eid}: {result.get('error','no receipt')}")
        with db:
            db.execute("DELETE FROM queue WHERE host=? AND id=?",(args.host,eid))
        print("confirmed",json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    main()
