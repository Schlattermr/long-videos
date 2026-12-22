"""Cinema shots, the planning and instruction half: what Claude is told agrees with what the kit offers and the gates
measure, and an odd reply (a plan or an edit) never loses or corrupts a shot."""
import importlib.util
import json
import os
import random
import subprocess
import sys

import pytest

from longform import cinema, imagegen, llm, looks
from tests.test_cinema_splice import _ep_with

BUILD = "import kit\ns = kit.start()\nkit.box()\nkit.light(power=300)\nfor i in range(3):\n    kit.box(at=(i, 0, 0))\nkit.done()\n"


def edit(old, new):
    return f"<<<<<<< SEARCH\n{old}\n=======\n{new}\n>>>>>>> REPLACE"


# ---------------------------------------------------------------- replies with a script or edits

def test_a_malformed_edit_is_never_taken_for_the_script_or_half_applied():
    fenced = "```python\n" + edit("kit.box()", "kit.plane()").replace("SEARCH", "SEARCH ") + "\n```"
    assert cinema._apply_edits(BUILD, fenced) == BUILD.replace("kit.box()", "kit.plane()")
    broken = edit("kit.box()", "kit.plane()") + "\n<<<<<<< SEARCH\nkit.light(power=300)\n>>>>>>> REPLACE"
    assert cinema._apply_edits(BUILD, broken) is None
    assert cinema._apply_edits(BUILD, "Brighter:\n```python\nkit.light(power=900)\n```") is None   # a snippet, not the script
    assert cinema._apply_edits(BUILD, "```python\n" + BUILD.replace("300", "900") + "```") == BUILD.replace("300", "900")


def test_an_edit_that_breaks_the_script_is_not_applied():
    assert cinema._apply_edits(BUILD, edit("kit.light(power=30", "kit.light(power=99")) is None   # inside 300: became 990
    gone = "<<<<<<< SEARCH\n    kit.box(at=(i, 0, 0))\n=======\n>>>>>>> REPLACE"   # an empty loop
    assert cinema._apply_edits(BUILD, gone) is None
    assert cinema._apply_edits("for i in\nx = 1\n", edit("for i in", "for i in (1,):\n    pass")) == "for i in (1,):\n    pass\nx = 1\n"


def test_an_edit_copied_without_its_indent_keeps_every_line_in_the_loop():
    out = cinema._apply_edits(BUILD, edit("kit.box(at=(i, 0, 0))", "o = kit.box(at=(i, 0, 0))\nkit.pop(o, 5)"))
    assert "    o = kit.box(at=(i, 0, 0))\n    kit.pop(o, 5)\nkit.done()" in out


@pytest.mark.parametrize("text", [BUILD, "Here it is.\n" + BUILD + "\nDone.", "```python\n" + BUILD, "```Python\n" + BUILD + "```",
                                  "``` python\n" + BUILD + "```"])
def test_a_whole_script_is_found_however_it_is_fenced(text):
    assert cinema._code(text) == BUILD
    assert cinema._code("No script today.") == ""


# ---------------------------------------------------------------- planning

BOARD = {"kind": "board"}


@pytest.fixture
def ep(tmp_path, monkeypatch):
    title = {"kind": "board", "items": [{"type": "title", "title": "T"}]}
    e = _ep_with(tmp_path, [(0, "", BOARD, 1.2), (0, "A hook.", BOARD, 6), (0, "", title, 3)]
                 + [(1, f"Line {k}.", BOARD, 7) for k in range(4)] + [(1, "", BOARD, 8)])
    beats = e.beats()
    beats[-1][2]["id"] = "outro"
    e.beats = lambda: beats
    tl = e.load("timeline.json")
    tl[-1]["id"] = "outro"
    (tmp_path / "timeline.json").write_text(json.dumps(tl))
    (tmp_path / "script.json").write_text('{"title": "T", "chapters": []}')
    e.slug, e.has = "t", lambda name: (tmp_path / name).exists()

    def path(*parts):
        tmp_path.joinpath(*parts).parent.mkdir(parents=True, exist_ok=True)
        return tmp_path.joinpath(*parts)
    e.path, e.save = path, lambda name, data: path(name).write_text(json.dumps(data))
    monkeypatch.setattr(cinema, "beat_id", lambda ci, bi, b: b["id"])
    monkeypatch.setattr(cinema, "history", lambda n=6: [])
    monkeypatch.setattr(cinema, "SHOTS", 3)
    monkeypatch.setattr(cinema, "SHARE", 0)
    return e


