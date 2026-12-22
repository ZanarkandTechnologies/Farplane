"""Does a finished work reply show the user a visual, and is the thread due a recap film?

Shared by the Claude/Codex Stop gate and the Antigravity (Gemini) Stop hook. Kenji, 6 Dec
2026: "visuals are very important for conveying information and should be on all threads,
if thread is super long worth making a video". Measured that day: 19-20% of report-length
T3 replies (23 Nov - 6 Dec) carried any image, clip or diagram. Kenji, 22 Dec 2026: "i want all
thread that has run something for more than 30 mins to always gen a video to summarize what it
has worked on, kinda for teaching me what happened vox style".
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

# Anything the user actually sees rendered: a Markdown embed (![alt](path)), an
# absolute video clip path (e.g. "Clip: /tmp/demo.mp4"), a Mermaid block, or a
# published artifact link. Bare `.jpg`/`.png` filenames in prose NEVER render and
# must not satisfy this check (15 Dec 2026: 11 of 38 missing-visual 3D turns typed
# `.sparse.jpg` / `00013.jpg` in text with zero embeds and bypassed the hook).
EMBED_TARGET = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
NON_EMBED_VISUAL = re.compile(
    r"(?i)(?:^|[\s(])(?:/|~/)[^\s)`\"']+\.(?:mp4|mov|webm)\b"
    r"|```mermaid"
    r"|claude\.ai/\S*artifact")
VISUAL = re.compile(
    r"(?i)!\[[^\]]*\]\([^)]+\)"
    r"|(?:^|[\s(])(?:/|~/)[^\s)`\"']+\.(?:mp4|mov|webm)\b"
    r"|```mermaid"
    r"|claude\.ai/\S*artifact")
BARE_MEDIA = re.compile(r"(?i)\.(?:png|jpe?g|gif|webp|svg|mp4|mov|webm)\b")
# A recap film lives in a recaps/ folder, so a clip of one feature or bug never passes for it.
RECAP_FILM = re.compile(r"(?i)/recaps/[^\n)`\"']+\.mp4\b")
# Tools that put a visual in front of the user without a path in the reply (T3 inline render).
SHOWN_TOOL = re.compile(r"html_render$")
VISUAL_MARKER = "<!-- farplane-visual:v1 -->"
RECAP_MARKER = "<!-- farplane-recap-video:v1 -->"
MIN_REPORT_WORDS = 150   # a turn that only ran tools must say this much to count as a report
RECAP_MINUTES = 30       # agent work since the last recap film (or the last ask for one)
GAP_CAP_S = 300          # longer silences (Kenji away, overnight) are not work


def has_visual(text: object) -> bool:
    return isinstance(text, str) and bool(VISUAL.search(text))


def embedded_paths(text: object) -> set[str]:
    if not isinstance(text, str):
        return set()
    return {m.strip() for m in EMBED_TARGET.findall(text) if m.strip()}


def _iso_ts(stamp: object) -> float | None:
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _all_recycled(final: str, prior_embeds: set[str] | None, turn_start_ts: float | None) -> bool:
    """True when every embedded image in `final` already appeared in a prior turn and wasn't regenerated."""
    if not prior_embeds or NON_EMBED_VISUAL.search(final):
        return False
    cur = embedded_paths(final)
    if not cur or not (cur <= prior_embeds):
        return False
    if turn_start_ts is not None:
        for raw in cur:
            p = Path(raw).expanduser()
            try:
                if p.exists() and p.stat().st_mtime >= turn_start_ts:
                    return False  # overwritten fresh during this turn
            except OSError:
                continue
    return True


def active_hours(stamps: list[str]) -> float:
    """Hours of work in a transcript: gaps between rows, each capped at GAP_CAP_S."""
    times = [t for stamp in stamps if (t := _iso_ts(stamp)) is not None]
    times.sort()
    return sum(min(b - a, GAP_CAP_S) for a, b in zip(times, times[1:])) / 3600


def recap_minutes(rows: list[tuple[str, str]]) -> float:
    """Minutes of work since the last recap film or ask. `rows` are (timestamp, text) in order."""
    since = 0
    for idx, (_, text) in enumerate(rows):
        if RECAP_MARKER in text or RECAP_FILM.search(text):
            since = idx
    return active_hours([stamp for stamp, _ in rows[since:]]) * 60


def visual_reason(final: object, *, edited: bool, tooled: bool, shown: bool, minutes: float,
                  guide: str, prior_embeds: set[str] | None = None,
                  turn_start_ts: float | None = None) -> str | None:
    """The nudge for this stop, or None. Discussion replies (no work this turn) are exempt."""
    if not isinstance(final, str) or not final.strip():
        return None
    recycled = (not shown) and _all_recycled(final, prior_embeds, turn_start_ts)
    mentions_unembedded_media = bool(BARE_MEDIA.search(final)) and not has_visual(final)
    if not (edited or (tooled and (len(final.split()) >= MIN_REPORT_WORDS or mentions_unembedded_media or recycled))):
        return None
    need_visual = not (shown or (has_visual(final) and not recycled))
    need_recap = minutes >= RECAP_MINUTES and not RECAP_FILM.search(final)
    if not (need_visual or need_recap):
        return None
    lines = [f"#### Show it\n\n{VISUAL_MARKER}"]
    if need_recap:
        lines[0] += f"\n{RECAP_MARKER}"
    lines.append("")
    if need_visual:
        if recycled:
            lines.append(
                "- **Seen:** Every image embedded in this reply was already shown in an earlier turn "
                "(recycled stale visual).\n"
                "- **Do:** Render a fresh visual of the exact objects, marks, or diff this turn "
                "changed or discussed—paint every named ID (e.g. `mark 99`, `mark 16`, `w17`) onto "
                "the photo or plan, and embed it with `![caption](/abs/path.png)`.")
        else:
            lines.append(
                "- **Seen:** This turn did work (or named an image/clip) and the reply embeds no "
                "picture: no `![caption](/abs/path.png)`, rendered chart, diagram or clip.\n"
                "- **Do:** Lead the reply with the one visual that carries the result: a screenshot "
                "or render of a visible change, a chart of before/after numbers, or a small diagram "
                "of what changed. Embed images with `![caption](/abs/path.png)` — a bare filename "
                "like `00013.jpg` does not render. Keep the command output as the proof under it.")
    if need_recap:
        lines.append(
            f"- **Recap film:** About {minutes:.0f} min of work since the last one. Make the voiced "
            f"Vox-style film that teaches the user what happened, as `{guide}` says, from pictures and "
            "clips this thread already has. Render it in the background. Put its absolute path "
            "(`~/.farplane/recaps/...`) at the top of the reply.")
    lines.append("- **Return:** The same reply with the visual added; do not mention this gate.")
    return "\n".join(lines)
