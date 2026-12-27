"""The episode's signature device: a small element in a corner that changes at every chapter (a counter, a meter, a
clock face or a jar of coins), drawn here with Pillow and laid over the finished picture with ffmpeg.

The script's "device" is {"kind", "label", "stops": [{"chapter", "level" 0-1, "text"}]}. A stop is in force from its chapter's
start until the next stop's chapter. It is hidden in the cold open, over chapter cards, over 3D shots, and over the closing card.
"""
import json
import math
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import looks
from .config import FPS, SCENES
from .episode import Episode

SIZE = (440, 250)
MARGIN = 48
FONT = SCENES / "assets" / "fonts" / "Inter-Variable.ttf"
HEAD = SCENES / "assets" / "fonts" / "Anton-Regular.ttf"
FADE = 0.45


CORNERS = ("top_right", "top_left", "bottom_right", "bottom_left")


def corner(slug: str) -> str:
    """The corner an episode starts from (overlay_args takes another when this one is mostly in use)."""
    return CORNERS[sum(map(ord, slug)) % 3]


def _rgb(hexcolor: str) -> tuple:
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _fit(d, text: str, path: Path, size: int, width: int):
    """The font at the largest size up to `size` that fits `text` in `width` pixels (never cut off at the edge)."""
    while size > 12:
        f = ImageFont.truetype(str(path), size)
        if d.textlength(text, font=f) <= width:
            return f
        size -= 2
    return ImageFont.truetype(str(path), size)


def draw(kind: str, label: str, level: float, text: str, accent: str, out: Path) -> Path:
    """One state of the device as a transparent PNG (SIZE)."""
    w, h = SIZE
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink, paper = (29, 27, 25, 255), (244, 239, 230, 240)
    a = _rgb(accent) + (255,)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=22, fill=paper, outline=ink, width=4)
    lab = (label or "").upper()[:22]
    d.text((24, 16), lab, font=_fit(d, lab, FONT, 26, w - 48), fill=(90, 84, 74, 255))
    if kind == "meter":
        x0, y0, x1, y1 = 24, 78, w - 24, 122
        d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=(214, 207, 192, 255), outline=ink, width=3)
        fill = int((x1 - x0 - 8) * max(0.0, min(1.0, level)))
        if fill > 8:
            d.rounded_rectangle([x0 + 4, y0 + 4, x0 + 4 + fill, y1 - 4], radius=9, fill=a)
        d.text((24, 142), text, font=_fit(d, text, HEAD, 74, w - 48), fill=ink)
    elif kind == "clock":
        cx, cy, r = 92, 142, 78
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 255), outline=ink, width=5)
        for k in range(12):
            ang = k / 12 * 2 * math.pi
            d.line([cx + math.sin(ang) * (r - 14), cy - math.cos(ang) * (r - 14), cx + math.sin(ang) * (r - 4), cy - math.cos(ang) * (r - 4)], fill=ink, width=3)
        turn = (level * 12) % 12
        for length, frac, width, col in ((r - 26, turn / 12, 7, ink), (r - 10, (turn * 12) % 12 / 12, 4, a)):
            ang = frac * 2 * math.pi
            d.line([cx, cy, cx + math.sin(ang) * length, cy - math.cos(ang) * length], fill=col, width=width)
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=ink)
        d.text((196, 118), text, font=_fit(d, text, HEAD, 46 if len(text) > 7 else 74, w - 196 - 20), fill=ink)
    elif kind == "jar":
        jx0, jy0, jx1, jy1 = 36, 70, 156, 232
        d.rounded_rectangle([jx0, jy0, jx1, jy1], radius=22, fill=(235, 242, 245, 200), outline=ink, width=4)
        rows = int(round(max(0.0, min(1.0, level)) * 7))
        for rr in range(rows):
            for cc in range(3 if rr % 2 == 0 else 2):
                x = jx0 + 22 + cc * 34 + (17 if rr % 2 else 0)
                y = jy1 - 22 - rr * 20
                d.ellipse([x - 16, y - 9, x + 16, y + 9], fill=a, outline=ink, width=2)
        d.rectangle([jx0 + 12, jy0 - 14, jx1 - 12, jy0 + 2], fill=ink)
        d.text((176, 118), text, font=_fit(d, text, HEAD, 46 if len(text) > 7 else 74, w - 176 - 20), fill=ink)
    else:   # counter
        d.text((24, 84), text, font=_fit(d, text, HEAD, 74 if len(text) <= 8 else 46, w - 48), fill=ink)
        n = max(1, int(round(level * 10))) if level > 0 else 0   # (nothing is nothing, as on the meter and in the jar)
        for k in range(10):
            d.rectangle([24 + k * 40, 192, 24 + k * 40 + 30, 208], fill=a if k < n else (214, 207, 192, 255), outline=ink, width=2)
    img.save(out)
    return out


