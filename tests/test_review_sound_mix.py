"""Faults found by measuring real mixes: silent stretches in the music, tracks at very different levels, cues and
effects that didn't match the picture, and captions that split figures."""
import subprocess
from pathlib import Path

import numpy as np
import pytest

SR = 48000


@pytest.fixture(scope="module", autouse=True)
def lib():
    global render, segments, sound, MUSIC, MUSIC_MOODS, SFX_DIRS
    from longform import render, segments, sound
    from longform.config import MUSIC, MUSIC_MOODS, SFX_DIRS


class FakeEpisode:
    def __init__(self, folder, chapters, timeline, **script):
        self.slug, self.dir = "review-mix", folder
        self.files = {"script.json": {"chapters": chapters, **script}, "timeline.json": timeline}

    def load(self, name):
        return self.files[name]

    def has(self, name):
        return name in self.files

    def path(self, *parts):
        p = self.dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def beats(self):
        return [(ci, bi, b) for ci, ch in enumerate(self.files["script.json"]["chapters"]) for bi, b in enumerate(ch["beats"])]


def read(f):
    return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                                        capture_output=True, check=True).stdout, "<f4")


def level(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x, dtype=np.float64))) + 1e-9)


def tone(f, volume, before=2.0, seconds=6.0, after=3.0, hz=440):
    f.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine={hz}:r=44100:d={seconds}", "-af",
                    f"volume={volume}dB,adelay={int(before * 1000)}:all=1,apad=pad_dur={after}", "-ac", "2", str(f)], check=True)
    return f


def chapters_of(moods, seconds):
    chs = [{"title": f"c{i}", "beats": [{"id": f"b{i}"}], **({"music_mood": m} if m is not None else {})} for i, m in enumerate(moods)]
    return chs, [{"id": f"b{i}", "chapter": i, "start": i * seconds, "seconds": seconds, "spoken": 0} for i in range(len(moods))]


# ---------------------------------------------------------------- music

def test_tracks_are_brought_to_one_level_without_the_silence_at_their_ends(tmp_path):
    loud, soft = tone(tmp_path / "loud.mp3", 0), tone(tmp_path / "soft.mp3", -24)
    for f in (loud, soft):
        a, b, _ = sound.track_span(f)
        assert a == pytest.approx(2.0, abs=.15) and b == pytest.approx(8.0, abs=.15)
    assert sound.track_span(soft)[2] - sound.track_span(loud)[2] == pytest.approx(24, abs=.5)
    (tmp_path / "bad.mp3").write_text("not a track")
    assert sound.track_span(tmp_path / "bad.mp3") == (0.0, 0.0, 0.0)


def test_the_music_has_no_hole_at_its_start_its_loops_or_a_change_of_track(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "MUSIC", tmp_path / "music")
    tone(tmp_path / "music" / "tense" / "a.mp3", 0)
    tone(tmp_path / "music" / "somber" / "b.mp3", -24, hz=330)
    chs, tl = chapters_of(["tense", "somber"], 15.0)
    tl.append({"id": "x", "chapter": 1, "start": 30.0, "seconds": 5.0, "spoken": 0})
    chs.insert(0, {"beats": []})   # (a chapter with no beats takes no time, and starts no track)
    for t in tl:
        t["chapter"] += 1
    ep = FakeEpisode(tmp_path, chs, tl)
    assert [(a, b, m) for a, b, m in render.music_acts(ep)] == [(0.0, 15.0, "tense"), (15.0, 35.0, "somber")]
    out, _ = render.music_bed(ep, 35.0)
    x = read(out)
    assert len(x) / SR == pytest.approx(35.0, abs=.01)
    db = np.array([level(x[k:k + SR]) for k in range(0, len(x) - SR + 1, SR // 2)])
    assert db.min() > db.max() - 9   # both tracks at one level, from the first second to the last (the mix fades the end)


def test_a_track_must_cover_its_fade_into_the_next_too(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "MUSIC", tmp_path / "music")
    for name, seconds in (("just", 101.0), ("enough", 110.0)):
        tone(tmp_path / "music" / "tense" / f"{name}.mp3", 0, seconds=seconds)
    tone(tmp_path / "music" / "epic" / "e.mp3", 0)
    chs, tl = chapters_of(["tense", "epic"], 100.0)
    for slug in ("a", "b", "c", "d"):
        ep = FakeEpisode(tmp_path, [{"beats": []}] + chs, [dict(t, chapter=t["chapter"] + 1) for t in tl])
        ep.slug = slug
        assert render.music_plan(ep)[0][2].stem == "enough"


def test_a_track_starts_where_its_music_does_not_in_a_long_quiet_opening(tmp_path):
    f = tmp_path / "slow.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=440:r=44100:d=90", "-af",
                    "volume='if(lt(t,50),0.1,1)':eval=frame", str(f)], check=True)
    a, b, _ = sound.track_span(f)
    assert 44 < a <= 50 and b == pytest.approx(90, abs=.2)
    for t in sorted(MUSIC.rglob("*.mp3")):   # and in the library: never 5 s or more of near silence first
        a, _, gain = sound.track_span(t)
        x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a), "-t", "20", "-i", str(t), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                                         capture_output=True, check=True).stdout, "<f4")
        assert level(x) + gain > -33, t.name


