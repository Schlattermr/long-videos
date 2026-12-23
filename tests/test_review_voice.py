"""Faults found reviewing the narrator: cuts at the wrong word, stale takes, paying twice, the narration check."""
import base64
import os
import subprocess
import sys
import wave
from unittest import mock

import numpy as np
import pytest

from longform import config, delivery, variety, voice, voice_check
from longform.episode import Episode

SR = 48000


def tone(seconds):
    return (8000 * np.sin(2 * np.pi * 220 * np.arange(int(SR * seconds)) / SR)).astype(np.int16)


def write(path, *parts):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR); f.writeframes(np.concatenate(parts).tobytes())


def episode(tmp_path, monkeypatch, chapters, **script):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("e")
    ep.save("script.json", {"chapters": [{"title": "t", "beats": [{"say": s} for s in ch]} for ch in chapters]} | script)
    return ep


# ---- cutting

def test_a_beat_opening_with_a_figure_starts_on_the_figure():
    # Edge times "$1.4 billion" and "in 1999" as one word each: the beat was cut at "went" and the figure was left on the beat before
    said = [("It", 0.0, .1), ("was", .2, .2), ("in 1999", .5, .8), ("$1.4 billion", 2.0, 1.0), ("went", 3.2, .2), ("well", 3.5, .2), ("known", 3.8, .2)]
    words = [x for w, t, d in said for x in voice._split_boundary(w, t, d)]
    assert [w for w, _ in words] == ["It", "was", "in", "1999", "$1.4", "billion", "went", "well", "known"]
    assert voice._beat_starts(["It was in 1999.", "$1.4 billion went.", "Well-known."], words) == [0.0, 2.0, 3.5]


def test_the_look_back_for_an_onset_stops_at_the_word_before(tmp_path):
    # "... it" (1.0 s) runs straight into the next beat (1.2 s): the pause before "it" is not the next beat's
    write(tmp_path / "a.wav", tone(.8), np.zeros(int(.2 * SR), np.int16), tone(1.0))
    for t in (1.0, .97):   # (a time a moment early, inside the pause, too)
        assert voice._onsets(tmp_path / "a.wav", [0.0, 1.2], words=[("sold", 0.0), ("it", t), ("Then", 1.2)]) == [0.0, 1.2]


# ---- kept takes

def test_a_take_with_another_number_is_not_reused():
    assert voice._said("It cost $1.5 a share.") != voice._said("It cost 15% a share.")
    assert voice._said("[pause] It cost $1,500, well-known.") == voice._said("it cost $1500 well known")


# ---- paying

MP3 = b"x" * 5000


def cut(mp3, words, pause):
    wav = mp3.with_suffix(".wav")
    write(wav, tone(4))
    return wav, words


def eleven(monkeypatch, post, history=None):
    """ElevenLabs faked: post(...) per request; history: its items, or None for a key that may not read it."""
    for k, v in (("TTS_PROVIDER", "elevenlabs"), ("ELEVENLABS_VOICE_ID", "v"), ("DELIVERY_TAGS", False)):
        monkeypatch.setattr(voice, k, v)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.delenv("VOICE_NO_NEW", raising=False)
    monkeypatch.setattr(voice.time, "sleep", lambda s: None)
    monkeypatch.setattr(voice, "eleven_remaining", lambda: None)
    monkeypatch.setattr(voice, "tighten", cut)
    monkeypatch.setattr(voice, "speak", mock.Mock(side_effect=AssertionError("voiced beat by beat")))
    sent = mock.Mock(side_effect=post)

    def get(url, headers=None, timeout=None):
        if "/audio" in url:
            return mock.Mock(ok=True, status_code=200, content=MP3)
        return mock.Mock(ok=history is not None, status_code=200, json=lambda: {} if history is None else {"history": history})
    monkeypatch.setattr(voice.requests, "post", sent)
    monkeypatch.setattr(voice.requests, "get", get)
    return sent


def answer(text, times=True):
    n = [i for i, c in enumerate(text)]
    al = {"characters": list(text), "character_start_times_seconds": [i * .1 for i in n]} if times else None
    return mock.Mock(ok=True, status_code=200, json=lambda: {"audio_base64": base64.b64encode(MP3).decode(), "alignment": al})


def lose(*a, **k):
    raise voice.requests.ReadTimeout("read timed out")


SAID = "One two three. Four five six."
ITEM = {"history_item_id": "h", "text": SAID, "voice_id": "v", "model_id": voice.ELEVENLABS_MODEL}


@pytest.mark.parametrize("lost", [lose, lambda *a, **k: mock.Mock(ok=False, status_code=504, text="", json=lambda: {}),
                                  lambda *a, **k: mock.Mock(ok=True, status_code=200, json=lambda: {}),
                                  mock.Mock(side_effect=voice.requests.ConnectionError("Connection aborted."))])
