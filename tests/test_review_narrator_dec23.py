"""The narrator rechecked against a stand-in for ElevenLabs that bills, drops, delays and forgets, and against the sound of
finished takes: chapters that could still be paid for twice, a stray sound at the end of a take, lost word times."""
import time
import wave
from unittest import mock

import numpy as np
import pytest

from longform import voice
from tests.test_review_voice import ITEM, SAID, SR, answer, eleven, episode, tone, write

LINES = [["One two three.", "Four five six."]]
TIMES = {"alignment": {"characters": list(SAID), "character_start_times_seconds": [i * .1 for i in range(len(SAID))]}}


def failed(status):
    return mock.Mock(ok=False, status_code=status, text="no", headers={}, json=lambda: {})


# ---- never paid twice

@pytest.mark.parametrize("status", [408, 520, 524])
def test_any_gateway_that_gave_up_waiting_is_a_lost_answer(tmp_path, monkeypatch, status):
    ep = episode(tmp_path, monkeypatch, LINES)   # it was taken for a refusal, and the next run paid again
    sent = eleven(monkeypatch, [failed(status)], [dict(ITEM, alignments=TIMES)])
    voice.voice_episode(ep)
    assert sent.call_count == 1


@pytest.mark.parametrize("status", [500, 503])
def test_after_a_server_error_nothing_is_sent_again_while_the_history_cannot_be_read(tmp_path, monkeypatch, status):
    ep = episode(tmp_path, monkeypatch, LINES)
    sent = eleven(monkeypatch, [failed(status), answer(SAID)], None)
    with pytest.raises(voice.LostReply, match="History: read"):
        voice.voice_episode(ep)
    assert sent.call_count == 1 and (ep.dir / "audio" / "take-00.raw.lost.json").exists()


def late_history(monkeypatch, looks):
    """The history lists the audio only from the given look on."""
    seen = [0]

    def get(url, headers=None, timeout=None):
        if "/audio" in url:
            return mock.Mock(ok=True, status_code=200, content=b"x" * 5000)
        seen[0] += 1
        items = [dict(ITEM, alignments=TIMES)] if seen[0] >= looks else []
        return mock.Mock(ok=True, status_code=200, json=lambda: {"history": items})
    monkeypatch.setattr(voice.requests, "get", get)


def test_audio_that_reaches_the_history_a_little_late_is_not_paid_for_again(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, LINES)
    sent = eleven(monkeypatch, [failed(500), answer(SAID)])
    late_history(monkeypatch, 3)
    voice.voice_episode(ep)
    assert sent.call_count == 1


def test_a_run_started_again_at_once_waits_for_the_chapter_still_being_read(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, LINES)

    def killed(*a, **k):
        raise KeyboardInterrupt
    eleven(monkeypatch, killed)
    with pytest.raises(KeyboardInterrupt):
        voice.voice_episode(ep)
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID))
    late_history(monkeypatch, 4)
    voice.voice_episode(ep)
    assert sent.call_count == 0


def test_a_history_that_stops_answering_does_not_count_as_read(monkeypatch):
    eleven(monkeypatch, [])
    replies = [mock.Mock(ok=True, json=lambda: {"history": []}), mock.Mock(ok=False, json=lambda: {})]
    monkeypatch.setattr(voice.requests, "get", mock.Mock(side_effect=replies))
    assert voice.eleven_history(SAID, "v", time.time(), waits=(0, 0)) == (None, False)


def test_a_take_is_known_by_its_script_even_when_its_times_spell_the_words_out(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["It cost $5 then."]])
    spelled = "It cost five dollars then."
    al = {"characters": list(spelled), "character_start_times_seconds": [i * .1 for i in range(len(spelled))]}
    body = dict(answer(SAID).json(), alignment=None, normalized_alignment=al)
    sent = eleven(monkeypatch, lambda *a, **k: mock.Mock(ok=True, status_code=200, json=lambda: body))
    voice.voice_episode(ep)
    monkeypatch.setattr(voice, "MAX_PAUSE", voice.MAX_PAUSE + .1)   # cut again
    assert voice.kept_take(ep.dir / "audio", "take-00", ["It cost $5 then."], "another key", "v")
    assert not voice.kept_take(ep.dir / "audio", "take-00", ["It cost $6 then."], "another key", "v")
    assert sent.call_count == 1


def test_edges_own_pace_does_not_change_an_elevenlabs_take(monkeypatch):
    monkeypatch.setattr(voice, "TTS_PROVIDER", "elevenlabs")
    before = voice._voice_settings("v")
    monkeypatch.setattr(voice, "RATE", "+5%")
    assert voice._voice_settings("v") == before
    monkeypatch.setattr(voice, "TTS_PROVIDER", "edge")
    edge = voice._voice_settings("v")
    monkeypatch.setattr(voice, "RATE", "+15%")
    assert voice._voice_settings("v") != edge


# ---- the sound

def samples(path):
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), np.int16)


def test_a_stray_sound_the_take_stops_in_is_silenced(tmp_path):
    quiet = np.zeros(int(.4 * SR), np.int16)
    write(tmp_path / "in.wav", tone(1), quiet, tone(.03))   # the first moment of a word that never came: a tick
    x = samples(_tighten(tmp_path, "in")[0])
    assert np.abs(x[int(1.1 * SR):]).max() == 0 and np.abs(x[:SR]).max() > 7000
    assert abs(len(x) / SR - 1.43) < .01   # the pause at the end keeps its length


def test_a_last_word_that_runs_to_the_end_of_the_take_is_kept(tmp_path):
    for name, last, gap in (("word", .25, .4), ("closure", .05, .08)):
        write(tmp_path / f"{name}.wav", tone(1), np.zeros(int(gap * SR), np.int16), tone(last))
        x = samples(_tighten(tmp_path, name)[0])
        assert np.abs(x[-int(.02 * SR):]).max() > 7000


def _tighten(folder, name):
    src = folder / f"{name}.wav"
    take = folder / f"{name}.src"
    src.rename(take)
    return voice.tighten(take, [("Done.", 0.0)])


def test_beats_after_the_last_word_time_share_the_rest_of_the_take():
    beats = ["One two.", "Three four.", "Five six.", "Seven eight."]
    words = [("One", 0.0), ("two.", .5), ("Three", 1.0), ("four.", 1.5)]   # the service sent no more
    starts = voice._beat_starts(beats, words, 4.0)
    assert starts[:2] == [0.0, 1.0]
    assert 1.7 < starts[2] < 2.3 and 2.7 < starts[3] < 3.3
