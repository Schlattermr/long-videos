"""An episode about one company is in that company's colours."""
import json

import pytest

from longform import cinema, looks
from longform.config import SCENES

BRANDS = {"red": ["#E21A2C", "#FFFFFF", "#000000"], "yellow and red": ["#FFC72C", "#DA291C"], "green": ["#1DB954", "#191414"],
          "blue and yellow": ["#0046BE", "#FFF200"], "orange": ["#F96302"], "yellow": ["#FFFC00"], "purple": ["#4D148C", "#FF6600"]}


@pytest.fixture(autouse=True)
def no_history(tmp_path, monkeypatch):
    monkeypatch.setattr(looks, "STATE", tmp_path)


def _look(colours, **kw):
    return looks.look_for("ep", {"brand": {"company": "X", "colors": colours}, **kw})


def test_a_red_company_gets_red_marks_and_no_blue():
    for name in looks.LOOKS:
        lk = _look(BRANDS["red"], look=name)
        st = looks.style(lk)
        assert looks._hue_gap(st["accent"], "#E21A2C") < 5 and looks._hue_gap(st["accent_dark"], "#E21A2C") < 10
        assert lk["board"] not in ("blueprint", "felt")
        for c in (st["accent2"], *st["pins"], *lk["walls"], lk["tint"] or "#888888"):
            assert not looks._coloured(c) or looks._hue_gap(c, "#E21A2C") < 40, (name, c)


@pytest.mark.parametrize("colours", BRANDS.values(), ids=BRANDS)
@pytest.mark.parametrize("name", looks.LOOKS)
def test_a_companys_colours_can_be_read_everywhere(name, colours):
    from PIL import Image
    lk = {**looks._in_brand({"name": name, **looks.LOOKS[name]}, colours)}
    st, ink = looks.style(lk), looks.SURFACE_INK[lk["board"]]
    with Image.open(SCENES / "assets" / f"{lk['board']}.jpg") as im:
        board = "#%02x%02x%02x" % im.convert("RGB").resize((1, 1)).getpixel((0, 0))
    for a in ("accent", "accent2"):
        assert looks._contrast(st[a], "#f4efe6") > cinema.TEXT_CONTRAST and looks._contrast(st[a + "_dark"], "#1d1b19") > cinema.TEXT_CONTRAST
        if int(ink[1:3], 16) > 128:
            pen = st[a + "_dark"]
        elif lk["board"] in ("cork", "kraft", "concrete"):   # (the boards draw a darker shade there)
            pen = looks._hex(x * .55 for x in looks._rgb(st[a]))
        else:
            pen = st[a]
        assert looks._contrast(pen, board) > 2.9, (name, a, pen, board)


def test_a_look_fits_the_brand_and_other_episodes_are_as_before():
    assert _look(["#0046BE"], look="teal_orange")["name"] == "teal_orange"   # a blue board for a blue company
    assert _look(["#E21A2C"], look="teal_orange")["name"] != "teal_orange"
    for b in (None, "Red", {}, {"colors": None}, {"colors": ["red", 7]}, {"company": "X", "colors": "nope"}):
        lk = looks.look_for("ep", {"brand": b, "look": "clean"})
        assert lk == {"name": "clean", **looks.LOOKS["clean"]} and looks.style(lk)["accent"] == "#1f4fa8" and "pins" not in looks.style(lk)


def test_signs_are_the_companys_and_other_companies_keep_theirs():
    lk = _look(["#E21A2C", "#fff"], look="clean")
    dress = lambda o, s="store": looks.dress(o, s, "ep", lk)   # noqa: E731
    assert (dress({})["accent"], dress({})["signColor"]) == ("#e21a2c", "#ffffff")
    assert dress({"accent": "#C62828"})["accent"] == "#e21a2c"   # the script's guess at the same red
    bank = dress({"accent": "#1E88E5"}, "bank")
    assert bank["accent"] == "#1E88E5" and "signColor" not in bank
    assert "accent" not in dress({}, "home")
    black = _look(["#000", "#fff"], look="clean")
    for s in looks.SCREENS:   # ink or light on something dark
        assert looks._contrast(looks.dress({}, s, "ep", black)["accent"], looks.SCREEN) >= 4.5
        assert looks._contrast(dress({"accent": "#1E3A8A"}, s)["accent"], looks.SCREEN) >= 4.5


def test_the_3d_shots_are_told_the_companys_colours(tmp_path):
    from longform.episode import Episode
    ep = Episode.__new__(Episode)
    ep.slug, ep.load = "ep", lambda f: json.loads(json.dumps({"brand": {"colors": ["#E21A2C", "#fff"]}, "look": "clean"}))
    assert "#e21a2c, #ffffff" in cinema._palette(ep)