def test_a_lost_answer_is_fetched_from_the_history_never_sent_again(tmp_path, monkeypatch, lost):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    times = {"alignment": {"characters": list(SAID), "character_start_times_seconds": [i * .1 for i in range(len(SAID))]}}
    sent = eleven(monkeypatch, lost, [dict(ITEM, text="Something else."), dict(ITEM, alignments=times)])
    timing = voice.voice_episode(ep)
    assert sent.call_count == 1 and [w for w, _ in timing["c00b001"]["words"]] == ["Four", "five", "six."]


def test_a_lost_answer_nobody_can_find_stops_and_is_looked_for_first_next_time(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    sent = eleven(monkeypatch, lose, None)
    with pytest.raises(voice.LostReply):
        voice.voice_episode(ep)
    with pytest.raises(voice.TTSFatal, match="History: read"):   # still can't tell: still not sent
        voice.voice_episode(ep)
    assert sent.call_count == 1
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID), [])   # the history can be read and hasn't got it: never made
    voice.voice_episode(ep)
    assert sent.call_count == 1


def test_a_request_that_never_left_is_tried_again(monkeypatch):
    replies = [voice.requests.ConnectionError("NewConnectionError: Failed to establish a new connection"), answer("Hello.")]
    sent = eleven(monkeypatch, replies)
    assert voice.eleven_speech("Hello.", "v")[1] == [("Hello.", 0.0)] and sent.call_count == 2


def test_audio_without_word_times_is_kept_and_timed_by_ear(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID, times=False))
    monkeypatch.setattr(voice_check, "word_times", mock.Mock(side_effect=RuntimeError("Whisper is down")))
    with pytest.raises(voice.TTSFatal, match="paid for and kept"):
        voice.voice_episode(ep)
    monkeypatch.setenv("VOICE_NO_NEW", "1")   # a later run only times it
    heard = [("One", .1), ("two", .5), ("3", 1.0), ("four,", 2.0), ("five", 2.4), ("six", 2.8)]
    monkeypatch.setattr(voice_check, "word_times", lambda p: heard)
    timing = voice.voice_episode(ep)
    assert sent.call_count == 1 and [w for w, _ in timing["c00b001"]["words"]] == ["Four", "five", "six."]
    take = voice.kept_take(ep.dir / "audio", "take-00", ["One two three.", "Four five six."], voice="v")
    assert take[2][0] == "three." and .5 < take[2][1] < 2.0   # heard as a figure: placed between its neighbours


