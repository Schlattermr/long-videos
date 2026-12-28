"""The ElevenLabs voice provider, with the HTTP layer faked and real audio cut by ffmpeg.

    python -m unittest discover -s tests
"""
import base64
import importlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from longform import config, delivery, episode, llm, voice

MODULES = (config, episode, llm, delivery, voice)
_before = {}


def setUpModule():
    """Settings are read when longform.config is imported: read them again as an ElevenLabs run has them, for this file only."""
    global Episode
    _before.update(env=dict(os.environ), modules=[dict(vars(m)) for m in MODULES])
    os.environ.update(TTS_PROVIDER="elevenlabs", ELEVENLABS_API_KEY="test-key", ELEVENLABS_VOICE_ID="voiceX",
                      ELEVENLABS_MODEL="eleven_v4", EPISODES_DIR=tempfile.mkdtemp(prefix="eps-"))
    os.environ.pop("MAX_PAUSE", None)
    os.environ["DELIVERY_TAGS"] = "0"   # the tag tests below switch them on; the rest must never reach for Claude
    for m in MODULES:
        importlib.reload(m)
    Episode = episode.Episode


def tearDownModule():
    """The very same objects go back, so the other test files never notice (left on, they ran with ElevenLabs' settings)."""
    os.environ.clear()
    os.environ.update(_before["env"])
    for m, names in zip(MODULES, _before["modules"]):
        vars(m).clear()
        vars(m).update(names)


def ffmpeg_mp3(*parts) -> bytes:
    """MP3 from [("tone"|"quiet", seconds), ...]."""
    ins, labels = [], []
    for i, (kind, sec) in enumerate(parts):
        src = f"sine=frequency=220:duration={sec}" if kind == "tone" else f"anullsrc=r=44100:cl=mono:d={sec}"
        ins += ["-f", "lavfi", "-i", src]
        labels.append(f"[{i}:a]")
    out = tempfile.mktemp(suffix=".mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", "".join(labels) + f"concat=n={len(parts)}:v=0:a=1",
                    "-ar", "44100", "-ac", "1", out], check=True)
    data = Path(out).read_bytes()
    os.unlink(out)
    return data


def alignment(text: str, starts: list) -> dict:
    """ElevenLabs' per-character alignment for text whose words start at the given times."""
    chars, st, en, k, prev = [], [], [], -1, 0.0
    for i, ch in enumerate(text):
        if not ch.isspace() and (i == 0 or text[i - 1].isspace()):
            k += 1
        t = starts[k] if k >= 0 and not ch.isspace() else prev
        chars.append(ch); st.append(t); en.append(t + 0.05); prev = t + 0.05
    return {"characters": chars, "character_start_times_seconds": st, "character_end_times_seconds": en}


class Reply:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body if body is not None else {}, headers or {}
        self.ok = status < 400
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


def speech_reply(text: str, pause_after_word=None):
    """A successful with-timestamps reply: a tone per word, 0.3 s apart (optionally a 1.5 s silence after a word)."""
    n = len(text.split())
    if pause_after_word is None:
        starts, audio = [0.3 * i for i in range(n)], ffmpeg_mp3(("tone", 0.3 * n + 0.4))
    else:
        k = pause_after_word
        starts = [0.3 * i for i in range(k + 1)] + [0.3 * k + 0.3 + 1.5 + 0.3 * (i - k - 1) for i in range(k + 1, n)]
        audio = ffmpeg_mp3(("tone", 0.3 * (k + 1)), ("quiet", 1.5), ("tone", 0.3 * (n - k - 1) + 0.4))
    return Reply(200, {"audio_base64": base64.b64encode(audio).decode(), "alignment": alignment(text, starts)})


def make_episode(slug, chapters):
    ep = Episode(slug)
    ep.save("script.json", {"voice": "en-US-ChristopherNeural", "chapters": [
        {"title": f"c{i}", "beats": [{"say": s, "shot": {}} for s in beats]} for i, beats in enumerate(chapters)]})
    return ep


SUB = Reply(200, {"character_limit": 75000, "character_count": 1000, "max_credit_limit_extension": 0})


