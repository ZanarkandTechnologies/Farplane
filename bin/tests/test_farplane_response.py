from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "bin" / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from farplane_response import check_response, measure_response


class ResponseMeasureTests(unittest.TestCase):
    def test_plain_prose_and_blank_lines(self) -> None:
        result = measure_response("one two\n\nthree")
        self.assertEqual(result.prose_words, 3)
        self.assertEqual(result.prose_nonblank_lines, 2)
        self.assertEqual(result.total_nonblank_lines, 2)

    def test_marker_only_blockquote_spacers_are_excluded(self) -> None:
        markdown = (
            "> **Before:** one\n"
            ">\n"
            "> >\n"
            ">>\n"
            "> **After:** two"
        )
        result = measure_response(markdown)
        self.assertEqual(result.prose_nonblank_lines, 0)  # labelled Before/After lines are excluded
        self.assertEqual(result.prose_words, 0)
        self.assertEqual(result.blockquote_spacers, 3)
        self.assertEqual(result.blockquote_spacer_words, 4)
        self.assertEqual(result.blockquote_spacer_nonblank_lines, 3)

    def test_blockquote_content_and_code_markers_remain_prose(self) -> None:
        result = measure_response(
            "> quoted content\n"
            "    >\n"
            "```text\n"
            ">\n"
            "```\n"
            "```text\n"
            ">"
        )
        self.assertEqual(result.prose_nonblank_lines, 4)  # the closed block is excluded
        self.assertEqual(result.blockquote_spacers, 0)

    def test_tables_are_excluded_and_total_is_capped(self) -> None:
        table = "| Option | Cost |\n| --- | --- |\n| A | low |\n| B | high |"
        result = measure_response("Pick A.\n\n" + table)
        self.assertEqual(result.prose_words, 2)
        self.assertEqual(result.table_rows, 4)
        self.assertNotIn("total_words", result.violations(500, 50))
        huge = measure_response("Pick A.\n\n" + table + "\n| C | " + "word " * 1300 + "|")
        self.assertIn("total_words", huge.violations(500, 50))
        self.assertEqual(measure_response("a | b").table_rows, 0)
        ft_table = (
            "| Field | Detail |\n"
            "| --- | --- |\n"
            "| **Facts** | " + "word " * 40 + "|\n"
            "| **Theory** | " + "word " * 40 + "|\n"
        )
        ft_result = measure_response("Confirmed.\n\n" + ft_table)
        self.assertEqual(ft_result.prose_words, 1)
        self.assertLess(ft_result.total_words, 20)

    def test_closed_mermaid_block_is_excluded(self) -> None:
        markdown = "Result.\n```mermaid\nflowchart LR\nA --> B\n```"
        result = measure_response(markdown)
        self.assertEqual(result.prose_words, 1)
        self.assertEqual(result.prose_nonblank_lines, 1)
        self.assertEqual(result.mermaid_blocks, 1)
        self.assertEqual(result.mermaid_nonblank_lines, 4)

    def test_colored_mermaid_data_flow_is_excluded(self) -> None:
        markdown = (
            "Decision.\n"
            "```mermaid\n"
            "flowchart LR\n"
            "classDef changed fill:#fef3c7,stroke:#b45309,color:#111827\n"
            'request["Advice"]:::changed -->|1| plan["Data flow"]:::changed\n'
            "```"
        )
        result = measure_response(markdown)
        self.assertEqual(result.prose_words, 1)
        self.assertEqual(result.prose_nonblank_lines, 1)
        self.assertEqual(result.mermaid_blocks, 1)
        self.assertEqual(result.mermaid_nonblank_lines, 5)

    def test_closed_wireframe_block_is_excluded(self) -> None:
        markdown = "Result.\n```wireframe\nPROJECT\n+---+\n```"
        result = measure_response(markdown)
        self.assertEqual(result.prose_words, 1)
        self.assertEqual(result.prose_nonblank_lines, 1)
        self.assertEqual(result.wireframe_blocks, 1)
        self.assertEqual(result.wireframe_nonblank_lines, 4)

    def test_nonexempt_and_unclosed_diagram_fences_count_as_prose(self) -> None:
        ordinary = measure_response("```less\nbody { color: red; }\n```")
        unclosed = measure_response("```mermaid\nflowchart LR\nA --> B")
        unclosed_wireframe = measure_response("```wireframe\nPROJECT\n+---+")
        self.assertEqual(ordinary.prose_nonblank_lines, 0)  # closed blocks are excluded
        self.assertEqual(ordinary.block_words, 7)
        self.assertEqual(ordinary.mermaid_blocks, 0)
        self.assertEqual(unclosed.prose_nonblank_lines, 3)
        self.assertEqual(unclosed.mermaid_blocks, 0)
        self.assertEqual(unclosed_wireframe.prose_nonblank_lines, 3)
        self.assertEqual(unclosed_wireframe.wireframe_blocks, 0)

    def test_exact_image_and_video_embeds_are_excluded(self) -> None:
        markdown = (
            "![image](</tmp/demo image.png>)\n"
            "![video](https://example.com/demo.mp4?download=1)"
        )
        result = measure_response(markdown)
        self.assertEqual(result.media_embeds, 2)
        self.assertEqual(result.prose_words, 0)

    def test_caption_inline_text_and_unproven_media_types_count(self) -> None:
        markdown = (
            "Caption: ![image](/tmp/demo.png)\n"
            "![audio](/tmp/demo.mp3)\n"
            "See [proof](/tmp/proof.md)."
        )
        result = measure_response(markdown)
        self.assertEqual(result.media_embeds, 0)
        self.assertEqual(result.prose_nonblank_lines, 3)

    def test_short_labeled_proof_lines_are_excluded(self) -> None:
        markdown = (
            "Worked now.\n"
            "- **Verified:** 42 unit tests passed.\n"
            "**Limit**: production remains unverified.\n"
            "Unverified: no device was available.\n"
            "Grounding: local hook code and the eval run."
        )
        result = measure_response(markdown)
        self.assertEqual(result.proof_lines, 4)
        self.assertEqual(result.prose_words, 2)
        self.assertEqual(result.prose_nonblank_lines, 1)

    def test_long_unlabeled_or_fenced_proof_lines_count(self) -> None:
        long_line = "Verified: " + " ".join(["word"] * 40)
        markdown = (
            f"{long_line}\n"
            "I verified: the tests pass.\n"
            "```text\nVerified: inside a fence\n```"
        )
        result = measure_response(markdown)
        self.assertEqual(result.proof_lines, 0)
        self.assertEqual(result.prose_nonblank_lines, 2)  # the closed block is excluded

    def test_final_link_only_references_are_excluded(self) -> None:
        markdown = (
            "Worked.\n\n### References\n"
            "- [Review](</tmp/review.md>)\n"
            "- [Proof](https://example.com/proof)"
        )
        result = measure_response(markdown)
        self.assertEqual(result.prose_words, 1)
        self.assertEqual(result.reference_entries, 2)
        self.assertEqual(result.reference_nonblank_lines, 3)

    def test_reference_like_sections_inside_fences_remain_prose(self) -> None:
        closed = measure_response("```text\nReferences:\n- [Proof](/tmp/p.md)\n```")
        unclosed = measure_response("```text\nReferences:\n- [Proof](/tmp/p.md)")
        self.assertEqual(closed.prose_nonblank_lines, 0)  # closed blocks are excluded
        self.assertEqual(closed.reference_entries, 0)
        self.assertEqual(unclosed.prose_nonblank_lines, 3)
        self.assertEqual(unclosed.reference_entries, 0)

    def test_media_like_lines_inside_fences_remain_prose(self) -> None:
        closed = measure_response("```text\n![demo](/tmp/demo.png)\n```")
        unclosed = measure_response("```text\n![demo](/tmp/demo.png)")
        self.assertEqual(closed.prose_nonblank_lines, 0)  # closed blocks are excluded
        self.assertEqual(closed.media_embeds, 0)
        self.assertEqual(unclosed.prose_nonblank_lines, 2)
        self.assertEqual(unclosed.media_embeds, 0)

    def test_mixed_or_nonfinal_references_count_as_prose(self) -> None:
        mixed = measure_response("Worked.\nReferences:\n- [Proof](/tmp/p.md)\nResidual remains.")
        nonfinal = measure_response("References:\n- [Proof](/tmp/p.md)\n\nWorked.")
        self.assertEqual(mixed.reference_entries, 0)
        self.assertEqual(mixed.prose_nonblank_lines, 4)
        self.assertEqual(nonfinal.reference_entries, 0)
        self.assertEqual(nonfinal.prose_nonblank_lines, 3)

    def test_combined_categories_and_limits(self) -> None:
        markdown = (
            "Worked now.\n"
            "![demo](/tmp/demo.webp)\n"
            "```mermaid\nflowchart LR\nA --> B\n```\n"
            "```wireframe\nPROJECT\n+---+\n```\n"
            "References:\n- [Proof](/tmp/proof.md)"
        )
        payload = check_response(markdown, max_prose_words=2, max_prose_lines=1)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["counts"]["prose_words"], 2)
        self.assertEqual(payload["excluded"]["blockquote_spacers"], 0)
        self.assertEqual(payload["excluded"]["mermaid_blocks"], 1)
        self.assertEqual(payload["excluded"]["wireframe_blocks"], 1)
        self.assertEqual(payload["excluded"]["media_embeds"], 1)
        self.assertEqual(payload["excluded"]["reference_entries"], 1)

    def test_violation_names_are_stable(self) -> None:
        payload = check_response("one two\nthree", max_prose_words=2, max_prose_lines=1)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["violations"], ["prose_words", "prose_nonblank_lines"])


