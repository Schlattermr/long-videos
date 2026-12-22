"""Faults found in the logs of the Dec 3-21 runs that were still there."""
import json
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


def test_one_odd_value_in_a_shot_never_stops_the_script_stage():
    odd = [None, 3.7, [], {}, ["a"], {"a": None}, True]
    for v in odd:
        for shot in ({"kind": "board", "items": [{"type": "photo", "query": v}, {"type": v, "text": "x"}]},
                     {"kind": "scene", "set": "office", "cast": [{"id": v, "holds": v, "face": v}, {"id": "a", "face": v}],
                      "camera": {"preset": "medium", "subject": v, "move": v}},
                     {"kind": "blueprint", "zones": [{"id": "a", "label": "A", "x": 1, "y": 1, "w": 20, "h": 10}],
                      "arrows": [{"from": v, "to": "a"}], "notes": [{"zone": v, "text": "n"}], "highlight": v}):
            json.dumps(shots.fix_shot(shot, {"a": {"name": "A"}}, {}, 1)[0])


def test_a_long_bar_chart_keeps_its_latest_years():
    pts = [{"label": str(y), "value": y - 2010} for y in range(2015, 2025)]
    out = shots._fix_chart({"style": "bars", "points": pts, "highlight": "2024"}, [])
    assert out["style"] == "line" and out["points"][out["highlight"]]["label"] == "2024"
    names = shots._fix_chart({"style": "bars", "points": [{"label": "Company " + c, "value": 1} for c in "abcdefghij"]}, [])
    assert names["style"] == "bars" and len(names["points"]) == 8   # a line between companies would mean nothing
    few = shots._fix_chart({"style": "bars", "points": [{"label": "Before the pandemic", "value": 5}, {"label": "After", "value": 2}],
                            "highlight": "Before the pandemic"}, [])
    assert few["points"][0]["label"] == "Before the pandemic" and few["highlight"] == 0


def test_a_failed_redesign_keeps_the_shots_that_are_fine(monkeypatch):
    from longform import llm
    beats = [{"id": f"1.{k}", "chapter": 1, "seconds": 7.0, "start": k * 7, "frames": 210, "ok": True, "ends_ok": True, "say": "x"}
             for k in range(3)]
    replies = [{"shots": ["junk", {"beats": ["1.0"], "title": "a", "brief": "b", "set": "harbour crane steel", "move": "orbit"},
                          {"beats": "1.1", "title": "b", "brief": "b", "set": "paper ledger desk", "move": "push"},
                          {"beats": ["1.2"], "title": "c", "brief": "b", "set": "harbour crane steel", "move": "push"}]}]

    def ask(*a, **k):
        if not replies:
            raise RuntimeError("overloaded")
        return replies.pop()
    monkeypatch.setattr(llm, "ask_json", ask)
    monkeypatch.setattr(cinema, "_eligible", lambda *a: beats)
    monkeypatch.setattr(cinema, "_recipes", lambda: [])
    monkeypatch.setattr(cinema, "history", lambda: [])

    class Ep:
        slug = "t"

        def load(self, name):
            return {"title": "T", "chapters": []}

        def has(self, name):
            return False
    assert [s["title"] for s in cinema._plan_story(Ep(), 3)["shots"]] == ["a", "b"]


def test_a_fault_only_the_finished_render_showed_is_not_forgotten(monkeypatch, tmp_path):
    (tmp_path / "build.py").write_text("t = 1\nkit.done()\n")
    low, cut = '"A" (t1): too close in tone to what', '"B" (t2), frames 1-9: cut off by the frame edge'
    monkeypatch.setattr(cinema, "preview", lambda *a: {"why": "", "blank": False, "text": []})
    monkeypatch.setattr(cinema, "text_gate", lambda *a: [])
    assert cinema.back_texts(tmp_path, 90, [low, cut]) == [cut]
