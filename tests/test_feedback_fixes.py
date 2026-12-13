"""Fixes from the Starbucks episode's review: the spokesperson at the podium, clean seams in the narration, a
closing line that sounds like the end, cards on text-only boards, and flow cards that stay.

    python -m unittest discover -s tests
"""
import os
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

import numpy as np  # noqa: E402

from longform import delivery, segments, shots, voice  # noqa: E402


class Podium(unittest.TestCase):
    cast = {"sam": {"name": "Sam"}, "rep": {"name": "Reporter"}}

    def fix(self, cast_list, **cam):
        sh = {"kind": "scene", "set": "press_conference", "cast": cast_list, "camera": {"preset": "medium", **cam}}
        return shots.fix_shot(sh, self.cast, {}, 0)

    def test_speaker_out_front_steps_up_to_the_podium(self):
        out, notes = self.fix([{"id": "sam", "mark": "right", "pose": "point"}, {"id": "rep", "mark": "left"}], subject="sam")
        marks = {a["id"]: a["mark"] for a in out["cast"]}
        self.assertEqual(marks["sam"], "podium")
        self.assertEqual(marks["rep"], "left")
        self.assertTrue(notes)

    def test_someone_already_at_the_podium_stays_put(self):
        out, notes = self.fix([{"id": "sam", "mark": "podium"}, {"id": "rep", "mark": "right"}])
        self.assertEqual({a["id"]: a["mark"] for a in out["cast"]}, {"sam": "podium", "rep": "right"})
        self.assertEqual(notes, [])

    def test_nobody_sits_at_the_podium(self):
        out, _ = self.fix([{"id": "sam", "mark": "center", "pose": "sit"}])
        self.assertEqual(out["cast"][0]["pose"], "stand")


def write_wav(path: Path, x: np.ndarray, sr: int = 48000):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


class Seams(unittest.TestCase):
    def test_shortened_pause_has_no_click(self):
        """Speech, 2.4 s of room tone with a DC offset, speech: after tightening, the join in the tone is smooth."""
        sr = 48000
        t = np.arange(int(.6 * sr)) / sr
        speech = .3 * np.sin(2 * np.pi * 220 * t)
        tone = .006 * np.sin(2 * np.pi * 50 * np.arange(int(2.4 * sr)) / sr + 1.0)   # room hum: quiet (under -42 dB) but not zero
        x = np.concatenate([speech, tone, speech])
        d = Path(tempfile.mkdtemp())
        write_wav(d / "source.wav", x)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "source.wav"), str(d / "take.mp3")], check=True)
        out, words = voice.tighten(d / "take.mp3", [("a", 0.0), ("b", 3.0)], max_pause=.75)
        with wave.open(str(out)) as f:
            y = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(float) / 32768
        self.assertAlmostEqual(len(y) / sr, 1.2 + .75, delta=.05)
        jump = np.abs(np.diff(y[int(.62 * sr):int(1.18 * sr)])).max()   # inside the pause only
        self.assertLess(jump, .002)
        self.assertLess(words[1][1], 3.0)


class Closing(unittest.TestCase):
    def test_last_sentence_is_slow_and_soft(self):
        out = delivery.closing("It was never a tip. It was a loan, and nobody paid it back.")
        self.assertEqual(out, "It was never a tip. [pause] [slowly] [softly] It was a loan, and nobody paid it back.")

    def test_stripping_the_tags_gives_the_line_back(self):
        plain = "One sentence only."
        self.assertEqual(delivery.strip(delivery.closing(plain)), plain)
        self.assertTrue(all(t.strip("[]") in delivery.allowed() for t in delivery.CLOSING_TAGS.split()
                            for t in [t]))

    def test_settle_slows_the_line_and_moves_its_words(self):
        sr = 48000
        d = Path(tempfile.mkdtemp())
        write_wav(d / "end.wav", .2 * np.sin(2 * np.pi * 200 * np.arange(2 * sr) / sr))
        secs, words = voice.settle(d / "end.wav", [("the", 0.0), ("end", 1.0)])
        self.assertAlmostEqual(secs, 2 / voice.END_TEMPO, delta=.1)
        self.assertAlmostEqual(words[1][1], 1 / voice.END_TEMPO, delta=.01)