def test_an_odd_mood_still_plays_a_track():
    for mood, want in (("Tense", "tense"), (" epic ", "epic"), ("", "documentary"), (None, "documentary"), (["x"], "documentary")):
        chs, tl = chapters_of([None, mood], 20.0)
        plan = render.music_plan(FakeEpisode(Path("."), chs, tl, music_mood=None))
        assert [p[2].parent.name for p in plan] == [want]


def test_every_track_is_listed_with_its_own_credit():
    import json
    rows = json.loads((MUSIC / "tracks.json").read_text())
    assert sorted(r["file"] for r in rows) == sorted(p.relative_to(MUSIC).as_posix() for p in MUSIC.rglob("*.mp3"))
    for r in rows:
        assert r["folder"] == r["file"].split("/")[0] and r["folder"] in MUSIC_MOODS
        credit = (MUSIC / r["file"]).with_suffix(".txt").read_text()
        assert f'"{r["title"]}" by Kevin MacLeod' in credit and "licenses/by/4.0" in credit


# ---------------------------------------------------------------- the mix

def _mix(tmp_path, monkeypatch, cues):
    """The real mix of a tone as music under a silent narrator, 4 s a beat. Returns the music's level in it, twice a second."""
    bed = tmp_path / "bed.wav"
    total = 4.0 * len(cues)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=1000:r=48000:d={total}", "-ac", "2", str(bed)], check=True)
    voice = tmp_path / "voice.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", str(total), str(voice)], check=True)
    chs = [{"beats": [{"id": f"b{k}", "edit": {"music": c} if c else None} for k, c in enumerate(cues)]}]
    ep = FakeEpisode(tmp_path, chs, [{"id": f"b{k}", "chapter": 0, "start": 4.0 * k, "seconds": 4.0, "spoken": 0} for k in range(len(cues))])
    monkeypatch.setattr(render, "music_bed", lambda e, t: (bed, []))
    monkeypatch.setattr(render, "music_plan", lambda e: [])
    monkeypatch.setattr(render.cinema, "covered", lambda e: [])
    monkeypatch.setattr(render.cinema, "sound_events", lambda e: [])
    monkeypatch.setattr(render.segments, "sound_events", lambda e, gone=(): [])
    real = render.ff
    # the loudness stage evens out what is measured here: left out
    monkeypatch.setattr(render, "ff", lambda *a: real(*[x.split(",loudnorm")[0] if isinstance(x, str) else x for x in a]))
    out, _ = render.mix(ep, voice, total)
    return [level(read(out)[int(k * SR / 4):int((k + 1) * SR / 4)]) for k in range(int(total * 4))]


def test_the_music_stays_out_across_two_drops_in_a_row(tmp_path, monkeypatch):
    db = _mix(tmp_path, monkeypatch, [None, "drop", "drop", None, None])
    playing, seam = db[13], max(db[30:34])   # 3.25 s; 7.5 - 8.5 s, either side of the cut between the two dropped beats
    assert seam < playing - 15


