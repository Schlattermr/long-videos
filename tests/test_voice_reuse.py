"""Redoing an episode from its saved takes never pays ElevenLabs again: the audio tags are written afresh on a
reuse run, so a take's key differs, but a take that says the chapter's very words, in the same voice, is kept."""
import json

import pytest

from longform import voice


def _save(folder, words, settings=True, key="old"):
    (folder / "take-00.raw.mp3").write_bytes(b"x" * 2000)
    meta = {"key": key, "words": words}
    if settings:
        meta["voice"] = voice._voice_settings("v")
    (folder / "take-00.raw.json").write_text(json.dumps(meta))


WORDS = [["[warmly]", 0.0], ["Delta", 0.1], ["bought", 0.4], ["a", 0.6], ["refinery.", 0.7], ["[pause]", 1.0], ["Why?", 1.2]]


def test_same_words_new_tags_keeps_the_take(tmp_path):
    _save(tmp_path, WORDS)
    assert voice.kept_take(tmp_path, "take-00", ["Delta bought a refinery.", "Why?"], "new-key", "v")


def test_takes_saved_before_settings_were_recorded_are_kept(tmp_path):
    _save(tmp_path, WORDS, settings=False)
    assert voice.kept_take(tmp_path, "take-00", ["Delta bought a refinery.", "Why?"], "new-key", "v")


def test_changed_words_or_voice_are_voiced_again(tmp_path):
    _save(tmp_path, WORDS)
    assert not voice.kept_take(tmp_path, "take-00", ["Delta bought two refineries.", "Why?"], "new-key", "v")
    assert not voice.kept_take(tmp_path, "take-00", ["Delta bought a refinery.", "Why?"], "new-key", "another voice")
    assert voice.kept_take(tmp_path, "take-00", ["anything"], "old", "v")   # the same key is the same take


def test_a_reuse_run_never_voices(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE_NO_NEW", "1")
    with pytest.raises(voice.TTSFatal):
        voice.voice_chapter(["Something new."], [tmp_path / "a.wav"], "v", tmp_path)
    with pytest.raises(voice.TTSFatal):
        voice.speak("Something new.", tmp_path / "b.wav", provider="elevenlabs")


def test_saved_takes_are_whole_part_or_no_longer_fit(tmp_path, monkeypatch):
    from longform import __main__ as main, episode
    monkeypatch.setattr(episode, "EPISODES", tmp_path)
    monkeypatch.setattr(voice, "TTS_PROVIDER", "elevenlabs")
    monkeypatch.setattr(voice, "ELEVENLABS_VOICE_ID", "v")
    ep = episode.Episode("e")
    first, silent = {"beats": [{"say": "Delta bought a refinery."}, {"say": "Why?"}]}, {"beats": [{"say": ""}]}
    ep.save("script.json", {"chapters": [first, silent]})
    ep.path("audio", "x")
    assert main.takes(ep) == "part"
    _save(ep.dir / "audio", WORDS)
    assert main.takes(ep) == "whole"   # a chapter with nothing to say needs no take
    ep.save("script.json", {"chapters": [first, {"beats": [{"say": "More."}]}]})
    assert main.takes(ep) == "part"
    monkeypatch.setattr(voice, "ELEVENLABS_VOICE_ID", "another")   # it would be voiced and paid for again
    with pytest.raises(SystemExit):
        main.takes(ep)