def shot(beat, name, **more):
    return {"beats": [beat], "title": name, "brief": "b", "set": f"{name}house {name}yard", "move": "orbit", **more}


def planned(ep, monkeypatch, story, intro=None, outro=None, fix=None):
    one = {"title": "x", "brief": "b"}

    def ask(system, user, **k):
        r = {"cinema intro": intro or {"shots": [one]}, "cinema outro": outro or one}.get(llm.STAGE["name"], story)
        r = fix if "Redesign each" in user else r
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(llm, "ask_json", ask)
    return cinema.plan(ep)["shots"]


def test_a_failed_story_plan_keeps_the_opening_and_the_outro(ep, monkeypatch):
    assert [s["id"] for s in planned(ep, monkeypatch, RuntimeError("overloaded"))] == ["intro1", "outro"]


def test_design_replies_wrapped_another_way_are_read(ep, monkeypatch):
    one = {"title": "x", "brief": "b"}
    got = planned(ep, monkeypatch, [shot("b3", "coal")], intro={"shots": {"1": one}}, outro=[{"title": "End", "brief": "b"}])
    assert [(s["id"], s["title"]) for s in got] == [("intro1", "x"), ("s01", "coal"), ("outro", "End")]


def test_nulls_in_a_plan_are_blank_not_the_word_none(ep, monkeypatch):
    s = planned(ep, monkeypatch, {"shots": [shot("b3", "coal", frame_prompt=None) | {"set": None, "title": None}]})[1]
    assert (s["frame_prompt"], s["set"], s["title"], s["recipe"]) == ("", "", "", "none")   # ("None" was painted as a picture)


def test_a_redesigned_shot_keeps_its_beats_and_its_index_may_be_text(ep, monkeypatch):
    twin = shot("b4", "tide") | {"set": "coalhouse coalyard"}
    new = {"index": "1", "title": "new", "brief": "b", "set": "bank vault", "move": "crane up"}
    got = planned(ep, monkeypatch, {"shots": [shot("b3", "coal"), twin]}, fix={"shots": [new]})
    assert [(s["title"], s["beats"]) for s in got[1:-1]] == [("coal", ["b3"]), ("new", ["b4"])]


def test_the_recipe_a_plan_names_reaches_the_builder(tmp_path, monkeypatch):
    (tmp_path / "references").mkdir()
    (tmp_path / "references" / "recipes-x.md").write_text(
        "# X\n## Case File: desk and page reveal\ntext\n## Bar Chart Rise\nbars\n## Photo Parallax\nphoto\n## Retro TV with Footage\nclip\n")
    monkeypatch.setattr(cinema, "SKILL", tmp_path)
    assert [r[0] for r in cinema._recipes()] == ["Case File: desk and page reveal", "Bar Chart Rise"]   # no photo or film reaches Blender
    assert cinema._recipe_name("Case File") == "Case File: desk and page reveal"   # as past plans wrote it: the builder got no recipe
    assert cinema._recipe_name("bar chart rise (recipes-x)") == "Bar Chart Rise"
    assert cinema._recipe_name(None) == cinema._recipe_name("none") == cinema._recipe_name("Globe") == "none"


def test_intro_groups_cover_every_beat_once_and_end_on_a_line():
    rng = random.Random(4)
    for _ in range(500):
        run = [({"say": rng.choice(["", "a line"])}, {"seconds": rng.uniform(.3, 12)}) for _ in range(rng.randint(0, 8))]
        while run and not run[-1][0]["say"]:
            run.pop()
        n = rng.randint(1, 5)
        groups = cinema._intro_groups(run, n)
        assert [b for g in groups for b in g] == run
        assert len(groups) == min(n, sum(bool(b["say"]) for b, _ in run)) and all(g[-1][0]["say"] for g in groups)


