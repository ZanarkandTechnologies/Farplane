import importlib.util
import time
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("disk_space_watch", Path(__file__).resolve().parents[1] / "disk-space-watch.py")
watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watch)


@pytest.fixture
def box(tmp_path, monkeypatch):
    out = []
    monkeypatch.setattr(watch, "STATE", tmp_path / "s" / "state.json")
    monkeypatch.setattr(watch, "send", out.append)
    monkeypatch.setattr(watch, "measure", lambda: {"scan runs": 30.0, "Docker": 20.0})
    return out


def run(free):
    return watch.check(free, watch.load_state(), dry=False)


def lows(box):
    return [t for t in box if "of disk left" in t]


def test_each_line_fires_once_and_again_only_after_recovery(box):
    for free in (87, 39, 38, 41, 39):   # wobbling round 40 is one message
        run(free)
    assert len(lows(box)) == 1
    run(19)
    assert len(lows(box)) == 2
    run(60)
    run(39)
    assert len(lows(box)) == 3


def test_a_sudden_drop_is_one_alert_sent_before_measuring(box, monkeypatch):
    seen = []
    monkeypatch.setattr(watch, "measure", lambda: seen.append(len(box)) or {"Docker": 20.0})
    run(3)
    run(3)
    assert len(lows(box)) == 1 and "3 GB of disk left" in box[0] and seen == [1]


def test_message_names_what_grew(box):
    base = {"at": time.time() - 7200, "free": 61, "sizes": {"scan runs": 12.0, "Docker": 20.0}}
    assert "It was 61 GB 2 h ago" in watch.low(9, base)
    text = watch.grown({"scan runs": 30.0, "Docker": 20.0}, base)
    assert "scan runs: +18.0 GB, now 30 GB" in text and "Docker" not in text


def test_failed_send_is_tried_again(box, monkeypatch):
    def broken(_):
        raise RuntimeError("offline")
    monkeypatch.setattr(watch, "send", broken)
    with pytest.raises(RuntimeError):
        run(9)
    monkeypatch.setattr(watch, "send", box.append)
    run(9)
    assert len(lows(box)) == 1


def test_dry_run_saves_and_sends_nothing(box):
    assert watch.check(9, {}, dry=True)["texts"]
    assert box == [] and not watch.STATE.exists()