class ResponseCliTests(unittest.TestCase):
    def run_cli(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "bin" / "farplane.py"), "response", "check", *args],
            input=stdin,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_stdin_and_path_return_identical_json(self) -> None:
        markdown = "Worked.\n![demo](/tmp/demo.png)\nReferences:\n- [Proof](/tmp/p.md)"
        stdin_result = self.run_cli("--stdin", "--json", stdin=markdown)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "response.md"
            path.write_text(markdown, encoding="utf-8")
            path_result = self.run_cli(str(path), "--json")
        self.assertEqual(stdin_result.returncode, 0)
        self.assertEqual(path_result.returncode, 0)
        self.assertEqual(json.loads(stdin_result.stdout), json.loads(path_result.stdout))

    def test_text_output_reports_wireframe_blocks(self) -> None:
        result = self.run_cli(
            "--stdin", stdin="Result.\n```wireframe\nPROJECT\n+---+\n```"
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("wireframe=1", result.stdout)

    def test_over_budget_exits_one(self) -> None:
        result = self.run_cli("--stdin", "--json", "--max-words", "1", stdin="one two")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["violations"], ["prose_words"])

    def test_default_hard_ceiling_is_five_hundred_words(self) -> None:
        at_limit = self.run_cli("--stdin", "--json", stdin=" ".join(["word"] * 500))
        over_limit = self.run_cli("--stdin", "--json", stdin=" ".join(["word"] * 501))
        self.assertEqual(at_limit.returncode, 0)
        self.assertEqual(over_limit.returncode, 1)
        self.assertEqual(json.loads(over_limit.stdout)["limits"]["prose_words"], 500)

    def test_default_normal_line_ceiling_is_fifty(self) -> None:
        at_limit = self.run_cli("--stdin", "--json", stdin="\n".join(["line"] * 50))
        over_limit = self.run_cli("--stdin", "--json", stdin="\n".join(["line"] * 51))
        self.assertEqual(at_limit.returncode, 0)
        self.assertEqual(over_limit.returncode, 1)
        self.assertEqual(json.loads(over_limit.stdout)["limits"]["prose_nonblank_lines"], 50)

    def test_conflicting_inputs_exit_two(self) -> None:
        result = self.run_cli("missing.md", "--stdin", "--json")
        self.assertEqual(result.returncode, 2)
        # Under --json a CLI error is a JSON object on stdout (see docs/guides/cli.md).
        self.assertIn("choose either", json.loads(result.stdout)["error"])

    def test_nonpositive_limits_exit_two(self) -> None:
        result = self.run_cli("--stdin", "--max-words", "0", stdin="worked")
        self.assertEqual(result.returncode, 2)
        self.assertIn("limits must be positive", result.stderr)


if __name__ == "__main__":
    unittest.main()