def test_the_music_is_heard_under_the_voice_and_never_near_it(tmp_path, monkeypatch):
    """A quiet passage (14 dB down) and a loud one, under a narrator with pauses: both well below the voice, not lost, and
    about as loud as each other (they were 50 and 64 dB below this voice)."""
    total = 60
    t = np.arange(total * SR) / SR
    music = np.sin(2 * np.pi * 1000 * t) * np.where(t < 30, .028, .141)
    voice = np.sin(2 * np.pi * 300 * t) * .2 * (t % 5 < 4)
    for name, x in (("bed", music), ("voice", voice)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-ar", "48000", "-ac", "2" if name == "bed" else "1",
                        str(tmp_path / f"{name}.wav")], input=x.astype("<f4").tobytes(), check=True)
    ep = FakeEpisode(tmp_path, [{"beats": [{"id": "b0"}]}], [{"id": "b0", "chapter": 0, "start": 0.0, "seconds": float(total), "spoken": 0}])
    monkeypatch.setattr(render, "music_bed", lambda e, t: (tmp_path / "bed.wav", []))
    monkeypatch.setattr(render, "music_plan", lambda e: [])
    monkeypatch.setattr(render.cinema, "covered", lambda e: [])
    monkeypatch.setattr(render.cinema, "sound_events", lambda e: [])
    monkeypatch.setattr(render.segments, "sound_events", lambda e, gone=(): [])
    out, _ = render.mix(ep, tmp_path / "voice.wav", total)
    x = read(out)

    def under(a):   # one second of speech: how far the music's note is below the voice's
        f = np.abs(np.fft.rfft(x[int(a * SR):int(a * SR) + SR] * np.hanning(SR)))
        return 20 * np.log10(f[298:303].max() / f[998:1003].max())
    quiet, loud = [under(a) for a in (11.5, 16.5, 21.5)], [under(a) for a in (41.5, 46.5, 51.5)]
    assert 20 < min(quiet + loud) and max(quiet + loud) < 36 and abs(quiet[0] - loud[0]) < 5, (quiet, loud)


# ---------------------------------------------------------------- effects

def test_an_effect_under_a_3d_shot_does_not_silence_the_one_after_it(monkeypatch):
    data = {"beats": [{"start": 0.0, "end": 9.0, "items": [{"type": "stamp", "at": 4.8}, {"type": "photo", "at": 5.3}]}]}
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"kind": "board", "start": 0.0, "beats": []}])
    monkeypatch.setattr(segments, "board_data", lambda *a: (data, {}))
    assert segments.sound_events(None) == [(4.98, "stamp")]   # (as it hits the paper)
    assert segments.sound_events(None, [(0.0, 5.0)]) == [(5.3, "pin")]


def test_a_whoosh_only_where_the_camera_whips(monkeypatch):
    note = lambda at: {"type": "photo", "at": at}
    data = {"beats": [{"start": 0.0, "end": 14.0, "whip": True, "items": [note(1.0)]},
                      {"start": 14.0, "end": 20.0, "whip": True, "items": [note(15.4)]}]}
    monkeypatch.setattr(segments, "board_data", lambda *a: (data, {}))
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"kind": "board", "start": 0.0, "beats": []}])
    # none into a board's first beat (it is a cut), and the next lands on the camera's move, just before its first photo
    assert [t for t, k in segments.sound_events(None) if k == "whoosh"] == [pytest.approx(15.4 - .6 - .15)]
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"kind": "footage", "start": 0.0, "beats": []}])
    assert not [k for _, k in segments.sound_events(None) if k == "whoosh"]


def test_a_till_only_for_money(monkeypatch):
    props = {"shots": [{"set": "office", "start": 0}], "enter": False,
             "paper": [{"type": "tag", "value": 900, "text": "stores closed", "at": 1.0},
                       {"type": "tag", "value": 900, "prefix": "$", "text": "a share", "at": 6.0}]}
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"kind": "scene", "start": 0.0, "beats": []}])
    monkeypatch.setattr(segments, "scene_props", lambda *a: props)
    assert segments.sound_events(None) == [(1.0, "slap"), (6.0, "cash")]


def _graphic(monkeypatch, **beat):
    b = {"start": 0.0, "end": 20.0, "punches": [], **beat}
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"kind": "diagram", "start": 0.0, "beats": []}])
    monkeypatch.setattr(segments, "diagram_data", lambda *a: {"beats": [b]})
    return segments.sound_events(None)


