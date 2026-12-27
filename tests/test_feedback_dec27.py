"""What one finished episode's viewer reported: no corner badge, smeared 3D shots, a run that kept asking a renderer that
was switched off, too many short chapters, a fast narrator, cushions through a sofa."""
import json
import re
import subprocess

import numpy as np
import pytest

from longform import cinema, device, variety
from longform.config import FPS


# ---------------------------------------------------------------- the corner badge

def _video(path, vf, seconds=12):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0xd9c9ab:s=1920x1080:d={seconds}:r=10", "-vf", vf,
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_shaded_paper_is_an_empty_corner(tmp_path):
    # paper much darker at the edges of the picture: nothing on it, so every corner is free
    v = _video(tmp_path / "v.mp4", "vignette=angle=0.95", 3)
    places = [device._place(c, 1920, 1080) for c in device.CORNERS]
    for (x, y), q in zip(places, device.quiet_boxes(v, places, *device.SIZE)):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(v), "-frames:v", "1", "-vf", f"crop=440:250:{x}:{y},format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        assert np.ptp(np.percentile(np.frombuffer(raw, np.uint8), (2, 98))) > 48   # (more than the old limit allowed)
        assert q and q[0][1] - q[0][0] > 2.5


def _badge(tmp_path, monkeypatch, vf, words=()):
    """The appearances and the corner of the badge over a 24 s video: two chapters of 12 s, a figure in each."""
    from longform.episode import Episode
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("a")   # (its own corner: top left)
    assert device.corner("a") == "top_left"
    say = ["It took five billion.", "Then it took nine billion."]
    ep.save("script.json", {"title": "T", "look": "midnight", "chapters": [
        {"title": "", "beats": []}, *({"title": "A", "beats": [{"id": f"b{k}", "say": s, "shot": {"kind": "board", "items": []}}]} for k, s in enumerate(say))],
        "device": {"kind": "jar", "label": "CASH", "stops": [{"chapter": 1, "level": .5, "text": "$5B"}, {"chapter": 2, "level": .9, "text": "$9B"}]}})
    ep.save("timeline.json", [{"id": f"b{k}", "chapter": k + 1, "start": 12.0 * k, "seconds": 12.0, "frames": 360} for k in range(2)])
    ep.save("audio/timing.json", {f"b{k}": {"words": [[w, .2 + i * .3] for i, w in enumerate(s.split())]} for k, s in enumerate(say)}
            | {b: {"words": w} for b, w in dict(words).items()})
    shows = []
    monkeypatch.setattr(device, "badge_track", lambda s, *a: shows.extend(s) or tmp_path / "t.mov")
    spec = device.overlay_args(ep, _video(tmp_path / "v.mp4", vf, 24))
    return shows, spec


def test_the_badge_moves_to_a_corner_that_is_free(tmp_path, monkeypatch):
    shows, spec = _badge(tmp_path, monkeypatch, "drawgrid=x=0:y=0:w=30:h=30:t=6:c=black,drawbox=x=960:y=0:w=960:h=1080:c=0xd9c9ab:t=fill")
    assert len(shows) == 2 and f"x={1920 - 440 - 48}:y=48" in spec[1]


def test_the_badge_is_up_when_the_narrator_names_it(tmp_path, monkeypatch):
    # "the jar" is said well after the chapter's figure, and once before the next figure is out
    shows, _ = _badge(tmp_path, monkeypatch, "null", {
        "b0": [["five", .3], ["billion", .6], ["watch", 8.6], ["the", 8.8], ["jar", 9.0]],
        "b1": [["the", .4], ["jar", .6], ["nine", 7.0], ["billion", 7.3]]})
    up = lambda t: [p.stem for p, a, b in shows if a <= t <= b]   # noqa: E731
    assert up(1.0) == ["stop0"] and up(9.2) == ["stop0"]
    assert up(12.3) == up(13.0) == ["stop0"] and up(19.5) == ["stop1"]        # as it stood, until the new figure is said
    assert len(shows) == 3 and all(b[1] >= a[2] for a, b in zip(shows, shows[1:]))    # never two at once


def test_no_badge_is_said_out_loud(tmp_path, monkeypatch, capsys):
    _, spec = _badge(tmp_path, monkeypatch, "drawgrid=x=0:y=0:w=30:h=30:t=6:c=black")
    assert spec is None and "::warning::" in capsys.readouterr().out


