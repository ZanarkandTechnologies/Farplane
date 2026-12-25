#!/usr/bin/env python3
"""Tell Kenji on Telegram when this Mac runs low on disk, and which agent folder grew.

Run every hour by the T3 Code scheduled task "Disk space watch" (farplane/automations/disk-space-watch.md).
Reading free space is instant, so that message goes first; measuring folders takes minutes, so it happens
once a day and after a line is crossed, and what grew follows in a second message. Never deletes
anything: proposals and cleaning belong to disk-review.py.

25 Dec 2026: free space went from 61 GB to 1 GB in three days, the last 7 GB in half an hour, and
nothing said so.

  disk-space-watch.py             check, and message Kenji when a line is crossed
  disk-space-watch.py --dry-run   print what it would send; send nothing, save no state
  disk-space-watch.py --free-gb N pretend N GB are free (always a dry run)
  disk-space-watch.py --test      send one test line, to prove the phone route works

Lines: 40, 20, 10 and 5 GB free. Each fires once, and again only after free space was back 10 GB above it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
STATE = HOME / ".farplane" / "disk-space-watch" / "state.json"
SENDER = ROOT / "skills" / "notify" / "scripts" / "send_message.py"

GB = 1e9
LINES_GB = [40, 20, 10, 5]
REARM_GB = 10
BASELINE_S = 86400
DU_TIMEOUT_S = 600       # each folder; a folder that takes longer is left out of the message
FOLDERS = {              # what agents write to, by the name Kenji knows
    "agent scratch files": Path(f"/private/tmp/claude-{os.getuid()}"),
    "T3 worktrees": HOME / ".t3/worktrees",
    "Claude worktrees": HOME / "Eddison/oures/.claude/worktrees",
    "room rebuilds (oures-manual)": HOME / "Eddison/oures-manual",
    "research runs": HOME / "Eddison/research",
    "scan runs": HOME / ".cache/oures-shell-runs",
    "Claude chats": HOME / ".claude/projects",
    "T3 Code data": HOME / ".t3/userdata",
    "Docker": HOME / "Library/Containers/com.docker.docker",
}


def crossed(free: float, sent: list[int]) -> tuple[list[int], list[int]]:
    """(lines newly crossed, lines that stay quiet). A line is ready again once free is REARM_GB above it."""
    quiet = [g for g in sent if free < g + REARM_GB]
    return [g for g in LINES_GB if free < g and g not in quiet], quiet


def measure() -> dict[str, float]:
    def one(item: tuple[str, Path]) -> tuple[str, float | None]:
        name, path = item
        if not path.exists():
            return name, None
        try:
            out = subprocess.run(["nice", "-n", "15", "du", "-sxk", str(path)], capture_output=True, text=True,
                                 timeout=DU_TIMEOUT_S).stdout
            return name, int(out.split()[0]) * 1024 / GB
        except (subprocess.TimeoutExpired, IndexError, ValueError):
            return name, None
    with ThreadPoolExecutor(max_workers=3) as pool:
        return {n: round(v, 1) for n, v in pool.map(one, FOLDERS.items()) if v is not None}


def low(free: float, base: dict) -> str:
    text = f"boss, your Mac has {free:.0f} GB of disk left."
    if "free" in base:
        text += f" It was {base['free']:.0f} GB {max(1, round((time.time() - base['at']) / 3600))} h ago."
    return text + " Nothing was deleted."


def grown(now: dict[str, float], base: dict) -> str | None:
    old = base.get("sizes", {})
    grew = sorted(((now[n] - old[n], n) for n in now if n in old and now[n] - old[n] >= 0.5), reverse=True)[:3]
    if grew:
        return "Disk, what grew most:\n" + "\n".join(f"- {n}: +{d:.1f} GB, now {now[n]:.0f} GB" for d, n in grew)
    big = sorted(now.items(), key=lambda kv: -kv[1])[:3]
    return "Disk, biggest agent folders:\n" + "\n".join(f"- {n}: {v:.0f} GB" for n, v in big) if big else None


def send(text: str) -> None:
    cmd = ["doppler", "run", "--project", "farplane", "--config", "dev_personal", "--",
           sys.executable, str(SENDER), "--raw-telegram"]
    r = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"Telegram send failed: {(r.stderr or r.stdout).strip()[-300:]}")


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")  # a full disk must not leave half a file
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


def check(free: float, state: dict, dry: bool) -> dict:
    new, quiet = crossed(free, state.get("sent", []))
    base = state.get("base", {})
    stale = time.time() - base.get("at", 0) >= BASELINE_S
    texts = [low(free, base)] if new else []
    if not dry:
        for t in texts:
            send(t)  # before the state: a failed send is tried again on the next run
        save_state({"sent": sorted(set(quiet) | set(new)), "base": base})
    sizes = measure() if new or (stale and not dry) else {}
    if new and (more := grown(sizes, base)):
        texts.append(more)
        if not dry:
            send(more)
    if stale and not dry:
        base = {"at": time.time(), "free": round(free, 1), "sizes": sizes}
        save_state({"sent": sorted(set(quiet) | set(new)), "base": base})
    return {"at": time.strftime("%F %T"), "free_gb": round(free, 1), "crossed": new, "sent": bool(texts) and not dry, "texts": texts}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--free-gb", type=float)
    a = ap.parse_args()
    if a.test:
        send("boss, disk watch test: you get a line like this when your Mac drops below 40, 20, 10 or 5 GB free.")
        print(json.dumps({"sent": "test"}))
    else:
        free = a.free_gb if a.free_gb is not None else shutil.disk_usage("/System/Volumes/Data").free / GB
        print(json.dumps(check(free, load_state(), a.dry_run or a.free_gb is not None)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
