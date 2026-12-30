#!/usr/bin/env python3
"""Local kiosk, SSH and paired private-LAN clients share a SQLite journal."""
import argparse
import hashlib
import ipaddress
import json
import mimetypes
import os
import secrets
import sqlite3
import ssl
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from model import CANDIDATES, Conflict, Ledger, TZ, envelope, fields, key_for, load_bank, require, today

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 512 * 1024
PAGE_SIZE = 30


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def identity(e):
    return canonical({k: v for k, v in e.items() if k not in ("id", "source")})


def delta(before, after, day):
    def minutes(state, key):
        return state["days"].get(day, {}).get(key, 0)
    return dict(scores=[(b or 0) - (a or 0) for a, b in zip(before["scores"], after["scores"])],
                study=minutes(after, "study") - minutes(before, "study"),
                bass=minutes(after, "bass") - minutes(before, "bass"))


class Store:
    def __init__(self, filename, demo=False):
        self.candidates = CANDIDATES
        if not demo and str(filename) != ":memory:":
            private_bank = Path(filename).with_name("bank.private.json")
            if private_bank.exists():
                self.candidates = load_bank(private_bank)
        self.db = sqlite3.connect(":memory:" if demo else filename, check_same_thread=False)
        self.lock = threading.RLock()
        self.demo = demo
        self.inbox = None
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS events(
            seq INTEGER PRIMARY KEY, id TEXT UNIQUE, practice TEXT UNIQUE,
            payload TEXT NOT NULL, received TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS devices(hash TEXT PRIMARY KEY, expires INTEGER);
        CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('store',?)", (secrets.token_hex(12),))
        self.uid = self.db.execute("SELECT value FROM meta WHERE name='store'").fetchone()[0]
        self.pin = None
        self.pin_until = 0
        self.pin_tries = 0
        self.cache = None
        if demo:
            self.submit(dict(id="sample-study", practice_id="sample-study", date=today(), timezone=TZ,
                             source="demo", minutes=17, question_id="", stage=1, kind="practice",
                             data=dict(name="First Occurrence")))
            self.submit(dict(id="sample-bass", practice_id="sample-bass", date=today(), timezone=TZ,
                             source="demo", minutes=0, question_id="", stage=0, kind="bass",
                             data=dict(index=1, level=3, evidence="示例")))

    def pairing(self):
        with self.lock:
            self.pin = f"{secrets.randbelow(10**8):08d}"
            self.pin_until = time.monotonic() + 180
            self.pin_tries = 5
            return self.pin

    def authorize(self, pin):
        with self.lock, self.db:
            if not self.pin or time.monotonic() >= self.pin_until or not self.pin_tries:
                return None
            self.pin_tries -= 1
            if not isinstance(pin, str) or not pin.isascii() or not secrets.compare_digest(self.pin, pin):
                return None
            self.pin = None
            token = secrets.token_hex(32)
            self.db.execute("INSERT INTO devices VALUES(?,?)", (digest(token), int(time.time()) + 2592000))
            return token

    def valid(self, token):
        with self.lock:
            return bool(self.db.execute("SELECT 1 FROM devices WHERE hash=? AND expires>?",
                                        (digest(token), int(time.time()))).fetchone())

    def read(self, when=None):
        with self.lock:
            when = when or today()
            if self.cache:
                if self.cache["date"] != when:
                    self.cache = {**self.cache, **self.ledger.view(when)}
                return self.cache
            rows = self.db.execute("SELECT payload,received FROM events ORDER BY seq").fetchall()
            events = [json.loads(r[0]) for r in rows]
            ledger = Ledger(events, self.candidates)
            effective = {e["id"]:e for e in ledger.events if e["kind"] == "practice"}
            history = [{**effective.get(e["id"],e), "received": r[1], "disabled": e["id"] in ledger.disabled}
                       for e, r in zip(events, rows)]
            self.ledger = ledger
            self.practice_days = {}
            self.version_dates = {}
            for h in history:
                if h["kind"] == "practice" and not h["disabled"]:
                    self.practice_days.setdefault(h["date"], []).append(h)
                if h["kind"] in ("config", "settings", "goal", "tracklist", "snapshot"):
                    self.version_dates[h["id"]] = h["date"]
            self.cache = {**ledger.view(when), "history": history, "revision": len(events),
                          "demo": self.demo, "store": self.uid, "last": rows[-1][1] if rows else None}
            return self.cache

    def summary(self):
        with self.lock:
            state = self.read()
            return {**state, "history": state["history"][-PAGE_SIZE:],
                    "before": max(0, state["revision"] - PAGE_SIZE),
                    "versionDates": self.version_dates}

    def history_page(self, revision, before, question=""):
        with self.lock:
            state = self.read()
            if revision != state["revision"]:
                raise Conflict("历史已更新，请刷新")
            require(0 <= before <= revision)
            rows = []
            while before and len(rows) < PAGE_SIZE:
                before -= 1
                row = state["history"][before]
                if question and self.ledger.resolve(row["question_id"]) != question:
                    continue
                rows.append(row)
            return dict(history=rows[::-1], before=before, revision=revision, store=self.uid)

    def submit(self, event, base=None, confirmed=False, repeat=False):
        with self.lock:
            old = self.cache
            try:
                with self.db:
                    return self._submit(event, base, confirmed, repeat)
            except Exception:
                # A failed commit must never leave an uncommitted view in memory.
                if self.cache is not old:
                    self.cache = None
                raise

    def _submit(self, event, base, confirmed, repeat):
        e = envelope(event)
        if e["kind"] in ("practice", "assign") and not e["question_id"]:
            e = dict(e, question_id=key_for(e["data"]["name"]))
        require(self.demo or e["source"] != "demo", "示例不能写入个人库")
        require(e["date"] <= today(), "不能提前登记未来的练习")
        raw = canonical(e)
        e = json.loads(raw)
        before = self.read()
        rows = self.db.execute("SELECT payload FROM events WHERE id=? OR practice=?",
                               (e["id"], e["practice_id"])).fetchall()
        if rows:
            existing = json.loads(rows[0][0])
            if len(rows) != 1 or identity(existing) != identity(e) or (
                    existing["id"] == e["id"] and raw != rows[0][0]):
                raise Conflict("事件或练习 ID 冲突，请核对原记录")
            return {"duplicate": True, "revision": before["revision"], "id": existing["id"]}
        kind, data = e["kind"], e["data"]
        if kind == "snapshot":
            if any(h["kind"] == kind and h["data"] == data for h in before["history"]):
                return {"duplicate": True, "revision": before["revision"]}
            require(before["canMigrate"], "快照只可导入空白个人库")
        if kind == "undo":
            fields(data, "target")
            require(any(h["id"] == data["target"] and not h["disabled"] for h in before["history"]),
                    "找不到可撤销的事件")
        if repeat or e["source"].startswith("chatgpt-"):
            if base != before["revision"]:
                raise Conflict("登记期间记录已变化，请重试")
        if kind == "practice" and not (confirmed or repeat):
            def target(row):
                key = row["question_id"] or key_for(row["data"]["name"])
                if key not in before["questions"]:
                    name = row["data"]["name"].strip().casefold()
                    key = next((k for k,q in before["questions"].items()
                                if q["number"] and q["number"].casefold()==name),key)
                while key in before["aliases"]:
                    key = before["aliases"][key]
                return key
            for h in reversed(self.practice_days.get(e["date"], ())):
                if h["disabled"] or h["source"] == e["source"] or h["date"] != e["date"]:
                    continue
                if h["kind"] == kind and target(h) == target(e):
                    raise Conflict("另一设备今天也登记过这道题，请核对是否是同一次练习")
        if base is not None and base != before["revision"] and not confirmed:
            if not (kind == "minutes" and data.get("mode") == "add"):
                raise Conflict("其他设备已更新记录，请核对后再提交")
        projection = self.ledger.append_view(e)
        received = iso()
        self.db.execute("INSERT INTO events(id,practice,payload,received) VALUES(?,?,?,?)",
                        (e["id"], e["practice_id"], raw, received))
        if projection is None:
            self.cache = None
            after = self.read()
        else:
            row = {**e, "received": received, "disabled": False}
            after = {**before, **projection.view(before["date"]), "last": received,
                     "history": before["history"] + [row], "revision": before["revision"] + 1}
            self.cache = after
            self.ledger = projection
            if kind == "practice":
                self.practice_days.setdefault(e["date"], []).append(row)
        diff = delta(before, after, e["date"])
        if kind == "practice":
            key = e["question_id"] or key_for(data["name"])
            while key in after["aliases"]:
                key = after["aliases"][key]
            q = after["questions"][key]
            diff["reviews"] = max(0, q["attempts"] - 1)
            diff["unchanged"] = q["stage"] == before["questions"].get(key, {}).get("stage")
        return dict(id=e["id"], revision=after["revision"], delta=diff, duplicate=False)


class DashboardHTTP(ThreadingHTTPServer):
    def get_request(self):
        client, addr = super().get_request()
        client.settimeout(12)
        return client, addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, content, mime="application/json", cookie=None):
        if not isinstance(content, bytes):
            content = canonical(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if "svg" not in mime else ""))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; style-src 'self' 'unsafe-inline'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        try:
            self.dispatch()
        except Conflict as exc:
            self.send(409, dict(error=str(exc)))
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError) as exc:
            message = str(exc) if type(exc) is ValueError and str(exc)[:1] > "\u3000" else "请核对字段、格式和日期"
            self.send(400, dict(error=message))
        except sqlite3.Error:
            self.server.store.cache = None
            self.send(503, dict(error="存储暂不可用，请稍后重试"))

    do_POST = do_GET

    def dispatch(self):
        server = self.server
        store = server.store
        host = self.headers.get("Host")
        allowed = f"{server.server_address[0]}:{server.server_port}"
        origin = ("https://" if server.mobile else "http://") + allowed
        if host != allowed or self.headers.get("Origin", origin) != origin or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.send(403, dict(error="来源不匹配"))
        if server.mobile and ipaddress.ip_address(self.client_address[0]) not in server.network:
            return self.send(403, dict(error="仅限同一局域网"))
        path = urlsplit(self.path).path
        post = self.command == "POST"
        if not post and path in ("/", "/style.css", "/app.js", "/icons.svg", "/sw.js"):
            f = STATIC / ("index.html" if path == "/" else path[1:])
            return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "text/plain")
        if not post and path == "/health":
            return self.send(200, dict(status="ok", demo=store.demo))
        if self.headers.get("X-Growth") != "1":
            return self.send(403, dict(error="缺少客户端标识"))
        if post:
            size = int(self.headers.get("Content-Length", "0"))
            require(0 < size <= MAX_BYTES and self.headers.get_content_type() == "application/json")
            body = json.loads(self.rfile.read(size))
            require(type(body) is dict)
        if server.mobile:
            if post and path == "/api/pair":
                token = store.authorize(body.get("pin"))
                if token:
                    return self.send(200, dict(ok=True), cookie=f"growth={token}; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000")
                return self.send(401, dict(error="配对码无效或已过期"))
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            if "growth" not in cookie or not store.valid(cookie["growth"].value):
                return self.send(401, dict(error="此设备需要配对"))
        if post and path == "/api/pin" and not server.mobile and server.phone:
            return self.send(200, dict(pin=store.pairing(), **server.phone))
        if not post and path == "/api/history":
            query = parse_qs(urlsplit(self.path).query, max_num_fields=3)
            return self.send(200, store.history_page(int(query["revision"][0]), int(query["before"][0]),
                                                     query.get("question", [""])[0]))
        if not post and path in ("/api/state", "/api/summary"):
            state = store.summary() if path == "/api/summary" else store.read()
            return self.send(200, dict(**state, mobile=server.mobile, pairing=bool(server.phone),
                                       inbox=store.inbox))
        if not post and path == "/api/version":
            s = store.read()
            return self.send(200, dict(store=store.uid, revision=s["revision"], date=s["date"],
                                       pairing=bool(server.phone), inbox=store.inbox))
        if post and path == "/api/inbox" and not server.mobile and not store.demo:
            fields(body, "checked last accepted added pending errors probes online head")
            require(size <= 4096 and type(body.get("online")) is bool)
            require(type(body.get("errors")) is list and type(body.get("probes")) is list)
            store.inbox = body
            return self.send(200, {"ok": True})
        if post and path == "/api/events":
            fields(body, "event base confirmed store" if server.mobile else "event base confirmed store repeat")
            require(body.get("store", store.uid) == store.uid, "数据集已变化，请核对来源")
            if server.mobile:
                require(body["event"]["source"].startswith("phone-"))
            result = store.submit(body["event"], body.get("base"), body.get("confirmed") is True,
                                  body.get("repeat") is True)
            return self.send(200, result)
        return self.send(404, dict(error="找不到接口"))


