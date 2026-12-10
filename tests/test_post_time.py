from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from longform.zernio_post import when

TZ = ZoneInfo("America/Chicago")
NOW = datetime(2026, 12, 10, 20, 0, tzinfo=TZ)


@pytest.mark.parametrize("post_at,expected", [
    ("15:00", datetime(2026, 12, 11, 15, 0, tzinfo=TZ)),
    ("9:30", datetime(2026, 12, 12, 9, 30, tzinfo=TZ)),      # no leading zero (used to crash)
    ("15:00:00", datetime(2026, 12, 11, 15, 0, tzinfo=TZ)),
    ("3pm", datetime(2026, 12, 11, 15, 0, tzinfo=TZ)),
    ("2026-12-20T15:00:00-06:00", datetime(2026, 12, 20, 15, 0, tzinfo=TZ)),
])
def test_clock_and_exact_times(post_at, expected):
    assert when(post_at, TZ, 18, NOW) == expected


def test_now_and_past_times_post_right_away():
    assert when("now", TZ, 18, NOW) is None
    assert when("2026-12-01T15:00", TZ, 18, NOW) is None


def test_post_day_and_bad_input():
    assert when("15:00", TZ, 18, NOW, day="Tuesday") == datetime(2026, 12, 15, 15, 0, tzinfo=TZ)
    with pytest.raises(ValueError):
        when("teatime", TZ, 18, NOW)