def spans(script: dict, timeline: list) -> list:
    """[(stop, start seconds, end seconds)]: when each stop shows. The cold open, the chapter cards and the closing
    card are left out."""
    dev = script.get("device")
    if not isinstance(dev, dict) or not dev.get("stops"):
        return []
    # only stops whose chapter has beats: a stop for a missing chapter left the one before it running to the end,
    # under every later stop
    stops = sorted((s for s in dev["stops"] if starts_of(timeline, s["chapter"])), key=lambda s: s["chapter"])
    ends = {}
    for t in timeline:
        c = t["chapter"]
        ends[c] = max(ends.get(c, 0), t["start"] + t["seconds"])
    out = []
    for k, st in enumerate(stops):
        ch = st["chapter"]
        starts = [t["start"] for t in timeline if t["chapter"] == ch]
        if not starts:
            continue
        a = min(starts)
        nxt = stops[k + 1]["chapter"] if k + 1 < len(stops) else None
        b = min(starts_of(timeline, nxt)) if nxt is not None and starts_of(timeline, nxt) else max(ends.values())
        out.append((st, round(a, 3), round(b, 3)))
    return out


def starts_of(timeline: list, chapter: int) -> list:
    return [t["start"] for t in timeline if t["chapter"] == chapter]


def cards(script: dict, beats: list, timeline: list) -> list:
    """The times chapter cards and the closing card are on screen: [(a, b)]."""
    from .render import is_chapter_card
    by = {t["id"]: t for t in timeline}
    out = []
    for ci, bi, b in beats:
        t = by.get(b.get("id"))
        if t and (is_chapter_card(b) or b.get("id") == "outro"):
            out.append((t["start"], t["start"] + t["seconds"]))
    return out


def _place(where: str, vw: int, vh: int) -> tuple:
    """A corner's top-left pixel for the device in a vw x vh picture."""
    return (vw - SIZE[0] - MARGIN if where.endswith("right") else MARGIN,
            MARGIN if where.startswith("top") else vh - SIZE[1] - MARGIN)


def quiet_spans(video: Path, x: int, y: int, w: int, h: int, step: float = .25) -> list:
    """[(a, b)]: the stretches of `video` where this one box is empty (see quiet_boxes)."""
    return quiet_boxes(video, [(x, y)], w, h, step)[0]


def quiet_boxes(video: Path, places: list, w: int, h: int, step: float = .25) -> list:
    """For each (x, y) in places, [(a, b)]: the stretches of `video` where a w x h box there holds nothing but plain
    background (no text, no card, no person, no chart), measured on the finished picture. The device may only sit there,
    so it never covers anything a check has passed."""
    import numpy as np
    sw, sh, n = 88, 50, len(places)
    cut = "".join(f";[s{i}]crop={w}:{h}:{x}:{y},scale={sw}:{sh},format=gray[o{i}]" for i, (x, y) in enumerate(places))
    join = "".join(f"[o{i}]" for i in range(n)) + (f"vstack={n}" if n > 1 else "null")
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-an", "-filter_complex",
                          f"[0:v]fps={1 / step},split={n}" + "".join(f"[s{i}]" for i in range(n)) + cut + f";{join}[o]",
                          "-map", "[o]", "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=600).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, n, sh, sw).astype(np.float32)
    # Paper is shaded towards the edges of the picture, some looks far more than others: on one episode's blank paper the
    # shading alone spread wider than the limit, no corner was ever "empty" and the device never showed. So the smooth
    # shading (a curved surface fitted to the box) is taken off before the spread of tones is measured.
    yy, xx = np.mgrid[-1:1:sh * 1j, -1:1:sw * 1j]
    base = np.stack([np.ones_like(xx), xx, yy, xx * yy, xx * xx, yy * yy], -1).reshape(-1, 6).astype(np.float32)
    fit = np.linalg.pinv(base)
    spans = []
    for i in range(n):
        out, start = [], None
        for k, f in enumerate(frames[:, i]):
            # busy: any edge (text strokes, card borders) or tones that vary beyond smooth shading; paper grain is not
            edges = max(np.abs(np.diff(f, axis=0)).max(), np.abs(np.diff(f, axis=1)).max())
            quiet = edges < 26
            if quiet:
                v = f.reshape(-1)
                lo, hi = np.percentile(v - base @ (fit @ v), (2, 98))
                quiet = hi - lo < 24
            t = k * step
            if quiet and start is None:
                start = t
            if not quiet and start is not None:
                out.append((start, t - step))
                start = None
        if start is not None:
            out.append((start, len(frames) * step))
        spans.append(out)
    return spans