def test_elevenlabs_is_never_voiced_beat_by_beat(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three."], ["Four five six."]])

    def post(url, json=None, **k):
        if json["text"].startswith("Four"):
            return mock.Mock(ok=False, status_code=503, text="down", headers={}, json=lambda: {})
        return answer(json["text"])
    monkeypatch.setenv("CHAPTER_WORKERS", "1")
    sent = eleven(monkeypatch, post)
    with pytest.raises(voice.TTSFatal):
        voice.voice_episode(ep)
    sent = eleven(monkeypatch, lambda url, json=None, **k: answer(json["text"]), [])   # the history can be read, and has no such audio
    voice.voice_episode(ep)
    assert [c.kwargs["json"]["text"] for c in sent.call_args_list] == ["Four five six."]   # only the one not made


# ---- delivery

def test_the_beat_by_beat_fallback_keeps_the_chapters_delivery(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three."]], delivery="urgent")
    monkeypatch.setattr(voice, "TTS_PROVIDER", "edge")
    monkeypatch.setattr(voice, "voice_chapter", mock.Mock(side_effect=RuntimeError("down")))
    speak = mock.Mock(side_effect=lambda text, wav, **kw: write(wav, tone(1)))
    monkeypatch.setattr(voice, "speak", speak)
    voice.voice_episode(ep)
    rate, pitch, _ = variety.rate_of(ep.load("script.json"), 0)
    assert speak.call_args.kwargs["rate"] == voice.edge_rate(rate)
    assert speak.call_args.kwargs["pitch"] == voice.edge_pitch(pitch)


def test_deliveries_follow_the_configured_pace(monkeypatch):
    s = {"delivery": "steady", "chapters": [{}]}
    monkeypatch.setattr(config, "RATE", "+15%")
    assert variety.rate_of(s)[0] == 15 and variety.speed_factor(15) == 1
    monkeypatch.setattr(config, "RATE", "+20%")
    assert variety.rate_of(s)[0] == 20 and variety.speed_factor(20) == 1


@pytest.mark.parametrize("line,last", [
    ("He left. He went to the U.S. in the end.", "He went to the U.S. in the end."),
    ("It was over. Dr. Pepper won.", "Dr. Pepper won."),
    ('He said "no." Then he left.', "Then he left."),
    ("They said no. Nobody came.", "Nobody came."),
    ("Done.", "Done."),
])
def test_the_closing_pause_never_lands_inside_a_sentence(line, last):
    out = delivery.closing(line)
    assert out.endswith(f"{delivery.CLOSING_TAGS} {last}")
    assert delivery.strip(out) == line


# ---- the narration check

def test_figures_and_curly_quotes_are_not_misheard_lines():
    beats = [("a", "It didn’t matter that they weren’t ready, because he’d already sold."),
             ("b", "Ninety million dollars in the nineteen nineties, then two dollars and fifty cents a share.")]
    heard = "It didn't matter that they weren't ready, because he'd already sold. $90 million in the 1990s, then $2.50 a share."
    assert [s["coverage"] for s in voice_check._score(beats, heard)] == [1.0, 1.0]


def checked(tmp_path, monkeypatch, heard):
    ep = episode(tmp_path, monkeypatch, [["The quick brown fox jumps over lazy dogs."]])
    ep.save("audio/timing.json", {"c00b000": {"text": "The quick brown fox jumps over lazy dogs.", "seconds": 1, "take": "old"}})
    write(ep.path("audio", "c00b000.wav"), tone(1))
    ep.path("audio", "take-00.raw.mp3").write_bytes(b"raw")
    monkeypatch.delenv("VOICE_NO_NEW", raising=False)
    monkeypatch.setattr(voice_check, "available", lambda: True)
    monkeypatch.setattr(voice_check, "transcribe", heard)
    return ep


def test_a_failed_check_is_not_skipped_by_the_next_run(tmp_path, monkeypatch):
    ep = checked(tmp_path, monkeypatch, lambda p: "something else entirely was said here today")
    for _ in range(2):
        with pytest.raises(RuntimeError, match="doesn't match"):
            voice_check.check(ep, revoice=False)


def test_a_check_is_for_the_narration_it_heard(tmp_path, monkeypatch):
    hear = mock.Mock(return_value="The quick brown fox jumps over lazy dogs.")
    ep = checked(tmp_path, monkeypatch, hear)
    voice_check.check(ep)
    voice_check.check(ep)
    assert hear.call_count == 1
    ep.save("audio/timing.json", {"c00b000": {"text": "x", "seconds": 2, "take": "new"}})
    voice_check.check(ep)
    assert hear.call_count == 2


def test_a_failed_revoice_keeps_the_first_take(tmp_path, monkeypatch):
    ep = checked(tmp_path, monkeypatch, lambda p: "The quick brown and then nothing")
    before = ep.path("audio", "c00b000.wav").read_bytes()
    monkeypatch.setattr(voice, "voice_episode", mock.Mock(side_effect=RuntimeError("service down")))
    report = voice_check.check(ep, revoice=True)
    assert report["revoiced"] == [] and report["chapters"][0]["problems"]
    assert ep.path("audio", "c00b000.wav").read_bytes() == before
    assert ep.path("audio", "take-00.raw.mp3").read_bytes() == b"raw"
    assert ep.load("audio/timing.json")["c00b000"]["take"] == "old"


def test_an_empty_transcript_is_the_transcribers_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    (tmp_path / "a.mp3").write_bytes(b"x")
    reply = mock.Mock(ok=True, json=lambda: {"success": True, "result": {"text": ""}})
    with mock.patch("requests.post", return_value=reply), pytest.raises(RuntimeError, match="no words"):
        voice_check.transcribe(tmp_path / "a.mp3")


# ---- settings

def test_blank_settings_count_as_unset(tmp_path, monkeypatch):
    # an unset repository variable reaches the run as an empty string
    env = os.environ | {"ELEVENLABS_API_URL": "", "CF_WHISPER_MODEL": "", "END_TEMPO": "", "ELEVENLABS_CREDITS_PER_CHAR": ""}
    out = subprocess.run([sys.executable, "-c", "from longform import voice, voice_check; print(voice.ELEVEN_API, voice_check.MODEL)"],
                         env=env, cwd=config.ROOT, capture_output=True, text=True, check=True).stdout
    assert out.split() == ["https://api.elevenlabs.io", "@cf/openai/whisper-large-v3-turbo"]
    ep = episode(tmp_path, monkeypatch, [["One two three."]])
    monkeypatch.setenv("CHAPTER_WORKERS", "")
    monkeypatch.setattr(voice, "TTS_PROVIDER", "edge")
    monkeypatch.setattr(voice, "speak", mock.Mock(side_effect=AssertionError("voiced for real")))
    monkeypatch.setattr(voice, "voice_chapter", lambda texts, wavs, *a, **kw: [(write(w, tone(1)), (1.0, []))[1] for w in wavs])
    assert voice.voice_episode(ep)["c00b000"]["seconds"] == 1.0
