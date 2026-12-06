"""Does a finished work reply show the user a visual, and is a long thread due a recap clip?

Shared by the Claude/Codex Stop gate and the Antigravity (Gemini) Stop hook. Kenji, 6 Dec
2026: "visuals are very important for conveying information and should be on all threads,
if thread is super long worth making a video". Measured that day: 19-20% of report-length
T3 replies (23 Nov - 6 Dec) carried any image, clip or diagram.
"""
from __future__ import annotations

from datetime import datetime
import re

# Anything the user sees as a picture: markdown image, a media file path, a Mermaid block,
# or a published artifact link.
VISUAL = re.compile(
    r"(?i)!\[[^\]]*\]\([^)]+\)|\.(?:png|jpe?g|gif|webp|svg|mp4|mov|webm)\b|```mermaid"
    r"|claude\.ai/\S*artifact")
CLIP = re.compile(r"(?i)\.(?:mp4|mov|webm)\b")
# Tools that put a visual in front of the user without a path in the reply (T3 inline render).
SHOWN_TOOL = re.compile(r"html_render$")
VISUAL_MARKER = "<!-- farplane-visual:v1 -->"
RECAP_MARKER = "<!-- farplane-recap-video:v1 -->"
MIN_REPORT_WORDS = 150   # a turn that only ran tools must say this much to count as a report
RECAP_HOURS = 3.0        # one recap clip per this many hours of agent work
GAP_CAP_S = 300          # longer silences (Kenji away, overnight) are not work


def has_visual(text: object) -> bool:
    return isinstance(text, str) and bool(VISUAL.search(text))


def active_hours(stamps: list[str]) -> float:
    """Hours of work in a transcript: gaps between rows, each capped at GAP_CAP_S."""
    times = []
    for stamp in stamps:
        try:
            times.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
        except (AttributeError, ValueError):
            continue
    times.sort()
    return sum(min(b - a, GAP_CAP_S) for a, b in zip(times, times[1:])) / 3600


def visual_reason(final: object, *, edited: bool, tooled: bool, shown: bool, hours: float,
                  recaps: int, script: str) -> str | None:
    """The nudge for this stop, or None. Discussion replies (no work this turn) are exempt."""
    if not isinstance(final, str) or not final.strip():
        return None
    if not (edited or (tooled and len(final.split()) >= MIN_REPORT_WORDS)):
        return None
    need_visual = not (shown or has_visual(final))
    need_recap = hours >= RECAP_HOURS * (recaps + 1) and not CLIP.search(final)
    if not (need_visual or need_recap):
        return None
    lines = [f"#### Show it\n\n{VISUAL_MARKER}"]
    if need_recap:
        lines[0] += f"\n{RECAP_MARKER}"
    lines.append("")
    if need_visual:
        lines.append(
            "- **Seen:** This turn did work and the reply shows no picture: no screenshot, "
            "chart, diagram or clip.\n"
            "- **Do:** Lead the reply with the one visual that carries the result: a screenshot "
            "of a visible change, a chart of before/after numbers, or a small diagram of what "
            "changed (rendered, not raw source where the app can show it). Embed it with its "
            "absolute path. Keep the command output as the proof under it.")
    if need_recap:
        lines.append(
            f"- **Long thread:** About {hours:.0f} h of work so far. Make a recap clip of 60 s or "
            "less from the screenshots and clips this thread already has (no new recording, at "
            f"most 10 min): `{script} OUT.mp4 --title \"<goal>\" SHOT::caption ...`. Put its path "
            "at the top of the reply.")
    lines.append("- **Return:** The same reply with the visual added; do not mention this gate.")
    return "\n".join(lines)