def _shown(a: float, b: float, hide: list, quiet: list) -> list:
    """The parts of (a, b) the device is drawn in: outside the cards, inside the quiet stretches, each with room to
    fade in and out fully (a margin of one fade on each side), and long enough to be worth showing."""
    parts = []
    for qa, qb in quiet:
        lo, hi = max(a, qa + FADE), min(b, qb - FADE)
        if hi - lo <= 0:
            continue
        cuts = sorted((ca, cb) for ca, cb in hide if cb > lo and ca < hi)
        cur = lo
        for ca, cb in cuts:
            if ca - FADE > cur:
                parts.append((cur, ca - FADE))
            cur = max(cur, cb + FADE)
        if hi > cur:
            parts.append((cur, hi))
    return [(p, q) for p, q in parts if q - p >= 2.5]


SHOW_S, MIN_SHOW_S = 6.0, 3.0   # how long the device stays up each time, and the least worth showing


def _values(text: str) -> list:
    """The amounts in a text ('$27 billion', '26.6B', '1.2 million') as numbers."""
    from .shots import _amount
    out = []
    for m in re.finditer(r"\$?\d[\d,]*(?:\.\d+)?\s*(?:thousand|million|billion|trillion|[bmt]n\b|[kmbt]\b)?", str(text or ""), re.I):
        v = _amount(m.group(0).replace("$", ""))
        if v:
            out.append((float(v), m.start()))
    return out


_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if i > 1}
_TWO = {t + o: _TENS[t] + _ONES[o] for t in _TENS for o in _ONES if 0 < _ONES[o] < 10}   # ("twenty-six", one word)
_NUM = {*_ONES, *_TENS, *_TWO}
_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}


def _spoken(words: list) -> list:
    """(number, index of its first word) of each amount said in words: see _spoken_spans."""
    return [(v, i) for v, i, _ in _spoken_spans(words)]


def _joins(w: list, j: int, before: str) -> bool:
    """Whether the "and" at w[j] is inside a number ("two hundred and fifty", "two thousand and eight") and not between
    two of them ("between two hundred and three hundred", "two hundred and one of them")."""
    k = j + 1
    while k < len(w) and (w[k] in _NUM or w[k] == "hundred" or w[k] in _SCALE):
        k += 1
    after = w[j + 1:k]
    if not after or after[0] not in _NUM or "hundred" in after or (after == ["one"] and w[k:k + 1] == ["of"]):
        return False
    if w[j - 1] == "thousand":
        return not any(x in _SCALE for x in after) and before != "between"
    return w[j - 1] == "hundred" and (before != "between" or (w[k:k + 1] == ["and"] and w[k + 1:k + 2] and w[k + 1] in _NUM))


