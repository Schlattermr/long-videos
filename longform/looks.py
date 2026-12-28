"""Each episode gets its own look, so episodes don't all feel the same with only the story
changed: a colour grade and light tint over the 3D, a wall and floor palette the sets draw
from, and a board surface. Sets are also dressed differently per episode (a variant seed per
set: which plants, pictures, shelves and lamps, and where).

The script may name a look ("look": "noir"); otherwise one is picked per episode, never the
same as the previous episode's.

An episode about one company wears that company's colours ("brand" in the script): the accent, highlighter, notes and
pins on the boards, the shop signs, and quieter walls and light behind them, whatever look it has.
"""
import colorsys
import hashlib
import json
import re

from .config import STATE

LOOKS = {
    "midnight":    {"grade": "saturate(1.05) contrast(1.05)", "tint": "#3a4a8a", "tintK": .2, "vignette": "rgba(5,10,30,.5)",
                    "walls": ["#3a4466", "#4a5070", "#2e3a55", "#56506e"], "floors": ["#22283a", "#2b2f3d"], "board": "slate"},
    "sunset":      {"grade": "sepia(.15) saturate(1.15)", "tint": "#ff9a5a", "tintK": .22, "vignette": "rgba(40,15,0,.45)",
                    "walls": ["#c9875a", "#d9a06b", "#b86b4a", "#e0b48a"], "floors": ["#6b4a33", "#7a5c44"], "board": "desk"},
    "noir":        {"grade": "grayscale(.5) contrast(1.06) brightness(1.12)", "tint": "#c0c6d4", "tintK": .25, "vignette": "rgba(0,0,0,.5)",
                    "walls": ["#7a7a82", "#8a8a90", "#6a6a72"], "floors": ["#3a3a40", "#46464c"], "board": "concrete"},
    "teal_orange": {"grade": "saturate(1.2) hue-rotate(-6deg)", "tint": "#2a9d8f", "tintK": .18, "vignette": "rgba(0,25,30,.45)",
                    "walls": ["#2f6f73", "#e09a5a", "#3a7f7a", "#d98a4a"], "floors": ["#3a3530", "#2a3a3a"], "board": "blueprint"},
    "retro":       {"grade": "sepia(.3) saturate(1.1) contrast(.95)", "tint": "#e9c46a", "tintK": .2, "vignette": "rgba(40,25,5,.45)",
                    "walls": ["#c9a24a", "#8a5a3a", "#6b8a5a", "#c96a4a"], "floors": ["#5a4030", "#6b5040"], "board": "kraft"},
    "clean":       {"grade": "", "tint": "", "tintK": 0, "vignette": "rgba(0,0,0,.35)",
                    "walls": ["#e9e4da", "#d9dee6", "#e6e0d0", "#cfd8dc"], "floors": ["#9aa7b3", "#b8b0a0"], "board": "linen"},
    "neon":        {"grade": "saturate(1.35) contrast(1.08)", "tint": "#b04aff", "tintK": .22, "vignette": "rgba(20,0,35,.55)",
                    "walls": ["#2a1f44", "#1f2a44", "#3a1f3a"], "floors": ["#15121f", "#1a1a2a"], "board": "felt"},
    "newsroom":    {"grade": "contrast(1.05) saturate(.9)", "tint": "#cfe0ff", "tintK": .15, "vignette": "rgba(0,10,25,.45)",
                    "walls": ["#8a96a8", "#a8b0bc", "#6a7688"], "floors": ["#4a5260", "#3a4250"], "board": "cork"},
}
# The boards' and diagrams' type and colour, per look: a headline font (cards, numbers, stamps), a handwriting
# font (notes, captions), an accent colour (stamps, key figures) with a lighter one for dark boards, the paper the
# cards are cut from (cream, white or newsprint) and the highlighter. Every episode used Anton, Caveat, red, cream
# cards and yellow on the same green board before: the charts all looked alike.
STYLE = {
    "midnight":    ("Anton-Regular.ttf", "Caveat-Bold.woff2", "#c1272d", "#ff7466", "paper", "rgba(255, 221, 51, .85)"),
    "sunset":      ("BebasNeue-Regular.ttf", "PatrickHand-Regular.ttf", "#c2410c", "#ffa066", "paper", "rgba(255, 170, 90, .8)"),
    "noir":        ("FjallaOne-Regular.ttf", "Caveat-Bold.woff2", "#8b1a1a", "#ff8a7a", "paper_news", "rgba(255, 221, 51, .85)"),
    "teal_orange": ("FjallaOne-Regular.ttf", "PatrickHand-Regular.ttf", "#d4561c", "#ffab70", "paper", "rgba(120, 230, 170, .75)"),
    "retro":       ("BebasNeue-Regular.ttf", "Caveat-Bold.woff2", "#7a3008", "#f2b26b", "paper", "rgba(255, 221, 51, .85)"),
    "clean":       ("FjallaOne-Regular.ttf", "PatrickHand-Regular.ttf", "#1f4fa8", "#8fb8ff", "paper_white", "rgba(130, 200, 255, .7)"),
    "neon":        ("BebasNeue-Regular.ttf", "Caveat-Bold.woff2", "#b0186a", "#ff6fb5", "paper_white", "rgba(255, 110, 190, .7)"),
    "newsroom":    ("Anton-Regular.ttf", "PatrickHand-Regular.ttf", "#1f4fa8", "#7fb0ff", "paper_news", "rgba(255, 221, 51, .85)"),
}
# what's written straight onto each board surface (paper items stay dark ink)
SURFACE_INK = {"cork": "#1d1b19", "desk": "#f4efe6", "slate": "#f0ece0", "blueprint": "#e6f0ff",
               "kraft": "#1d1b19", "concrete": "#1d1b19", "felt": "#f0ece0", "linen": "#1d1b19"}


