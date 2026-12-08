from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "hooks" / "response-length" / "final_response_gate.py"
SPEC = importlib.util.spec_from_file_location("final_response_gate", MODULE_PATH)
assert SPEC and SPEC.loader
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


class FinalResponseGateTests(unittest.TestCase):
    def payload(self, message: str | None, *, active: bool = False) -> dict[str, object]:
        return {
            "hook_event_name": "Stop",
            "last_assistant_message": message,
            "stop_hook_active": active,
        }

    def test_under_cap_allows(self) -> None:
        self.assertIsNone(gate.gate_response(self.payload("one two"), 3, 2))

    def test_same_page_and_theory_lines_do_not_count(self) -> None:
        # 16 Nov 2026: the length limit was cutting the restated point and the reasoning.
        lines = ["Got it: " + "word " * 50, "- **Theory:** " + "word " * 50, "`Wrong if:` " + "word " * 50]
        self.assertIsNone(gate.gate_response(self.payload("\n".join(lines + ["one two"])), 3, 2))
        # 8 Dec 2026: Markdown table rows for Facts / Theory / Wrong if / Sure get the same exemption.
        table_lines = [
            "| Field | Detail |",
            "| --- | --- |",
            "| **Facts** | " + "word " * 40 + "|",
            "| **Theory** | " + "word " * 40 + "|",
            "| **Wrong if** | " + "word " * 40 + "|",
            "| **Sure** | high |",
        ]
        self.assertIsNone(gate.gate_response(self.payload("\n".join(table_lines + ["one two"])), 3, 2))
        hidden = "Plan: " + "word " * 80
        self.assertIsNotNone(gate.gate_response(self.payload(hidden), 3, 2))

    def test_exact_cap_allows(self) -> None:
        self.assertIsNone(gate.gate_response(self.payload("one two three"), 3, 2))

    def test_exact_line_cap_allows(self) -> None:
        self.assertIsNone(gate.gate_response(self.payload("one\ntwo"), 10, 2))

    def test_over_cap_requests_semantic_compression(self) -> None:
        result = gate.gate_response(self.payload("one two three four"), 3, 2)
        self.assertEqual(result["decision"], "block")
        self.assertTrue(result["reason"].startswith("#### Response length\n\n"))
        self.assertIn("\n- **Limit:**", result["reason"])
        self.assertIn("\n- **Keep:**", result["reason"])
        self.assertIn("\n- **Remove:**", result["reason"])
        self.assertIn("\n- **Return:**", result["reason"])
        self.assertIn("at most 3 (current: 4)", result["reason"])
        self.assertIn("current: 4", result["reason"])
        self.assertIn("safety-critical", result["reason"])
        self.assertIn("The total counts every word", result["reason"])
        self.assertNotIn("truncate", result["reason"].lower())

    def test_over_line_cap_requests_compression(self) -> None:
        result = gate.gate_response(self.payload("one\ntwo\nthree"), 10, 2)
        self.assertEqual(result["decision"], "block")
        self.assertIn("at most 2 nonblank prose lines", result["reason"])
        self.assertIn("current: 3", result["reason"])

    def test_blank_lines_do_not_count(self) -> None:
        self.assertIsNone(gate.gate_response(self.payload("one\n\n  \ntwo"), 10, 2))

    def test_line_only_retry_remains_blocked(self) -> None:
        result = gate.gate_response(self.payload("one\ntwo\nthree", active=True), 10, 2)
        self.assertEqual(result["decision"], "block")
        self.assertIn("previous compression attempt", result["reason"])

    def test_repeated_continuation_gets_stronger_feedback(self) -> None:
        result = gate.gate_response(self.payload("one two three four", active=True), 3, 2)
        self.assertIn("previous compression attempt", result["reason"])
        self.assertIn("\n- **Retry:**", result["reason"])

    def test_missing_message_and_other_events_allow(self) -> None:
        self.assertIsNone(gate.gate_response(self.payload(None), 3, 2))
        payload = self.payload("one two three four")
        payload["hook_event_name"] = "SubagentStop"
        self.assertIsNone(gate.gate_response(payload, 3, 2))

    def test_invalid_env_uses_default(self) -> None:
        self.assertEqual(
            gate.configured_max_prose_words({gate.ENV_MAX_PROSE_WORDS: "bad"}), 500
        )
        self.assertEqual(
            gate.configured_max_prose_words({gate.ENV_MAX_PROSE_WORDS: "0"}), 500
        )
        self.assertEqual(
            gate.configured_max_prose_lines({gate.ENV_MAX_PROSE_LINES: "bad"}),
            50,
        )
        self.assertEqual(
            gate.configured_max_prose_lines({gate.ENV_MAX_PROSE_LINES: "0"}),
            50,
        )

    def test_main_emits_valid_stop_json_only_when_blocked(self) -> None:
        stdin = io.StringIO(json.dumps(self.payload("one two three four")))
        stdout = io.StringIO()
        with patch.dict(
            os.environ,
            {gate.ENV_MAX_PROSE_WORDS: "3", gate.ENV_MAX_PROSE_LINES: "30"},
        ), patch("sys.stdin", stdin), patch("sys.stdout", stdout), patch.object(
            gate, "report_gate_block"
        ) as report:
            self.assertEqual(gate.main(), 0)
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["decision"], "block")
        report.assert_called_once()
        self.assertEqual(report.call_args.args[1], "response-length")


if __name__ == "__main__":
    unittest.main()