def _spoken_spans(words: list, before: str = "") -> list:
    """The amounts said in words ('twenty six point six billion', 'thirty four and a half billion') as
    (number, index of its first word, index after its last): the narration spells its figures out for the voice.
    before: the word said just before them."""
    w = [re.sub(r"[^a-z0-9]", "", str(x).lower()) for x in words]   # ("billion." at the end of a sentence)
    ends = [bool(re.search(r"[,.!?;:]\W*$", str(x))) for x in words]   # a pause ends a number ("in twenty twenty, five hundred million")
    out, i, last = [], 0, 0
    while i < len(w):
        if w[i] not in _NUM:
            i += 1
            continue
        start, total, cur, j = i, 0.0, 0.0, i
        while j < len(w):
            x = w[j]
            if j > start and ends[j - 1]:
                break
            if (x in _TENS or x in _TWO) and cur % 100 == 0 and (j == start or w[j - 1] in ("hundred", "and") or w[j - 1] in _SCALE):
                cur += _TENS.get(x) or _TWO[x]
            elif x in _ONES and (cur % 10 == 0 and (j == start or (w[j - 1] in _TENS and _ONES[x] < 10) or w[j - 1] in ("hundred", "and") or w[j - 1] in _SCALE)):
                cur += _ONES[x]
            elif x == "hundred" and cur:
                cur *= 100
            elif x == "point" and j + 1 < len(w) and w[j + 1] in _ONES:
                k, frac = j + 1, ""
                while k < len(w) and w[k] in _ONES and _ONES[w[k]] < 10:
                    frac, k = frac + str(_ONES[w[k]]), k + 1
                cur, j = cur + float("0." + frac), k - 1
            elif x == "and" and w[j + 1:j + 3] == ["a", "half"]:
                if w[j - 1] in _SCALE:   # ("one million and a half" is 1.5 million)
                    total += .5 * _SCALE[w[j - 1]]
                else:
                    cur += .5
                j += 2
            elif x == "and" and _joins(w, j, w[start - 1] if start else before):
                pass
            elif x in _SCALE and (cur or total):
                total, cur = total + (cur or 1) * _SCALE[x], 0.0
            else:
                break
            j += 1
        if not total and cur != int(cur) and last:   # '... thirty five billion ... down to twenty six point six'
            total, cur = cur * last, 0.0
        last = next((_SCALE[x] for x in reversed(w[start:j]) if x in _SCALE), last)
        out.append((total + cur, start, max(j, start + 1)))
        i = max(j, i + 1)
    return out


def figures(text: str) -> str:
    """The narration's line as it is written on screen: 'seven hundred and seventy million dollars' -> '$770 million',
    'twenty twenty one' -> '2021', 'sixty point six percent' -> '60.6%'. Small counts stay words."""
    text = re.sub(r"\ba hundred(?= (?:and (?:" + "|".join([*_ONES, *_TENS]) + r")|thousand|million|billion|percent|dollars)\b)", "one hundred", str(text or ""), flags=re.I)
    text = "".join(_figures(p) for p in re.split(r"([,.;:!?…]+(?:\s+|$))", text))
    return re.sub(r"(\$\d+) and (\d\d) cents", r"\1.\2", text)


def _two(w: list, i: int) -> tuple | None:
    """A number from 10 to 99 (or "oh five") said from w[i]: (value, index after it)."""
    if i < len(w) and w[i] in _TWO:
        return _TWO[w[i]], i + 1
    if w[i:i + 1] == ["oh"] and i + 1 < len(w) and 0 < _ONES.get(w[i + 1], 0) < 10:
        return _ONES[w[i + 1]], i + 2
    if i < len(w) and w[i] in _TENS:
        if i + 1 < len(w) and 0 < _ONES.get(w[i + 1], 0) < 10:
            return _TENS[w[i]] + _ONES[w[i + 1]], i + 2
        return _TENS[w[i]], i + 1
    return (_ONES[w[i]], i + 1) if i < len(w) and _ONES.get(w[i], 0) >= 10 else None


_ORDINALS = set("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
                "sixteenth seventeenth eighteenth nineteenth twentieth thirtieth fortieth fiftieth sixtieth seventieth eightieth "
                "ninetieth hundredth thousandth millionth billionth".split())
_YEARS = {"seventeen": 1700, "eighteen": 1800, "nineteen": 1900, "twenty": 2000}