def test_effects_land_when_the_thing_does(monkeypatch):
    total = {"at": 5.0, "amount": "$100", "label": "TOTAL"}
    assert _graphic(monkeypatch, kind="split", total=total) == [(5.0, "cash")]   # printed whole
    assert _graphic(monkeypatch, kind="document", total=total) == [(5.9, "cash")]   # counted up
    assert _graphic(monkeypatch, kind="document", stamp={"at": 7.0, "text": "VOID"}) == [(7.18, "stamp")]
    # the second card's slap is too soon after the first: no pen scratch in its place
    points = [{"side": "left", "text": "a", "at": 1.0}]
    assert _graphic(monkeypatch, kind="versus", points=points, notes=[{"at": .1}]) == [(.1, "slap")]


def test_media_graphics_are_heard_and_a_news_line_is_not_typed(monkeypatch):
    for kind, key in (("thread", "messages"), ("desktop", "windows"), ("comic", "panels"), ("broadcast", "lines")):
        # (the first was up in the beat before)
        assert _graphic(monkeypatch, kind=kind, **{key: [{"at": -5.0}, {"at": 1.0}, {"at": 5.0}]}) == [(1.0, "click"), (5.0, "click")]
    assert _graphic(monkeypatch, kind="document", lines=[{"at": 1.0}]) == [(1.0, "typewriter")]


def test_every_effect_the_code_plays_has_recordings_and_a_level():
    import re
    from longform import variety
    src = Path(segments.__file__).read_text()
    body = src[src.index("def sound_events"):src.index("FADE_IN, FADE_OUT")]
    used = set(segments.SCENE_SFX.values()) | set(segments.BOARD_SFX.values()) | {k for k in sound.LEVEL if re.search(f'"{k}"', body)}
    assert used <= set(sound.LEVEL) == set(segments.KIND_GAP) == set(segments.PRIORITY) == set(variety.sfx_palette("x")["gain"])


def test_public_and_private_recordings_are_both_played_and_a_missing_one_is_named(tmp_path, monkeypatch, capsys):
    import shutil
    from longform import config
    public = SFX_DIRS[0]
    assert {p.name for p in public.iterdir() if p.is_dir()} == {"click", "flash"}   # only what may be shared publicly
    shutil.copytree(public / "click", tmp_path / "click")
    shutil.copytree(public / "click", tmp_path / "stamp")
    monkeypatch.setattr(config, "SFX_DIRS", (public, tmp_path))
    got = sound._recorded()
    assert (len(got["click"]), len(got["stamp"]), len(got["flash"])) == (6, 3, 2)
    said = capsys.readouterr().out
    assert "whoosh" in said and "stamp" not in said


# ---------------------------------------------------------------- captions

def test_captions_never_split_a_figure_or_end_a_sentence_at_a_title():
    for text, whole in (("The company that nobody had heard of was now worth about $4.5 billion and it kept on growing", "$4.5 billion"),
                        ("By the end of that year the city had already run up forty one point three billion dollars of debt", "forty one point three billion dollars"),
                        ("The whole deal was signed in one night for a price of one hundred and ten million dollars in cash", "one hundred and ten million dollars"),
                        ("Mr. Smith left. He owed J. P. Morgan a lot.", "Mr. Smith left."), ("It was sold to Smith Co. in 1995. Nobody asked.", "Smith Co. in 1995."),
                        ("The lawyer walked into a small and crowded federal courtroom in Little Rock, and he entered a plea", "Little Rock"),
                        ("It turned out later that the old plant had made about a hundred and eight million dollars", "a hundred and eight million")):
        lines = render._chunks(text)
        assert " ".join(lines) == text and any(whole in x for x in lines), lines
        assert max(len(x.split()) for x in lines) <= 14
    assert render._chunks("Did he? No. He ran.") == ["Did he?", "No.", "He ran."]
    assert render._chunks("") == []


def test_captions_stay_in_order_inside_a_beat_too_short_for_them(tmp_path):
    say = "No. Not one. Gone. All of it. Over."
    ep = FakeEpisode(tmp_path, [{"beats": [{"id": "a", "say": say}]}],
                     [{"id": "a", "chapter": 0, "start": 10.0, "seconds": 1.0, "spoken": 1.0}])
    ep.files["audio/timing.json"] = {"a": {"seconds": 1.0, "words": [[w, .9] for w in say.split()]}}
    times = [ln.split(" --> ") for ln in render.captions(ep, ep.load("timeline.json")).read_text().splitlines() if "-->" in ln]
    assert len(times) == 5 and all(a < b for a, b in times) and all(p[1] <= q[0] for p, q in zip(times, times[1:]))
    assert times[0][0] >= "00:00:10,000" and times[-1][1] == "00:00:11,000"
