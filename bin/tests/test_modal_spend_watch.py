from __future__ import annotations

import datetime as dt
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "modal-spend-watch.py"
spec = importlib.util.spec_from_file_location("modal_spend_watch", SCRIPT)
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

NOW = dt.datetime(2026, 12, 7, 19, 30, tzinfo=dt.timezone.utc)


def row(app, env, hour, cost):
    return {"description": app, "environment": env, "interval_start": f"2026-12-07T{hour:02d}:00:00", "resource": "H100", "cost": str(cost)}


class TallyTests(unittest.TestCase):
    def test_quiet_day_sends_nothing(self):
        t = watch.tally([row("oures-stream", "main", 10, 2.0)], NOW)
        self.assertEqual(watch.lines_crossed(t, set()), [])

    def test_research_loop_day_fires_day_burst_and_app(self):
        rows = [row("oures-s4vy", "dev", h, 1.5) for h in range(8, 20)] + [row("oures-walls", "dev", 18, 0.5)]
        t = watch.tally(rows, NOW)
        keys = watch.lines_crossed(t, set())
        self.assertIn("day1", keys)
        self.assertTrue(any(k.startswith("burst") for k in keys))
        self.assertIn("app:oures-s4vy (dev)", keys)
        self.assertIn("Mac research", watch.message(t, keys))

    def test_each_line_fires_once(self):
        rows = [row("oures-s4vy", "dev", h, 1.5) for h in range(8, 20)]
        t = watch.tally(rows, NOW)
        first = watch.lines_crossed(t, set())
        self.assertEqual(watch.lines_crossed(t, set(first)), [])

    def test_next_ten_dollars_fires_again(self):
        t = {"total": 21.0, "burst": 0.0, "apps": {}}
        self.assertEqual(watch.lines_crossed(t, {"day1"}), ["day2"])


if __name__ == "__main__":
    unittest.main()
