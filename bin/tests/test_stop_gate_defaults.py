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
import finish_judge  # noqa: E402  (on the path once the gate has loaded)


class DefaultChecksTests(unittest.TestCase):
    def test_by_default_no_check_polices_the_wording(self):
        # Kenji, 17 Nov 2026: "cover the topline in the agents.md and dont cature
        # bottom line with the hooks" (1,112 length and format send-backs that week).
        self.assertEqual(stop_gate.configured_checks({}), frozenset({"spec", "notes", "finish", "visual", "placed"}))
        payload = {"hook_event_name": "Stop", "last_assistant_message": "word " * 600}
        with patch.object(stop_gate, "load_runtime_env", return_value={}), \
                patch.object(stop_gate, "jev_gate") as jev:
            self.assertIsNone(stop_gate.run_gate(payload))
        jev.assert_not_called()

    def finish_case(self, final, answer, *, rows=()):
        """Run the finish gate on a transcript with the judge's answer fixed."""
        path = Path(tempfile.mkdtemp()) / "t.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in (
            {"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": "build it"}},
            *rows)) + "\n")
        with patch.object(finish_judge, "judge", return_value=answer) as judge, \
                patch.object(finish_judge, "append_decision"), patch.object(finish_judge, "report_outage"):
            result = stop_gate.finish_gate({"last_assistant_message": final, "transcript_path": str(path)}, {})
        return result, judge

    def test_a_needless_ask_or_unfinished_reply_goes_back_with_the_next_action(self):
        # Kenji, 25 Dec 2026: "claude would frequently not do the work or keep asking me stupid questions".
        for verdict in ("needless_ask", "unfinished"):
            result, judge = self.finish_case("Waiting on Kenji: [live] say merge", {
                "user": "act", "verdict": verdict, "do": "Merge #4322 into dev."})
            self.assertEqual(stop_gate.gate_name(result["reason"]), "finish")
            self.assertIn("Merge #4322 into dev.", result["reason"])
            self.assertIn("not the user's yes", result["reason"])
            self.assertEqual(judge.call_args.args[0], ["build it"])
        self.assertIsNone(self.finish_case("Done.", {"user": "act", "verdict": "ok", "do": ""})[0])

    def test_the_finish_push_repeats_only_after_real_work_and_never_a_third_time(self):
        # Kenji, 17 Nov 2026: "im sick and tired of multiple rehooks".
        bad = {"user": "act", "verdict": "unfinished", "do": "Fix it."}
        def back(marker):
            return {"type": "user", "isMeta": True, "message": {
                "role": "user", "content": "Stop hook feedback:\n" + marker}}
        tool = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}
        push = back(finish_judge.FINISH_MARKER)
        for rows, blocked in (([push], False), ([push, tool, tool, tool], True),
                              ([push, tool, tool, tool, push, tool, tool, tool], False),
                              ([back(stop_gate.VISUAL_MARKER), tool], False)):
            with self.subTest(rows=len(rows)):
                result, judge = self.finish_case("Half done.", bad, rows=rows)
                self.assertEqual(bool(result), blocked)
                self.assertEqual(judge.called, blocked)

    def test_without_the_judge_only_a_plain_untagged_menu_goes_back(self):
        menus = [
            "Want me to test-run `--agentic-loop` on `j57az7h2` now, or add that top-down plan check first?",
            "Done with the parser.\n\nShould I wire it into the CLI next?",
            "Waiting on Kenji: fix those two here, or archive and leave them?",
        ]
        plain = [
            "Shipped the parser; 41 tests pass.",
            "Waiting on Kenji: [spend] approve the $12 GPU run?",
            "Waiting on Kenji (data loss): OK to trim the old job history?",
        ]
        for final, blocked in [(m, True) for m in menus] + [(p, False) for p in plain]:
            with self.subTest(final=final):
                self.assertEqual(bool(self.finish_case(final, None)[0]), blocked)

    def test_kenji_is_told_once_when_the_judge_keeps_failing(self):
        # The last judge ran out of credit on 25 Nov 2026 and nobody saw it for a month.
        with tempfile.TemporaryDirectory() as home, \
                patch.object(finish_judge, "farplane_home", return_value=Path(home)), \
                patch.object(finish_judge.subprocess, "Popen") as send:
            state = Path(home) / "state" / "stop-gate"
            state.mkdir(parents=True)
            row = lambda verdict: json.dumps({"check": "finish", "verdict": verdict}) + "\n"
            log = state / "decisions.jsonl"
            log.write_text(row("ok") + row("unavailable") * 9)
            finish_judge.report_outage()
            send.assert_not_called()
            log.write_text(row("ok") + row("unavailable") * 10)
            finish_judge.report_outage()
            finish_judge.report_outage()
            send.assert_called_once()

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


if __name__ == "__main__":
    unittest.main()