class SparseBoards(unittest.TestCase):
    say = "Starbucks has a word for that money, breakage. It is the part of a balance that never gets spent."

    def test_lone_note_becomes_a_card(self):
        out = segments._enrich_sparse([{"type": "note", "text": "breakage", "at": 3.0}], self.say, 2.0)
        self.assertEqual([i["type"] for i in out], ["panel"])
        self.assertEqual(out[0]["title"], "breakage")
        self.assertIn("word for that money", out[0]["sub"])
        self.assertEqual(out[0]["icon"], "card")

    def test_boards_with_real_evidence_are_left_alone(self):
        items = [{"type": "photo", "at": 1}, {"type": "note", "text": "x", "at": 2}]
        self.assertEqual(segments._enrich_sparse(items, self.say, 0), items)

    def test_card_appears_with_the_beat_not_a_second_late(self):
        out = segments._enrich_sparse([{"type": "note", "text": "breakage", "at": 9.0}], self.say, 2.0)
        self.assertLessEqual(out[0]["at"], 2.3)


class FlowCards(unittest.TestCase):
    def test_card_the_next_beat_doesnt_mention_stays(self):
        prev = {"nodes": [{"id": "cust", "label": "Customers", "at": 0}, {"id": "bal", "label": "The balance", "at": 1}],
                "links": [{"from": "cust", "to": "bal", "at": 2}]}
        nodes = [{"id": "cust", "label": "Customers", "at": -5}, {"id": "sales", "label": "Sales", "at": 12}]
        links = [{"from": "cust", "to": "sales", "at": 13}]
        when = {"cust": -5, "sales": 12}
        nodes, links = segments.carry_flow(prev, nodes, links, when, start=10.0)
        self.assertEqual({n["id"] for n in nodes}, {"cust", "bal", "sales"})
        self.assertEqual(next(n for n in nodes if n["id"] == "bal")["at"], 5.0)   # already up when the beat starts
        self.assertIn(("cust", "bal"), {(x["from"], x["to"]) for x in links})

    def test_renamed_card_is_not_duplicated(self):
        prev = {"nodes": [{"id": "a", "label": "Customers", "at": 0}, {"id": "b", "label": "The float", "at": 1}], "links": []}
        nodes = [{"id": "a", "label": "Customers", "at": -5}, {"id": "b2", "label": "The Float", "at": 12}]
        out, _ = segments.carry_flow(prev, nodes, [], {"a": -5, "b2": 12}, start=10.0)
        self.assertEqual(sorted(n["id"] for n in out), ["a", "b2"])

    def test_never_more_cards_than_a_flow_can_hold(self):
        prev = {"nodes": [{"id": f"p{i}", "label": f"Prev {i}", "at": 0} for i in range(6)], "links": []}
        nodes = [{"id": "n1", "label": "New 1", "at": 12}, {"id": "n2", "label": "New 2", "at": 12}]
        out, _ = segments.carry_flow(prev, nodes, [], {"n1": 12, "n2": 12}, start=10.0)
        self.assertLessEqual(len(out), shots.MAX_NODES)


