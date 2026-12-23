"""3D shots: what a usage limit, an outage or an odd reply does to a shot, and saved clips used again."""
import json
import shutil
import subprocess

import pytest

from longform import cinema, looks
from longform.episode import Episode

from test_card_rows_and_saved_shots import FAKE_GH, _step


@pytest.mark.parametrize("text", [
    "You've hit your session limit · resets 3:45pm", "You've hit your weekly limit · resets Mon 12:00am",
    "You've hit your Sonnet limit · resets 3:45pm", "You've hit your monthly spend limit · raise it", "5-hour limit reached ∙ resets 3am"])
def test_a_usage_limit_is_known_by_todays_messages(text):
    """They weren't: every shot left was given up on within seconds, where the job should wait or leave them to the next one."""
    assert cinema._limited({"is_error": True, "result": text}) and not cinema._limited({"result": text})


def _calls(monkeypatch, *replies):
    left, slept = list(replies), []
    monkeypatch.setattr(cinema, "_ask", lambda *a: left.pop(0))
    monkeypatch.setattr(cinema.time, "sleep", slept.append)
    return left, slept


def test_a_short_outage_is_waited_out_and_a_real_failure_is_not(tmp_path, monkeypatch):
    busy = {"is_error": True, "result": "API Error: Repeated 529 Overloaded errors. The API is at capacity"}
    left, slept = _calls(monkeypatch, busy, busy, {"result": "OK"})
    assert cinema._call("p", tmp_path, False, cinema._Usage(), True) == "OK" and slept == [120, 240]
    throttled = {"is_error": True, "result": "API Error: Server is temporarily limiting requests (not your usage limit)"}
    left, slept = _calls(monkeypatch, *[throttled] * 9)
    assert cinema._call("p", tmp_path, False, cinema._Usage(), True) is None and sum(slept) == 1200   # (not half an hour each)
    left, slept = _calls(monkeypatch, {"is_error": True, "result": "API Error: 401 Invalid authentication credentials"})
    assert cinema._call("p", tmp_path, False, cinema._Usage(), True) is None and not slept


def test_edits_marked_with_one_sign_too_many_apply():
    for k in (7, 8):
        edit = f"{'<' * k} SEARCH\nb = 2\n{'=' * k}\nb = 3\n{'>' * k} REPLACE"
        assert cinema._apply_edits("a = 1\nb = 2\n", edit) == "a = 1\nb = 3\n"


def _built(tmp_path, monkeypatch, *replies):
    """_build_one with these replies and no Blender: (its result, the script it ends with, replies not asked for)."""
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep, shot = Episode("e"), tmp_path / "shot"
    shot.mkdir()
    left, _ = _calls(monkeypatch, *({"result": r} for r in replies))
    monkeypatch.setattr(cinema, "test", lambda d, f, n: {"ok": True, "check": "", "sheet": "x", "mid": 1, "rest": [2], "unreadable": []})
    monkeypatch.setattr(cinema, "preview", lambda d, f, n: {"why": "", "blank": False, "text": []})
    s = {"id": "s01", "frames": 90, "say": "", "brief": "b", "title": "t"}
    return cinema._build_one(ep, s, "", shot, cinema._Usage(), True), (shot / "build.py").read_text() if (shot / "build.py").exists() else "", left


SCRIPT = "```python\nimport kit\nx = 1\nkit.done()\n```"
EDIT = "<<<<<<< SEARCH\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE"


def test_an_ok_with_edits_under_it_is_not_an_ok_and_a_bold_one_is(tmp_path, monkeypatch):
    (ok, _, rounds), script, left = _built(tmp_path, monkeypatch, SCRIPT, "OK, but the card is cut off:\n" + EDIT, "**OK**")
    assert ok and rounds == 2 and "x = 2" in script and not left


def test_a_first_reply_with_no_script_is_asked_for_once_more(tmp_path, monkeypatch):
    (ok, _, _), script, left = _built(tmp_path, monkeypatch, "```python\nimport kit\nx = ", SCRIPT, "OK")
    assert ok and "x = 1" in script and not left


def test_a_bold_off_topic_drops_the_shot(tmp_path, monkeypatch):
    (ok, notes, _), _, _ = _built(tmp_path, monkeypatch, SCRIPT, "**OFF TOPIC**\nIt shows a lamp.")
    assert not ok and notes == "off topic: It shows a lamp."


def test_the_builder_is_offered_nothing_that_loads_a_file():
    assert "image_material" not in cinema._kit_api()


# ---------------------------------------------------------------- clips saved by an earlier run