def test_a_long_frame_prompt_keeps_its_no_text_ending(ep, monkeypatch):
    sent = []
    monkeypatch.setattr(imagegen, "available", lambda: True)
    monkeypatch.setattr(imagegen, "generate", lambda prompt, out: sent.append(prompt[:2048]))
    ep.save("cinema/plan.json", {"shots": [{"id": "s01", "frame_prompt": "rust " * 600}]})
    cinema.references(ep)
    assert sent[0].endswith(imagegen.NEVER)


def test_an_episode_made_again_replaces_itself_in_the_history(ep, tmp_path, monkeypatch):
    monkeypatch.setattr(cinema, "HISTORY", tmp_path / "history.json")
    monkeypatch.setattr(cinema, "delivered", lambda e: [{"title": "a", "set": "", "recipe": "none"}])
    for slug in ("one", "two"):
        ep.slug = slug
        cinema.remember(ep)
    assert [h["episode"] for h in json.loads((tmp_path / "history.json").read_text())] == ["two"]


# ---------------------------------------------------------------- what the builder is told

def briefed(tmp_path, words, frames=150):
    files = {"audio/timing.json": {"b1": {"words": words}}, "timeline.json": [{"id": "b1", "start": 10.0}], "script.json": {}}
    e = type("Ep", (), {"slug": "x", "dir": tmp_path, "load": lambda s, n: files[n]})()
    s = {"id": "s01", "frames": frames, "start": 10.0, "say": "x", "brief": "B", "beats": ["b1"]}
    return cinema._word_frames(e, s), cinema._brief(e, s, "")


def test_words_before_a_comma_are_kept_when_the_list_is_read_back(tmp_path):
    words, _ = briefed(tmp_path, [["Then,", 0.0], ["Harbour,", .3], ["sailed.", 1.0], ["late", 5.0]])
    assert [x.rsplit(" ", 1) for x in words.split(", ")] == [["Then", "1"], ["Harbour", "10"], ["sailed.", "31"]]


def test_the_brief_offers_no_files_the_builder_cannot_have(tmp_path):
    (tmp_path / "media").mkdir()   # the photos stay on the GitHub machine: only the shot's folder goes to Modal
    _, brief = briefed(tmp_path, [["one", 0.0]])
    assert "media" not in brief and "comes on by frame 120" in brief


def _contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c]
        return .2126 * r + .7152 * g + .0722 * b
    lo, hi = sorted((lum(a), lum(b)))
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("name", list(looks.LOOKS))
def test_the_accent_named_for_each_ground_passes_the_contrast_gate(name, tmp_path, monkeypatch):
    monkeypatch.setattr(looks, "look_for", lambda *a: {"name": name, **looks.LOOKS[name]})
    accent, dark = (looks.style({"name": name})[k] for k in ("accent", "accent_dark"))
    assert f"accent {accent} on a pale card or surface, {dark} on a dark one" in briefed(tmp_path, [])[1]
    assert _contrast(accent, "#f4efe6") > cinema.TEXT_CONTRAST and _contrast(dark, "#1d1b19") > cinema.TEXT_CONTRAST


@pytest.mark.skipif(not importlib.util.find_spec("bpy"), reason="needs bpy")
def test_a_callout_and_a_late_text_made_as_the_rules_say_pass_the_checks(tmp_path):
    (tmp_path / "build.py").write_text("""import os, sys; sys.path.insert(0, os.environ["CINEMA_KIT"]); import kit
kit.start()
kit.camera(at=(0, -6, 1), aim=(0, 0, 1), lens=50, fstop=8)
h = 6 * 36 / 50 * 9 / 16   # the frame's height where the texts are
kit.callout((-1, 0, 1), (-.6, 0, 1.3), "Tank four", "a lighter line", size=h / 15)
kit.pop(kit.text("4 BILLION", size=h / 10, at=(-.5, 0, .8)), kit.FRAMES - kit.FPS)
kit.done()
""")
    r = subprocess.run([sys.executable, str(tmp_path / "build.py")], capture_output=True, text=True, env={
        **os.environ, "CINEMA_KIT": str(cinema.KIT), "CINEMA_SHOT": str(tmp_path), "CINEMA_MODE": "check", "CINEMA_FRAMES": "180"})
    assert "IN_FRAME_CHECK all inside" in r.stdout and "TEXT_REPORT []" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:]
    assert "at least a fifteenth" in " ".join(cinema.RULES.split()) and "at least 38 px" in cinema.RULES