class Calls:
    """Stands in for requests.post/get and records what was sent."""
    def __init__(self, post=speech_reply, sub=SUB):
        self.posts, self._post, self._sub = [], post, sub

    def post(self, url, params=None, headers=None, json=None, timeout=None):
        self.posts.append({"url": url, "params": params, "headers": headers, "json": json})
        return self._post(json["text"]) if callable(self._post) else self._post.pop(0)

    def get(self, url, headers=None, timeout=None):
        return self._sub


class ElevenLabsTests(unittest.TestCase):
    def setUp(self):
        self.sleep = mock.patch.object(voice.time, "sleep").start()
        self.addCleanup(mock.patch.stopall)

    def run_episode(self, ep, calls):
        with mock.patch.object(voice.requests, "post", calls.post), mock.patch.object(voice.requests, "get", calls.get):
            return voice.voice_episode(ep)

    def test_alignment_words_one_per_script_word(self):
        text = "It was 1999, and—well—nobody knew."
        words = voice._alignment_words(alignment(text, [0, .1, .2, .3, .4, .5, .6]))
        self.assertEqual([w for w, _ in words], text.split())
        self.assertEqual(voice._alignment_words({}), [])

    def test_chapter_is_one_request_cut_into_beats_and_cached(self):
        ep = make_episode("one", [["Hello there friend.", "This is beat two."]])
        calls = Calls()
        timing = self.run_episode(ep, calls)
        self.assertEqual(len(calls.posts), 1, "a chapter is a single request")
        sent = calls.posts[0]
        self.assertTrue(sent["url"].endswith("/v1/text-to-speech/voiceX/with-timestamps"))
        self.assertEqual(sent["headers"], {"xi-api-key": "test-key"})
        self.assertEqual(sent["json"]["model_id"], "eleven_v4")
        self.assertEqual(sent["json"]["text"], "Hello there friend. This is beat two.")
        self.assertEqual(sent["json"]["voice_settings"], {"stability": 0.5, "speed": 1.0})
        self.assertNotIn("previous_text", sent["json"])
        for bid in ("c00b000", "c00b001"):
            self.assertTrue(ep.path("audio", bid + ".wav").exists())
            self.assertGreater(timing[bid]["seconds"], 0.3)
            self.assertTrue(timing[bid]["words"], "pictures land on words, so each beat keeps its word times")
            self.assertTrue(timing[bid]["voice"].startswith("eleven voiceX eleven_v4"))
        self.assertEqual([w for w, _ in timing["c00b001"]["words"]], ["This", "is", "beat", "two."])
        self.assertEqual(ep.load("audio/tts-usage.json")["characters"], len("Hello there friend. This is beat two."))
        self.run_episode(ep, calls)
        self.assertEqual(len(calls.posts), 1, "a voiced chapter is never paid for twice")

    def test_a_failed_cut_of_a_paid_take_is_not_voiced_again(self):
        ep = make_episode("cutfail", [["Hello there friend.", "This is beat two."]])
        calls = Calls()
        with mock.patch.object(voice, "tighten", side_effect=RuntimeError("ffmpeg broke")), \
                self.assertRaises(voice.TTSFatal):
            self.run_episode(ep, calls)
        self.assertEqual(len(calls.posts), 1, "the chapter was paid for once and never voiced beat by beat")
        self.assertTrue(ep.path("audio", "take-00.raw.mp3").exists(), "the paid take is kept")
        self.run_episode(ep, calls)   # the cut fixed: the kept take is cut again, nothing new is voiced
        self.assertEqual(len(calls.posts), 1)
        self.assertTrue(ep.path("audio", "c00b001.wav").exists())

    def test_long_silence_is_trimmed_and_word_times_follow(self):
        text = "One two three four five six"
        ep = make_episode("pause", [[text]])
        self.run_episode(ep, Calls(post=lambda t: speech_reply(t, pause_after_word=2)))
        words = ep.load("audio/timing.json")["c00b000"]["words"]
        gap = words[3][1] - words[2][1]
        self.assertAlmostEqual(gap, 0.3 + voice.MAX_PAUSE, delta=0.2)   # the 1.5 s silence is cut to MAX_PAUSE
        self.assertLess(gap, 1.5)   # uncut it would be 1.8

    def test_chapters_carry_context_across_the_cut(self):
        ep = make_episode("ctx", [["First chapter ends here."], ["Second chapter starts."]])
        calls = Calls()
        self.run_episode(ep, calls)
        by_text = {p["json"]["text"]: p["json"] for p in calls.posts}
        self.assertEqual(by_text["First chapter ends here."]["next_text"], "Second chapter starts.")
        self.assertEqual(by_text["Second chapter starts."]["previous_text"], "First chapter ends here.")
        self.assertNotIn("previous_text", by_text["First chapter ends here."])

    def test_model_that_refuses_context_is_asked_again_without_it(self):
        refuse = Reply(422, {"detail": [{"msg": "previous_text is not supported for this model"}]})
        sent = []

        def post(text):
            return refuse if len(sent) == 0 else speech_reply(text)
        calls = Calls(post=lambda t: post(t))
        orig = calls.post

        def tracked(*a, **k):
            r = orig(*a, **k)
            sent.append(1)
            return r
        calls.post = tracked
        with mock.patch.object(voice.requests, "post", calls.post):
            voice.eleven_speech("Hello there.", "voiceX", previous_text="Before.", next_text="After.")
        self.assertIn("previous_text", calls.posts[0]["json"])
        self.assertNotIn("previous_text", calls.posts[1]["json"])
        self.assertNotIn("next_text", calls.posts[1]["json"])

    def test_rate_limit_is_waited_out_and_retried(self):
        calls = Calls(post=[Reply(429, {"detail": {"status": "too_many_concurrent_requests", "message": "slow"}},
                                  {"Retry-After": "7"}), speech_reply("Hello there.")])
        with mock.patch.object(voice.requests, "post", calls.post):
            audio, words = voice.eleven_speech("Hello there.", "voiceX")
        self.assertEqual(len(calls.posts), 2)
        self.assertGreater(len(audio), 100)
        self.assertEqual([w for w, _ in words], ["Hello", "there."])
        self.assertTrue(any(c.args and c.args[0] >= 7 for c in self.sleep.call_args_list), "honours Retry-After")

    def test_out_of_characters_stops_everything_without_retrying(self):
        quota = Reply(401, {"detail": {"status": "quota_exceeded", "message": "You have 0 characters remaining."}})
        ep = make_episode("quota", [["Alpha beta."], ["Gamma delta."], ["Epsilon zeta."], ["Eta theta."]])
        calls = Calls(post=lambda t: quota)
        with self.assertRaises(voice.TTSFatal) as cm:
            self.run_episode(ep, calls)
        self.assertIn("quota_exceeded", str(cm.exception))
        self.assertLessEqual(len(calls.posts), 3, "no retries and no beat-by-beat fallback after a fatal error")
        self.assertTrue(all("with-timestamps" in p["url"] for p in calls.posts))

    def test_episode_that_cannot_fit_the_plan_is_refused_before_spending(self):
        ep = make_episode("tight", [["A fairly long sentence for the plan to refuse."]])
        calls = Calls(sub=Reply(200, {"character_limit": 75000, "character_count": 74990, "max_credit_limit_extension": 0}))
        with self.assertRaises(voice.TTSFatal) as cm:
            self.run_episode(ep, calls)
        self.assertIn("are left", str(cm.exception))
        self.assertEqual(calls.posts, [])

    def test_overage_allowed_goes_ahead_and_a_key_that_cannot_read_the_plan_is_not_blocked(self):
        for sub in (Reply(200, {"character_limit": 75000, "character_count": 74990, "max_credit_limit_extension": 10000}),
                    Reply(401, {"detail": {"status": "missing_permissions", "message": "user_read"}})):
            ep = make_episode(f"go-{sub.status_code}", [["A fairly long sentence for the plan to accept."]])
            calls = Calls(sub=sub)
            self.run_episode(ep, calls)
            self.assertEqual(len(calls.posts), 1)

    def test_no_key_no_voice_and_too_long_are_fatal(self):
        with mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": ""}), self.assertRaises(voice.TTSFatal):
            voice.eleven_speech("Hi.", "voiceX")
        with mock.patch.object(voice, "ELEVENLABS_VOICE_ID", ""), self.assertRaises(voice.TTSFatal):
            voice.eleven_speech("Hi.", "")
        with mock.patch.object(voice, "ELEVENLABS_MODEL", "eleven_v3"), self.assertRaises(voice.TTSFatal):
            voice.eleven_speech("x" * 5001, "voiceX")

    def test_elevenlabs_never_falls_back_to_another_voice(self):
        down = Calls(post=lambda t: Reply(503, {"detail": "down"}))
        with mock.patch.object(voice.requests, "post", down.post), \
                mock.patch.object(voice, "eleven_history", return_value=(None, True)), \
                mock.patch.dict(voice.PROVIDERS, {"edge": mock.Mock(side_effect=AssertionError("fell back to Edge"))}), \
                self.assertRaises(RuntimeError):
            voice.speak("Hello there.", Path(tempfile.mkdtemp()) / "x.wav", voice="voiceX")
        self.assertEqual(len(down.posts), 4, "one request's own four tries, not four requests of four")

    def test_only_edge_and_elevenlabs_are_providers(self):
        self.assertEqual(set(voice.PROVIDERS), {"edge", "elevenlabs"})
        with self.assertRaisesRegex(RuntimeError, "use edge or elevenlabs"):
            voice.speak("Hello there.", Path(tempfile.mkdtemp()) / "x.wav", provider="azure")

    def test_changing_the_voice_settings_voices_the_episode_again(self):
        ep = make_episode("retag", [["Hello there friend."]])
        calls = Calls()
        self.run_episode(ep, calls)
        with mock.patch.object(voice, "ELEVENLABS_SPEED", 1.1):
            self.run_episode(ep, calls)
        self.assertEqual(len(calls.posts), 2)
        self.assertEqual(calls.posts[1]["json"]["voice_settings"]["speed"], 1.1)