def _year_at(w: list, i: int) -> tuple | None:
    """A year said from w[i] ("nineteen ninety nine", "twenty oh eight"): (year, index after it)."""
    two = _two(w, i + 1) if w[i] in _YEARS else None
    if not two or (_YEARS[w[i]] < 1900 and two[0] < 20 and w[i + 1] != "oh"):   # ("seventeen eighteen year olds")
        return None
    # "in twenty twenty two hundred stores": the two goes with its hundred
    for v, end in [two] + ([(_TENS[w[i + 1]], i + 2)] if w[i + 1] in _TENS else []):
        if end >= len(w) or w[end] not in ("hundred", "point", "percent", "dollars", "cents", *_SCALE):
            return _YEARS[w[i]] + v, end
    return None


def _figures(part: str) -> str:
    raw = part.split(" ")
    w = [re.sub(r"[^a-z0-9]", "", x.lower()) for x in raw]
    out, i = [], 0

    def put(text: str, a: int, b: int) -> None:   # in place of raw[a:b], with the quote marks or brackets round it
        lead, tail = re.match(r"[^\w$]*", raw[a])[0], re.search(r"[^\w%]*$", raw[b - 1])[0]
        out.append(lead + text + (tail if lead or tail not in ("'", "\u2019") else ""))   # (not "dollars'" its apostrophe)

    while i < len(raw):
        year = _year_at(w, i)
        if year:
            put(str(year[0]), i, year[1])
            i = year[1]
            continue
        v, a, b = next((s for s in _spoken_spans(w[i:], w[i - 1] if i else "") if s[1] == 0), (None, 0, 0)) if w[i] in _NUM else (None, 0, 0)
        if v is None:
            out.append(raw[i])
            i += 1
            continue
        unit = w[i + b] if i + b < len(w) else ""
        as_said = lambda k: 0 <= k < i and w[k] in _NUM and out[k - i] == raw[k]   # the word at k is a number left in words
        # numbers said one after the other ("seven thirty", "fifty fifty", "seven forty seven") are a time, a name or a
        # score, not amounts; and a range keeps one form ("two to three hundred dollars", never "two to $300")
        if unit in _NUM or as_said(i - 1) or w[i - 1:i] == ["point"] \
                or (w[i - 1:i] in (["to"], ["or"]) and as_said(i - 2)) or (w[i - 1:i] == ["and"] and w[i - 3:i - 2] == ["between"] and as_said(i - 2)):
            out += raw[i:i + b]
            i += b
            continue
        if unit in _ORDINALS or (unit == "and" and i + b + 1 < len(w) and w[i + b + 1] in _ORDINALS) or (unit.endswith("ies") and unit[:-3] + "y" in _TENS) \
                or (v < 13 and v == int(v) and unit not in ("percent", "dollars")):
            out.append(raw[i])
            i += 1
            continue
        big = next((k for k in ("trillion", "billion", "million") if v >= _SCALE[k]), None)
        n = f"{v / _SCALE[big]:.10g} {big}" if big else f"{v:,.10g}" if v >= 10000 or not 1900 <= v < 2100 else f"{v:g}"
        n = f"${n}" if unit == "dollars" else f"{n}%" if unit == "percent" else n
        end = i + b + (unit in ("dollars", "percent"))
        put(n, i, end)
        i = end
    return " ".join(out)


def reveal(text: str, a: float, b: float, timeline: list, beats: dict, timing: dict, label: str = "") -> float:
    """When, between a and b (its chapter), the device's figure is first said or put on screen: the word that says it,
    or the beat whose graphic shows it. Without either, the chapter's last third (after its sums, not before)."""
    want = _values(text)
    if not want:
        return a + (b - a) * 2 / 3
    v = want[0][0]
    close = lambda x: abs(x - v) <= .04 * abs(v)   # ($26.6B said as '$26.6 billion', or rounded to '$27 billion')
    # a line that names what the device counts comes first ('the debt was still $26.6B', not '$26.6B in sales')
    key = str(label or "").strip().lower()
    names = lambda t: bool(key) and key in str((beats.get(t["id"]) or {}).get("say") or "").lower()
    for t in sorted((t for t in timeline if a - .01 <= t["start"] < b), key=lambda t: (not names(t), t["start"])):
        beat = beats.get(t["id"]) or {}
        say = str(beat.get("say") or "")
        words = (timing.get(t["id"]) or {}).get("words") or []
        said = next((k for x, k in _spoken([w for w, _ in words]) if close(x)), None)   # the voice's own words, spelled out
        if said is not None:
            return t["start"] + float(words[said][1])
        if next((k for x, k in _spoken(say.split()) if close(x)), None) is not None:
            return t["start"] + .5
        hit = next((pos for x, pos in _values(say) if close(x)), None)
        if hit is not None:
            words = (timing.get(t["id"]) or {}).get("words") or []
            head = re.sub(r"[^0-9]", "", say[hit:hit + 12])[:2]   # the word that starts the figure
            n = max(0, len(say[:hit].split()) - 2)   # from about where it falls in the line: not a year said before it
            w = next((ws for w, ws in words[n:] + words[:n] if head and head in re.sub(r"[^0-9]", "", str(w))), None)
            return t["start"] + (w if w is not None else 0.0)
        if any(close(x) for x, _ in _values(json.dumps(beat.get("shot") or {}))):
            return t["start"] + 1.0
    for t in timeline:   # said in an earlier chapter (the reading this chapter starts from): up from its start
        beat = beats.get(t["id"]) or {}
        if t["start"] < a and any(close(x) for x, _ in _spoken(str(beat.get("say") or "").split()) + _values(beat.get("say"))):
            return a
    return a + (b - a) * 2 / 3


