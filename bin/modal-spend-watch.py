#!/usr/bin/env python3
"""Tell Kenji on Telegram when Modal spends more than a normal day.

Run every hour by launchd (`modal-spend-watch.py install` writes and loads its job). Reads Modal's own
billing report, so it sees every call however it was made: the CLI, the Python SDK, or Node's JS SDK.
The spend-approval hook only sees `modal run/deploy/serve/shell` typed in a shell, so it missed
$179 of scan2room research from 1 to 11 Dec 2026, which reached Modal through Node.

  modal-spend-watch.py            check today (UTC) and message Kenji when a line is crossed
  modal-spend-watch.py --dry-run  print what it would send; send nothing, save no state
  modal-spend-watch.py --test     send one test line, to prove the phone route works
  modal-spend-watch.py install    write ~/Library/LaunchAgents/com.farplane.modal-spend-watch.plist and load it

Lines: today's total past $10, then every further $10; $4 or more in the last two full hours (a
loop running; again every 3 hours while it runs); one app in one environment past $5 today. Each
line fires once a day.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path.home() / ".farplane" / "modal-spend-watch" / "state.json"
LABEL = "com.farplane.modal-spend-watch"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = Path.home() / ".farplane" / "logs" / "modal-spend-watch.log"
SENDER = ROOT / "skills" / "notify" / "scripts" / "send_message.py"
PROFILES = ["kenji", "kenjipcx", "oures-team"]  # Modal workspaces; everything Oures runs in oures since 24 Dec 2026

DAY_USD = 10.0        # a normal day is ~$2-5 (live scans + real builds on prod)
DAY_STEP_USD = 10.0   # then again at every further $10
BURST_USD = 4.0       # in the last two full hours
APP_USD = 5.0         # one app in one environment, today


def report(profile: str, start: str) -> list[dict]:
    env = {**os.environ, "MODAL_PROFILE": profile}
    out = subprocess.run(["modal", "billing", "report", "--start", start, "-r", "h", "--json"],
                         capture_output=True, text=True, env=env, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"modal billing report ({profile}): {out.stderr.strip()[:300]}")
    return json.loads(out.stdout or "[]")


def tally(rows: list[dict], now: dt.datetime) -> dict:
    """rows: one per app, hour and resource -> today's total, the last two full hours, per app."""
    cut = (now.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H")
    total = burst = 0.0
    apps: dict[str, float] = defaultdict(float)
    for r in rows:
        c = float(r["cost"])
        total += c
        apps[f'{r["description"]} ({r.get("environment") or "?"})'] += c
        if r["interval_start"][:13] >= cut:
            burst += c
    return {"total": total, "burst": burst, "apps": dict(sorted(apps.items(), key=lambda kv: -kv[1]))}


def lines_crossed(t: dict, sent: set[str]) -> list[str]:
    """The alert keys newly crossed, in order. Keys already in `sent` (today's) stay quiet."""
    keys = []
    step = int(t["total"] // DAY_STEP_USD)
    if t["total"] >= DAY_USD and f"day{step}" not in sent:
        keys.append(f"day{step}")
    # a loop still running is told again every 3 hours, never every hour
    block = f"burst{dt.datetime.now(dt.timezone.utc).hour // 3}"
    if t["burst"] >= BURST_USD and block not in sent:
        keys.append(block)
    for app, usd in t["apps"].items():
        if usd >= APP_USD and f"app:{app}" not in sent:
            keys.append(f"app:{app}")
    return keys


def message(t: dict, keys: list[str]) -> str:
    top = [f"- {a}: ${u:.2f}" for a, u in list(t["apps"].items())[:4] if u >= 0.5]
    head = f"Modal: ${t['total']:.2f} today (UTC)"
    if any(k.startswith("burst") for k in keys):
        head += f", ${t['burst']:.2f} in the last 2 hours (a loop is running)"
    hint = ""
    if any("(dev)" in a for a, u in t["apps"].items() if u >= APP_USD):
        hint = "\nDev-lane apps are Mac research runs: check the running scan2room threads."
    return f"boss, {head}\n" + "\n".join(top) + hint


def send(text: str) -> None:
    if os.environ.get("FARPLANE_MODAL_WATCH_SEND"):  # tests: a command that receives the text on stdin
        subprocess.run(os.environ["FARPLANE_MODAL_WATCH_SEND"], shell=True, input=text, text=True, check=True)
        return
    cmd = ["doppler", "run", "--project", "farplane", "--config", "dev_personal", "--",
           sys.executable, str(SENDER), "--raw-telegram"]
    r = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"Telegram send failed: {(r.stderr or r.stdout).strip()[-300:]}")


def load_state(day: str) -> set[str]:
    try:
        s = json.loads(STATE.read_text())
        return set(s.get("sent", [])) if s.get("day") == day else set()
    except (OSError, ValueError):
        return set()


def install() -> None:
    """The hourly launchd job: runs this script with the login shell's PATH (modal, doppler)."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    cmd = f'export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"; exec python3 "{Path(__file__).resolve()}"'
    esc = lambda x: x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    PLIST.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>-lc</string><string>{esc(cmd)}</string></array>
  <key>StartInterval</key><integer>3600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{LOG}</string>
  <key>StandardErrorPath</key><string>{LOG}</string>
</dict>
</plist>
""")
    subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
    subprocess.run(["launchctl", "load", str(PLIST)], check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("command", nargs="?", choices=["install"])
    a = ap.parse_args()
    if a.command == "install":
        install()
        print(json.dumps({"installed": str(PLIST)}))
        return 0
    if a.test:
        send("boss, Modal spend watch test: this is the line you get when Modal spends past a normal day.")
        print(json.dumps({"sent": "test"}))
        return 0
    now = dt.datetime.now(dt.timezone.utc)
    day = now.strftime("%Y-%m-%d")
    rows: list[dict] = []
    for p in PROFILES:
        rows += report(p, day)
    t = tally(rows, now)
    sent = load_state(day)
    keys = lines_crossed(t, sent)
    text = message(t, keys) if keys else None
    if text and not a.dry_run:
        send(text)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"day": day, "sent": sorted(sent | set(keys))}))
    print(json.dumps({"day": day, "total": round(t["total"], 2), "burst": round(t["burst"], 2),
                      "crossed": keys, "sent": bool(text) and not a.dry_run, "text": text}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
