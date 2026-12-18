import json
import subprocess

import pytest


@pytest.fixture(scope="module", autouse=True)
def lib():
    global cinema, sound
    from longform import cinema, sound


def test_tags_mark_the_kind_of_picture_a_line_suggests():
    assert cinema._tags("Sales doubled to $4 billion in a year.").startswith("[figure")
    assert "document" in cinema._tags("The headline on the front page read BANKRUPT.")
    assert "collapse" in cinema._tags("Then the whole chain of lenders began to unravel.")
    assert cinema._tags("He sat down and thought about it.") == ""


def test_hero_shots_are_the_intro_and_the_outro():
    assert cinema.is_hero({"id": "outro"}) and cinema.is_hero({"id": "intro2"})
    assert not cinema.is_hero({"id": "s03"})


def test_tint_filter_runs_in_ffmpeg_and_leans_toward_the_tint():
    assert cinema.tint_filter("", .2) == "" and cinema.tint_filter("#3a4a8a", 0) == "" and cinema.tint_filter("nope", .2) == ""
    f = cinema.tint_filter("#3a4a8a", .2)   # midnight: blue
    assert f.startswith(",colorbalance=") and "bm=" in f
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x64:d=0.1,format=gbrp" + f,
                        "-frames:v", "1", "-f", "null", "-"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_finish_filter_reads_look_json(tmp_path):
    (tmp_path / "look.json").write_text(json.dumps({"tint": "#ff9a5a", "k": .22}))
    assert "colorbalance" in cinema.finish_filter(tmp_path)
    (tmp_path / "look.json").write_text("{}")
    assert "colorbalance" not in cinema.finish_filter(tmp_path)


def test_snap_moves_an_effect_onto_a_near_beat_only(monkeypatch):
    monkeypatch.setattr(sound, "beat_times", lambda track: ((0.0, 0.5, 1.0, 1.5, 2.0), 2.5))
    plan = [(0.0, 100.0, "track.mp3")]
    out = dict((k, t) for t, k in sound.snap_to_beats([(10.05, "click"), (10.3, "slap")], plan))
    assert out["click"] == pytest.approx(10.0)           # 10.05 -> the beat at 10.0 (4 loops of 2.5 s)
    assert out["slap"] == pytest.approx(10.3)            # 0.2 s from the nearest beat: left alone
    # the loop: a beat 0.5 s into the 2nd pass of the track
    assert sound.snap_to_beats([(3.05, "click")], plan)[0][0] == pytest.approx(3.0)


def test_snap_leaves_times_alone_without_beats(monkeypatch):
    monkeypatch.setattr(sound, "beat_times", lambda track: ((), 0.0))
    assert sound.snap_to_beats([(4.2, "slap")], [(0, 10, "t.mp3")]) == [(4.2, "slap")]
    assert sound.snap_to_beats([(4.2, "slap")], []) == [(4.2, "slap")]


def test_cinema_sound_events_land_in_the_episode_timeline(tmp_path, monkeypatch):
    shot = tmp_path / "cinema" / "s01"
    shot.mkdir(parents=True)
    (shot / "sound.json").write_text(json.dumps([[1, "slap"], [30, "click"], [60, "cash"], [999, "click"]]))
    ep = type("Ep", (), {"dir": tmp_path})()
    monkeypatch.setattr(cinema, "shots_over", lambda e: [{"id": "s01", "start": 100.0, "frames": 90}])
    got = cinema.sound_events(ep)
    assert [k for _, k in got] == ["click", "cash"]       # frame 1 (the shot's opening) and a frame past its end make no sound
    assert got[0][0] == pytest.approx(100 + 29 / 30 - .04, abs=1e-3)
