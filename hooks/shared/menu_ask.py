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
# A real ask names its STOP reason as a tag; the agent judges which one applies, this only
# checks a tag is there. It replaced a keyword list that sent back real asks worded another
# way ("allowance", "migration"; Kenji, 21 Dec 2026). Reasons, not actions: the STOP list in
# runtimes/AGENTS.md plus sign-ins only he can do.
STOP_REASONS = ("design", "spend", "data loss", "publish", "live", "login")
TAGGED_ASK = re.compile(
    r"(?im)^\W*waiting on (?:kenji|you|the user)\W{1,6}(?:" + "|".join(STOP_REASONS) + r")\s*[\])]")
MENU_NUDGE = (
    f"#### Rank, don't menu\n\n{MENU_MARKER}\n\n"
    "- **Seen:** Your answer ends by asking the user to pick a next step or its order.\n"
    "- **Do instead:** Score each option `value = gain × odds ÷ (cost_$ + hours)`, run "
    "the best one now, then the next while each stays worth it. Say the order and "
    "why in one line.\n"
    "- **Ask only when:** One of these is really the reason: `design` (look, feel, product "
    "direction), `spend` (over the limit, or his Codex allowance), `data loss` (irreversible), "
    "`publish` (posting or messaging as him or a company), `live` (turning off or changing "
    "something live that others use), `login` (a sign-in only he can do). Then end with the tag: "
    "`Waiting on Kenji: [spend] <the one choice>`. If none fits, pick the best option and do it.\n"
    "- **Return:** Do not mention this gate."
)


def ends_on_menu(final: object) -> bool:
    if not isinstance(final, str):
        return False
    tail = final.strip()[-600:]
    return bool(MENU_ASK.search(tail)) and not TAGGED_ASK.search(final)
