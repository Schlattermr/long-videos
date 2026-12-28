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


def test_the_opening_is_in_cycles_and_the_rest_and_every_preview_in_eevee(tmp_path, monkeypatch):
    ran = []

    def modal(shot_dir, env, timeout):
        ran.append((shot_dir.name, "preview" if env.get("CINEMA_SCALE") else env["CINEMA_MODE"], env.get("CINEMA_ENGINE", "EEVEE")))
        return subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(cinema, "_run_modal", modal)
    for renderer, intro, other in (("intro", "CYCLES", "EEVEE"), ("cycles", "CYCLES", "CYCLES"), ("eevee", "EEVEE", "EEVEE")):
        monkeypatch.setattr(cinema, "RENDERER", renderer)
        for sid, engine in (("intro1", intro), ("s01", other), ("outro", other)):
            d = tmp_path / renderer / sid
            d.mkdir(parents=True)
            (d / "shot.json").write_text('{"frames": 90}')
            ran.clear()
            cinema.run_blender(d, "still", "x", 5)
            cinema.preview(d, 90, 1)
            assert ran == [(sid, "still", engine), (sid, "preview", "EEVEE")]
            used = []
            monkeypatch.setattr(cinema, "_render_shot", lambda ep, s, e: used.append(e) or "clip")
            cinema.render_shot(None, {"id": sid})
            assert used == [engine.lower()]


def test_a_job_leaves_time_for_an_opening_in_cycles():
    import os
    import sys
    for renderer, minutes in (("", "60"), ("cycles", "60"), ("eevee", "45")):
        r = subprocess.run([sys.executable, "-c", "from longform import cinema; print(cinema.LAST_START)"], capture_output=True,
                           text=True, cwd=cinema.ROOT, env={**os.environ, "CINEMA_RENDERER": renderer})
        assert r.stdout.strip() == minutes, r.stderr


def test_every_blender_run_is_in_cycles_unless_it_finds_no_gpu(tmp_path, monkeypatch):
    """Test frames, previews and final renders alike; the backup is EEVEE, there and then."""
    (tmp_path / "shot.json").write_text('{"frames": 90}')
    ran, gpu = [], [True]

    def modal(shot_dir, env, timeout):
        ran.append((env.get("CINEMA_ENGINE", "EEVEE"), env.get("CINEMA_SAMPLES"), env.get("CINEMA_SCALE")))
        ok = gpu[0] or "CINEMA_ENGINE" not in env
        return subprocess.CompletedProcess([], 0 if ok else 1, "", "" if ok else "RuntimeError: CYCLES needs a GPU and none was found")
    monkeypatch.setattr(cinema, "_run_modal", modal)
    monkeypatch.setattr(cinema, "RENDERER", "cycles")
    monkeypatch.setenv("CINEMA_SAMPLES", "32")   # (EEVEE's, as the workflow sets it)
    small = {"CINEMA_SCALE": "25", "CINEMA_SAMPLES": "16"}
    cinema.run_blender(tmp_path, "still", "x", 5)
    cinema.run_blender(tmp_path, "render", "x", extra=small)
    assert ran == [("CYCLES", "48", None), ("CYCLES", "16", "25")]
    ran.clear()
    gpu[0] = False
    assert cinema.run_blender(tmp_path, "render", "x", extra=small).returncode == 0
    assert ran == [("CYCLES", "16", "25"), ("EEVEE", "32", "25")]
    ran.clear()
    monkeypatch.setattr(cinema, "RENDERER", "eevee")
    cinema.run_blender(tmp_path, "still", "x", 5)
    assert ran == [("EEVEE", "32", None)]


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


def test_a_text_unreadable_only_in_the_preview_stops_the_render_until_it_is_left_out(tmp_path):
    import hashlib, json
    from longform import cinema
    d = tmp_path
    (d / "tests").mkdir()
    script = "import kit\nkit.start()\nkit.done()\n"
    (d / "build.py").write_text(script)
    fault = '"EXTENDED" (stamptxt): too close in tone to what is behind it to read (contrast 1.2:1, at least 3:1)'
    (d / "tests" / "preview_text.json").write_text(json.dumps(
        {"hash": hashlib.sha1(script.encode()).hexdigest()[:16], "text": [fault]}))

    def verdict():   # the stills all read clean, for whatever build.py is now
        (d / "tests" / "text_verdict.json").write_text(json.dumps({"hash": cinema._script_hash(d), "unreadable": []}))
    verdict()
    assert cinema.text_gate(d, 90) == [fault]   # caught before the full render, not after it
    (d / "build.py").write_text(script.replace("kit.done()", "kit.drop_texts(['stamptxt'])\nkit.done()"))
    verdict()
    assert cinema.text_gate(d, 90) == []        # left out: the shot renders without it
    (d / "build.py").write_text(script.replace("kit.start()", "kit.start(samples=8)"))
    verdict()
    assert cinema.text_gate(d, 90) == []        # a preview of another script says nothing about this one


def test_a_text_box_off_the_frame_is_not_measured_as_readable():
    import numpy as np
    from longform import cinema
    rgb = np.zeros((540, 960, 3), np.uint8)
    assert cinema.text_contrast(rgb, ["t", 1200, 700, 1100, 600]) is None   # wholly past the bottom-right corner


def test_a_test_frame_too_dark_washed_out_or_one_tone_is_sent_back(tmp_path):
    import numpy as np
    from PIL import Image
    from longform import cinema
    rng = np.random.default_rng(1)
    def png(a):
        f = tmp_path / f"{len(list(tmp_path.iterdir()))}.png"
        Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(f)
        return f
    dark = rng.normal(8, 4, (90, 160)); dark[40:46, 70:80] = 240   # a black frame with one lamp in it
    night = rng.normal(15, 5, (90, 160)); night[50:, :] = 90; night[20:30, 30:130] = 220   # dark, but lit things
    assert "dark" in cinema.exposure(png(dark))
    assert "washed" in cinema.exposure(png(np.full((90, 160), 245.0)))
    assert "one tone" in cinema.exposure(png(rng.normal(120, 3, (90, 160))))
    assert cinema.exposure(png(night)) == ""
