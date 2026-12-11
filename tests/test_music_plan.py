import subprocess

import pytest

# longform.config reads its settings when first imported, and test_voice_elevenlabs sets them first,
# so these modules are imported by a fixture (after every test file is collected), not at the top.


@pytest.fixture(scope="module", autouse=True)
def lib():
    global render, MUSIC, MUSIC_MOODS
    from longform import render
    from longform.config import MUSIC, MUSIC_MOODS


class FakeEpisode:
    """Just the two things music_acts / music_plan ask of an Episode."""

    def __init__(self, moods, seconds=120, **script):
        self.slug = "fake-episode"
        self._script = {"chapters": [{"title": f"c{i}", **({"music_mood": m} if m else {})}
                                     for i, m in enumerate(moods)], **script}
        self._timeline = [{"chapter": i, "start": i * seconds, "seconds": seconds} for i in range(len(moods))]

    def load(self, name):
        return self._script if name == "script.json" else self._timeline


def test_every_mood_has_tracks_with_credits():
    for mood in MUSIC_MOODS:
        mp3s = sorted((MUSIC / mood).glob("*.mp3"))
        assert len(mp3s) >= 5, mood
        for t in mp3s:
            assert t.with_suffix(".txt").read_text().strip(), f"no credit line for {t}"


def test_same_mood_chapters_share_an_act_until_it_gets_too_long():
    # cold open + 4 documentary chapters of 120 s: the cold open runs into chapter 1 (0-240), and
    # an act stops growing once it would pass 300 s
    acts = render.music_acts(FakeEpisode([None] * 5))
    assert acts == [(0.0, 240.0, "documentary"), (240.0, 480.0, "documentary"), (480.0, 600.0, "documentary")]


def test_mood_change_starts_a_new_act_and_unknown_moods_fall_back():
    acts = render.music_acts(FakeEpisode([None, "documentary", "tense", "tense", "nonsense"], seconds=60))
    assert acts == [(0.0, 120.0, "documentary"), (120.0, 240.0, "tense"), (240.0, 300.0, "documentary")]


def test_tracks_cover_their_act_and_dont_repeat_back_to_back():
    ep = FakeEpisode([None, "somber", "epic", "somber", "wonder", "tense"], seconds=80)
    plan = render.music_plan(ep)
    assert len(plan) == 5
    for (a, b, track), nxt in zip(plan, plan[1:] + [None]):
        assert track.exists() and track.parent.name in MUSIC_MOODS
        assert render._seconds(track) >= b - a, f"{track.name} would loop"
        if nxt:
            assert nxt[2] != track
    assert plan[0][0] == 0.0 and plan[-1][1] == 480.0


def test_the_script_can_name_the_first_track():
    ep = FakeEpisode([None, "somber", "epic"], music_track="disquiet", music_mood="somber")
    assert render.music_plan(ep)[0][2].stem == "Disquiet"


def test_the_plan_is_the_same_every_time():
    ep = FakeEpisode([None, "somber", "epic", "wonder", "tense"])
    assert render.music_plan(ep) == render.music_plan(ep)


def test_music_bed_renders(tmp_path, monkeypatch):
    ep = FakeEpisode([None, "somber", "epic"], seconds=20)
    ep.path = lambda *parts: tmp_path / parts[-1]
    out, credits = render.music_bed(ep, 60.0)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                       capture_output=True, text=True)
    assert float(r.stdout) == pytest.approx(60.0, abs=0.5)
    assert len(credits) == 2 and all("Kevin MacLeod" in c for c in credits)
