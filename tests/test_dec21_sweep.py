import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from longform import cinema, package, segments, shots, visual_check, write

ROOT = Path(__file__).resolve().parent.parent


def test_the_cover_pops_line_is_python(tmp_path, monkeypatch):
    # written as JSON, "on": true was a NameError in Blender and the shot was dropped
    (tmp_path / "build.py").write_text("import kit\nkit.done()\n")
    monkeypatch.setattr(cinema, "pop_gate", lambda d, f: [])
    monkeypatch.setattr(cinema, "text_gate", lambda d, f: [])
    cinema.cover_pops(tmp_path, 90, [{"object": "b0", "at": [0, 0, 1], "on": True, "why": "appears"}])
    got = []
    kit = type("kit", (), {"cover_pops": staticmethod(got.extend), "done": staticmethod(lambda: None)})
    exec((tmp_path / "build.py").read_text().replace("import kit\n", ""), {"kit": kit})
    assert got == [{"object": "b0", "at": [0, 0, 1], "on": True}]


def test_the_visual_check_expects_what_was_drawn():
    board = {"kind": "board", "items": [{"type": "photo", "query": "ship", "caption": "The ship"}, {"type": "number", "value": 5}]}
    drawn = lambda shot, media: [i["type"] for i in visual_check._as_drawn(shot, "b1", media)["items"]]   # noqa: E731
    assert drawn(board, {}) == ["number"]
    assert drawn(board, {"b1:0": {"file": "x.jpg"}}) == ["photo", "number"]
    assert drawn({"kind": "footage", "query": "ship"}, {}) == ["note"]
    assert board["items"][0]["type"] == "photo"


@pytest.mark.parametrize("shot, text", [
    ({"kind": "thread", "messages": [{"from": "Al", "text": "WORDS"}]}, "WORDS"),
    ({"kind": "broadcast", "channel": "NEWS", "lines": [{"text": "WORDS"}], "ticker": ["t"]}, "WORDS"),
    ({"kind": "desktop", "windows": [{"title": "Inbox", "lines": ["WORDS"]}]}, "WORDS"),
    ({"kind": "comic", "panels": [{"caption": "WORDS", "balloon": ""}]}, "WORDS"),
    ({"kind": "footage", "query": "ship", "clip": "a.mp4", "caption": "WORDS"}, "WORDS")])
def test_every_medium_is_described_and_fact_checked(shot, text):
    assert "Investigation board" not in package._visual(shot)
    assert text in " ".join(package.screen_texts(shot))
    assert text in json.dumps(write.screen_part(shot))


def test_what_a_graphic_draws_is_fact_checked():
    assert set(shots.CONTENT.values()) <= set(write.SCREEN_KEYS)


def test_bars_do_not_wait_for_the_bar_on_their_left():
    clk = segments.Clock(0, 12, [], 0)
    late = lambda at, need: at   # noqa: E731
    pts = [{"label": "a", "value": 1, "_at": 9.0}, {"label": "b", "value": 2, "_at": 1.5}]
    for style, want in (("bars", [9.0, 1.5]), ("line", [9.0, 9.12])):
        b = {}
        segments._chart_data(None, "x", {"style": style, "points": [dict(p) for p in pts]}, b, clk, late, None, {})
        assert [p["at"] for p in b["points"]] == want


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_chart_labels_keep_their_decimals():
    src = re.search(r"^function money\(.*?^}", (ROOT / "scenes/diagram.html").read_text(), re.M | re.S).group(0)
    calls = '[money(34.5,"$","B"),money(106.8,"","%"),money(126.85,"$"),money(12.5,"$"),money(150,"$"),money(9094),money(1250000,"$"),money(0.1+0.2,"","%"),money(-4.2,"$","B")]'
    out = subprocess.run(["node", "-e", f"{src}\nconsole.log(JSON.stringify({calls}))"], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ["$34.5B", "106.8%", "$126.85", "$12.50", "$150", "9,094", "$1.25M", "0.3%", "-$4.2B"]


def test_the_intro_is_as_short_as_it_says(tmp_path, monkeypatch):
    from longform import render
    saved = {}
    beats = [(0, 0, {"id": "intro", "hold": shots.INTRO_SECONDS}), (0, 1, {"id": "b"})]
    ep = type("Ep", (), {"load": lambda s, f: {}, "beats": lambda s: beats, "save": lambda s, f, d: saved.update({f: d})})()
    assert [round(t["seconds"], 1) for t in render.plan(ep)] == [1.2, 2.0]