def _named(kind: str, timeline: list, timing: dict) -> list:
    """When the narrator names the device ("the jar"): just before the word. Not a counter: a shop has one too."""
    if kind == "counter":
        return []
    out = []
    for t in timeline:
        words = [re.sub(r"[^a-z]", "", str(w).lower()) for w, _ in (timing.get(t["id"]) or {}).get("words") or []]
        out += [max(t["start"], t["start"] + float(timing[t["id"]]["words"][i][1]) - .4)
                for i, w in enumerate(words) if w == kind and words[i - 1:i] in (["the"], ["that"], ["this"], ["our"])]
    return out


def overlay_args(ep: Episode, video: Path) -> tuple | None:
    """(extra ffmpeg inputs, filter_complex, the output label) to put the device over `video`, or None without one."""
    script = ep.load("script.json")
    timeline = ep.load("timeline.json")
    sp = spans(script, timeline)
    if not sp:
        return None
    dev = script["device"]
    look = looks.look_for(ep.slug, script)
    accent = looks.style(look)["accent"]
    from . import cinema
    hide = cards(script, ep.beats(), timeline) + cinema.covered(ep)   # (nor over a 3D shot: its dark corners count as empty)
    vw, vh = (int(v) for v in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                               "stream=width,height", "-of", "csv=p=0", str(video)],
                                              capture_output=True, text=True, check=True).stdout.strip().split(",")[:2])
    folder = ep.path("build", "device")
    folder.mkdir(parents=True, exist_ok=True)
    from .episode import beat_id
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    timing = ep.load("audio/timing.json") if ep.has("audio/timing.json") else {}

    def plan(quiet: list) -> list:
        """[(stop's number, start, end)]: the device's appearances in a corner that is empty in these stretches."""
        out, last = [], None
        for k, (st, a, b) in enumerate(sp):
            text = str(st.get("text", ""))
            # once a chapter, from the moment its figure is said (or shown), for a steady SHOW_S: it came up at
            # random-looking times and for random lengths, and "$27B" before the sums that make it were done
            at = max(a, min(reveal(text, a, b, timeline, beats, timing, dev.get("label", "")), b - SHOW_S))   # said in the last seconds: still a full show
            # and whenever the narrator speaks of it by name ("watch the jar"), from just before the word: with this
            # chapter's reading, or the one before it while this one's figure is still to come
            asks = ([] if text == last else [(at, k)]) + [(t, k if t >= at else k - 1) for t in _named(dev["kind"], timeline, timing)
                                                          if a <= t < b and (t >= at or k)]   # (text == last: it was shown the chapter before)
            for want, which in sorted(asks):
                if out and want < out[-1][2] + 2 and which == out[-1][0]:   # still up, or only just gone: it stays on
                    was, end = out[-1][1:]
                    out[-1] = next(((which, was, max(end, min(pb, want + SHOW_S / 2))) for pa, pb in _shown(was, b, hide, quiet)
                                    if pa <= was and pb >= want), out[-1])
                    continue
                late = b if (want, which) == (at, k) else want + 2.5   # (seconds after its name is said is no longer that moment)
                start = max(want, out[-1][2] + 2 * FADE) if out else want
                part = next(((pa, min(pb, pa + SHOW_S)) for pa, pb in _shown(start, b, hide, quiet)
                             if pb - pa >= MIN_SHOW_S and pa <= late), None)
                if part:
                    out.append((which, *part))
                    last = str(sp[which][0].get("text", ""))
        return out
    # the episode's own corner, unless another is empty for more of the chapters (its boards fill some corners more)
    own = corner(ep.slug)
    order = [own] + [c for c in CORNERS if c != own]
    plans = [plan(q) for q in quiet_boxes(video, [_place(c, vw, vh) for c in order], *SIZE)]
    best = max(range(len(order)), key=lambda i: (len({k for k, *_ in plans[i]}), len(plans[i]), -i))
    where, (px, py) = order[best], _place(order[best], vw, vh)
    pngs = {k: draw(dev["kind"], dev.get("label", ""), float(sp[k][0].get("level", .5)), str(sp[k][0].get("text", "")), accent,
                    folder / f"stop{k}.png") for k, *_ in plans[best]}
    shows = [(pngs[k], a, b) for k, a, b in plans[best]]   # every appearance fades in and out in full, never a cut on or off
    if not shows:
        # loud, not a line in passing: the episode airs without its signature element
        print("::warning::The corner badge is not in this episode: no corner is ever clear long enough", flush=True)
        return None
    track = badge_track(shows, _duration(video), folder / "track.mov")
    print(f"  device: shown {len(shows)} times in the {where.replace('_', ' ')} corner, only where it covers nothing", flush=True)
    # one corner-sized track on the picture's own clock: an input per appearance, each moved to its time, froze
    # ffmpeg for good on a GitHub runner (at the same frame every time; never here)
    return ["-i", str(track)], f"[1:v]format=rgba[d];[0:v][d]overlay=x={px}:y={py}:eof_action=pass[v]", "v"