def listener(store, host="127.0.0.1", port=0, network=None):
    server = DashboardHTTP((host, port), Handler)
    server.store, server.mobile, server.network, server.phone = store, bool(network), network, None
    return server


def serve_lan(store, folder, local):
    import subprocess
    pem = folder / "lan.pem"
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem, folder / "lan.key")
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.read_text())).hexdigest()
    server = None
    while True:
        try:
            data = json.loads(subprocess.check_output(["ip", "-j", "-4", "addr", "show", "wlan0"]))
            allowed = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
            addr = next(ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}") for d in data
                        for a in d["addr_info"] if any(ipaddress.ip_address(a["local"]) in net for net in allowed))
            if server and server.server_address[0] != str(addr.ip):
                server.shutdown()
                server.server_close()
                server = None
            if server is None:
                server = listener(store, str(addr.ip), 8788, addr.network)
                server.socket = ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
                threading.Thread(target=server.serve_forever, daemon=True).start()
            local.phone = dict(url=f"https://{addr.ip}:8788", fingerprint=fingerprint)
        except (OSError, StopIteration, ValueError, subprocess.CalledProcessError):
            local.phone = None
            if server:
                server.shutdown()
                server.server_close()
                server = None
        time.sleep(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--lan", action="store_true")
    args = parser.parse_args()
    if args.data is None:
        args.data = Path.home()/".local/share/growth-dashboard"
    os.umask(0o077)
    if not args.demo:
        args.data.mkdir(parents=True, exist_ok=True)
    journal = Store(args.data / "journal.sqlite3", args.demo)
    httpd = listener(journal, port=8789 if args.demo else 8787)
    if args.lan and not args.demo:
        threading.Thread(target=serve_lan, args=(journal, args.data, httpd), daemon=True).start()
    print("Growth:", httpd.server_address, flush=True)
    httpd.serve_forever()
