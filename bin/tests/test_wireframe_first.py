"""Wireframe first (Kenji, 6 Dec 2026): a new UI file with no wireframe shown gets one nudge."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("wireframe_first", ROOT / "hooks/wireframe-first/wireframe_first.py")
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def say(text: str) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def call(name: str, args: dict) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "name": name, "input": args}]}}


class WireframeFirstTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        hook.STATE = self.folder / "state"

    def run_hook(self, rows, *, tool="Write", path="/repo/app/PieceStory.tsx", created=True, patch=None):
        transcript = self.folder / "t.jsonl"
        ask = {"type": "user", "timestamp": "2026-12-06T10:00:00Z", "message": {"role": "user", "content": "build it"}}
        transcript.write_text("\n".join(json.dumps(r) for r in [ask, *rows]) + "\n")
        given = {"command": patch} if tool == "apply_patch" else {"file_path": path, "content": "x"}
        return hook.gate({"hook_event_name": "PostToolUse", "session_id": "s1", "transcript_path": str(transcript),
                          "tool_name": tool, "tool_input": given,
                          "tool_response": {"type": "create" if created else "update"}})

    def test_a_new_screen_with_no_wireframe_goes_back_once_per_turn(self):
        result = self.run_hook([])
        self.assertIn(hook.MARKER, result["reason"])
        self.assertIn("PieceStory.tsx", result["reason"])
        self.assertIsNone(self.run_hook([]))

    def test_codex_add_file_counts(self):
        self.assertIsNotNone(self.run_hook([], tool="apply_patch",
                                           patch="*** Begin Patch\n*** Add File: web/Comments.vue\n+<template/>"))

    def test_edits_tests_and_non_ui_files_pass(self):
        self.assertIsNone(self.run_hook([], created=False))
        self.assertIsNone(self.run_hook([], path="/repo/app/PieceStory.test.tsx"))
        self.assertIsNone(self.run_hook([], path="/repo/lib/story.ts"))

    def test_a_shown_wireframe_passes_but_a_result_screenshot_does_not(self):
        self.assertIsNone(self.run_hook([call("mcp__t3-code__html_render", {"html": "<div/>"})]))
        self.assertIsNone(self.run_hook([say("Wireframe:\n![story panel wireframe](/tmp/w.png)")]))
        self.assertIsNone(self.run_hook([call("Write", {"file_path": "/tmp/story-wireframe.html"})]))
        hook.STATE = self.folder / "fresh"
        self.assertIsNotNone(self.run_hook([say("Live:\n![oven panel](/tmp/browser-screenshot.png)")]))


if __name__ == "__main__":
    unittest.main()
