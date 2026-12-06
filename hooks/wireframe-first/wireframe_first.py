#!/usr/bin/env python3
"""Wireframe first: the first new screen, panel or component file in a turn, with no
wireframe shown in the thread's last 3 user turns, gets feedback to show one now.

Kenji, 6 Dec 2026, on the Rooms Debugger thread (5 new UI files, no wireframe before any):
"it just makes features without showing me what its done, and it should automatically
propose wiregrames instead of waiting on me to do so".

PostToolUse on Write (Claude, tool_response.type == "create") and apply_patch (Codex,
"*** Add File:"). Once per user turn; free; never blocks on errors.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT / "hooks" / "shared", ROOT / "hooks" / "continuation"):
    sys.path.insert(0, str(directory))

from continuation import bounded_rollout_lines, claude_entry  # noqa: E402

STATE = Path(os.environ.get("FARPLANE_WIREFRAME_DIR", Path.home() / ".farplane" / "wireframe-first"))
UI_FILE = re.compile(r"\.(?:tsx|jsx|vue|svelte)$")
NOT_UI = re.compile(r"(?i)(?:\.test\.|\.spec\.|\.stories\.|__tests__/|/tests?/|/e2e/)")
SHOWN_TOOL = re.compile(r"html_render|html_preview|claude-artifacts__publish|generate_diagram|use_figma")
WIREFRAME_FILE = re.compile(r"(?i)wirefram|mock-?up|sketch|\.excalidraw$")
# A picture of the proposal, not a screenshot of a result: its alt text or file name says so.
WIREFRAME_PICTURE = re.compile(
    r"(?i)!\[[^\]]*(?:wirefram|mock-?up|sketch)[^\]]*\]\(|(?:wirefram|mock-?up|sketch)[^\s)]*\.(?:png|jpe?g|svg|webp|html)")
TURNS_BACK = 3
MARKER = "<!-- farplane-wireframe:v1 -->"


def new_ui_files(payload: dict) -> list[str]:
    tool, given = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(given, dict):
        return []
    paths: list[str] = []
    if tool == "Write":
        response = payload.get("tool_response")
        if isinstance(response, dict) and response.get("type") == "create":
            paths.append(str(given.get("file_path", "")))
    elif tool == "apply_patch":
        command = given.get("command") or given.get("input") or ""
        paths += [line.removeprefix("*** Add File: ").strip()
                  for line in str(command).splitlines() if line.startswith("*** Add File: ")]
    return [p for p in paths if UI_FILE.search(p) and not NOT_UI.search(p)]


def shows_wireframe(row: dict) -> bool:
    """An agent row that put a proposed layout in front of the user (result screenshots don't count)."""
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if row.get("type") != "assistant" or not isinstance(content, list):
        return False
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and WIREFRAME_PICTURE.search(str(part.get("text", ""))):
            return True
        if part.get("type") == "tool_use":
            name, args = str(part.get("name", "")), part.get("input") or {}
            if SHOWN_TOOL.search(name):
                return True
            if name == "Write" and WIREFRAME_FILE.search(str(args.get("file_path", ""))):
                return True
            if name.endswith("send_to_user") and WIREFRAME_PICTURE.search(json.dumps(args)):
                return True
    return False


def turn_state(path: str) -> tuple[str, bool]:
    """(key of the current user turn, whether a wireframe was shown in the last turns)."""
    lines, _ = bounded_rollout_lines(Path(path))
    key, turns = "", 0
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        entry = claude_entry(row)
        if entry and entry[0] == "user":
            turns += 1
            key = key or str(row.get("timestamp") or row.get("uuid") or turns)
            if turns >= TURNS_BACK:
                break
            continue
        if shows_wireframe(row):
            return key, True
    return key, False


def gate(payload: dict) -> dict | None:
    files = new_ui_files(payload)
    path, session = payload.get("transcript_path"), str(payload.get("session_id") or "")
    if not files or not isinstance(path, str):
        return None
    key, shown = turn_state(path)
    if shown:
        return None
    flag = STATE / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session)}.turn"
    try:
        if flag.read_text() == key:
            return None
    except OSError:
        pass
    STATE.mkdir(parents=True, exist_ok=True)
    flag.write_text(key)
    names = ", ".join(Path(f).name for f in files)
    return {"decision": "block", "reason": (
        f"#### Wireframe first\n\n{MARKER}\n\n"
        f"- **Seen:** You created new UI ({names}) and the thread shows no wireframe of it.\n"
        "- **Do now:** Before more UI code, show a low-fi wireframe of the screen: grey boxes, "
        "real labels and real data, one frame per state (empty, loaded, error, selected). "
        "Render it where the user sees it (T3 `html_render`, a published artifact, or an "
        "embedded image) with one line on what each part is for.\n"
        "- **Then:** Keep building to it in this turn. Wait for an answer only for a look call on "
        "a customer-facing screen or on someone else's UI (a STOP line).\n"
        "- **Return:** Do not mention this hook.")}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        result = gate(payload) if isinstance(payload, dict) else None
        if result:
            sys.path.insert(0, str(ROOT / "hooks" / "shared"))
            from hook_delivery import report_gate_block
            report_gate_block(payload, "wireframe-first")
            print(json.dumps(result))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
