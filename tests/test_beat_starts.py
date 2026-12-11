"""Where each beat of a chapter take starts, when some beats' words can't be found in what the voice said."""
import unittest

from longform.voice import _beat_starts

WORDS = [("Blockbuster", 0.0), ("had", 0.5), ("stores", 0.9), ("Then", 2.0), ("it", 2.3), ("fell", 2.6)]


class BeatStarts(unittest.TestCase):
    def test_matched_beats_start_on_their_first_word(self):
        self.assertEqual(_beat_starts(["Blockbuster had stores.", "Then it fell."], WORDS), [0.0, 2.0])

    def test_an_unmatched_beat_between_two_gets_a_share_not_nothing(self):
        starts = _beat_starts(["Blockbuster had stores.", "1985!", "Then it fell."], WORDS)
        self.assertLess(starts[0], starts[1])
        self.assertLess(starts[1], starts[2])
        self.assertEqual(starts[2], 2.0)

    def test_an_unmatched_last_beat_starts_after_the_one_before(self):
        starts = _beat_starts(["Blockbuster had stores.", "Then it fell.", "$$$"], WORDS)
        self.assertGreater(starts[2], starts[1])

    def test_starts_never_go_backwards(self):
        starts = _beat_starts(["Then it fell.", "Blockbuster had stores."], WORDS)
        self.assertEqual(starts, sorted(starts))


if __name__ == "__main__":
    unittest.main()
