"""Does a reply that changed code say which layer owns each change, and why not the next one?

Kenji asked about 60 times in 14 days (24 Nov - 8 Dec 2026, 15 Rooms threads) "where does
rule stay? in the agent prompt right? why not other owners? is this in the right layer of
abstraction?". 8 Dec: "figure out how to improve the agents response format such that i dont
have to ask this ever again". The rule itself is "Right owner, right layer" in the global
rules; this only checks that a code-changing reply carries its `Placed:` line.
"""
from __future__ import annotations

from pathlib import PurePosixPath
import re

PLACED_MARKER = "<!-- farplane-placed:v1 -->"
# Source code, plus agent prompt files (a rule moved into a prompt is a placement too).
CODE_FILE = re.compile(
    r"\.(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|swift|kt|java|rb|cs|vue|svelte|sql|sh)$"
    r"|(?:prompt|instructions)[\w.-]*\.(?:md|txt)$", re.I)
NOT_PLACED = re.compile(
    r"(?i)(?:\.test\.|\.spec\.|_test\.|/tests?/|__tests__/|/e2e/|/fixtures?/|(?:^|/)test_"
    r"|/(?:private/)?tmp/|/scratchpad/|/\.farplane/|/var/folders/)")
PLACED_LINE = re.compile(r"(?im)^[\s>*+|-]*[*_`]{0,2}placed[*_`]{0,2}\s*[:|]")
PATCH_FILE = re.compile(r"(?m)^\*\*\* (?:Add|Update) File: (.+)$")
# The reply explicitly reports or proposes a code, PR, commit, rule, or prompt change
# (e.g. via shell, subagent, or PR). Tightened 9 Dec 2026 after passive filename/hex/PR
# mentions (`Three.js`, `#373638`, `awin-feed.ts`, "only in your open PR #3228") caused
# 68 of 95 (72%) stop-hook fires on turns that edited zero code files.
_PR_REF = r"(?:PR\s*(?:\[)?\#?\d{2,}(?:\]\([^)]+\))?|\#\d{3,}\b)"
TALKS_CODE = re.compile(
    r"(?ix)("
    r"\b(?:opened|created|pushed|merged|updated|shipped|landed|fixes\s+are\s+on|combined)\s+(?:a\s+|the\s+|as\s+)?" + _PR_REF +
    r"|\bPR\s*(?:\[)?\#?\d{2,}(?:\]\([^)]+\))?\s+(?:is\s+(?:open|up|ready|merged)|adds|fixes|moves|changes|removes|replaces)"
    r"|\bcommit(?:ted)?\s+`?[0-9a-f]{7,}\b"
    r"|\b(?:add|move|put|change|remove|drop|update|keep|fix|rewrite|replace|split|wire)\w*\s+(?:[\w`'-]+\s+){0,4}(?:rule|prompt|layer|hook|validator)\b"
    r"|\b(?:one|new|this|that)\s+(?:[\w-]+\s+){0,2}rule\s+(?:in\s+the\s+|changes?\b|moves?\b|goes\b|lives\b|belongs\b)"
    r"|\b(?:move|put|keep|fix)\w*\s+(?:it|this|that|them)\s+in\s+the\s+(?:\w+\s+)?prompt\b"
    r")")


def edited_paths(row: dict) -> list[str]:
    """Paths a Claude Edit/Write/MultiEdit/NotebookEdit or a Codex apply_patch row changed."""
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    found: list[str] = []
    if row.get("type") == "assistant" and isinstance(content, list):
        for part in content:
            if not (isinstance(part, dict) and part.get("type") == "tool_use"):
                continue
            args = part.get("input") if isinstance(part.get("input"), dict) else {}
            if part.get("name") in {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
                found.append(str(args.get("file_path") or args.get("notebook_path") or ""))
            elif part.get("name") == "apply_patch":
                found += PATCH_FILE.findall(str(args.get("command") or args.get("input") or ""))
    item = row.get("payload")
    if row.get("type") == "response_item" and isinstance(item, dict) and item.get("name") == "apply_patch":
        found += PATCH_FILE.findall(str(item.get("input") or item.get("arguments") or ""))
    return [p.strip() for p in found if p.strip()]


def code_files(paths: list[str]) -> list[str]:
    return sorted({PurePosixPath(p).name for p in paths if CODE_FILE.search(p) and not NOT_PLACED.search(p)})


def placement_reason(final: object, changed: list[str]) -> str | None:
    """The nudge, or None when no code changed or was named, or the reply already places it."""
    if not isinstance(final, str) or not final.strip() or PLACED_LINE.search(final):
        return None
    if not (changed or TALKS_CODE.search(final)):
        return None
    names = (", ".join(changed[:6]) + (" …" if len(changed) > 6 else "")) or "named in the reply"
    return (
        f"#### Say where it lives\n\n{PLACED_MARKER}\n\n"
        f"- **Seen:** This reply changes or proposes code ({names}) and does not say which "
        "layer owns each change.\n"
        "- **Do:** Add one `Placed:` line per change, made or proposed: `<change> -> <layer and file>; not <the "
        "next-best layer> because <why>`. In software with an agent in it the layers are: prompt "
        "(judgment, tips, common mistakes), tools (exact actions and measurements), shared data "
        "(one typed definition), code (wiring, context, checking the reply's shape), reviewer "
        "(scores and sends back). A code rule that overrides the model's answer afterwards "
        "(size threshold, per-kind fallback, cleanup rule) is a bandage: move it or label it.\n"
        "- **Return:** The same reply with the `Placed:` lines added; do not mention this gate.")