class AudioTagTests(unittest.TestCase):
    def setUp(self):
        self.sleep = mock.patch.object(voice.time, "sleep").start()
        mock.patch.object(voice, "DELIVERY_TAGS", True).start()
        self.addCleanup(mock.patch.stopall)

    def run_episode(self, ep, calls):
        with mock.patch.object(voice.requests, "post", calls.post), mock.patch.object(voice.requests, "get", calls.get):
            return voice.voice_episode(ep)

    def test_tags_are_never_word_timings_whether_or_not_the_alignment_lists_them(self):
        listed = voice._alignment_words(alignment("Hello [short pause] there friend.", [0, .1, .2, .3, .4, .5]))
        self.assertEqual([w for w, _ in listed], ["Hello", "there", "friend."])
        unlisted = voice._alignment_words(alignment("Hello there friend.", [0, .3, .6]))
        self.assertEqual([w for w, _ in unlisted], ["Hello", "there", "friend."])

    def test_only_a_faithful_sparse_allowed_tagging_is_kept(self):
        plain = "Northmarket said no. Then the board changed its mind about everything that mattered that year."
        self.assertTrue(delivery._ok(plain, "Northmarket said no. [short pause] Then the board changed its mind about everything that mattered that year."))
        self.assertFalse(delivery._ok(plain, "Northmarket said no. [short pause] Then the board changed its mind."), "words must not change")
        self.assertFalse(delivery._ok(plain, "[laughs] Northmarket said no. Then the board changed its mind about everything that mattered that year."), "only the allowed tags")
        self.assertFalse(delivery._ok(plain, "[pause] Northmarket [pause] said [pause] no. [pause] Then the board changed its mind about everything that mattered that year."), "too many")

    def test_sound_effect_tags_are_allowed_but_capped_and_switchable(self):
        plain = "The phone rang at dawn."
        self.assertTrue(delivery._ok(plain, "The [phone ringing] phone rang at dawn."))
        self.assertTrue(delivery._ok(plain, "[scoffing] The phone rang at dawn."), "a narrator's wry beat")
        self.assertFalse(delivery._ok(plain, "[witch voice] The phone rang at dawn."), "character voices stay out")
        with mock.patch.object(delivery, "DELIVERY_SFX", False):
            self.assertFalse(delivery._ok(plain, "The [phone ringing] phone rang at dawn."))
        ep = make_episode("sfxcap", [["The phone rang.", "The bell rang.", "The drum rolled."]])
        mock.patch.object(delivery.llm, "ask_json", return_value={"lines": [
            {"line": 0, "say": "The [phone ringing] phone rang."}, {"line": 1, "say": "The [bell ringing] bell rang."},
            {"line": 2, "say": "The [drum roll] drum rolled."}]}).start()
        calls = Calls()
        self.run_episode(ep, calls)
        sent = calls.posts[0]["json"]["text"]
        self.assertIn("[phone ringing]", sent)
        self.assertIn("[bell ringing]", sent)
        self.assertNotIn("[drum roll]", sent, "two sounds a chapter, then plain")

    def test_tagged_text_is_sent_while_beats_stay_plain_and_are_cut_on_the_script_words(self):
        ep = make_episode("tags", [["Hello there friend.", "This is beat two."]])
        ask = mock.patch.object(delivery.llm, "ask_json", return_value={"lines": [
            {"line": 0, "say": "Hello there friend."}, {"line": 1, "say": "[short pause] This is beat two."}]}).start()
        calls = Calls()
        timing = self.run_episode(ep, calls)
        # the episode's last line is always delivered as the end (its own tags give way to the closing ones)
        self.assertEqual(calls.posts[0]["json"]["text"], "Hello there friend. [pause] [slowly] [softly] This is beat two.")
        self.assertEqual(timing["c00b001"]["text"], "This is beat two.", "captions and descriptions read the plain line")
        self.assertEqual([w for w, _ in timing["c00b001"]["words"]], ["This", "is", "beat", "two."])
        self.assertEqual(ep.load("script.json")["chapters"][0]["beats"][1]["say"], "This is beat two.")
        self.run_episode(ep, calls)
        self.assertEqual((len(calls.posts), ask.call_count), (1, 1), "voiced once, and Claude asked once")
        ask.return_value = {"lines": []}
        ep.save("audio/timing.json", {})   # cut it all again: the kept takes are reused, so it costs no credits
        self.run_episode(ep, calls)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(len(calls.posts), 1, "a re-cut never voices again")

    def test_a_failed_or_unfaithful_tagging_voices_the_line_plain(self):
        ep = make_episode("tagsfail", [["Hello there friend.", "This is beat two."]])
        mock.patch.object(delivery.llm, "ask_json", return_value={"lines": [
            {"line": 0, "say": "[laughs] Hello there friend."}, {"line": 1, "say": "This was beat two."}]}).start()
        calls = Calls()
        self.run_episode(ep, calls)
        self.assertEqual(calls.posts[0]["json"]["text"], "Hello there friend. [pause] [slowly] [softly] This is beat two.")
        ep2 = make_episode("tagsdown", [["Hello there friend."]])
        mock.patch.object(delivery.llm, "ask_json", side_effect=RuntimeError("no Claude")).start()
        calls2 = Calls()
        self.run_episode(ep2, calls2)
        self.assertEqual(calls2.posts[0]["json"]["text"], "[pause] [slowly] [softly] Hello there friend.")

    def test_models_without_tags_never_get_them(self):
        ep = make_episode("tagsold", [["Hello there friend."]])
        ask = mock.patch.object(delivery.llm, "ask_json").start()
        calls = Calls()
        with mock.patch.object(voice, "ELEVENLABS_MODEL", "eleven_multilingual_v2"):
            self.run_episode(ep, calls)
        ask.assert_not_called()
        self.assertEqual(calls.posts[0]["json"]["text"], "Hello there friend.")


if __name__ == "__main__":
    unittest.main()