class NarrationCut(unittest.TestCase):
    """The review's worst bug: every beat after a chapter's first was faded out to silence."""

    def chapter(self, mismatch=False):
        sr = 48000
        rng = np.random.default_rng(1)
        texts, words, parts, t = [], [], [], 0.0
        for b in range(6):
            ws = [f"w{b}x{i}" for i in range(9)]
            texts.append(" ".join(ws))
            for w in ws:
                n = int(.3 * sr)
                words.append((w, round(t, 3)))
                parts += [.3 * np.sin(2 * np.pi * 180 * np.arange(n) / sr) * np.sin(np.pi * np.arange(n) / n), rng.normal(0, 1e-4, int(.1 * sr))]
                t += .4
            parts.append(rng.normal(0, 3e-4, int(1.6 * sr)))
            t += 1.6
        d = Path(tempfile.mkdtemp())
        write_wav(d / "s.wav", np.concatenate(parts))
        return d, texts, words

    def cut(self, d, texts, words):
        from unittest import mock

        def fake(text, out, v, before="", after=""):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "s.wav"), str(out)], check=True)
            return list(words)
        wavs = [d / f"b{i}.wav" for i in range(len(texts))]
        with mock.patch.object(voice, "_take_words", fake):
            out = voice.voice_chapter(texts, wavs, "v", d, name="take")
        return wavs, out

    def test_every_beat_keeps_its_voice(self):
        d, texts, words = self.chapter()
        wavs, out = self.cut(d, texts, words)
        for w in wavs:
            self.assertGreater(voice.audible(w), .5, f"{w.name} is silent")
        self.assertAlmostEqual(sum(o[0] for o in out), 6 * 4.0 + 0, delta=2.5)

    def test_the_take_is_kept_so_recutting_costs_nothing(self):
        d, texts, words = self.chapter()
        self.cut(d, texts, words)
        self.assertTrue((d / "take.raw.mp3").exists() and (d / "take.raw.json").exists())
        from unittest import mock
        with mock.patch.object(voice, "_take_words", side_effect=AssertionError("voiced again")):
            wavs = [d / f"c{i}.wav" for i in range(len(texts))]
            voice.voice_chapter(texts, wavs, "v", d, name="take")
        self.assertGreater(voice.audible(wavs[3]), .5)

    def test_a_silent_beat_stops_the_episode_before_anything_more_is_spent(self):
        d = Path(tempfile.mkdtemp())
        write_wav(d / "a.wav", np.zeros(48000 * 3))
        with self.assertRaises(voice.TTSFatal):
            voice.check_beats(["one two three four five"], [d / "a.wav"])

    def test_finished_narration_with_holes_is_not_joined(self):
        from longform import render
        sr = 48000
        d = Path(tempfile.mkdtemp())
        x = np.zeros(sr * 40)
        x[:sr * 8] = .2 * np.sin(2 * np.pi * 180 * np.arange(sr * 8) / sr)   # voice in the first beat only
        write_wav(d / "n.wav", x)
        tl = [{"id": f"b{i}", "start": i * 8.0, "seconds": 8.0, "spoken": 7.5} for i in range(5)]
        with self.assertRaises(RuntimeError):
            render.check_narration(None, tl, d / "n.wav")
        x[:] = .2 * np.sin(2 * np.pi * 180 * np.arange(len(x)) / sr)
        write_wav(d / "n.wav", x)
        render.check_narration(None, tl, d / "n.wav")


class CinemaReview(unittest.TestCase):
    """The reviewer never approved a shot in the AMC run (5 rounds of edits each), and the outro rule would have dropped it."""

    def run_shot(self, replies, sid="s01", tests_ok=True):
        from unittest import mock
        from longform import cinema
        d = Path(tempfile.mkdtemp())
        it = iter(replies)
        t = {"ok": True, "sheet": "s.png", "mid": 5, "last": 9, "rest": [1, 9], "check": "fine", "error": ""}
        with mock.patch.object(cinema, "_call", lambda *a, **k: next(it)), \
             mock.patch.object(cinema, "test", lambda *a, **k: dict(t, ok=tests_ok)), \
             mock.patch.object(cinema, "_brief", lambda *a, **k: "brief"), \
             mock.patch.object(cinema, "preview", lambda *a, **k: {"why": "", "blank": False}):
            return cinema._build_one(None, {"id": sid, "frames": 10}, "", d, None, False)

    EDIT = "<<<<<<< SEARCH\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE"

    def test_ok_ends_the_review(self):
        ok, notes, n = self.run_shot(["```python\nx = 1\n```", "OK"])
        self.assertTrue(ok)
        self.assertEqual(n, 1)

    def test_a_shot_that_is_never_approved_still_ships_and_the_outro_too(self):
        for sid in ("s01", "outro"):
            ok, notes, n = self.run_shot(["```python\nx = 1\n```"] + [self.EDIT.replace("x = 1", f"x = {i}").replace("x = 2", f"x = {i + 1}") for i in range(1, 6)], sid)
            self.assertTrue(ok, sid)

    def test_the_prompt_asks_only_for_faults_a_viewer_would_mind(self):
        from longform import cinema
        self.assertIn("Taste is not a fault", cinema.REVIEW)
        self.assertNotIn("NO:", cinema.REVIEW)


if __name__ == "__main__":
    unittest.main()
