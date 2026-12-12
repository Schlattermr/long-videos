"""The cinema splice counts a video's frames with ffprobe. A video with side data (Remotion's scenes carry an ICC
profile, which newer ffmpeg keeps through the splice) prints the count as "307,": that has to read as 307, not as a
failed splice that throws the shot away (the AMC episode lost 2 of its 8 shots this way).

    python -m unittest discover -s tests
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

from longform import cinema  # noqa: E402


class FrameCount(unittest.TestCase):
    def count(self, stdout):
        with mock.patch.object(cinema.subprocess, "run", return_value=mock.Mock(stdout=stdout)):
            return cinema._frames(Path("x.mp4"))

    def test_plain_count(self):
        self.assertEqual(self.count("307\n"), 307)

    def test_count_with_side_data(self):
        self.assertEqual(self.count("307,\n"), 307)

    def test_no_count(self):
        self.assertEqual(self.count(""), -1)
        self.assertEqual(self.count("N/A\n"), -1)


if __name__ == "__main__":
    unittest.main()
