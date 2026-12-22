import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from longform import cinema, competition, geo, package, photos, segments, shots, visual_check, write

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
    pts = [{"label": "a", "value": 1, "at": .75, "_at": 9.0}, {"label": "b", "value": 2, "at": .125, "_at": 1.5}]
    for style, want in (("bars", [9.0, 1.5]), ("line", [9.0, 9.12])):
        b = {}
        segments._chart_data(None, "x", {"style": style, "points": [dict(p) for p in pts]}, b, clk, late, None, {})
        assert [p["at"] for p in b["points"]] == want


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_chart_labels_keep_their_decimals():
    src = re.search(r"^const places = .*?^function money\(.*?^}", (ROOT / "scenes/diagram.html").read_text(), re.M | re.S).group(0)
    calls = '[money(34.5,"$","B"),money(106.8,"","%"),money(126.85,"$"),money(12.5,"$"),money(150,"$"),money(9094),money(1250000,"$"),money(0.1+0.2,"","%"),money(-4.2,"$","B")]'
    out = subprocess.run(["node", "-e", f"{src}\nconsole.log(JSON.stringify({calls}))"], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ["$34.5B", "106.8%", "$126.85", "$12.50", "$150", "9,094", "$1.25M", "0.3%", "-$4.2B"]


def test_the_intro_is_as_short_as_it_says(tmp_path, monkeypatch):
    from longform import render
    saved = {}
    beats = [(0, 0, {"id": "intro", "hold": shots.INTRO_SECONDS}), (0, 1, {"id": "b"})]
    ep = type("Ep", (), {"load": lambda s, f: {}, "beats": lambda s: beats, "save": lambda s, f, d: saved.update({f: d})})()
    assert [round(t["seconds"], 1) for t in render.plan(ep)] == [1.2, 2.0]


@pytest.mark.parametrize("text, amount, split", [
    ("-$125M", -125e6, ("$", -125, "M")), ("−$63M", -63e6, ("$", -63, "M")), ("$-5", -5, ("$", -5, "")),
    ("$5 - $10", 5, ("$", 5, "- $10")), ("$5-$10", 5, ("$", 5, "-$10")), ("$225,000", 225000, ("$", 225000, ""))])
def test_a_minus_before_the_currency_is_kept(text, amount, split):
    q = {"value": text}
    assert shots._amount(text) == amount
    assert shots._number(q) and (q["prefix"], q["value"], q["suffix"]) == split


def test_chart_points_are_in_the_unit_the_chart_shows():
    fix = lambda v, suf: shots._fix_chart({"suffix": suf, "points": [{"label": "a", "value": v}]}, [])["points"][0]["value"]   # noqa: E731
    assert (fix("$34.5B", "B"), fix("$34.5", "B"), fix("500M", "B"), fix("12%", "%"), fix("2.5B", "")) == (34.5, 34.5, 0.5, 12, 2.5e9)


@pytest.mark.parametrize("unit, want", [("USD billions", 20.8e9), ("$B", 20.8e9), ("US$ mn", 20.8e6), ("% of sales", 20.8), ("ships", 20.8)])
def test_a_research_series_keeps_its_units(unit, want):
    se = {"name": "Carnival annual revenue", "unit": unit, "points": [["2019", 20.8], ["2020", 5.6], ["2021", 1.9]]}
    g = shots.as_graphic({"say": "Carnival annual revenue fell to 5.6"}, {"series": [se]}, set())
    assert g["points"][0]["value"] == pytest.approx(want)


def test_cash_stacks_count_the_tags_suffix():
    paper = [{"type": "tag", "text": t, "value": v, "prefix": "$", "suffix": s} for t, v, s in (("Debt", 30, "B"), ("Cash", "500", "M"))]
    g = shots.as_graphic({"say": "x", "shot": {"paper": paper}}, {}, set())
    assert [x["value"] for x in g["stacks"]] == [30e9, 500e6]


def test_a_photo_whose_thumbnails_all_fail_is_fetched_whole(tmp_path, monkeypatch):
    from io import BytesIO

    from PIL import Image
    png, asked = BytesIO(), []
    Image.new("RGB", (800, 600)).save(png, "PNG")

    def get(u, *a, **k):
        asked.append(u)
        r = photos.requests.Response()
        r.status_code, r._content, r.url = (404 if "/thumb/" in u else 200), png.getvalue(), u
        return r
    monkeypatch.setattr(photos, "_get", get)
    url = "https://upload.wikimedia.org/wikipedia/commons/a/ab/Ship.jpg"
    assert photos.download({"url": url}, tmp_path) and asked[-1] == url and len(asked) == 4


def test_a_cycles_timeout_falls_back_to_eevee(monkeypatch):
    def render(ep, s, extra, chunk):
        if extra:
            raise subprocess.TimeoutExpired("modal", 1)
        return Path("clip.mp4")
    monkeypatch.setattr(cinema, "_render_shot", render)
    monkeypatch.setattr(cinema, "HERO_ENGINE", "cycles")
    assert cinema.render_shot(None, {"id": "outro"}) == Path("clip.mp4")


def test_an_item_shown_as_a_note_keeps_its_word():
    for it in ({"type": "number", "value": "none", "label": "x"}, {"type": "list", "title": "x"}, {"type": "photo", "caption": "x"}):
        assert shots._board_item(dict(it, on="ship", at=2), {"chapters": [], "episode": ""}, 0, []) == {"type": "note", "text": "x", "on": "ship", "at": 2}


def test_the_named_clause_is_the_one_under_the_glass():
    out = shots._fix_fineprint({"lines": ["one", "two", "three"], "clause": "two"}, [])
    assert [ln["text"] for ln in out["lines"] if ln.get("clause")] == ["two"]


def test_a_place_with_its_state_and_country():
    assert geo.place("Orlando, Florida, USA") == geo.place("Orlando, Florida") != None   # noqa: E711
    assert geo.place("Orlando, Florida, France") is None


def test_insights_with_nulls_do_not_stop_the_script():
    c = {"insights": {"missing": None, "wrong": "the date", "loved": [None, 3]}}
    ep = type("Ep", (), {"has": lambda s, f: True, "load": lambda s, f: json.loads(json.dumps(c))})()
    assert "- the date" in competition.brief(ep, for_research=True)
    assert "Viewers loved: 3" in competition.brief(ep)


def test_the_builder_is_not_told_two_things_at_once():
    system = cinema._system()
    assert "kit.flicker(" not in system and "kit.check_" not in system   # forbidden, or run by kit.done
    for fn in re.findall(r"kit\.(\w+)\(", cinema.RULES):
        assert f"kit.{fn}(" in cinema._kit_api()
    assert len(system) < 16000   # the part sent with every call stays small


def test_the_planner_never_asks_for_what_the_rules_forbid(tmp_path, monkeypatch):
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "recipes-x.md").write_text("# X\n## Globe: highlighted region\nmap\n## Bar Chart Rise\n**Use it for:** bars\n")
    monkeypatch.setattr(cinema, "SKILL", tmp_path)
    assert [r[0] for r in cinema._recipes()] == ["Bar Chart Rise"]   # a globe needs a real map
    assert not any("locked" in m or "through" in m for m in cinema.MOVES)
    monkeypatch.setattr(cinema, "_palette", lambda ep: "'noir': walls #111")
    assert "#111" in cinema._design(None) and "count up" in cinema._design(None)


