"""Is a final answer handing the user a menu of next steps? Shared by the Claude/Codex
Stop gate and the Antigravity (Gemini) Stop hook so both catch the same endings."""
from __future__ import annotations

import re

# A final that hands the user a menu ("X or Y first?", "Want me to X?") gets the
# keep-working push even while he is awake (Kenji, 6 Dec 2026: "it should just plan
# whats the best order ... the only thing it needs an ask for is like when im
# designing or ... lots of money").
MENU_ASK = re.compile(
    r"(?im)\b(?:want (?:me )?to|should i|shall i|do you want|would you like|which (?:one|first|order|do you)"
    r"|or (?:should i|do you|would you rather)|ok to|ready (?:for me )?to|look good|how do you want"
    r"|waiting on (?:kenji|you|the user)|your call|you pick|say (?:go|the word))\b[^?]{0,400}\?"
    # Statement-form asks with no "?" (Gemini replay, 6 Dec 2026): 'Say "go" and I'll ...'.
    r"|\bsay [\"'“‘]?(?:go|the word)\b")


MENU_MARKER = "<!-- farplane-menu:v1 -->"
# A real ask (a design call he owns, spend over the limit, publishing, deleting) closes on a
# `Waiting on Kenji:` line that names that reason; 6 of 19 missed menus hid behind a bare one.
NAMED_ASK = re.compile(
    r"(?im)^\W*waiting on (?:kenji|you|the user)\b[^\n]*(?:\$\s*\d|spend|cost|pay|publish|post\b|"
    r"message|email|send\b|delete|irreversib|live\b|production|prod\b|dns\b|design|look\b|feel\b|"
    r"colou?r|layout|style|brand|password|"
    r"log ?in|sign ?in|credential)")
MENU_NUDGE = (
    f"#### Rank, don't menu\n\n{MENU_MARKER}\n\n"
    "- **Seen:** Your answer ends by asking the user to pick a next step or its order.\n"
    "- **Do instead:** Score each option `value = gain × odds ÷ (cost_$ + hours)`, run "
    "the best one now, then the next while each stays worth it. Say the order and "
    "why in one line.\n"
    "- **Ask only when:** It is a design call the user owns (look, feel, product "
    "direction) or hits a STOP line (spend over the limit, irreversible loss, "
    "publishing as them). Then end with `Waiting on Kenji: <the choice and that reason>`.\n"
    "- **Return:** Do not mention this gate."
)


def ends_on_menu(final: object) -> bool:
    if not isinstance(final, str):
        return False
    tail = final.strip()[-600:]
    return bool(MENU_ASK.search(tail)) and not NAMED_ASK.search(tail)