def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


RECENT = 3   # a look the script asks for is used only if none of the last few episodes had it


# Looks whose board is a strong colour of its own (a blue blueprint, purple felt), by hue: only for a brand of about
# that colour (a red company's story on a blue board looks like another company's).
BOARD_HUE = {"teal_orange": 216, "neon": 270}
PALE, DARK = "#f4efe6", "#1d1b19"   # a card, and a dark board (also the boards' ink)


def _rgb(c: str) -> tuple:
    c = c.lstrip("#")
    c = "".join(x * 2 for x in c) if len(c) == 3 else c
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(255 * min(1, max(0, x))):02x}" for x in rgb)


def _contrast(a: str, b: str) -> float:
    lum = lambda c: sum(w * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) for w, x in zip((.2126, .7152, .0722), _rgb(c)))   # noqa: E731
    lo, hi = sorted((lum(a), lum(b)))
    return (hi + .05) / (lo + .05)


def _mix(a: str, b: str, k: float) -> str:
    return _hex(x + (y - x) * k for x, y in zip(_rgb(a), _rgb(b)))


def _readable(c: str, ground: str, least: float) -> str:
    """The colour, darkened (on a pale ground) or lightened (on a dark one) only as far as it takes to be read there."""
    to = "#000000" if _contrast(ground, "#000000") > _contrast(ground, "#ffffff") else "#ffffff"
    return next((m for m in (_mix(c, to, k / 25) for k in range(25)) if _contrast(m, ground) >= least), to)


def _coloured(c: str) -> bool:
    """Not black, white or grey."""
    r = _rgb(c)
    return max(r) - min(r) > .2


def _hue_gap(a: str, b) -> float:
    h = [colorsys.rgb_to_hsv(*_rgb(x))[0] * 360 if isinstance(x, str) else x for x in (a, b)]
    return abs((h[0] - h[1] + 180) % 360 - 180)


def _muted(c: str, keep: float = .3) -> str:
    """The colour with most of its hue taken out, as light as it was: a background that doesn't argue with the brand."""
    r = _rgb(c)
    grey = .299 * r[0] + .587 * r[1] + .114 * r[2]
    return _hex(grey + (x - grey) * keep for x in r)


