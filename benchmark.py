"""Synthetic timings only. No user database, browser or external services."""
import json
import statistics
import time
from datetime import date, timedelta

from server import Store, canonical, iso, today
from model import TZ


def minute(i, start):
    key = f"bench-{i}"
    return dict(id=key, practice_id=key, source="bench", timezone=TZ,
                date=str(start + timedelta(days=i // 20)), kind="minutes",
                data=dict(activity="study", mode="add"), stage=0, minutes=1, question_id="")


def measure(n, cold):
    store = Store(":memory:")
    start = date.fromisoformat(today()) - timedelta(days=(n + 7) // 20)
    try:
        with store.db:
            store.db.executemany("INSERT INTO events(id,practice,payload,received) VALUES(?,?,?,?)",
                                 ((e["id"], e["practice_id"], canonical(e), iso())
                                  for e in (minute(i, start) for i in range(n))))
        state = store.read()
        def size(obj):
            return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode())
        sizes = size(state), size(store.summary())
        timings = []
        for i in range(n, n + 7):
            event = minute(i, start)
            # Compare the same commit path, forcing a full replay only for the baseline.
            if cold:
                store.ledger.append_view = lambda _: None
            clock = time.perf_counter()
            store.submit(event, base=i)
            timings.append((time.perf_counter() - clock) * 1000)
        actual = store.read()
        store.cache = None
        assert actual == store.read()
        return statistics.median(timings), sizes
    finally:
        store.db.close()


if __name__ == "__main__":
    print("events  replay_ms  incremental_ms  state_bytes  summary_bytes")
    for count in (100, 1000, 5000, 10000):
        baseline, _ = measure(count, True)
        elapsed, (full, summary) = measure(count, False)
        print(f"{count:6d}  {baseline:9.2f}  {elapsed:14.2f}  {full:11d}  {summary:13d}")
