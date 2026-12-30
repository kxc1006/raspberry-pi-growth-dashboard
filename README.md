# Raspberry Pi Growth Dashboard

**English** | [简体中文](README.zh-CN.md)

A local-first practice journal for a **480 × 320 Raspberry Pi touchscreen**.
Track today's activities, technical interview preparation, and bass performance.
Tap a progress bar for details, or switch between two six-axis charts.
These previews use English labels and simulated data.
The [device interface](README.zh-CN.md) is in Simplified Chinese.

| Daily view | Personal goals |
| :---: | :---: |
| ![Daily progress, interview preparation and bass practice](docs/growth-progress-en.png) | ![Six personal goals on a radar chart with a progress table](docs/growth-filled-en.png) |

## Try it locally

Use Python 3.11+ with the IANA time zone database. On machines without that
database, install `tzdata` in your Python environment. No account is required.

```sh
python server.py --demo
```

Open [the demo](http://127.0.0.1:8789). Its in-memory journal disappears
when the process stops. Run `python server.py` without the flag for a separate,
initially empty journal at [localhost:8787](http://127.0.0.1:8787). Personal
data defaults to `~/.local/share/growth-dashboard`. Do not use a shared browser
profile: the latest state and offline queue are stored locally.

## What the scores mean

- **Daily activity:** 25 minutes of coding practice, 10 minutes of bass, and
  going outside are worth one third each. Extra minutes are recorded.
  Dates roll over at midnight in Shanghai. There is no streak penalty.
- **Interview readiness:** one verified, independent solution contributes
  `45 × 0.7 / 250 = 0.1260` percentage points. Repeating it does not stack.
  A verified retest on a later date brings it to `0.1800`. The rest comes
  from preparation, mock interviews and concept checklists. This measures
  activity against a target, not hiring odds.
- **Bass:** course units (25%), a confirmed repertoire (35%) and five
  performance skills (40%). Adding a song as a goal does not mark it played.
  Practice time alone does not increase a proficiency level.
- **Radar:** mastery averages the best stages of distinct attempted problems.
  Coverage uses the whole topic bank. An unmeasured axis is not a zero.
  Personal goals also include exercise, Japanese and active days.

The 250-problem target is independent of the **21 sample titles** in
[bank.json](bank.json). Use the settings screen for weights and targets.
Changes retain previous versions.

## Keep personal data local

Leave the tracked sample bank unchanged. To use a personal bank, copy its
six-array format to `bank.private.json` beside `journal.sqlite3`, outside
the checkout. For a local setup:

```sh
install -d -m 700 ~/.local/share/growth-dashboard
bank=~/.local/share/growth-dashboard/bank.private.json
if [ ! -e "$bank" ]; then install -m 600 bank.json "$bank"; fi
```

Edit only the private copy before first use. With `--data`, use the specified
directory instead. For the Pi service the directory is
`/var/lib/growth-dashboard`; keep the file readable only by the service user.
Restart after changes. Stable IDs depend on normalized titles, so keep the
original bank with any journal backups. Demo mode and automated tests use
the bundled samples, never the personal file.

Do not commit exports, screenshots of live data, keys, or practice logs.
The ignore rules are a fallback, not access control. Review the staged diff
before sharing. The optional reader resolves question IDs on the Pi.

## Architecture

```mermaid
flowchart LR
  K[Chromium kiosk] --> H[Python HTTP service]
  P[Paired phone] -->|LAN HTTPS| H
  C[Desktop CLI] -->|SSH| H
  G[Optional private Git inbox] -->|Read-only pull| I[Event validator]
  I --> H
  H --> D[(SQLite event journal)]
  D --> L[Replay and scoring]
  L --> H
```

[server.py](server.py) checks event IDs, practice IDs and revisions before
committing. [model.py](model.py) replays events, corrections and undo records.
[The browser](static/app.js) polls every five seconds and retries queued writes
after reconnecting. A receipt from the server, not a Git commit, confirms a write.

### What if the phone misses a receipt?

A phone logs 12 minutes. SQLite commits the entry, but the connection drops
before the reply arrives. The server restarts and another device logs an outing.
When the phone retries, [the server](server.py) checks the event and practice IDs
before rejecting an outdated revision. It returns the original ID and the current
revision (2). The outing stays on the record and the total is still 12 minutes.
Reusing the same ID for 20 minutes instead raises a conflict.

[The regression tests](test_growth.py) cover that restart and five simultaneous
submissions of the same event. Two tabs can also log offline at once: IndexedDB
transactions update a shared outbox per journal. Web Locks serialize delivery
where available. A receipt can only remove its matching queue head. The client
imports the old localStorage queue before retiring it. Reload all open tabs
after updating; do not clear site data while writes are pending.

### Keeping a long journal responsive

Routine entries such as minutes, practice and checklist items update a cached
projection. Undo, corrections, merges and configuration changes still replay
the full journal. The kiosk requests a summary with the latest 30 events;
earlier pages are tied to a revision so edits cannot silently shift a page.
The original full-state API remains available for sync clients. The service
still keeps history in memory and copies the list of row references on append.

Run [`python benchmark.py`](benchmark.py) to compare forced replay with the
incremental path using synthetic minute entries. It checks the result against
a cold replay. On one Raspberry Pi 5 with Python 3.13.5 and a customized question
bank, 10,000 entries took **120.73 ms vs 0.75 ms** per additional write (median
of seven, in-memory SQLite). Full state and summary measured 2,712,899 and
83,071 bytes of compact JSON. These numbers exclude storage and network latency
and vary with hardware, the question bank and event mix.

## Raspberry Pi setup

Start with a working touchscreen, Wi-Fi on `wlan0`, and a graphical session
that supports XDG autostart. The installer expects systemd, Python 3.11+,
OpenSSL, curl, iproute2, Chromium at `/usr/bin/chromium`, xset and CJK fonts.
The service uses the loopback interface and enables a paired HTTPS endpoint on
a private Wi-Fi address. Use a trusted network only. Do not forward these ports.

```sh
sudo bash deploy/install.sh
# As the desktop user, for automatic launch on the next graphical login:
install -Dm644 deploy/growth.desktop ~/.config/autostart/growth.desktop
```

Use `bash deploy/kiosk.sh` to launch now from a graphical session. Only the
kiosk URL hides the pointer. The service stores its journal and self-signed TLS
key under `/var/lib/growth-dashboard`. Check the certificate fingerprint on
the Pi before entering a one-time pairing code. A paired device has read/write
access to the entire journal. Pairing codes expire after 180 seconds, and
sessions after 30 days.

## Optional clients

- With existing trusted SSH access, run `python client.py --host USER@HOST status`.
  The CLI supports `practice`, `send`, `pending` and `flush`. Retry with the original
  practice ID. Use `resolve` only after checking for duplicates.
- [inbox.py](inbox.py) reads small, structured JSON events from a **separate
  private** repository called `growth-inbox`. The public source repo is not an
  event destination. See [the inbox guide](docs/inbox.md). No chat service,
  credentials, or third-party permissions are bundled.

## Verification

```sh
python -m unittest -v
# Optional UI checks with Node.js and Playwright:
npm install --no-save --package-lock=false playwright
npx playwright install chromium
PYTHON=python node test_ui.cjs
```

[CI checks](https://github.com/kxc1006/raspberry-pi-growth-dashboard/actions/workflows/checks.yml)
use isolated stores. Browser tests cover touch navigation, portrait
layout, cursor visibility, offline replay, correction, undo and target selection.
They also exercise two offline tabs, a page restart, concurrent reconnect,
migration from localStorage and access to older history.
They do not replace a physical touchscreen test. Set `CAPTURES` to an output
directory to collect test screenshots. [Icon notices](static/LICENSE-lucide.txt).