def brand(script: dict) -> list:
    """The colours of the company the episode is about, the main one first ([]: no one company, or none given)."""
    b = script.get("brand")
    got = b.get("colors") or b.get("colours") if isinstance(b, dict) else None
    got = [str(c).strip().lower() for c in (got if isinstance(got, list) else [got])]
    return [c for c in dict.fromkeys(got) if _HEX.fullmatch(c)][:3]


def _in_brand(look: dict, colours: list) -> dict:
    """The look in a company's colours: its own hues step back (walls, light, grade), so the brand's stand out."""
    if not colours:
        return look
    out = {**look, "brand": [_hex(_rgb(c)) for c in colours]}
    if any(map(_coloured, colours)):
        out |= {"walls": [_muted(c) for c in look["walls"]], "floors": [_muted(c, .5) for c in look["floors"]],
                "tint": look["tint"] and _muted(look["tint"]),
                "grade": look["grade"].replace("grayscale(.5)", "grayscale(.2)").replace(" hue-rotate(-6deg)", "")}
    return out


def look_for(slug: str, script: dict) -> dict:
    """The episode's look. The script may ask for one, but not one of the last few episodes' (the writer chose
    "midnight" six episodes out of seven); otherwise the look used longest ago (never used counts as longest),
    ties broken by the episode, so every look comes round in turn."""
    order = []
    p = STATE / "episodes.json"
    if p.exists():
        # (an episode made again has a new slug and the same title: its earlier copy is not a recent episode, or the redo
        # would change its look and no longer match its saved 3D shots)
        order = [e.get("look") for e in json.loads(p.read_text()) if e.get("look") and e.get("slug") != slug
                 and not (e.get("title") and e.get("title") == script.get("title"))]
    colours = brand(script)
    main = next(filter(_coloured, colours), None)
    fits = [n for n in LOOKS if not main or n not in BOARD_HUE or _hue_gap(main, BOARD_HUE[n]) <= 45]
    name = script.get("look")
    if name not in fits or name in order[-RECENT:]:
        ago = {n: next((k for k, x in enumerate(reversed(order)) if x == n), len(order) + 1) for n in fits}
        far = max(ago.values())
        names = sorted(n for n in fits if ago[n] == far)
        name = names[_h(slug) % len(names)]
    return _in_brand({"name": name, **LOOKS[name]}, colours)


def style(look: dict) -> dict:
    """The look's type and accent, as board and diagram data."""
    head, hand, accent, accent_dark, paper, hl = STYLE.get(look.get("name"), STYLE["midnight"])
    out = {"head_font": head, "hand_font": hand, "accent": accent, "accent_dark": accent_dark, "paper": paper, "highlight": hl}
    inks = [c for c in look.get("brand") or [] if _coloured(c)]
    if inks:   # (a company that is only black and white keeps the look's accent: something has to stand out from the ink)
        # a colour too pale to write with (a yellow) leaves the writing to the company's other colour, and marks instead
        pens = sorted(inks, key=lambda c: _contrast(c, PALE) < 2)
        two = pens[1] if len(pens) > 1 else DARK
        marker = next((c for c in inks if _contrast(c, DARK) >= 8), None) or _readable(pens[0], DARK, 8)
        pale = 5.2 if look.get("board") in ("cork", "kraft") else 4   # (a mid-brown board asks for a darker shade)
        out |= {"accent": _readable(pens[0], PALE, pale), "accent_dark": _readable(pens[0], DARK, 5.5),
                "accent2": _readable(two, PALE, pale), "accent2_dark": _readable(two, DARK, 5.5),
                "highlight": "rgba({}, {}, {}, .75)".format(*(round(255 * x) for x in _rgb(marker)))}
        out["pins"] = list(dict.fromkeys([out["accent"], DARK, out["accent2"]]))
    return out


TIMES = {"morning": "day", "noon": "day", "afternoon": "day", "daytime": "day", "sunset": "dusk", "sunrise": "dusk", "dawn": "dusk",
         "twilight": "dusk", "midnight": "night", "nighttime": "night"}