def test_the_writer_is_told_never_to_point_at_the_badge():
    said = variety.chapter_brief({"device": {"kind": "jar", "label": "CASH", "stops": []}})
    assert "never mentions it" in said and "can point at it" not in said


# ---------------------------------------------------------------- flicker in 3D shots

W, H, N = 640, 360, 90


def _clip(path, frame):
    raw = b"".join(np.clip(frame(k), 0, 255).astype(np.uint8).tobytes() for k in range(N))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                    "-pix_fmt", "yuv420p", "-crf", "12", str(path)], input=raw, check=True)
    return path


X, Y = np.meshgrid(np.arange(W), np.arange(H))


def _cloth(k, speed=4):   # a pegboard sliding past: holes every 14 px
    return 170 - 110 * (((X + k * speed) % 14 < 6) & (Y % 14 < 6))


def test_texture_sliding_past_is_not_flicker(tmp_path):
    f = cinema.clip_faults(_clip(tmp_path / "pan.mp4", _cloth))
    assert f["flicker"] == 0 and not any(f["still"][3:-3])


def _flash(k):   # a band that is bright every other frame, on a picture that holds still
    a = 120.0 + 30 * ((X // 40 + Y // 40) % 2)
    a[200:260, 100:400] += 45 * (k % 2)
    return a


def test_a_still_picture_that_flashes_is_flicker(tmp_path):
    f = cinema.clip_faults(_clip(tmp_path / "flash.mp4", _flash))
    assert f["flicker"] > .5 and all(f["still"])


def test_only_the_still_part_is_smoothed():
    assert cinema._stretches([True, True, False, True, False, False, True]) == [(0, 1), (3, 3), (6, 6)]
    assert cinema._stretches([False] * 3) == []


# ---------------------------------------------------------------- Modal switched off

class _Off:
    calls = 0

    def remote(self, *a):
        _Off.calls += 1
        raise RuntimeError("workspace ac-x is disabled")


def test_a_workspace_that_is_off_is_asked_once_and_ends_the_run(tmp_path, monkeypatch, capsys):
    from longform.episode import Episode
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("a")
    ep.save("cinema/plan.json", {"shots": [{"id": f"s{k:02d}", "title": "T", "frames": 90, "beats": []} for k in range(4)]})
    monkeypatch.setattr(cinema, "_modal_blender", _Off)
    monkeypatch.setattr(cinema.time, "sleep", lambda s: pytest.fail("waited for a workspace that is off"))
    d = tmp_path / "shot"
    d.mkdir()
    (d / "build.py").write_text("import kit\n")
    _Off.calls = 0
    with pytest.raises(cinema._ModalOff):
        cinema._run_modal(d, {}, 60)
    assert _Off.calls == 1
    monkeypatch.setattr(cinema.shutil, "which", lambda n: n)
    monkeypatch.setattr(cinema, "_modal_ready", lambda: True)
    monkeypatch.setattr(cinema, "_recipes", lambda: [])
    monkeypatch.setattr(cinema, "_build_one", lambda *a: pytest.fail("Claude was asked to write a shot nothing can render"))
    cinema.build(ep)
    out = capsys.readouterr().out
    assert out.count("::warning::Modal has switched the workspace off") == 1
    monkeypatch.setattr("sys.argv", ["cinema", "remaining", "a"])
    cinema.main()
    assert capsys.readouterr().out.strip().splitlines()[-1] == "0"   # no second and third job
    assert len(cinema.todo(ep)) == 4                                 # but a later run still makes them


def test_other_modal_errors_are_still_tried_again():
    assert not cinema.MODAL_OFF.search("ConnectionError: connection reset")
    assert not cinema.MODAL_OFF.search("RuntimeError: container killed: out of memory")


# ---------------------------------------------------------------- chapters, length and pace

def test_an_eight_minute_episode_has_three_or_four_chapters():
    from longform import write
    assert write.chapter_range(8) == (3, 4)
    assert write.chapter_range(14)[1] <= 7


def test_the_silent_cards_count_toward_the_length():
    from longform import write
    n = write.words_for(8, 4)
    silent = 3.5 + 4 * (write.CHAPTER_HOLD + write.CHAPTER_GAP) + 11.1
    assert 8 <= n / write.WORDS_PER_MINUTE + silent / 60 <= 8.3


def test_too_many_chapters_are_joined_and_the_badge_readings_follow():
    from longform import write
    out = {"chapters": [{"title": "Intro", "words": 60}] + [{"title": t, "summary": t, "words": w, "facts": [t]} for t, w in
                                                             (("A", 200), ("B", 100), ("C", 100), ("D", 300), ("E", 250))],
           "device": {"stops": [{"chapter": k, "value": k} for k in range(1, 6)]}}
    write.merge_chapters(out, 4)
    assert [c["title"] for c in out["chapters"]] == ["Intro", "A", "B", "D", "E"]
    b = out["chapters"][2]
    assert b["words"] == 200 and b["facts"] == ["B", "C"] and "C" in b["summary"]
    assert [(s["chapter"], s["value"]) for s in out["device"]["stops"]] == [(1, 1), (2, 3), (3, 4), (4, 5)]
    write.merge_chapters(out, 4)
    assert len(out["chapters"]) == 5


def test_the_voice_is_slowed_without_touching_its_words(tmp_path):
    import subprocess
    from longform import voice
    wav = tmp_path / "t.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=300:duration=4", "-ar", "48000", str(wav)], check=True)
    _, words = voice.pace(wav, [("one", 0.0), ("two", 1.9)], .95)
    assert words == [("one", 0.0), ("two", 2.0)]
    assert abs(voice_len(wav) - 4 / .95) < .1


