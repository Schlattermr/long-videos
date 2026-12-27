"""Each episode gets its own look, so episodes don't all feel the same with only the story
changed: a colour grade and light tint over the 3D, a wall and floor palette the sets draw
from, and a board surface. Sets are also dressed differently per episode (a variant seed per
set: which plants, pictures, shelves and lamps, and where).

The script may name a look ("look": "noir"); otherwise one is picked per episode, never the
same as the previous episode's.
"""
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
    name = script.get("look")
    if name not in LOOKS or name in order[-RECENT:]:
        ago = {n: next((k for k, x in enumerate(reversed(order)) if x == n), len(order) + 1) for n in LOOKS}
        far = max(ago.values())
        names = sorted(n for n in LOOKS if ago[n] == far)
        name = names[_h(slug) % len(names)]
    return {"name": name, **LOOKS[name]}


def style(look: dict) -> dict:
    """The look's type and accent, as board and diagram data."""
    head, hand, accent, accent_dark, paper, hl = STYLE.get(look.get("name"), STYLE["midnight"])
    return {"head_font": head, "hand_font": hand, "accent": accent, "accent_dark": accent_dark, "paper": paper, "highlight": hl}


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


def dress(opts: dict, set_name: str, slug: str, look: dict) -> dict:
    """A set's options for this episode: the look's wall and floor colours (unless the script
    chose them) and a dressing seed, the same for every shot of that set in the episode."""
    v = _h(slug, set_name)
    out = clean(opts)
    out.setdefault("wall", look["walls"][v % len(look["walls"])])
    out.setdefault("floor", look["floors"][(v // 7) % len(look["floors"])])
    out.setdefault("variant", v % 997)
    return out
