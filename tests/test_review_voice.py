"""Faults found reviewing the narrator: cuts at the wrong word, stale takes, paying twice, the narration check."""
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

def test_a_lost_reply_is_asked_for_once_more_only(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    post = mock.Mock(side_effect=voice.requests.ReadTimeout("read timed out"))
    with mock.patch.object(voice.requests, "post", post), mock.patch.object(voice.time, "sleep"), pytest.raises(voice.TTSFatal):
        voice.eleven_speech("Hello.", "v")
    assert post.call_count == 2


def test_a_chapter_paid_for_beat_by_beat_is_not_paid_for_again(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    monkeypatch.setattr(voice, "TTS_PROVIDER", "elevenlabs")
    monkeypatch.setattr(voice, "ELEVENLABS_VOICE_ID", "v")
    monkeypatch.setattr(voice, "DELIVERY_TAGS", False)
    monkeypatch.setattr(voice, "eleven_remaining", lambda: None)
    chapter = mock.Mock(side_effect=RuntimeError("no word times"))
    speak = mock.Mock(side_effect=lambda text, wav, **kw: write(wav, tone(1)))
    monkeypatch.setattr(voice, "voice_chapter", chapter)
    monkeypatch.setattr(voice, "speak", speak)
    voice.voice_episode(ep)
    voice.voice_episode(ep)
    assert (chapter.call_count, speak.call_count) == (1, 2)
    monkeypatch.setattr(voice, "ELEVENLABS_SPEED", 1.1)   # but a changed setting is voiced again
    voice.voice_episode(ep)
    assert speak.call_count == 4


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
