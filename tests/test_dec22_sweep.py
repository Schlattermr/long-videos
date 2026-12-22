"""Faults found in the logs of the Dec 3-21 runs that were still there."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from longform import cinema, photos, segments, shots  # noqa: E402


def test_a_cut_text_never_ends_on_a_dangling_word():
    assert shots._short("Promised cut in the fuel bill, every single year", 36) == "Promised cut in the fuel bill"
    assert shots._short("Sat by the", 60) == "Sat by the"   # not cut: left as written


def test_amounts_written_the_british_way():
    assert shots._amount("$1.5bn") == 1.5e9 and shots._amount("20mn") == 2e7


def test_a_drawing_is_never_picked_as_a_photo(monkeypatch):
    found = [{"url": "https://x.org/a.svg", "title": "a"}, {"url": "https://x.org/b.jpg", "title": "b"}]
    for f in ("commons", "openverse", "wikipedia", "loc"):
        if hasattr(photos, f):
            monkeypatch.setattr(photos, f, lambda *a, **k: list(found))
    assert all(not c["url"].endswith(".svg") for c in photos.search("a ship", 6, free_only=True))


def test_a_sticky_alone_is_not_a_full_board():
    assert "sticky" in segments.SPARSE_TYPES and "quote" not in segments.NOTE_LIKE


def test_a_shot_whose_text_fails_in_the_final_render_is_fixed_and_rendered_again(monkeypatch, tmp_path):
    (tmp_path / "build.py").write_text("t = 1\nkit.done()\n")
    monkeypatch.setattr(cinema, "back_texts", lambda d, n, bad: [])
    entry = {}
    assert cinema._rescue_text(tmp_path, {"id": "s01", "frames": 90}, ["low"], entry) == [] and "dark card" in entry["notes"]

    monkeypatch.setattr(cinema, "back_texts", lambda d, n, bad: bad)
    monkeypatch.setattr(cinema, "leave_out_texts", lambda d, n, bad: ([], ["EXTENDED"]))
    entry = {}
    assert cinema._rescue_text(tmp_path, {"id": "s01", "frames": 90}, ["low"], entry) == [] and "EXTENDED" in entry["notes"]


def test_a_card_is_not_put_behind_the_same_text_twice(monkeypatch, tmp_path):
    src = "kit.back_texts(['t1'])\nkit.done()\n"
    (tmp_path / "build.py").write_text(src)
    bad = ['"A" (t1): too close in tone to what']
    assert cinema.back_texts(tmp_path, 90, bad) == bad and (tmp_path / "build.py").read_text() == src


def test_only_a_change_of_place_whips():
    """The shot was looked up by its prepared copy, which is never in the list: every cut in a scene whipped."""
    src = (ROOT / "remotion/src/Segment.tsx").read_text()
    assert "shots.indexOf(found)" in src and "shots.indexOf(shot)" not in src


def test_a_shell_around_the_camera_is_never_hidden():
    """The jet's cabin is one tube with the camera in it: it was hidden in every shot, windows hanging in the sky."""
    assert "side === THREE.BackSide) continue" in (ROOT / "remotion/src/Segment.tsx").read_text()
