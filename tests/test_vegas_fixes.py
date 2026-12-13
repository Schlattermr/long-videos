"""Fixes from the Las Vegas episode's review: no long empty waits on boards and graphics, no stand-in caption for a
missing photo after a repair, and a picture with nothing in it caught by its edges.

    python -m pytest tests/test_vegas_fixes.py
"""
import os
import tempfile

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

import numpy as np  # noqa: E402

from longform import cinema, segments, visual_check  # noqa: E402


def test_a_late_word_never_leaves_the_screen_empty():
    pieces = [{"_at": 4.55}, {"_at": 9.8}]
    segments._no_long_waits(pieces, "_at", 0.0)
    assert [p["_at"] for p in pieces] == [segments.FIRST_WAIT, segments.FIRST_WAIT + segments.MAX_WAIT]


def test_pieces_already_on_time_keep_their_words():
    pieces = [{"at": 10.3}, {"at": 11.0}, {"at": 12.4}]
    segments._no_long_waits(pieces, "at", 10.0)
    assert [p["at"] for p in pieces] == [10.3, 11.0, 12.4]


class _Ep:
    def __init__(self, media):
        self.media = media

    def has(self, name):
        return True

    def load(self, name):
        return dict(self.media)


def test_a_repaired_board_drops_a_photo_with_no_picture_beside_a_number():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "A hotel guest", "caption": "the guest"},
                                       {"type": "number", "value": 15.6}]}
    new, media = visual_check._photos_follow(_Ep({"c07b003:0": None}), "c07b003", shot, {})
    assert [it["type"] for it in new["items"]] == ["number"]
    assert media == {}


def test_a_repaired_board_keeps_photos_found_at_their_new_places():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "gone"}, {"type": "number", "value": 1},
                                       {"type": "photo", "query": "found"}]}
    new, media = visual_check._photos_follow(_Ep({}), "b", shot, {"found": {"file": "x.jpg"}})
    assert [it["type"] for it in new["items"]] == ["number", "photo"]
    assert media == {"b:1": {"file": "x.jpg"}}


def test_a_photo_alone_on_the_board_still_becomes_its_caption():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "gone", "caption": "the guest"}]}
    new, _ = visual_check._photos_follow(_Ep({}), "b", shot, {})
    assert new["items"] == [{"type": "note", "text": "the guest"}]


def test_edges_tell_a_flat_blur_from_a_page_of_type():
    yy, xx = np.mgrid[0:270, 0:480].astype(np.float32)
    blur = 150 - 40 * (((xx - 240) / 240) ** 2 + ((yy - 135) / 135) ** 2)   # a tan surface, out of focus, vignetted
    page = np.full((270, 480), 235, np.float32)
    for row in range(60, 220, 24):                                           # a few lines of type
        page[row:row + 6, 60:300:3] = 40
    assert cinema._edges(blur) < cinema.EMPTY
    assert cinema._edges(page) > cinema.EMPTY