def test_edits_match_despite_spaces_at_line_ends():
    script = "a = 1  \nif a:\n    b = 2\nc = 3\n"
    edit = "<<<<<<< SEARCH\n\na = 1\nif a:\n    b = 2 \n=======\na = 9\n>>>>>>> REPLACE"
    assert cinema._apply_edits(script, edit) == "a = 9\nc = 3\n"
    assert cinema._apply_edits("x\nx\n", "<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE") is None   # which one?


def _build(monkeypatch, tmp_path, replies, tests, previews=()):
    calls, tests, previews = [], iter(tests), iter(previews)
    replies = iter(replies)
    monkeypatch.setattr(cinema, "_call", lambda prompt, cwd, images, *a: calls.append((prompt, images)) or next(replies))
    monkeypatch.setattr(cinema, "test", lambda *a: next(tests))
    monkeypatch.setattr(cinema, "preview", lambda *a: next(previews))
    monkeypatch.setattr(cinema, "_brief", lambda *a: "brief")
    (tmp_path / "tests").mkdir(exist_ok=True)
    return cinema._build_one(None, {"id": "s01", "frames": 90}, "", tmp_path, None, False), calls


SHEET = {"sheet": "t.jpg", "mid": 45, "rest": [1, 90]}
EDIT = "<<<<<<< SEARCH\nx = {}\n=======\nx = {}\n>>>>>>> REPLACE"


def test_a_blank_shot_is_fixed_looking_at_its_frames_then_written_again(monkeypatch, tmp_path):
    blank = {"ok": False, "blank": True, "error": cinema.BLANK.format(why="frames 1-9: against \"wall\""), **SHEET}
    (ok, _, n), calls = _build(monkeypatch, tmp_path, ["```python\nx = 1\n```", EDIT.format(1, 2), EDIT.format(2, 3),
                                                       "```python\nx = 4\n```"], [blank] * 4)
    assert not ok and n == 4
    assert all("t.jpg" in p and images for p, images in calls[1:])   # it used to be asked blind
    assert ["again more simply" in p for p, _ in calls] == [False, False, False, True]


def test_last_fixes_stay_unless_they_make_the_text_worse(monkeypatch, tmp_path):
    fine = {"ok": True, "check": "", "unreadable": [], **SHEET}
    replies = ["```python\nx = 1\n```"] + [EDIT.format(i, i + 1) for i in range(1, 5)]
    bad = lambda k: {"why": "", "blank": False, "text": ["t"] * k}
    (ok, note, _), _ = _build(monkeypatch, tmp_path, replies, [fine] * 5, [bad(1), bad(2)])
    assert ok and "applied" in note and (tmp_path / "build.py").read_text() == "x = 5\n"
    (ok, note, _), _ = _build(monkeypatch, tmp_path, replies, [fine] * 5, [bad(2), bad(1)])
    assert ok and "not used" in note and (tmp_path / "build.py").read_text() == "x = 4\n"


def test_unreadable_text_gets_a_card_before_it_is_taken_out(monkeypatch, tmp_path):
    src = "t = 1\nkit.done()\n"
    low, cut = '"A" (t1): too close in tone to what', '"B" (t2), frames 1-9: cut off by the frame edge'
    monkeypatch.setattr(cinema, "preview", lambda *a: {"why": "", "blank": False, "text": []})
    (tmp_path / "build.py").write_text(src)
    monkeypatch.setattr(cinema, "text_gate", lambda *a: [cut])
    assert cinema.back_texts(tmp_path, 90, [low, cut]) == [cut]
    assert "kit.back_texts(['t1'])\nkit.done()" in (tmp_path / "build.py").read_text()
    (tmp_path / "build.py").write_text(src)
    monkeypatch.setattr(cinema, "text_gate", lambda *a: [low, cut])
    assert cinema.back_texts(tmp_path, 90, [low, cut]) == [low, cut]   # no better: put back
    assert (tmp_path / "build.py").read_text() == src