def _episode(slug, title, look="", saved=None):
    ep = Episode(slug)
    ep.save("script.json", {"title": title, "look": look, "chapters": [{"title": "c", "beats": [
        {"id": "b0", "say": "one"}, {"id": "outro", "say": ""}]}]})
    ep.save("timeline.json", [{"id": "b0", "start": 0.0, "frames": 90, "seconds": 3.0, "chapter": 0},
                              {"id": "outro", "start": 3.0, "frames": 300, "seconds": 10.0, "chapter": 0}])
    if saved:
        shutil.copytree(saved, ep.dir / "cinema-saved")
    return ep


@pytest.fixture
def first(tmp_path, monkeypatch):
    """An earlier run, "run-1", with both its shots finished; clips are text files that say how many frames they have."""
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    monkeypatch.setattr(looks, "STATE", tmp_path / "state")
    monkeypatch.setattr(cinema, "HISTORY", tmp_path / "none.json")
    (tmp_path / "state").mkdir()
    (tmp_path / "state/episodes.json").write_text(json.dumps([{"slug": "x", "look": "noir"}]))
    monkeypatch.setattr(cinema, "_frames", lambda p: int(p.read_text() or 0))
    shot = lambda i, b, st, fr: {"id": i, "beats": [b], "start": st, "frames": fr, "title": i, "say": "", "brief": "b"}
    monkeypatch.setattr(cinema, "_intro", lambda ep: [shot("intro1", "b0", 0.0, 90)])
    monkeypatch.setattr(cinema, "_outro", lambda ep: shot("outro", "outro", 3.0, 300))
    monkeypatch.setattr(cinema, "_plan_story", lambda ep, n, intro: {"shots": [], "target": n})
    ep = _episode("run-1", "The Lamp Shop", "noir")   # (its look was used lately: another is drawn, by the slug)
    cinema.plan(ep)
    for s, n in (("intro1", 90), ("outro", 300)):
        ep.path("cinema", s, "clip.mp4").write_text(str(n))
    ep.save("cinema/results.json", {"intro1": {"ok": True}, "outro": {"ok": True}})
    return ep


def test_an_outro_with_another_episodes_title_is_never_used(first):
    other = _episode("other", "The Boat Yard", saved=first.dir / "cinema")
    other.save("script.json", json.loads(json.dumps(other.load("script.json")).replace('"one"', '"two"')))
    assert [s["id"] for s in cinema.plan(other)["shots"]] == ["intro1", "outro"] and len(cinema.todo(other)) == 2


def test_a_run_that_uses_the_shots_again_keeps_the_look_they_were_made_in(first):
    was = cinema._look(first)
    slug = next(s for s in (f"run-{k}" for k in range(2, 99)) if looks.look_for(s, first.load("script.json"))["name"] != was)
    again = _episode(slug, "The Lamp Shop", "noir", saved=first.dir / "cinema")
    cinema.plan(again)
    assert cinema.todo(again) == [] and cinema._look(again) == was


def test_a_damaged_saved_clip_is_built_again(first):
    (first.dir / "cinema/outro/clip.mp4").write_text("12")
    again = _episode("run-2", "The Lamp Shop", "noir", saved=first.dir / "cinema")
    cinema.plan(again)
    assert [s["id"] for s in cinema.todo(again)] == ["outro"] and list(again.load("cinema/results.json")) == ["intro1"]


def test_a_later_call_finds_the_finished_clips_when_the_artifact_does_not_come(tmp_path):
    store, bin_, temp, ci = (tmp_path / d for d in ("store", "bin", "temp", "ci"))
    for d in (store, bin_, temp, ci):
        d.mkdir()
    (bin_ / "gh").write_text(FAKE_GH)
    (bin_ / "sleep").write_text("#!/bin/bash\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    import os
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "STORE": str(store), "RUNNER_TEMP": str(temp), "PRIVATE": "o/r-private",
           "SLUG": "e1", "FROMTAG": "shots-e1", "FAIL": ""}
    back = _step("cinema.yml", "shots", "Fetch the shots an earlier call delivered from their saved copy")
    sh = lambda **more: subprocess.run(["bash", "-e", "-c", back], cwd=ci, env={**env, **more}, capture_output=True, text=True)
    assert sh().returncode == 0 and sh(FAIL="1").returncode == 1   # nothing finished before: go on. Can't tell: stop
    (tmp_path / "s1").mkdir()
    (tmp_path / "s1/clip.mp4").write_text("clip")
    (store / "shots-e1").mkdir()
    subprocess.run(["tar", "-cf", str(store / "shots-e1/shots.tar"), "-C", str(tmp_path), "s1/clip.mp4"], check=True)
    assert sh().returncode == 0 and (ci / "episodes/e1/cinema/s1/clip.mp4").read_text() == "clip"


def test_a_washed_out_picture_is_not_answered_with_more_light():
    """The advice for every hard-to-see picture was "raise the lights' power", for one near white too."""
    assert "Washed out: lower it" in cinema.MURKY and "haze far too thick" in cinema.BLANK