TEXTS = ("sign", "screen", "ticker")
COLOURS = ("accent", "wall", "floor", "signColor", "upper")
_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def _keyed(v):
    """A share (0-1) or its keyframes [[seconds, share], ...], as numbers; None if it is neither."""
    try:
        return [[float(a), float(b)] for a, b in v] or None if isinstance(v, list) else float(v)
    except (TypeError, ValueError):
        return None


_WEAR = re.compile(r"\b(cloth(?:es|ing)|apparel|fashions?|department(?: stores?)?|garments?|denim|jeans|dress(?:es)?|shirts?|shoes?|sneakers?|menswear|womenswear|outfits?)\b", re.I)
_FOOD = re.compile(r"\b(grocer(?:y|ies|s)|supermarkets?|food stores?|dairy|fresh food|produce aisles?)\b", re.I)


def goods(text: str) -> str:
    """What a store in this story sells, by the words used of it: "clothing", "grocery", or "" (nothing says)."""
    wear, food = len(_WEAR.findall(text)), len(_FOOD.findall(text))
    return "" if wear == food else "clothing" if wear > food else "grocery"


def clean(opts: dict) -> dict:
    """A set's options in the shape the renderer draws: one the script got wrong (a time of day there is no sky
    for, a year as a bare number on a sign, a colour by name) stopped the whole render or left a white sky."""
    out = {k: v for k, v in (opts or {}).items() if v is not None}
    if "time" in out:
        t = str(out["time"]).strip().lower()
        out["time"] = TIMES.get(t, t)
        if out["time"] not in ("day", "dusk", "night", "evening"):
            out.pop("time")
    for k in TEXTS:
        if k in out:
            out[k] = "   ".join(map(str, out[k])) if isinstance(out[k], list) else str(out[k])
            if not out[k].strip():
                out.pop(k)
    for k in COLOURS:
        if k in out and not _HEX.fullmatch(str(out[k]).strip()):
            out.pop(k)
    if "products" in out:
        p = out["products"] if isinstance(out["products"], list) else [out["products"]]
        out["products"] = [c for c in p if _HEX.fullmatch(str(c))]
        if not out["products"]:
            out.pop("products")
    if "goods" in out:
        out["goods"] = goods(str(out["goods"])) or "general"
    for k in ("lit", "stacks"):
        if k in out:
            out[k] = None if isinstance(out[k], bool) else _keyed(out[k])
            if out[k] is None:
                out.pop(k)
    return out


SCREENS = ("boardroom", "trading_floor", "concept", "map_room")   # sets whose accent is written or glows on something dark
SCREEN = "#15171c"


def _signs(out: dict, set_name: str, colours: list) -> None:
    """The company's colours on a set's signs and counters. A colour the script chose for someone else's place stays."""
    main = colours[0]
    given = out.get("accent")
    if set_name != "home" and (not given or _coloured(main) and _coloured(given) and _hue_gap(given, main) < 25):   # (a home's accent is its TV's light)
        out["accent"] = main
        ink = next((c for c in colours[1:] if _contrast(c, main) >= 3), None)
        out.setdefault("signColor", ink or max(("#ffffff", DARK), key=lambda c: _contrast(c, main)))


def dress(opts: dict, set_name: str, slug: str, look: dict) -> dict:
    """A set's options for this episode: the look's wall and floor colours (unless the script
    chose them) and a dressing seed, the same for every shot of that set in the episode."""
    v = _h(slug, set_name)
    out = clean(opts)
    out.setdefault("wall", look["walls"][v % len(look["walls"])])
    out.setdefault("floor", look["floors"][(v // 7) % len(look["floors"])])
    out.setdefault("variant", v % 997)
    if look.get("brand"):
        _signs(out, set_name, look["brand"])
    if set_name in SCREENS and out.get("accent"):
        out["accent"] = _readable(out["accent"], SCREEN, 4.5)
    return out
