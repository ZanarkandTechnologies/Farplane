"""What the Stop gate runs when nothing is configured (17 Nov 2026)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("stop_gate_defaults", ROOT / "hooks/stop-gate/stop_gate.py")
stop_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stop_gate)


class DefaultChecksTests(unittest.TestCase):
    def test_by_default_no_check_polices_the_wording(self):
        # Kenji, 17 Nov 2026: "cover the topline in the agents.md and dont cature
        # bottom line with the hooks" (1,112 length and format send-backs that week).
        self.assertEqual(stop_gate.configured_checks({}), frozenset({"spec", "notes", "menu", "visual", "placed", "continuation"}))
        payload = {"hook_event_name": "Stop", "last_assistant_message": "word " * 600}
        with patch.object(stop_gate, "load_runtime_env", return_value={}), \
                patch.object(stop_gate, "operator_asleep", return_value=False), \
                patch.object(stop_gate, "jev_gate") as jev:
            self.assertIsNone(stop_gate.run_gate(payload))
        jev.assert_not_called()

    def test_keep_working_push_runs_only_while_the_operator_is_asleep(self):
        payload = {"hook_event_name": "Stop", "last_assistant_message": "word " * 600}
        with patch.object(stop_gate, "load_runtime_env", return_value={}), \
                patch.object(stop_gate, "operator_asleep", return_value=True), \
                patch.object(stop_gate, "jev_gate", return_value=None) as jev:
            stop_gate.run_gate(payload)
        sent, checks = jev.call_args.args[0], jev.call_args.args[1]
        self.assertEqual(checks, frozenset({"continuation"}))
        # No length check will block, so the push must not wait for one.
        self.assertTrue(sent[stop_gate.LENGTH_CAPPED_KEY])

    def test_a_menu_ending_goes_back_once_without_a_judge(self):
        # Kenji, 6 Dec 2026: rank the options and run them; ask only for design or big money.
        menus = [
            "Want me to test-run `--agentic-loop` on `j57az7h2` now, or add that top-down plan check first?",
            "Done with the parser.\n\nShould I wire it into the CLI next?",
            "Two options: A or B. Which one first?",
            # A bare Waiting-on line hid 6 of 19 missed menus (6 Dec 2026 thread review).
            "Waiting on Kenji: fix those two here, or archive and leave them?",
            "OK to record new saved-room answers (item 1)?",
            # A reason word without the tag, and a tag that is not a STOP reason (21 Dec 2026).
            "Waiting on Kenji: approve the $12 GPU run?",
            "Waiting on Kenji: [feature] should I add the `dupe` mode to the MCP search?",
        ]
        plain = [
            "Shipped the parser; 41 tests pass.",
            "Two hero directions are on the board.\nWaiting on Kenji: [design] which look should the hero design take, A or B?",
            "Waiting on Kenji: [spend] approve the $12 GPU run?",
            # Sent back on 20 Dec only because "allowance" was not on the old keyword list.
            "**Waiting on Kenji:** [spend] OK to run auto-fix on `oures-vps` on your Codex allowance?",
            "Waiting on Kenji (data loss): OK to trim the old job history?",
        ]
        for final, blocked in [(m, True) for m in menus] + [(p, False) for p in plain]:
            payload = {"hook_event_name": "Stop", "last_assistant_message": final}
            with self.subTest(final=final), \
                    patch.object(stop_gate, "load_runtime_env", return_value={}), \
                    patch.object(stop_gate, "operator_asleep", return_value=False), \
                    patch.object(stop_gate, "jev_gate", return_value=None) as jev:
                result = stop_gate.run_gate(payload)
                self.assertEqual(bool(result), blocked)
                jev.assert_not_called()
                if blocked:
                    self.assertEqual(stop_gate.gate_name(result["reason"]), "menu")

    def test_the_menu_gate_asks_once_per_user_turn(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in [
                {"type": "user", "message": {"role": "user", "content": "build it"}},
                {"type": "user", "message": {"role": "user", "content": "Stop hook feedback:\n" + stop_gate.MENU_NUDGE}},
            ]) + "\n")
            payload = {"last_assistant_message": "Should I run it now?", "transcript_path": str(path)}
            self.assertIsNone(stop_gate.menu_gate(payload))

    def visual_case(self, final, *, tool="Edit", minutes=0, extra=(), before=()):
        """A transcript: the user's ask, one tool call, then `minutes` of 1-minute rows."""
        import datetime as dt
        start = dt.datetime(2026, 12, 6, 9, tzinfo=dt.timezone.utc)
        rows = [{"type": "user", "origin": {"kind": "human"}, "timestamp": start.isoformat(),
                 "message": {"role": "user", "content": "build it"}}]
        rows += [{"type": "assistant", "timestamp": (start + dt.timedelta(minutes=m)).isoformat(),
                  "message": {"role": "assistant", "content": [{"type": "text", "text": "working"}]}}
                 for m in range(1, minutes + 1)]
        rows += list(before)
        rows += [{"type": "user", "origin": {"kind": "human"}, "timestamp": (start + dt.timedelta(minutes=minutes + 1)).isoformat(),
                  "message": {"role": "user", "content": "next"}}]
        rows += list(extra)
        if tool:
            rows.append({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "name": tool, "input": {"file_path": "/x.py"}}]}})
        folder = tempfile.mkdtemp()
        path = Path(folder) / "t.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        return stop_gate.visual_gate({"last_assistant_message": final, "transcript_path": str(path)})

    def placed_case(self, final, calls):
        rows = [{"type": "user", "message": {"role": "user", "content": "fix the door rule"}}]
        rows += [{"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "name": name, "input": args}]}} for name, args in calls]
        folder = tempfile.mkdtemp()
        path = Path(folder) / "t.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        return stop_gate.placed_gate({"last_assistant_message": final, "transcript_path": str(path)})

    def test_a_code_change_without_a_placed_line_goes_back_once(self):
        # Kenji, 8 Dec 2026: "where does rule stay? ... why not other owners?" (~60 asks in 14 days).
        edit = ("Edit", {"file_path": "/repo/pipeline/doors/classify.ts"})
        result = self.placed_case("Fixed the double door.", [edit])
        self.assertEqual(stop_gate.gate_name(result["reason"]), "placed")
        self.assertIn("classify.ts", result["reason"])
        self.assertIsNone(self.placed_case(
            "Fixed.\n**Placed:** door kind -> prompt tips in `doorPrompt.ts`; not code, a size rule guesses",
            [edit]))
        patch = ("apply_patch", {"command": "*** Begin Patch\n*** Update File: agent/instructions.md\n+tip"})
        self.assertIsNotNone(self.placed_case("Moved the tip.", [patch]))

    def test_a_reply_reporting_or_proposing_code_goes_back_too(self):
        # Most asks followed turns that changed code by shell, subagent or PR, or proposed a rule.
        ls = [("Bash", {"command": "git push"})]
        for final in ("The review fixes are on PR #3181. Waiting on Kenji: done to merge.",
                      "PR [#3405](https://github.com/eddison-io/oures/pull/3405) is open into dev.",
                      "Shipped in commit `fc284c56`.",
                      "One rule in the join prompt changes. Want me to build that?",
                      "We should move that rule into the prompt."):
            with self.subTest(final=final):
                self.assertIsNotNone(self.placed_case(final, ls))
        # Passive mentions (filenames, libraries, hex colors, existing PRs, status updates) pass (9 Dec 2026).
        for passive in ("It was cut on 24 Oct; the walls look right now.",
                        "Only about half come from Awin (`awin-feed.ts`).",
                        "The redirect is only in your open PR [#3228](https://github.com/eddison-io/oures/pull/3228).",
                        "Background is #373638 and Three.js renders it.",
                        "I changed no Studio code (`server.ts`).",
                        "Still waiting on the runs (the same style rule applies)."):
            with self.subTest(passive=passive):
                self.assertIsNone(self.placed_case(passive, ls))

    def test_docs_tests_scratch_and_no_edit_replies_pass(self):
        for calls in ([("Edit", {"file_path": "/repo/README.md"})],
                      [("Write", {"file_path": "/repo/src/door.test.ts"})],
                      [("Write", {"file_path": "/private/tmp/claude-501/scratchpad/window_ruler.ts"})],
                      [("Write", {"file_path": "/repo/.farplane/thread-review/chart.py"})],
                      [("Bash", {"command": "ls"})]):
            with self.subTest(calls=calls):
                self.assertIsNone(self.placed_case("Done.", calls))

    def test_a_work_reply_without_a_visual_goes_back_once(self):
        # Kenji, 6 Dec 2026: "visuals are very important ... should be on all threads".
        result = self.visual_case("Shipped the parser; 41 tests pass.")
        self.assertEqual(stop_gate.gate_name(result["reason"]), "visual")
        self.assertNotIn(stop_gate.RECAP_MARKER, result["reason"])
        for final in ("Shipped. ![chart](/tmp/a b/chart.png)", "Clip: /tmp/demo.mp4",
                      "```mermaid\ngraph LR; a-->b\n```"):
            with self.subTest(final=final):
                self.assertIsNone(self.visual_case(final))
        # Rendered inline by the tool, so no path is needed in the text.
        self.assertIsNone(self.visual_case("Done.", tool="mcp__t3-code__html_render"))
        # Discussion turns are exempt: no edit, and a short reply after reading.
        self.assertIsNone(self.visual_case("It was cut on 24 Oct.", tool=None))
        self.assertIsNone(self.visual_case("It was cut on 24 Oct.", tool="Read"))
        self.assertIsNotNone(self.visual_case("word " * 200, tool="Bash"))
        # Bare .jpg/.png mentions in prose never count as an embedded visual (15 Dec 2026).
        self.assertIsNotNone(self.visual_case("Updated `.sparse.jpg` and `.diff.jpg` outputs."))
        self.assertIsNotNone(self.visual_case("Room 9's `00013.jpg` still misses wall w4.", tool="Read"))
        self.assertIsNotNone(self.visual_case("See /tmp/room9.png for the render.", tool="Bash"))
        # Recycling an image path already shown in an earlier turn is rejected (16 Dec 2026).
        prior_img = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "Here is ![stairs](/tmp/m13-stairs.png)"}]}}
        recycled = self.visual_case("![stairs](/tmp/m13-stairs.png)\nMark 99 and 16 differ.",
                                    tool="Read", before=[prior_img])
        self.assertIsNotNone(recycled)
        self.assertIn("already shown in an earlier turn", recycled["reason"])
        # Adding a fresh image alongside a prior image passes.
        self.assertIsNone(self.visual_case("![new](/tmp/marks-16-99.png)", tool="Read", before=[prior_img]))
        # Once per user turn.
        nudge = {"type": "user", "message": {"role": "user",
                 "content": "Stop hook feedback:\n" + stop_gate.VISUAL_MARKER}}
        self.assertIsNone(self.visual_case("Shipped.", extra=[nudge]))

    def test_thirty_minutes_of_work_since_the_last_recap_film_asks_for_one(self):
        # Kenji, 22 Dec 2026: "all thread that has run something for more than 30 mins to always gen a video".
        shot, film = "Shipped. ![shot](/tmp/s.png)", "![recap](/Users/k/.farplane/recaps/2026-12-22-x/build/x.mp4)"
        result = self.visual_case(shot, minutes=40)
        self.assertIn(stop_gate.RECAP_MARKER, result["reason"])
        self.assertIn("references/recap.md", result["reason"])
        self.assertTrue(stop_gate.RECAP_GUIDE.exists())
        self.assertIsNone(self.visual_case(shot, minutes=20))
        self.assertIsNone(self.visual_case(film, minutes=40))
        # A clip of one feature is not the recap.
        self.assertIsNotNone(self.visual_case("Clip: /tmp/demo.mp4", minutes=40))
        # Asked, or shown, at 40 min: the clock starts again there.
        at = "2026-12-06T09:40:30+00:00"
        asked = {"type": "user", "timestamp": at, "message": {"role": "user",
                 "content": "Stop hook feedback:\n" + stop_gate.RECAP_MARKER}}
        shown = {"type": "assistant", "timestamp": at, "message": {"role": "assistant",
                 "content": [{"type": "text", "text": film}]}}
        for earlier in (asked, shown):
            with self.subTest(earlier=earlier["type"]):
                self.assertIsNone(self.visual_case(shot, minutes=40, before=[earlier]))

    def test_asleep_is_read_from_the_evidence_switch(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(stop_gate.evidence, "STATE", Path(folder)):
            for mode, asleep in (("asleep", True), ("awake", False)):
                (Path(folder) / "mode").write_text(mode + "\n")
                self.assertEqual(stop_gate.operator_asleep(), asleep)
        with patch.object(stop_gate.evidence, "resolve", side_effect=OSError):
            self.assertFalse(stop_gate.operator_asleep())


if __name__ == "__main__":
    unittest.main()