def _duration(video: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1",
                                 str(video)], capture_output=True, text=True, check=True).stdout.split()[0])


def badge_track(shows: list, seconds: float, out: Path) -> Path:
    """[(png, start, end)] -> a transparent SIZE video `seconds` long at FPS: each still faded in and out over its
    stretch, nothing elsewhere. Frames are written straight to ffmpeg (no filter graph to stall)."""
    import numpy as np
    w, h = SIZE
    n = int(round(seconds * FPS))
    blank = bytes(w * h * 4)
    imgs = {png: np.asarray(Image.open(png).convert("RGBA").resize((w, h)), np.float32) for png, _, _ in shows}
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(FPS),
                             "-i", "-", "-c:v", "qtrle", str(out)], stdin=subprocess.PIPE)
    try:
        cur = sorted(shows, key=lambda s: s[1])
        for k in range(n):
            t = k / FPS
            hit = next(((png, a, b) for png, a, b in cur if a <= t < b), None)
            if not hit:
                proc.stdin.write(blank)
                continue
            png, a, b = hit
            f = min(1.0, (t - a) / FADE, (b - t) / FADE)
            px = imgs[png].copy()
            px[..., 3] *= max(0.0, f)
            proc.stdin.write(px.astype(np.uint8).tobytes())
        proc.stdin.close()
        if proc.wait(timeout=300):
            raise RuntimeError("ffmpeg could not write the device track")
    finally:
        if proc.poll() is None:
            proc.kill()
    return out


def apply(ep: Episode, video: Path, audio: Path, final: Path, enc: list) -> bool:
    """video + audio -> final with the device over it. False (and nothing written) when the episode has no device."""
    spec = overlay_args(ep, video)
    if not spec:
        return False
    inputs, graph, label = spec
    # progress every 30 s so a slow encode shows in the log; a stuck one is killed and the caller joins without the device
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-stats_period", "30", "-stats", "-y", "-i", str(video), *inputs, "-i", str(audio), "-filter_complex", graph,
                    "-map", f"[{label}]", "-map", f"{inputs.count('-i') + 1}:a", *[a for a in enc if a != "-an"],   # -an drops the mapped audio
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(final)],
                   check=True, timeout=900)
    return True
