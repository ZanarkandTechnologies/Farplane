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
        self.assertEqual(stop_gate.configured_checks({}), frozenset({"spec", "notes", "menu", "continuation"}))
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
        ]
        plain = [
            "Shipped the parser; 41 tests pass.",
            "Two hero directions are on the board.\nWaiting on Kenji: which look should the hero design take, A or B?",
            "Waiting on Kenji: approve the $12 GPU run?",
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