def voice_len(p):
    import wave
    with wave.open(str(p)) as f:
        return f.getnframes() / f.getframerate()


def test_a_take_saved_before_keeps_its_own_tempo(tmp_path):
    from longform import voice
    m = tmp_path / "m.json"
    assert voice._tempo(m) == 1
    m.write_text('{"key": "k", "words": []}')
    assert voice._tempo(m) == 1
    m.write_text('{"tempo": 0.95}')
    assert voice._tempo(m) == .95


# ---------------------------------------------------------------- what a store sells

def test_a_store_sells_what_the_story_is_about():
    from longform import looks
    assert looks.goods("The department store sold dresses and shoes") == "clothing"
    assert looks.goods("a supermarket with fresh food") == "grocery"
    assert looks.goods("It opened ten stores.") == ""
    assert looks.clean({"goods": "fashion"})["goods"] == "clothing"
    assert looks.clean({"goods": "toys"})["goods"] == "general"


def test_every_store_scene_gets_the_goods_the_script_left_out(tmp_path, monkeypatch):
    from longform import episode, shots
    monkeypatch.setattr(episode, "EPISODES", tmp_path)
    monkeypatch.setattr(shots, "fewer_scenes", lambda *a: {})
    ep = episode.Episode("e")
    scene = lambda **o: {"id": "", "say": "The department store sold dresses.", "shot": {"kind": "scene", "set": "store", "opts": o, "cast": [{"id": "a", "mark": "counter"}]}}
    ep.save("script.json", {"title": "T", "cast": {"a": {"look": {}}}, "chapters": [{"title": "Intro", "beats": [scene()]}, {"title": "One", "beats": [scene(goods="grocery")]}]})
    shots.lint(ep)
    got = [b["shot"].get("opts", {}).get("goods") for c in ep.load("script.json")["chapters"] for b in c["beats"] if b["shot"].get("set") == "store" and b.get("say")]
    assert got == ["clothing", "grocery"]


# ---------------------------------------------------------------- found in the last run's logs

def test_a_bar_on_the_last_word_is_up_long_enough_to_read():
    from longform import segments

    class Clk:
        start, end = 0.0, 5.0

        def word(self, w):
            return 4.8

        def at(self, x, *a):
            return 4.8
    late = lambda at, need: round(min(at, max(Clk.start, Clk.end - need)), 3)
    for style in ("bars", "line"):
        b = {}
        pts = [{"label": "2018", "value": 28, "_at": .5, "on": "a"}, {"label": "2019", "value": 25, "_at": 4.8, "on": "b"}]
        segments._chart_data(None, "b", {"style": style, "points": pts}, b, Clk(), late, None, {})
        assert b["points"][-1]["at"] <= 3.4, style


def test_a_long_preview_is_made_in_parts(tmp_path, monkeypatch):
    import subprocess
    from longform import cinema
    asked = []

    def run(shot_dir, mode, out, frame=0, timeout=0, frames=(), extra=None, engine=""):
        asked.append(frames)
        return subprocess.CompletedProcess([], 1, "", "")
    monkeypatch.setattr(cinema, "run_blender", run)
    assert cinema.preview(tmp_path, 238, 1) is None
    assert sorted(asked) == [(1, 120), (121, 238)]
