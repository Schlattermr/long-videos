"""The hard text gate of the 3D shots: a text too close in tone to what is behind it is measured in the rendered
frames, not left to a look at a contact sheet (the Delta episode aired "$11 billion" half behind a projector lens and
a pale serif line lost in its own light beam)."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from longform import cinema


def _frame(bg, ink, box=(100, 100, 500, 180)):
    img = np.zeros((1080, 1920, 3), np.uint8)
    img[:] = bg
    x0, y0, x1, y1 = box
    img[y0:y1, x0:x1] = bg
    for k in range(x0 + 10, x1 - 10, 24):   # letter strokes
        img[y0 + 10:y1 - 10, k:k + 8] = ink
    return img


BOX = ["t1", 100, 100, 500, 180]


def test_contrast_tells_readable_text_from_pale_on_pale():
    assert cinema.text_contrast(_frame((20, 20, 24), (240, 240, 235)), BOX) > 10
    assert cinema.text_contrast(_frame((230, 225, 215), (250, 248, 240)), BOX) < cinema.TEXT_CONTRAST   # in a lit beam
    assert cinema.text_contrast(_frame((120, 120, 120), (120, 120, 120)), BOX) == 1.0                   # gone


def test_one_unreadable_frame_fails_the_shot():
    report = {"problems": [], "boxes": {str(f): [BOX] for f in range(1, 31, 3)}, "bodies": {"t1": "$11 billion"}, "frames": 300}
    good, pale = _frame((20, 20, 24), (240, 240, 235)), _frame((230, 225, 215), (250, 248, 240))
    assert cinema.text_unreadable(report, {f: good for f in range(1, 31, 3)}) == []
    frames = {f: (pale if f == 16 else good) for f in range(1, 31, 3)}   # one glint of a beam, mid-shot
    assert cinema.text_unreadable(report, frames) != []


def test_the_picture_fading_up_at_the_start_is_not_unreadable_text():
    """Lights coming on over the first second: the whole frame is dark, not the text lost in it."""
    report = {"problems": [], "boxes": {str(f): [BOX] for f in range(1, 121, 3)}, "bodies": {"t1": "$11 billion"}, "frames": 120}
    good, dark = _frame((20, 20, 24), (240, 240, 235)), _frame((2, 2, 2), (6, 6, 6))
    frames = {f: (dark if f < 20 else good) for f in range(1, 121, 3)}
    assert cinema.text_unreadable(report, frames) == []
    frames = {f: (dark if 55 < f < 65 else good) for f in range(1, 121, 3)}   # the same dark, mid-shot: unreadable
    assert cinema.text_unreadable(report, frames) != []


def test_blender_faults_and_a_missing_report_always_fail():
    report = {"problems": [{"object": "t2", "body": "jet fuel a year", "frames": "1-60", "problem": "partly hidden behind lens"}],
              "boxes": {}}
    assert "partly hidden behind lens" in cinema.text_unreadable(report, {})[0]
    assert cinema.text_unreadable({}, {}) and cinema.text_unreadable({"error": True, "problems": [{"problem": "x"}]}, {})


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_frames_are_read_from_a_clip_by_number(tmp_path):
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=30:d=1", "-vf",
                    "drawbox=x=0:y=0:w=1920:h=1080:c=white:t=fill:enable='eq(n,6)'", "-pix_fmt", "yuv420p", str(clip)], check=True)
    got = cinema._rgb(clip, [1, 7, 13], 960)
    assert got.shape == (3, 540, 960, 3)
    assert got[0].mean() < 30 and got[1].mean() > 200 and got[2].mean() < 30
