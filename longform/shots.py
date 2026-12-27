"""Shot checks before anything is rendered (no Claude, no cost): every beat's shot is put in the
shape the renderers draw correctly. Unknown sets, marks, poses, props and item types are mapped
to the closest real one; people not in the cast are matched by name or dropped; two people on
one spot are moved apart; numbers written as text are split into prefix, value and suffix; card
titles are filled in; charts, timelines and lists get the structure the board expects.

The valid names are read from the renderers' own source (remotion/src/lowpoly, scenes/board.html),
so a set or pose added there is valid here at once.

lint(ep) fixes script.json and writes shots.json (what was changed). fix_shot() does one shot
(also used on the visual check's repairs); fallback() is the plain shot that always renders.
"""
import difflib
import json
import math
import re
from functools import lru_cache

from .config import ROOT, SCENES
from . import looks, variety
from .episode import Episode, beat_id, num

REMOTION = ROOT / "remotion" / "src" / "lowpoly"
BOARD_TYPES = {"photo", "note", "stamp", "sticky", "quote", "number", "dots", "chart", "timeline", "list", "compare",
               "chapter", "title", "strike", "article"}
MOTIFS = ("lock", "chip", "network", "money", "data")   # the concept set's ideas (Concept.tsx)
OVERLAY_TYPES = {"label", "tag", "counter", "stamp", "sticky", "checklist", "title"}
CAMERA = {"wide", "medium", "close", "two_shot", "over_shoulder", "low", "high"}
MOVES = {"push", "pull", "pan_left", "pan_right", "orbit", "crane_up", "crane_down", "still"}
HOLDS = {"phone", "briefcase", "newspaper", "coffee", "cash", "folder"}
PLACES = ("top", "top_left", "top_right", "bottom", "bottom_left", "bottom_right", "left", "right", "center")   # an overlay's (Segment.tsx)
MAX_ITEMS = 3
MAX_NODES, MAX_LINKS = 6, 7      # a money-flow diagram stays readable
MAX_PLACES, MAX_ROUTES, MAX_COUNTRIES = 6, 4, 6
MAX_EVENTS, MAX_POINTS, MAX_BARS, MAX_NOTES = 8, 16, 8, 3
MAX_PEOPLE, MAX_STRINGS, MAX_STACKS, MAX_LINES = 7, 9, 4, 14
MAX_RECEIPT, MAX_PARTS, MAX_ROWS, MAX_HEADLINES, MAX_FINE, MAX_SIDE, MAX_ZONES, MAX_ARROWS = 8, 6, 8, 6, 8, 4, 8, 6
DOC_STYLES = ("memo", "letter", "email", "receipt", "contract")
# the full-screen graphics (drawn by scenes/diagram.html), beside the 3D scenes and the board
GRAPHIC_KINDS = ("flow", "map", "timeline", "chart", "web", "stack", "document",
                 "split", "sheet", "headlines", "fineprint", "versus", "scale", "blueprint",
                 "thread", "broadcast", "desktop", "comic")   # the last four: another medium for a chapter (variety.MEDIA)
KIND_ALIASES = {"text_thread": "thread", "texts": "thread", "chat": "thread", "imessage": "thread", "sms": "thread",
                "news_broadcast": "broadcast", "tv_news": "broadcast", "newscast": "broadcast", "tv_broadcast": "broadcast",
                "retro_desktop": "desktop", "computer": "desktop", "win98": "desktop", "old_computer": "desktop",
                "comic_strip": "comic", "comics": "comic", "panels": "comic", "archive": "footage", "archival": "footage",
                "archive_footage": "footage", "stock_footage": "footage", "film": "footage", "thread": "thread",
                "broadcast": "broadcast", "desktop": "desktop", "comic": "comic", "footage": "footage",
                "flow": "flow", "money_flow": "flow", "moneyflow": "flow", "diagram": "flow", "flowchart": "flow",
                "flow_chart": "flow", "sankey": "flow", "money": "flow", "map": "map", "world_map": "map", "globe": "map",
                "geo": "map", "route": "map", "routes": "map", "scene": "scene", "board": "board",
                "timeline": "timeline", "history": "timeline", "chronology": "timeline", "dates": "timeline",
                "chart": "chart", "graph": "chart", "line_chart": "chart", "bar_chart": "chart", "bars": "chart",
                "web": "web", "connections": "web", "network": "web", "string_board": "web", "relationships": "web",
                "org_chart": "web", "red_string": "web",
                "stack": "stack", "stacks": "stack", "cash_stack": "stack", "money_stack": "stack", "cash": "stack",
                "document": "document", "doc": "document", "memo": "document", "receipt": "document", "letter": "document",
                "email": "document", "contract": "document",
                "split": "split", "your_receipt": "split", "breakdown": "split", "where_money_goes": "split", "receipt_split": "split",
                "sheet": "sheet", "spreadsheet": "sheet", "math": "sheet", "calculation": "sheet", "the_math": "sheet",
                "headlines": "headlines", "headline_wall": "headlines", "news_wall": "headlines", "clippings": "headlines",
                "fineprint": "fineprint", "fine_print": "fineprint", "magnifier": "fineprint", "small_print": "fineprint", "clause": "fineprint",
                "versus": "versus", "two_sides": "versus", "claim_vs_evidence": "versus", "split_screen": "versus", "vs": "versus",
                "scale": "scale", "scale_ladder": "scale", "how_big": "scale", "size": "scale",
                "blueprint": "blueprint", "floor_plan": "blueprint", "floorplan": "blueprint", "plan": "blueprint", "layout": "blueprint"}
# Words Claude sometimes uses for a real name (checked before the closest-spelling match).
ALIASES = {"graph": "chart", "line_chart": "chart", "bar_chart": "chart", "image": "photo", "picture": "photo",
           "text": "note", "handwriting": "note", "headline": "article", "newspaper": "article",
           "news": "article", "clipping": "article", "news_article": "article", "press": "article", "card": "note", "stat": "number", "figure": "number",
           "big_number": "number", "counter": "number", "checklist": "list", "bullets": "list", "versus": "compare",
           "vs": "compare", "comparison": "compare", "dates": "timeline", "chapter_card": "chapter", "title_card": "title",
           "crossed_out": "strike", "angry": "hands_hips", "frustrated": "hands_hips", "sad": "slump", "defeated": "slump",
           "upset": "head_in_hands", "happy": "laugh", "celebrate": "cheer", "victory": "arms_up", "clapping": "clap", "applause": "clap", "applaud": "clap",
           "nodding": "nod", "agree": "nod", "hands_in_pockets": "pockets", "leaning": "lean", "reading": "read",
           "hands_behind_back": "behind_back", "waiting": "clasp", "listening": "clasp", "embarrassed": "facepalm",
           "counting": "count", "listing": "count", "fist_pump": "cheer", "surprised": "shocked",
           "talk": "pitch", "talking": "pitch", "explain": "present", "explaining": "present", "presenting": "present",
           "thinking": "think", "worried": "think", "sitting": "sit", "walking": "walk", "pointing": "point",
           "typing": "type", "on_phone": "phone", "calling": "phone", "waving": "wave", "arms_crossed": "crossed",
           "shake_hands": "handshake", "closeup": "close", "close_up": "close", "zoom": "push", "zoom_in": "push",
           "zoom_out": "pull", "dolly_in": "push", "dolly_out": "pull", "static": "still", "pan": "pan_right",
           "centre": "center", "middle": "center", "money": "cash", "computer": "laptop", "newspaper_stack": "newspaper",
           "cash_stack": "cash", "money_stack": "cash", "box": "boxes", "suitcase": "briefcase", "television": "tv",
           "supermarket": "store", "shop": "store", "mall": "store", "stage": "keynote", "courthouse": "courtroom",
           "harbor": "port", "harbour": "port", "dock": "port", "airplane": "jet", "private_jet": "jet", "living_room": "home",
           "house": "home", "laboratory": "lab", "conference_room": "boardroom", "meeting_room": "boardroom",
           "server_room": "data_center", "stock_exchange": "trading_floor", "tv_studio": "newsroom", "press_room": "press_conference",
           "diner": "restaurant", "cafe": "restaurant", "bar": "restaurant", "police_station": "interrogation"}
SURE = 0.78   # how close a misspelt set, pose or object must be: a "contract" was drawn as a crate, a chair as a car
BASE_MARKS = ["left", "center", "right", "back_left", "back_right"]
ROLE_SEATS = {"judge", "suspect", "detective"}   # a seat that says who someone is: only for whoever the script puts there
SCENE_SHARE = 0.2   # at most this share of the narration over 3D scenes


@lru_cache(None)
def catalogue() -> dict:
    """{"sets": {set: [marks]}, "poses": [...], "props": [...]} from the renderer's source."""
    sets_src = (REMOTION / "Sets.tsx").read_text()
    body = sets_src[sets_src.index("export const SETS"):] + (REMOTION / "MoreSets.tsx").read_text().split("export const MORE_SETS", 1)[-1]
    sets, spots, seats = {}, {}, {}
    num = r"(-?[\d.]+)"
    base = re.search(r"const M = \(o[^)]*\) => \(\{(.*?)\.\.\.o\}\)", sets_src).group(1)
    base_xy = {k: (float(x), float(z)) for k, x, z in re.findall(rf"(\w+): \[{num}, {num}", base)}
    for m in re.finditer(r"^\s*(\w+): \{(.*?)marks: M\(\{(.*?)\}\)(.*)$", body, re.M):
        name, own = m.group(1), m.group(3)
        sets[name] = list(dict.fromkeys(BASE_MARKS + re.findall(r"(\w+): \[", own)))
        spots[name] = {**base_xy, **{k: (float(x), float(z)) for k, x, z in re.findall(rf"(\w+): \[{num}, {num}", own)}}
        st = re.search(r"seats: \{(.*?)\}", m.group(2) + m.group(4))
        seats[name] = re.findall(r"(\w+): ", st.group(1)) if st else []
    poses = re.findall(r"'(\w+)'", re.search(r"export const POSES[^=]*=\s*\[(.*?)\];",
                                              (REMOTION / "Person.tsx").read_text(), re.S).group(1))
    props = re.findall(r"'(\w+)'", re.search(r"export const PROP_TYPES\s*=\s*\[(.*?)\];",
                                              (REMOTION / "Variety.tsx").read_text(), re.S).group(1))
    board = set(re.findall(r"^  (\w+)\(it, b", (SCENES / "board.html").read_text(), re.M)) or BOARD_TYPES
    # which marks can be walked between (the sets' floor plans, made by remotion/floorplan.mjs)
    fp = REMOTION / "floorplan.json"
    plans = json.loads(fp.read_text()).get("sets", {}) if fp.exists() else {}
    islands = {k: v.get("island", {}) for k, v in plans.items()}
    return {"sets": sets, "spots": spots, "seats": seats, "poses": poses, "props": props, "board": board, "islands": islands}


def _closest(word, choices, default, cutoff: float = 0.6):
    w = str(word or "").strip().lower().replace(" ", "_").replace("-", "_")
    if w in choices:
        return w
    if ALIASES.get(w) in choices:
        return ALIASES[w]
    hit = difflib.get_close_matches(w, list(choices), n=1, cutoff=cutoff)
    return hit[0] if hit else default


def _signed(v) -> str:
    """A number's text with its minus a plain "-" right before the digits ("-$125M", "−$125M" -> "$-125M")."""
    return re.sub(r"^(\D*?)(?<!\w)[-−–]([$£€]?)(?=[\d.])", r"\1\2-", str(v or ""))


# a model, code or quarter with a number in it ("F-150", "COVID-19", "A380", "Q3 2024"): a name, never an amount to count up to
_NAME = re.compile(r"\s*(?:[A-Za-z][A-Za-z ]*-\d|(?![xX]\d)[A-Za-z]\d)")
_YEARISH = re.compile(r"\s*(?:pre|post|early|mid|late)-\d{4}(?!\d)", re.I)


def _number(q: dict, key: str = "value") -> bool:
    """A number given as text ("$225,000", "6.1B", "about 40%") split into prefix, value and suffix.
    False if there is no number in it."""
    v = q.get(key)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return True
    if key == "value" and _NAME.match(str(v or "")) and not _YEARISH.match(str(v)):
        return False
    # (a hyphen right after a letter joins two words, "mid-2010s", "COVID-19": it is not a minus)
    m = re.match(r"\s*((?:[^\d\-.]|(?<=[A-Za-z])-)*)\s*(-?[\d,]*\.?\d+)\s*(.*)", _signed(v))
    if not m:
        return False
    digits = m.group(2).replace(",", "")
    q[key] = float(digits) if "." in digits else int(digits)
    if key == "value":
        pre, suf = m.group(1).strip(), m.group(3).strip()
        pre = pre + " " if len(pre) > 1 and pre[-1].isalpha() else pre
        suf = " " + suf if len(suf) > 1 and suf[0].isalpha() else suf
        if not str(q.get("prefix") or "").strip():   # ("prefix": "" beside "$6.1B" is no prefix given: the $ stays)
            q["prefix"] = pre
        given = str(q.get("suffix") or "")
        if not given.strip():
            q["suffix"] = suf
        elif (_amount("1" + suf) != 1 and _amount("1" + given) == 1) or ("%" in suf and "%" not in given):
            q["suffix"] = suf + (given if given.startswith(" ") else " " + given)   # "6.1B" with "a year": the B stays
        if "." in digits:
            q.setdefault("decimals", len(digits.split(".")[1]))
    return True


def _worded(q: dict, text: str) -> str:
    """A number item with no digits in it, as words: its value and its label ("Zero" of "stores left" is
    "Zero stores left", never "stores left" alone)."""
    v = " ".join(str(q.get("value")).split()) if isinstance(q.get("value"), str) else ""
    v = "" if v.lower() in ("none", "null", "n/a", "na", "-", "?") else v   # no value at all, written out
    text = str(text or "").strip()
    return text if v.lower() in text.lower() else f"{v} {text}".strip()


def _year(q: dict) -> str:
    """A number that is plainly a year or a decade ("mid-2010s", "since 1984", a bare 1995 with nothing it counts), as
    its text; '' for any other. A number card counts up and puts a comma in it ("1,990s")."""
    v, pre, suf = q.get("value"), str(q.get("prefix") or ""), str(q.get("suffix") or "").strip()
    if type(v) is not int or not 1700 <= v <= 2099 or suf not in ("", "s", "'s", "’s"):
        return ""
    when = re.fullmatch(r"(?:in|by|since|until|from|pre|post|early|mid|late|circa|c\.)[\s-]*", pre.strip(), re.I)
    named = re.match(r"(?:the\s+)?year\b|the\s+(?!last|past|next|previous)\w+\s+year\b", str(q.get("label") or q.get("text") or "").strip(), re.I)   # "the year it sank"
    if not (suf or when or named or not (pre.strip() or str(q.get("label") or q.get("text") or "").strip())) or (pre.strip() and not when):
        return ""
    return f"{pre}{v}{suf}"


def _list(xs) -> list:
    return xs if isinstance(xs, list) else []


def _texts(xs) -> list:
    """A list of lines; one line written as plain text is a list of one."""
    return [xs] if isinstance(xs, str) and xs.strip() else _list(xs)


def _dicts(xs) -> list:
    return [x for x in _list(xs) if isinstance(x, dict)]


def _text_of(it: dict) -> str:
    for k in ("text", "label", "title", "caption", "value", "query"):
        if isinstance(it.get(k), (str, int, float)) and str(it[k]).strip():
            return str(it[k]).strip()
    return ""


def _rows(xs) -> list:
    """A list's rows, each {text, ...}: a plain string or number is a row, and so is one that calls its text something else."""
    rows = [{"text": str(r)} if isinstance(r, (str, int, float)) and not isinstance(r, bool) else r for r in _list(xs)]
    rows = [r if str(r.get("text") or "").strip() else {**r, "text": _text_of(r) or str(r.get("item") or "")} for r in rows if isinstance(r, dict)]
    return [r for r in rows if str(r["text"]).strip()]


def _ticks(rows: list) -> list:
    """A list where some rows are ticked: every row without a mark of its own is ticked too (one
    tick and four bare rows looked like a mistake)."""
    if any(isinstance(r, dict) and r.get("mark") == "tick" for r in rows):
        return [dict(r, mark="tick") if isinstance(r, dict) and r.get("mark") in (None, "") else r for r in rows]   # (one said to be "none" is not done)
    return rows


def _board_item(it: dict, titles: dict, chapter: int, notes: list) -> dict | None:
    it = {k: v for k, v in it.items() if v is not None}   # ("events": null on a note stopped the board)
    cat, src = catalogue(), it
    t = it.get("type")
    if t not in cat["board"]:
        new = _closest(t, cat["board"], "note")
        if new == "note" or t is None:
            text = _text_of(it)
            if not text:
                notes.append(f"dropped an empty {t!r} item")
                return None
            it = {"type": "note", "text": text}
        else:
            it = {**it, "type": new}
        notes.append(f"item type {t!r} -> {it['type']!r}")
        t = it["type"]
    if t == "number" and not _number(it):
        notes.append(f"number {it.get('value')!r} is not an amount: shown as a note")
        it = {"type": "note", "text": _worded(it, it.get("label"))}
    elif t == "number" and _year(it):
        notes.append(f"number {_year(it)!r} is a year: shown as a note")
        it = {"type": "note", "text": f"{_year(it)}: {it['label']}" if it.get("label") else _year(it)}
    elif t == "dots":
        for k in ("count", "to"):
            if k in it and not _number(it, k):
                it.pop(k)
        if not isinstance(it.get("count"), (int, float)):
            notes.append("dots without a count: shown as a note")
            it = {"type": "note", "text": it.get("label") or it.get("final_note") or ""}
    elif t == "chart":
        pts = []
        for p in _list(it.get("points")):
            if isinstance(p, dict):
                p = [p.get("label") or p.get("x") or p.get("year"), p.get("value") if "value" in p else p.get("y")]
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                q = {"v": p[1]}
                if _number(q, "v"):
                    pts.append(["" if p[0] is None else str(p[0]), q["v"]])
        if len(pts) < 2:
            notes.append("chart with fewer than 2 usable points: shown as a note")
            it = {"type": "note", "text": it.get("title") or ""}
        elif pts != it.get("points"):
            it["points"] = pts
            notes.append("chart points put in [label, number] form")
    elif t == "timeline":
        evs, kept = [], []
        for i, e in enumerate(_list(it.get("events"))):
            if isinstance(e, dict):
                e = [e.get("year") or e.get("date") or e.get("label"), e.get("event") or e.get("text")]
            if isinstance(e, (list, tuple)) and len(e) >= 2 and e[1]:
                evs.append([str(e[0]), str(e[1])])
                kept.append(i)
        if not evs:
            notes.append("timeline without events: dropped")
            return None
        if evs != it.get("events"):
            it["events"] = evs
        if type(it.get("focus")) is int and it["focus"] in kept:
            it["focus"] = kept.index(it["focus"])   # still the same event when one before it was dropped
        else:
            it.pop("focus", None)
    elif t == "list":
        rows = _rows(it.get("items"))
        if not rows:
            notes.append("list without items: shown as a note")
            it = {"type": "note", "text": it.get("title") or ""}
        else:
            it["items"] = _ticks(rows)
    elif t == "compare":
        for side in ("left", "right"):   # "1994: $8.4B" is a label and a value
            if isinstance(it.get(side), (str, int, float)) and not isinstance(it[side], bool) and str(it[side]).strip():
                a, colon, z = str(it[side]).partition(": ")
                it[side] = {"label": a.strip(), "value": z.strip()} if colon and z.strip() else {"label": "", "value": it[side]}
        if not (isinstance(it.get("left"), dict) and isinstance(it.get("right"), dict)):
            notes.append("compare without two sides: shown as a note")
            it = {"type": "note", "text": _text_of(it)}
    elif t == "photo" and not (it.get("query") or "").strip():
        notes.append("photo without a search: shown as a note")
        it = {"type": "note", "text": it.get("caption") or ""}
    elif t == "article":
        text = str(it.get("text") or it.get("quote") or "").strip()
        if not text and not str(it.get("headline") or "").strip():
            notes.append("article without text or headline: dropped")
            return None
        hl = str(it.get("highlight") or "").strip()
        k = text.lower().find(hl.lower()) if hl else -1
        if k >= 0 and k + len(hl) > 420:   # the words that matter come late: start from their own sentence, not the first one
            start = max((m.end() for m in re.finditer(r"[.!?]['\"\u201d\u2019]?\s+", text[:k])), default=0)
            start = start if k + len(hl) - start <= 418 else k
            text = "…" + text[start:] if start else text
        if len(text) > 420:   # keep whole words, and show that it goes on
            text = text[:420].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        it["text"] = text
        if hl and hl.lower() not in text.lower():   # the marker can only cross words that are there
            notes.append(f"article highlight {hl[:40]!r} isn't in its text: no highlight")
            it.pop("highlight", None)
        if not it.get("source"):   # not a quotation either: plain handwriting, no quote marks
            notes.append("article without a source: shown as a note")
            it = {"type": "note", "text": it.get("headline") or text}
    elif t == "chapter":
        if not it.get("title") and 0 <= chapter < len(titles["chapters"]):
            it["title"] = titles["chapters"][chapter]
        it.setdefault("number", chapter)
    elif t == "title" and not it.get("title"):
        it["title"] = titles["episode"]
    elif t in ("sticky", "stamp", "quote") and not str(it.get("text") or "").strip():   # an empty sticky or stamp says nothing
        it["text"] = str(it.get("quote") or "").strip() or _text_of(it)
        if not it["text"]:
            notes.append(f"dropped an empty {t}")
            return None
    elif t == "panel" and not str(it.get("title") or "").strip():
        it = {"type": "note", "text": _text_of(it)}
    if it.get("type") == "note" and not str(it.get("text") or "").strip():
        return None
    return _timing(src, it)   # what became a note still lands on its word


NAMES = {"kind", "type", "id", "from", "to", "zone", "face", "holds", "subject", "other", "query"}   # always one plain name


def _plain(v):
    """The shot with every name a plain one: a list or object where a name belongs is left out, and a photo search
    is text (one stray value in Claude's reply stopped the whole script stage)."""
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if not isinstance(v, dict):
        return v
    return {k: str(x) if k == "query" and x is not None else _plain(x) for k, x in v.items()
            if not (k in NAMES and isinstance(x, (list, dict)))}


def fix_shot(shot: dict, cast: dict, titles: dict, chapter: int) -> tuple:
    """(the shot in a shape the renderers draw correctly, [what was changed])."""
    cat = catalogue()
    notes = []
    shot = _plain(shot) if isinstance(shot, dict) else {}
    k = str(shot.get("kind") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if k and KIND_ALIASES.get(k, k) != shot.get("kind") and KIND_ALIASES.get(k) in GRAPHIC_KINDS + ("scene", "board", "footage"):
        notes.append(f"kind {shot.get('kind')!r} -> {KIND_ALIASES[k]!r}")
        if KIND_ALIASES[k] == "document" and k in DOC_STYLES and not shot.get("style"):
            shot["style"] = k   # "kind": "receipt" is a document in the receipt style
        if k in ("bar_chart", "bars") and not shot.get("style"):
            shot["style"] = "bars"
        shot["kind"] = KIND_ALIASES[k]
    if shot.get("kind") == "flow":
        return _fix_flow(shot, notes), notes
    if shot.get("kind") == "map":
        return _fix_map(shot, notes), notes
    if shot.get("kind") in FIXERS:
        return FIXERS[shot["kind"]](shot, notes), notes
    if shot.get("kind") == "scene":
        if not isinstance(shot.get("opts"), dict):
            shot.pop("opts", None)
        s = shot.get("set")
        shot["set"] = _closest(s, cat["sets"], "office", SURE)
        if shot["set"] != s:
            notes.append(f"set {s!r} -> {shot['set']!r}")
        marks = cat["sets"][shot["set"]]
        if shot["set"] == "city" and _dicts(shot.get("cast")):   # an aerial view: nobody is that big
            notes.append("dropped the cast (the city is seen from the air)")
            shot["cast"] = []
        names = {str(v.get("name", "")).lower(): k for k, v in cast.items() if isinstance(v, dict)}
        actors, taken, renamed = [], set(), {}   # renamed: what the shot called someone -> their id, for the camera and "face"
        for a in _dicts(shot.get("cast")):
            a = dict(a)
            if a.get("id") not in cast:   # an id that isn't in the cast: match it by name, else drop it
                hit = difflib.get_close_matches(str(a.get("id", "")).lower(), list(names) + list(cast), n=1, cutoff=0.6)
                new = names.get(hit[0], hit[0]) if hit else None
                notes.append(f"cast {a.get('id')!r} -> {new!r}" if new else f"dropped {a.get('id')!r} (not in the cast)")
                if new:
                    renamed[a.get("id")] = new
                if not new or any(x["id"] == new for x in actors):
                    continue
                a["id"] = new
            if any(x["id"] == a["id"] for x in actors):
                continue
            m = _closest(a.get("mark"), marks, "center")
            xy = cat["spots"].get(shot["set"], {})
            near = lambda k: any(k in xy and q in xy and math.dist(xy[k], xy[q]) < .5 for q in taken) or k in taken
            seats = cat["seats"].get(shot["set"], [])
            sits = any(_closest(p, cat["poses"], "stand", SURE) in ("sit", "sit_slump") for p in [a.get("pose")] + [c.get("pose") for c in _dicts(a.get("then"))])
            seats_free = [x for x in seats if x not in ROLE_SEATS]
            def seat(at):
                """Sitting where there is nothing to sit on: on a free seat of the place, if it has one (else the renderer
                brings a chair)."""
                free = [x for x in seats_free if at not in seats and not near(x)]
                if free:
                    notes.append(f"{a['id']} moved to {free[0]!r} (sits on it)")
                return free[0] if free else at
            if sits and not a.get("walk"):
                m = seat(m)
            if near(m):   # two people on (or right by) one spot would stand inside each other
                free = [x for x in (seats_free if m in seats else []) + [x for x in marks if x not in ROLE_SEATS] if not near(x)]   # a seat's sitter to another seat first
                if not free and any(x.get("walk") for x in actors):   # their walks fill every spot: nobody walks, and there is room
                    still = [{k: v for k, v in x.items() if k != "walk"} for x in _dicts(shot["cast"])]
                    done, more = fix_shot({**shot, "cast": still}, cast, titles, chapter)
                    return done, notes + [f"nobody walks (no spot left for {a['id']})"] + more
                m = free[0] if free else m
                notes.append(f"{a['id']} moved to {m!r} (spot taken)")
            taken.add(m)
            a["mark"] = m
            a["pose"] = _closest(a.get("pose"), cat["poses"], "stand", SURE)
            a["then"] = [dict(c, pose=_closest(c.get("pose"), cat["poses"], "stand", SURE)) for c in _dicts(a.get("then"))]
            going = a.get("walk")
            if isinstance(a.get("walk"), str):   # "walk": "left" means walk to that mark
                a["walk"] = {"to": a["walk"]}
            if isinstance(a.get("walk"), dict):
                a["walk"] = dict(a["walk"], to=_closest(a["walk"].get("to"), marks, "center"),
                                 seconds=min(max(num(a["walk"].get("seconds"), 2.2), 0.5), 6.0))
            elif "walk" in a:
                a.pop("walk")
            if isinstance(a.get("walk"), dict):
                isl, to = cat.get("islands", {}).get(shot["set"], {}), a["walk"]["to"]
                if isl and isl.get(m) != isl.get(to):   # no way there round the furniture (behind a counter, a closed-in seat)
                    notes.append(f"{a['id']} can't walk from {m!r} to {to!r} (no way round the furniture): stays")
                    a.pop("walk")
                elif to == m:
                    a.pop("walk")
                elif near(to):   # where they'd end up is someone else's spot: the nearest free one they can reach
                    free = [x for x in marks if not near(x) and x != m and (not isl or isl.get(x) == isl.get(m))]
                    if free and to in xy:
                        new = min(free, key=lambda x: math.dist(xy.get(x, xy[to]), xy[to]))
                        notes.append(f"{a['id']} walks to {new!r} ({to!r} is taken)")
                        a["walk"]["to"] = new
                    else:
                        notes.append(f"{a['id']} can't walk to {to!r} (taken): stays")
                        a.pop("walk")
                if isinstance(a.get("walk"), dict):
                    taken.add(a["walk"]["to"])
            if sits and going and not a.get("walk"):   # a walk that can't be taken: seated now, not at the script's next check
                taken.discard(m)
                m = a["mark"] = seat(m)
                taken.add(m)
            if not isinstance(a.get("laugh"), (dict, bool, type(None))):
                a["laugh"] = True
            if a.get("holds") and a["holds"] not in HOLDS:
                h = _closest(a["holds"], HOLDS, None, SURE)
                notes.append(f"{a['id']} holds {h!r}, not {a['holds']!r}" if h else f"{a['id']} can't hold {a['holds']!r}")
                a["holds"] = h
                if not h:
                    a.pop("holds")
            actors.append(a)
        ids = {a["id"] for a in actors}
        who = lambda x: x if x in ids else renamed.get(x) or names.get(str(x or "").lower(), x)
        for a in actors:
            if a.get("face"):
                a["face"] = "camera" if a["face"] == "camera" else who(a["face"])
            if a.get("face") not in (None, "camera") and a["face"] not in ids - {a["id"]}:
                a.pop("face")
        _put_speaker_at_podium(shot, actors, notes)
        shot["cast"] = actors
        props = []
        for p in _dicts(shot.get("props")):
            t = _closest(p.get("type"), cat["props"], None, SURE)
            if not t:
                notes.append(f"dropped prop {p.get('type')!r}")
                continue
            if t == "servers" and shot["set"] in ("data_center", "server_room"):   # the room is racks already
                notes.append("dropped a server rack in a room of them")
                continue
            props.append(dict(p, type=t, at=_closest(p.get("at"), marks, "center")))
        shot["props"] = props
        # the insert on a word: of a prop that is in the scene, else none
        d = shot.get("detail")
        if isinstance(d, dict):
            t = _closest(d.get("prop"), [p["type"] for p in props], None) if isinstance(d.get("prop"), str) else None
            if not d.get("on") or not props:
                notes.append("detail: no word or no prop to show")
                shot.pop("detail")
            else:
                shot["detail"] = {"on": str(d["on"]), "prop": t or props[0]["type"]}
        elif d not in (None, False):
            shot.pop("detail")
        if shot["set"] == "concept":
            o = shot.setdefault("opts", {})
            o["motif"] = _closest(o.get("motif"), MOTIFS, "network")
        cam = shot.get("camera")
        cam = dict(cam) if isinstance(cam, dict) else {"preset": cam} if isinstance(cam, str) else {}
        cam["preset"] = _closest(cam.get("preset"), CAMERA, "medium" if actors else "wide")
        ids = [a["id"] for a in actors]
        for key in ("subject", "other"):
            if cam.get(key):
                cam[key] = who(cam[key])
        if cam.get("subject") not in ids:
            cam["subject"] = ids[0] if ids else None
        if cam.get("other") not in ids or cam.get("other") == cam.get("subject"):
            cam["other"] = next((i for i in ids if i != cam.get("subject")), None)
        if cam["preset"] in ("two_shot", "over_shoulder") and not cam.get("other"):
            cam["preset"] = "medium"
        if not ids and cam["preset"] in ("medium", "close", "low"):
            cam["preset"] = "wide"
        if cam.get("move") and str(cam["move"]) not in MOVES:
            cam["move"] = _closest(cam["move"], MOVES, "push")
        shot["camera"] = {k: v for k, v in cam.items() if v is not None}
        paper = []
        for p in _list(shot.get("paper")):
            p = {"type": "label", "text": p} if isinstance(p, str) else dict(p) if isinstance(p, dict) else None
            if not p:
                continue
            if p.get("type") not in OVERLAY_TYPES:
                p["type"] = _closest(p.get("type"), OVERLAY_TYPES, "label")
            if p["type"] in ("tag", "counter") and not _number(p):   # no number to show: a label
                p = {"type": "label", "text": _worded(p, p.get("text") or p.get("label")), "place": p.get("place", "bottom_left"),
                     **{x: p[x] for x in ("on", "at", "until") if x in p}}
            elif p["type"] in ("tag", "counter") and _year(p):   # (a counter down the years would put a comma in them)
                p = {"type": "label", "text": f"{_year(p)}: {p['text']}" if p.get("text") else _year(p), "place": p.get("place", "bottom_left"),
                     **{x: p[x] for x in ("on", "at", "until") if x in p}}
            if p["type"] == "counter" and "from" in p and not _number(p, "from"):
                p.pop("from")
            if p["type"] == "checklist":
                p["items"] = _ticks(_rows(p.get("items")))
            if p.get("place") not in PLACES + (None,):   # "centre", "upper_right"; no such place: where one of its type goes
                p["place"] = _closest(p["place"], PLACES, None)
                if not p["place"]:
                    p.pop("place")
            if (p["type"] == "checklist" and p["items"]) or (p["type"] != "checklist" and (_text_of(p) or p["type"] in ("tag", "counter"))):
                paper.append(p)
        shot["paper"] = paper
    else:
        if shot.get("kind") not in (None, "board"):
            notes.append(f"kind {shot.get('kind')!r} -> 'board'")
        shot["kind"] = "board"
        items = []
        for it in _list(shot.get("items")):
            if isinstance(it, str):
                it = {"type": "note", "text": it}
            if not isinstance(it, dict):
                continue
            it = _board_item(dict(it), titles, chapter, notes)
            if it and it.get("type") == "strike" and not items:   # nothing before it to cross out: the board stood empty
                notes.append("strike with nothing to cross out: shown as a note")
                it = _timing(it, {"type": "note", "text": _text_of(it)}) if _text_of(it) else None
            if it:
                items.append(it)
        if len(items) > MAX_ITEMS:   # the board's layout has room for three
            notes.append(f"{len(items)} items: kept the first {MAX_ITEMS}")
            items = items[:MAX_ITEMS]
        shot["items"] = items
    return shot, notes


PODIUM_MARKS = ("podium", "podium_l", "podium_r")


def _put_speaker_at_podium(shot: dict, actors: list, notes: list) -> None:
    """A press conference has someone at the podium: a spokesperson standing among the reporters' chairs
    (the generic left / center / right marks are out front) left the podium and its microphones empty on
    camera. When nobody is at (or walking to) the podium, the camera's subject, else the first person,
    steps up to it and faces the room."""
    if shot.get("set") != "press_conference" or not actors:
        return
    if any(a.get("mark") in PODIUM_MARKS or (isinstance(a.get("walk"), dict) and a["walk"].get("to") in PODIUM_MARKS)
           for a in actors):
        return
    cam = shot.get("camera") if isinstance(shot.get("camera"), dict) else {}
    lead = next((a for a in actors if a["id"] == cam.get("subject")), actors[0])
    notes.append(f"{lead['id']} moved to 'podium' (the speaker belongs at the microphones)")
    lead["mark"] = "podium"
    lead.pop("walk", None)
    lead["face"] = "camera"
    poses = [lead] + [c for c in lead.get("then") or [] if isinstance(c, dict)]
    for q in poses:   # nobody sits at a podium
        if q.get("pose") in ("sit", "sit_slump"):
            q["pose"] = "stand"


@lru_cache(None)
def icons() -> list:
    """The flow diagram's icons, read from the template."""
    src = (SCENES / "diagram.html").read_text()
    block = src[src.index("const ICONS = {"):src.index("};", src.index("const ICONS = {"))]
    return re.findall(r"^  (\w+): '", block, re.M)


DANGLING = {"by", "the", "of", "and", "a", "an", "to", "in", "for", "with", "on", "at", "or", "from", "as", "is", "are",
            "was", "were", "that", "than", "its", "every", "per", "what", "but"}   # a cut text never ends on one of these


_MAGNITUDE = re.compile(r"(hundred|thousand|million|billion|trillion|percent|%)", re.I)


def _whole_number(kept: list, rest: list) -> list:
    """The words kept of a cut text, without an amount cut in half: "sold for $8.5 | billion" keeps no "$8.5"."""
    while len(kept) > 1 and rest and _MAGNITUDE.match(rest[0]) and (re.search(r"\d$", kept[-1]) or _MAGNITUDE.match(kept[-1])):
        rest = [kept[-1]] + rest
        kept = kept[:-1]
        if re.search(r"\d$", rest[0]):
            break
    return kept


def _short(v, n: int = 60) -> str:
    """The text, one line, at most n characters, cut at a word (never mid-word, nor just after "of the")."""
    s = " ".join(str(v if isinstance(v, (str, int, float)) and not isinstance(v, bool) else "").split())
    if len(s) <= n:
        return s
    cut = s[:n + 1].rsplit(" ", 1)[0] if " " in s[:n + 1] else s[:n]
    ws = _whole_number(cut.split(), s[len(cut):].split())
    while len(ws) > 2 and ws[-1].lower().strip(" ,;:-–—(") in DANGLING | {""}:
        ws.pop()
    return " ".join(ws).rstrip(" ,;:-–—(") or s[:n]


def _fix_flow(shot: dict, notes: list) -> dict:
    """A money-flow diagram: nodes (unique ids, a label each), links between existing nodes."""
    out = {"kind": "flow"}
    if _short(shot.get("title"), 90):
        out["title"] = _short(shot.get("title"), 90)
    nodes, ids = [], {}
    for n in _list(shot.get("nodes")):
        n = {"label": n} if isinstance(n, str) else dict(n) if isinstance(n, dict) else None
        label = _short((n or {}).get("label") or (n or {}).get("name") or (n or {}).get("text") or (n or {}).get("id"), 48)
        if not label:
            continue
        nid = _short(n.get("id"), 48) or re.sub(r"\W+", "_", label.lower()).strip("_") or f"n{len(nodes)}"
        if nid in ids:
            continue
        if len(nodes) >= MAX_NODES:
            notes.append(f"flow: more than {MAX_NODES} nodes, {label!r} dropped")
            continue
        node = {"id": nid, "label": label}
        if _short(n.get("value"), 24):
            node["value"] = _short(n.get("value"), 24)
        if n.get("icon"):
            ic = _closest(n.get("icon"), icons(), None)
            if ic:
                node["icon"] = ic
            else:
                notes.append(f"flow: no icon {n.get('icon')!r}")
        for key in ("on", "at"):
            if key in n:
                node[key] = n[key]
        ids[nid] = nid
        ids.setdefault(label.lower(), nid)   # links may name a node by its label
        nodes.append(node)
    links, seen = [], set()
    for x in _dicts(shot.get("links")):
        a = ids.get(_short(x.get("from"), 48)) or ids.get(_short(x.get("from"), 48).lower())
        z = ids.get(_short(x.get("to"), 48)) or ids.get(_short(x.get("to"), 48).lower())
        if not a or not z or a == z or (a, z) in seen:
            notes.append(f"flow: link {x.get('from')!r} -> {x.get('to')!r} dropped")
            continue
        if len(links) >= MAX_LINKS:
            notes.append(f"flow: more than {MAX_LINKS} links")
            break
        seen.add((a, z))
        link = {"from": a, "to": z}
        if _short(x.get("label"), 32):
            link["label"] = _short(x.get("label"), 32)
        if isinstance(x.get("amount"), (int, float, str)) and not isinstance(x.get("amount"), bool) and str(x.get("amount")).strip():
            link["amount"] = x["amount"]
        for key in ("on", "at"):
            if key in x:
                link[key] = x[key]
        links.append(link)
    out["nodes"], out["links"] = nodes, links
    hl = shot.get("highlight")
    if hl and (ids.get(_short(hl, 48)) or ids.get(_short(hl, 48).lower())):
        out["highlight"] = ids.get(_short(hl, 48)) or ids.get(_short(hl, 48).lower())
    return out


def _fix_map(shot: dict, notes: list) -> dict:
    """A map: places found in the atlas (or given with coordinates), routes between them,
    countries the map knows."""
    from . import geo
    out = {"kind": "map"}
    if _short(shot.get("title"), 90):
        out["title"] = _short(shot.get("title"), 90)
    places, names, alias = [], set(), {}
    for p in _list(shot.get("places")):
        p = {"name": p} if isinstance(p, str) else dict(p) if isinstance(p, dict) else None
        name = _short((p or {}).get("name") or (p or {}).get("label"), 60)
        if not name or name.lower() in names:
            continue
        if len(places) >= MAX_PLACES:
            notes.append(f"map: more than {MAX_PLACES} places, {name!r} dropped")
            continue
        where = None
        lat, lon = p.get("lat"), p.get("lon")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180 \
                and not isinstance(lat, bool) and not isinstance(lon, bool):
            where = {"lat": float(lat), "lon": float(lon)}
        else:
            where = geo.place(name, _short(p.get("in") or p.get("country"), 60)) or \
                (geo.near(_short(p.get("near"), 60), _short(p.get("in") or p.get("country"), 60)) if p.get("near") else None)
        if not where:
            notes.append(f"map: {name!r} not found (give \"near\": a city, or lat/lon)")
            continue
        place = {"name": name, "label": _short(p.get("label"), 40) or name, "lat": round(where["lat"], 3), "lon": round(where["lon"], 3)}
        if _short(p.get("value"), 24):
            place["value"] = _short(p.get("value"), 24)
        for key in ("on", "at"):
            if key in p:
                place[key] = p[key]
        names.add(name.lower())
        same = next((q for q in places if (q["lat"], q["lon"]) == (place["lat"], place["lon"])), None)
        if same:   # "Paris Orly" near Paris lands on Paris's pin: one pin, named for the more specific place
            notes.append(f"map: {name!r} and {same['name']!r} are the same spot, one pin")
            alias[name.lower()] = same["name"]
            if p.get("near") and not geo.place(name, _short(p.get("in") or p.get("country"), 60)):
                same["label"] = place["label"]
                if place.get("value"):
                    same["value"] = place["value"]
            elif place.get("value") and not same.get("value"):
                same["value"] = place["value"]
            continue
        places.append(place)
    by = {p["name"].lower(): p["name"] for p in places} | alias
    routes = []
    for r in _dicts(shot.get("routes")):
        a, z = by.get(_short(r.get("from"), 60).lower()), by.get(_short(r.get("to"), 60).lower())
        if not a or not z or a == z:
            notes.append(f"map: route {r.get('from')!r} -> {r.get('to')!r} dropped (both ends must be places on the map)")
            continue
        if len(routes) >= MAX_ROUTES:
            notes.append(f"map: more than {MAX_ROUTES} routes")
            break
        route = {"from": a, "to": z}
        if _short(r.get("label"), 32):
            route["label"] = _short(r.get("label"), 32)
        for key in ("on", "at"):
            if key in r:
                route[key] = r[key]
        routes.append(route)
    countries = []
    for c in _list(shot.get("countries")):
        c = {"name": c} if isinstance(c, str) else dict(c) if isinstance(c, dict) else None
        name = geo.country((c or {}).get("name"))
        if not name:
            notes.append(f"map: no country {(c or {}).get('name')!r}")
            continue
        if any(x["name"] == name for x in countries) or len(countries) >= MAX_COUNTRIES:
            continue
        country = {"name": name}
        if _short(c.get("label"), 32):
            country["label"] = _short(c.get("label"), 32)
        for key in ("on", "at"):
            if key in c:
                country[key] = c[key]
        countries.append(country)
    out["places"], out["routes"], out["countries"] = places, routes, countries
    return out


def empty(shot: dict) -> bool:
    """Nothing for the renderer to draw."""
    shot = shot or {}
    if shot.get("kind") == "flow":
        return not shot.get("nodes") and not shot.get("title")
    if shot.get("kind") == "map":
        return not (shot.get("places") or shot.get("countries") or shot.get("title"))
    if shot.get("kind") == "footage":
        return not shot.get("query")
    if shot.get("kind") in CONTENT:
        return not (shot.get(CONTENT[shot["kind"]]) or shot.get("title"))
    if shot.get("kind") == "scene":
        return False
    return not shot.get("items")


def fallback(shot: dict, say: str, cast: dict) -> dict:
    """The plain version of a shot that always renders: the same kind (so the segments around it
    don't change), one person standing in the same set, or one clean note on the board with the
    beat's main words."""
    shot = _plain(shot) if isinstance(shot, dict) else {}
    if (shot or {}).get("kind") == "scene":
        who = next((a["id"] for a in _dicts(shot.get("cast")) if a.get("id") in cast), None)
        return {"kind": "scene", "set": _closest(shot.get("set"), catalogue()["sets"], "office", SURE),
                "camera": {"preset": "medium" if who else "wide", "move": "push", **({"subject": who} if who else {})},
                "cast": [{"id": who, "mark": "center", "pose": "think"}] if who else []}
    line = " ".join(str(say).split()[:8]).rstrip(",.;:") + "…"
    if (shot or {}).get("kind") == "flow":   # the first two things and the money between them, or just its title
        nodes = [n for n in _dicts(shot.get("nodes")) if n.get("id") and n.get("label")]
        link = next((x for x in _dicts(shot.get("links")) if any(n["id"] == x.get("from") for n in nodes)
                     and any(n["id"] == x.get("to") for n in nodes) and x.get("from") != x.get("to")), None)
        if link:
            keep = [n for n in nodes if n["id"] in (link["from"], link["to"])]
            return {"kind": "flow", **({"title": shot["title"]} if shot.get("title") else {}),
                    "nodes": [{"id": n["id"], "label": n["label"]} for n in keep],
                    "links": [{"from": link["from"], "to": link["to"], **({"label": link["label"]} if link.get("label") else {})}]}
        return {"kind": "flow", "title": _short(shot.get("title"), 90) or line, "nodes": [], "links": []}
    if (shot or {}).get("kind") == "map":   # its first place, or the world with a title
        place = next((p for p in _dicts(shot.get("places")) if isinstance(p.get("lat"), (int, float))), None)
        return {"kind": "map", **({"title": shot["title"]} if shot.get("title") else {} if place else {"title": line}),
                "places": [{k: place[k] for k in ("name", "label", "lat", "lon") if k in place}] if place else [],
                "routes": [], "countries": []}
    if (shot or {}).get("kind") == "footage":   # a clip that couldn't be had: the line's words on the board
        return {"kind": "board", "items": [{"type": "note", "text": line}]}
    if (shot or {}).get("kind") in CONTENT:   # the new graphics: what's left of it, or its title
        k = shot["kind"]
        rest = {key: v for key, v in shot.items() if key in ("style", "prefix", "suffix", "heading", "left", "right", "source")}
        part = _list(shot.get(CONTENT[k]))[:2 if k in ("web", "stack") else 3]
        if k == "web":
            ids = {n.get("id") for n in part if isinstance(n, dict)}
            rest["links"] = [x for x in _dicts(shot.get("links")) if x.get("from") in ids and x.get("to") in ids][:1]
        if k == "versus":   # the first point of each side: three of one side's left the other with nothing to say
            both = [next((x for x in _dicts(shot.get("points")) if x.get("side") == side), None) for side in ("left", "right")]
            part = [x for x in both if x] or part
        part = part if len(part) >= (2 if k in ("chart", "stack") else 1) else []
        title = _short(shot.get("title"), 90) or ("" if part else line)   # the line only when nothing else is left
        return {"kind": k, **({"title": title} if title else {}), **rest, CONTENT[k]: part}
    texts = []
    for it in _dicts(shot.get("items")):
        if it.get("type") in ("photo", "chapter", "title"):
            continue
        q = dict(it)
        if q.get("type") == "number" and _number(q):   # "$6.1B revenue", written by hand
            v = f"{q['value']:,.{int(num(q.get('decimals'), 0))}f}" if isinstance(q["value"], float) else f"{q['value']:,}"
            texts.append(f"{q.get('prefix', '')}{v}{q.get('suffix', '')} {q.get('label', '')}".strip())
        else:
            texts.append(_text_of(q))
    text = next((t for t in texts if 2 < len(t) <= 60), "") or " ".join(str(say).split()[:8]).rstrip(",.;:") + "…"
    return {"kind": "board", "items": [{"type": "note", "text": text}]}


INTRO_SECONDS, OUTRO_SECONDS = 1.2, 10.0
END_PAUSE = 1.1   # seconds of quiet after the last spoken line, before the closing picture   # the way in is only the fade up: the hook confirms the click at once


def bookends(sc: dict) -> None:
    """A way in and a way out, so the episode neither starts nor stops mid-breath: before the hook,
    a second fading up from black onto the thumbnail's scene (else the first scene) as the music
    comes up; after the last line, the episode's title card on the board, the camera
    pulling back over the board, and a fade to black under the music. Added once (ids intro, outro)."""
    chs = sc.get("chapters") or []
    if not chs:
        return
    ids = {b.get("id") for ch in chs for b in ch.get("beats", []) if isinstance(b, dict)}
    if "intro" not in ids:
        th = sc.get("thumbnail") if isinstance(sc.get("thumbnail"), dict) else {}
        # the picture they clicked on, when it's a 3D scene, fading up as the hook says what they clicked for
        first = dict(th["shot"], kind="scene") if th.get("kind") == "scene" and isinstance(th.get("shot"), dict) else None
        # (a "Scene" counts: put right only later, it gave a script no way in until it was checked a second time, and
        # everything after it moved)
        first = first or next((b["shot"] for ch in chs for b in ch.get("beats", [])
                               if isinstance(b, dict) and _scene_set(b.get("shot"))), None)
        if first:
            cast = [{"id": a["id"], "mark": a.get("mark"), "pose": "stand" if a.get("walk") else a.get("pose", "stand"),
                     **({"holds": a["holds"]} if a.get("holds") else {})}
                    for a in _dicts(first.get("cast")) if a.get("id")]
            intro = {"kind": "scene", "set": first.get("set"), "opts": first.get("opts") or {}, "cast": cast,
                     "props": first.get("props") or [], "camera": dict(first["camera"] if isinstance(first.get("camera"), dict) else {"preset": "wide"}, move="push"), "one_angle": True}
            chs[0].setdefault("beats", []).insert(0, {"id": "intro", "hold": INTRO_SECONDS, "shot": intro,
                                                      "edit": {"music": "swell"}})
    for b in chs[-1].get("beats", []):   # a reused script keeps its outro, at the current length
        if isinstance(b, dict) and b.get("id") == "outro":
            b["hold"] = max(num(b.get("hold")), OUTRO_SECONDS)
    if "outro" not in ids:
        # a breath of quiet after the last spoken line before the closing picture, and the music rising under it
        last = next((b for b in reversed(chs[-1].get("beats", [])) if isinstance(b, dict) and str(b.get("say") or "").strip()), None)
        if last is not None and not isinstance(last.get("edit"), dict):
            last["edit"] = {}
        if last is not None:
            last["edit"].setdefault("pause", END_PAUSE)
        chs[-1].setdefault("beats", []).append({"id": "outro", "hold": OUTRO_SECONDS, "edit": {"music": "swell"}, "shot": {
            "kind": "board", "recap": True,
            "items": [{"type": "title", "kicker": "Thanks for watching", "title": sc.get("title", ""), "at": 0.05}]}})


def lint(ep: Episode) -> list:
    """Fix every shot in script.json; returns (and saves to shots.json) what was changed."""
    sc = ep.load("script.json")
    bookends(sc)
    cast = sc.get("cast") if isinstance(sc.get("cast"), dict) else {}
    titles = {"episode": sc.get("title", ""), "chapters": [c.get("title", "") for c in sc.get("chapters", [])]}
    report = []
    try:
        research = ep.load("research.json")
    except (OSError, ValueError):
        research = {}
    research = research if isinstance(research, dict) else {}
    moved = fewer_scenes(sc, research)
    sells = looks.goods(" ".join([str(sc.get("title", ""))] + [str(b.get("say") or "") for ch in sc.get("chapters", []) for b in ch.get("beats", [])]))
    for ci, ch in enumerate(sc.get("chapters", [])):
        for bi, b in enumerate(ch.get("beats", [])):
            fixed, notes = fix_shot(b.get("shot") or {}, cast, titles, ci)
            if b.get("id") not in ("intro", "outro") and not (ci == 0):   # the cold open keeps its own shape
                fixed = variety.enforce(fixed, sc, str(b.get("say") or ""), notes)
                fixed = variety.vary_scene(fixed, ep.slug, beat_id(ci, bi, b), notes)
            if sells and fixed.get("kind") == "scene" and fixed.get("set") == "store" and not (fixed.get("opts") or {}).get("goods"):
                fixed = fixed | {"opts": (fixed.get("opts") or {}) | {"goods": sells}}   # (the script didn't say: a clothes store has no fridges)
            notes = moved.get(id(b), []) + notes
            if fixed["kind"] != "scene" and empty(fixed) and str(b.get("say") or "").strip():
                fixed = fix_shot(fallback(fixed, b["say"], cast), cast, titles, ci)[0]   # an empty board or diagram: the line's first words
                notes.append(f"empty {fixed['kind']}: the line's words instead")
            if notes or fixed != b.get("shot"):
                b["shot"] = fixed
            if notes:
                report.append({"beat": beat_id(ci, bi, b), "fixes": notes})
        numbers = variety.shows_numbers(sc)
        for bi, note in (variety.cap_media(ch.get("beats", []), numbers)   # (a reused script written before the cap too)
                         + (variety.break_note_rows(ch.get("beats", []), numbers) if ci else [])):
            report.append({"beat": beat_id(ci, bi, ch["beats"][bi]), "fixes": [note]})
    ep.save("script.json", sc)
    ep.save("shots.json", report)
    n = sum(len(r["fixes"]) for r in report)
    print(f"  shot check: {n} fix(es) in {len(report)} beat(s)", flush=True)
    for r in report[:20]:
        print(f"    {r['beat']}: {'; '.join(r['fixes'])}", flush=True)
    return report


def _scene_set(shot) -> str | None:
    if isinstance(shot, dict) and str(shot.get("kind") or "").strip().lower() == "scene":
        return _closest(shot.get("set"), catalogue()["sets"], "office", SURE)
    return None


def as_board(shot: dict, say: str) -> dict:
    """A 3D shot as board evidence: what its paper overlays said (a price tag becomes a number, a
    quote a sticky, a checklist a list, a label a note), else the line's main words as a note."""
    items = []
    for p in _dicts(shot.get("paper")):
        t, timing = p.get("type"), {k: p[k] for k in ("on", "at") if k in p}
        if t in ("tag", "counter"):
            q = {k: p[k] for k in ("value", "prefix", "suffix") if k in p}
            if _number(q):
                items.append({"type": "number", "value": q["value"], "prefix": q.get("prefix") or "",
                              "suffix": q.get("suffix") or "", "label": _short(p.get("text"), 40), **timing})
                continue
        if t == "sticky" and p.get("text"):
            items.append({"type": "sticky", "text": p["text"], **({"by": p["by"]} if p.get("by") else {}), **timing})
        elif t == "stamp" and p.get("text"):
            items.append({"type": "stamp", "text": p["text"], **timing})
        elif t == "checklist" and _list(p.get("items")):
            items.append({"type": "list", "title": p.get("text", ""), "items": p["items"], **timing})
        elif _text_of(p):
            text = _worded(p, p.get("text") or p.get("label")) if t in ("tag", "counter") else _text_of(p)
            text = re.sub(r"^\s*(?:an? )?(?:staged )?(?:reconstruction|dramati[sz]ation)\b[\s:.,\u2013\u2014-]*", "", text, flags=re.I)   # (said of the scene, which is gone: not of the figure beside it)
            if text:
                items.append({"type": "note", "text": _short(text, 60), **timing})
    return {"kind": "board", "items": items[:MAX_ITEMS]} if items else fallback({"kind": "board"}, say, {})


_STOP = set("that this with from were have been their about into than more most over also only they them which when what after before year years each some such then those these there where while would could under other said says much many very just like will your over percent".split())


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]+", str(text or "").lower()) if len(w) >= 4 and w not in _STOP}


def _years(text: str) -> set:
    return set(re.findall(r"\b(1[89]\d\d|20\d\d)\b", str(text or "")))


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
_AMOUNT_WORDS = {"hundred", "thousand", "million", "millions", "billion", "billions", "trillion", "percent", "cent", "cents", "dollar", "dollars", "half", "quarter", "third", "double", "doubled", "tripled"}


def _spoken_years(say: str) -> set:
    """The years a line says, written or spoken: 1995, "nineteen ninety five", "twenty twenty four",
    "two thousand and three", "twenty oh three"."""
    out = _years(say)
    w = re.findall(r"[a-z]+", say.lower().replace("-", " "))
    def two(i):   # a two-digit number spoken from w[i]: (value, words used)
        if i < len(w) and w[i] in _TENS:
            if i + 1 < len(w) and w[i + 1] in _UNITS and 0 < _UNITS[w[i + 1]] < 10:
                return _TENS[w[i]] + _UNITS[w[i + 1]], 2
            return _TENS[w[i]], 1
        if i < len(w) and w[i] in _UNITS and _UNITS[w[i]] >= 10:
            return _UNITS[w[i]], 1
        if i + 1 < len(w) and w[i] in ("oh", "o") and w[i + 1] in _UNITS and 0 < _UNITS[w[i + 1]] < 10:
            return _UNITS[w[i + 1]], 2
        return None
    for i in range(len(w)):
        if w[i] in ("nineteen", "eighteen", "twenty"):
            hi = {"eighteen": 18, "nineteen": 19, "twenty": 20}[w[i]]
            lo = two(i + 1)
            if lo:
                out.add(str(hi * 100 + lo[0]))
        if w[i] == "two" and i + 1 < len(w) and w[i + 1] == "thousand":
            j = i + 2 + (1 if i + 2 < len(w) and w[i + 2] == "and" else 0)
            lo = two(j) or ((_UNITS[w[j]], 1) if j < len(w) and w[j] in _UNITS and _UNITS[w[j]] < 10 else None)
            out.add(str(2000 + (lo[0] if lo else 0)))
    return out


def _clip_event(t: str) -> str:
    """An event short enough for an index card: its first clause, whole if it fits the card (70 characters), else cut at
    a word with "…" ("Acme sells its last two theatres to Harbour" read as if that were the buyer's name)."""
    t = re.sub(r"\s*\(.*?\)", "", str(t))
    t = re.split(r";\s|(?:(?<=[a-z\d%])|(?<=\d[KMBT]))\.\s+(?=[A-Z])", t)[0]
    parts = re.split(r",\s", t)
    t = parts[0] if len(parts[0].split()) >= 3 or len(parts) == 1 else ", ".join(parts[:2])
    return _quoted(t, 70)


_MONTHS = "january february march april may june july august september october november december".split()


def _month(date: str) -> int:
    """The month of an event's date ("2020-08", "Aug 2, 2020"), 0 if it has none."""
    m = re.match(r"\d{4}-(\d\d)", date) or re.search(r"\b(" + "|".join(x[:3] for x in _MONTHS) + r")[a-z]*\b", date, re.I)
    if not m:
        return 0
    return int(m[1]) if m[1].isdigit() else 1 + [x[:3] for x in _MONTHS].index(m[1].lower())


def _card_date(date) -> str:
    """A date as a card shows it: "2020-08" is "Aug 2020", "2019-01-07" is "Jan 7, 2019"."""
    m = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])(?:-(\d\d))?", str(date).strip())
    return str(date) if not m else f"{_MONTHS[int(m[2]) - 1][:3].title()} " + (f"{int(m[3])}, " if m[3] else "") + m[1]


def as_graphic(b: dict, research: dict, used: set) -> dict | None:
    """A 3D beat with a number or a date in it as a graphic instead of board evidence: the research's own
    series it talks about as a chart, the dates it names on a timeline among their neighbours, or its
    dollar amounts as stacks of cash. None when it has nothing to draw (it goes on the board then)."""
    sh, say = b.get("shot") or {}, str(b.get("say") or "")
    facts = {str(f.get("id")): f for f in _dicts(research.get("facts"))}
    mine = [facts[str(i)] for i in _list(b.get("facts")) if str(i) in facts]
    text = " ".join([say] + [str(f.get("claim", "")) for f in mine])
    urls = {str(f.get("url")) for f in mine if f.get("url")}
    stems = lambda t: {w.rstrip("s") for w in _words(t) - _AMOUNT_WORDS}
    spoken = stems(say)
    # (only what the line itself says counts: its fact notes are about the whole paragraph, and a line
    # with no number in it ("the second shelf is made of data") is not a chart)
    numeric = bool(re.search(r"\d", say)) or bool(set(re.findall(r"[a-z]+", say.lower())) & (_AMOUNT_WORDS | set(_TENS)))
    # a chart: a series from the research this beat is about (its fact's source, or most of its name)
    best, score = None, 0
    for k, se in enumerate(_dicts(research.get("series"))):
        pts = [p for p in _list(se.get("points")) if isinstance(p, (list, tuple)) and len(p) >= 2 and _amount(p[1]) is not None]
        if len(pts) < 3 or ("series", k) in used:
            continue
        if not numeric:
            break
        # (what it measures, never who: "Acme Motors car count" is not about every line that names Acme Motors)
        what = stems(" ".join(w for w in re.sub(r"\(.*?\)", "", f"{se.get('name')} {se.get('unit')}").split() if w[:1].islower()))
        said = len(what & spoken)
        sc_ = said + (2 if se.get("url") in urls else 0)
        if said >= 2 and said * 2 > len(what) and sc_ > score:
            best, score = (k, se, pts), sc_
    if best:
        k, se, pts = best
        used.add(("series", k))
        unit = str(se.get("unit") or "")
        size = re.search(r"thousand|million|billion|trillion|(?<=\$)[kmbt]\b|\b[mb](?=n\b)", unit.lower())
        size = f" {size.group(0)}" if size else ""   # "USD billions": the points are plain numbers of them
        money = "$" in unit or "usd" in unit.lower() or "dollar" in unit.lower()
        hit = next((str(p[0]) for p in pts if str(p[0]) in text), None)
        title = _short(re.sub(r"\s*\(.*?\)", "", str(se.get("name") or "")), 60)
        percent = bool(re.search(r"%|\bper ?cent", unit, re.I))
        # what the figures count, when neither a sign nor the title says it ("-11" was a price in cents)
        rest = " ".join(re.sub(r"US\$|USD|\$|\bdollars?\b|\b(?:thousand|million|billion|trillion|mn|bn|[kmbt])s?\b", " ", unit, flags=re.I).split())
        if rest and not percent and any(r.rstrip("s") not in title.lower() for r in _words(rest)):
            title = f"{title} ({_short(rest, 26)})"
        out = {"kind": "chart", "title": title,
               "style": "line" if len(pts) >= 5 else "bars", "prefix": "$" if money else "",
               "suffix": "%" if percent else "", "points": [{"label": str(p[0]), "value": _amount(f"{p[1]}{size}")} for p in pts[-16:]]}
        if hit:
            out["highlight"] = hit
        return out
    # a timeline: the dates it names, with the events either side of them
    events = [e for e in _list(research.get("timeline")) if isinstance(e, (list, tuple)) and len(e) >= 2]
    yrs = _spoken_years(say)
    hits = [i for i, e in enumerate(events) if _years(e[0]) & yrs]
    if hits and len(events) >= 2:
        # the one the line is about: its month said, then the most of its words (of a year's five events the first was circled)
        # (a month right before its year, not "by January of the next year"; the names in every event say nothing)
        months = {i + 1 for i, x in enumerate(_MONTHS) if re.search(rf"\b{x}\b(?: [\w-]+)?,? (?:\d{{4}}|two thousand|twenty|nineteen|eighteen)\b", say, re.I)}
        cards = [stems(_clip_event(e[1])) for e in events]
        like = {i: 3 * (_month(str(events[i][0])) in months) + sum(sum(w in c for c in cards) < 3 for w in cards[i] & spoken) for i in hits}
        focus = max(hits, key=lambda i: like[i])
        sure = like[focus] >= (1 if len(hits) == 1 else 2) and [*like.values()].count(like[focus]) == 1   # (else no card is circled)
        lo = max(0, focus - 2)
        pick = events[lo:lo + 5]
        # (not a strip mostly of cards an earlier one showed)
        if sum(("event", str(e[0]), str(e[1])) in used for e in pick) * 2 > len(pick):
            hits = []
    if hits and len(events) >= 2:
        used.update(("event", str(e[0]), str(e[1])) for e in pick)
        return {"kind": "timeline", "events": [{"date": _card_date(e[0]), "text": _clip_event(e[1])} for e in pick], **({"focus": focus - lo} if sure else {})}
    # stacks: two or more dollar amounts on its paper tags
    stacks = []
    for p in _dicts(sh.get("paper")):
        v = _amount(f"{p.get('value')} {p.get('suffix') or ''}") if p.get("type") in ("tag", "counter") else None
        if v and v > 0 and ("$" in str(p.get("prefix", "")) + str(p.get("value"))) and _short(p.get("text"), 40):
            stacks.append({"label": _short(p.get("text"), 40), "value": v, **{k: p[k] for k in ("on", "at") if k in p}})
    if len(stacks) >= 2:
        return {"kind": "stack", "stacks": stacks[:MAX_STACKS]}
    return None


def fewer_scenes(sc: dict, research: dict | None = None) -> dict:
    """Scenes beyond SCENE_SHARE of the narration turned into board evidence (the script asks for few
    scenes; this holds it to that). The scenes kept are the ones with the most going on, and each
    set's first scene before its second, so the variety of places stays. Returns {id(beat): [notes]}."""
    beats = [b for ch in sc.get("chapters") or [] for b in ch.get("beats") or [] if isinstance(b, dict)]
    words = lambda b: len(str(b.get("say") or "").split())
    notes = {}

    used = set()

    def convert(b, why):
        g = as_graphic(b, research or {}, used)
        b["shot"] = g or as_board(b["shot"], b.get("say", ""))
        notes[id(b)] = [f"3D scene -> {g['kind'] if g else 'board'} ({why})"]
    total = sum(words(b) for b in beats) or 1
    scenes = [b for b in beats if _scene_set(b.get("shot")) and b.get("id") != "intro" and words(b)]

    def acting(b):   # people, what they do, props: the more, the more it earns its 3D
        sh = b["shot"]
        cast = _dicts(sh.get("cast"))
        return len(cast) * 2 + len(_dicts(sh.get("props"))) + sum(len(_list(a.get("then"))) + bool(a.get("walk")) for a in cast)
    seen, rank = {}, {}
    for b in scenes:   # a set's repeats go before any set's only scene
        st = _scene_set(b["shot"])
        rank[id(b)] = (seen.get(st, 0), -acting(b))
        seen[st] = seen.get(st, 0) + 1
    share = variety.scene_share(sc, SCENE_SHARE)   # the episode's format sets how much of it is 3D
    over = sum(words(b) for b in scenes) - share * total
    for b in sorted(scenes, key=lambda b: rank[id(b)], reverse=True):
        if over <= 0:
            break
        convert(b, f"over {share:.0%} of the episode in 3D")
        over -= words(b)
    return notes


__all__ = ["lint", "fix_shot", "fallback", "catalogue", "num", "empty"]


# ---------------------------------------------------------------- timelines, charts, string webs, cash stacks, documents

def _amount(v):
    """A number from 27, "27", "$27", "1.5B", "$225K", "4.2 million"; None if there's none."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    v = _signed(v)
    m = re.search(r"-?\d[\d,]*\.?\d*", v)
    if not m:
        return None
    x = float(m.group(0).replace(",", ""))
    # "3-4 million", "5 to 6 billion": the size after the range is the size of its first figure too
    rest = re.sub(r"^\s*(?:-|–|—|to)\s*[$£€]?\d[\d,]*\.?\d*(?=\s*[a-z])", "", v[m.end():], flags=re.I).strip().lower()
    for word, k in (("thousand", 1e3), ("million", 1e6), ("billion", 1e9), ("trillion", 1e12), ("bn", 1e9), ("mn", 1e6), ("tn", 1e12), ("k", 1e3), ("m", 1e6), ("b", 1e9), ("t", 1e12)):
        if rest.startswith(word) and (len(word) > 1 or not rest[1:2].isalpha()):
            return x * k
    return x


def _dollars(v, text):
    """An amount's plain number, held to how it is written on screen: 225 beside "$225K", or 282.8 beside "$282.8B",
    is that many thousands or billions (drawn as 225 dollars, the pile was next to nothing)."""
    n, t = _amount(v), _amount(text) if text else None
    if n and t and n > 0 and any(abs(t / n / k - 1) < .001 for k in (1e3, 1e6, 1e9, 1e12)):
        return t
    return n


_PRINTED = re.compile(r"\D{0,8}?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?: ?(?:thousand|million|billion|trillion|[KMBT]\b)|[%¢])?", re.I)


def _printed(v, n: int) -> str:
    """An amount as it is printed, in about n characters: a long one is written shorter ("$12.5 billion": "$12.5B") or loses
    the words after it, but its figure is never cut, which made it another amount ("$12.5", or "$1,234,567.89" as
    "$1,234,567.8")."""
    s = " ".join(str(v if isinstance(v, (str, int, float)) and not isinstance(v, bool) else "").split())
    if len(s) > n:
        s = re.sub(r"(?<=\d) ?(thousand|million|billion|trillion)\b", lambda m: {"th": "K", "mi": "M", "bi": "B", "tr": "T"}[m[1][:2].lower()], s, flags=re.I)
    if len(s) <= n:
        return s
    cut, fig = _short(s, n), _PRINTED.match(s)
    if not fig:
        return cut
    got = _PRINTED.match(cut)
    return cut if got and got.group(0) == fig.group(0) else fig.group(0) if len(fig.group(0)) <= 24 else ""


def _quoted(v, n: int) -> str:
    """Words quoted from a source, at most n characters; cut, they say so ("…"): they are shown as word for word."""
    s = _short(v, 10 ** 6)
    return s if len(s) <= n else _short(s, n - 1) + "…"


def _timing(src: dict, out: dict) -> dict:
    for key in ("on", "at"):
        if key in src:
            out[key] = src[key]
    return out


def _title(shot: dict, out: dict) -> dict:
    if _short(shot.get("title"), 90):
        out["title"] = _short(shot.get("title"), 90)
    return out


def _fix_timeline(shot: dict, notes: list) -> dict:
    """Dated events along a strip of tape: {date, text, value?}; "focus" names one of them."""
    out = _title(shot, {"kind": "timeline"})
    events, kept = [], []
    for i, e in enumerate(_list(shot.get("events"))):
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            e = {"date": e[0], "text": e[1]}
        if not isinstance(e, dict):
            continue
        date, text = _short(e.get("date") or e.get("year") or e.get("when"), 24), _short(e.get("text") or e.get("label") or e.get("event"), 70)
        if not date or not text:
            notes.append(f"timeline: event {e!r} needs a date and text")
            continue
        if len(events) >= MAX_EVENTS:
            notes.append(f"timeline: more than {MAX_EVENTS} events, {date!r} dropped")
            continue
        ev = {"date": date, "text": text}
        if _short(e.get("value"), 24):
            ev["value"] = _short(e.get("value"), 24)
        events.append(_timing(e, ev))
        kept.append(i)
    out["events"] = events
    f = shot.get("focus")
    if isinstance(f, int) and not isinstance(f, bool):
        if f in kept:   # the same event still, when one before it was dropped
            out["focus"] = kept.index(f)
    elif f is not None:
        hit = next((i for i, e in enumerate(events) if str(f).strip().lower() in (e["date"].lower(), e["text"].lower())), None)
        if hit is not None:
            out["focus"] = hit
    return out


def _fix_chart(shot: dict, notes: list) -> dict:
    """A line or bar chart on graph paper: points {label, value}, notes pinned to points."""
    out = _title(shot, {"kind": "chart", "style": "bars" if str(shot.get("style", "")).lower().startswith("bar") else "line"})
    for key in ("prefix", "suffix"):
        if _short(shot.get(key), 12):
            out[key] = _short(shot.get(key), 12)
    pts, kept = [], []
    dates = [str(p.get("label") or p.get("x") or p.get("date")) if isinstance(p, dict) else str(p) for p in _list(shot.get("points"))]
    if out["style"] == "bars" and len(dates) > MAX_BARS and all(re.search(r"\d", d) for d in dates):
        out["style"] = "line"   # too many years for bars: a line keeps them all (the latest were the ones cut)
        notes.append(f"chart: more than {MAX_BARS} bars: drawn as a line")
    cap = MAX_BARS if out["style"] == "bars" else MAX_POINTS
    room = 28 if len(_list(shot.get("points"))) <= 4 else 16   # a few points have room for whole labels
    for i, p in enumerate(_list(shot.get("points"))):
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            p = {"label": p[0], "value": p[1]}
        if not isinstance(p, dict):
            continue
        label, v = _short(p.get("label") or p.get("x") or p.get("date"), room), p.get("value", p.get("y"))
        if isinstance(v, str):
            n, unit = _amount(v), _amount(f"1{out.get('suffix', '')}")
            # "$34.5B" on a chart whose suffix is already "B" is 34.5
            v = v if n is None else round(n / unit, 6) if n != _amount(re.sub(r"[A-Za-z]", "", v)) else n
        if not label or not isinstance(v, (int, float)) or isinstance(v, bool):
            notes.append(f"chart: point {p!r} needs a label and a number")
            continue
        if len(pts) >= cap:
            notes.append(f"chart: more than {cap} points, {label!r} dropped")
            continue
        pts.append(_timing(p, {"label": label, "value": v}))
        kept.append(i)
    out["points"] = pts
    labels = [p["label"].lower() for p in pts]
    done = shot.get("indexed") is True   # checked before: its notes and highlight are places in the list, not labels
    if done or any(x.isdigit() and int(x) < len(pts) for x in labels):   # (only said when a label could be taken for a place)
        out["indexed"] = True

    def point(v):
        """Which point a note or the highlight names: a label, else its place in the list as written."""
        key = _short(v, room).lower()   # cut as the labels are, so it still matches
        if key in labels and not (done and isinstance(v, int)):
            return labels.index(key)
        return kept.index(int(key)) if key.isdigit() and int(key) in kept else None
    marks = []
    for n_ in _dicts(shot.get("notes")):
        i = point(n_.get("point", n_.get("label", "")))
        if i is None or not _short(n_.get("text"), 40):
            notes.append(f"chart: note {n_!r} dropped (\"point\" must be one of the labels)")
            continue
        if len(marks) < MAX_NOTES:
            marks.append(_timing(n_, {"point": i, "text": _short(n_.get("text"), 40)}))
    out["notes"] = marks
    hl = shot.get("highlight")
    if hl is not None and point(hl) is not None:
        out["highlight"] = point(hl)
    return out


def _fix_web(shot: dict, notes: list) -> dict:
    """People and companies pinned up and joined by red string: nodes {id, label, role?, photo?, icon?}."""
    out = _title(shot, {"kind": "web"})
    nodes, ids = [], {}
    for n_ in _list(shot.get("nodes")):
        n_ = {"label": n_} if isinstance(n_, str) else dict(n_) if isinstance(n_, dict) else None
        label = _short((n_ or {}).get("label") or (n_ or {}).get("name") or (n_ or {}).get("id"), 40)
        if not label:
            continue
        nid = _short(n_.get("id"), 48) or re.sub(r"\W+", "_", label.lower()).strip("_") or f"n{len(nodes)}"
        if nid in ids:
            continue
        if len(nodes) >= MAX_PEOPLE:
            notes.append(f"web: more than {MAX_PEOPLE} cards, {label!r} dropped")
            continue
        node = {"id": nid, "label": label}
        if _short(n_.get("role"), 40):
            node["role"] = _short(n_.get("role"), 40)
        if isinstance(n_.get("photo"), str) and n_["photo"].strip():
            node["photo"] = _short(n_["photo"], 120)
        if n_.get("icon"):
            ic = _closest(n_.get("icon"), icons(), None)
            if ic:
                node["icon"] = ic
        ids[nid] = nid
        ids.setdefault(label.lower(), nid)
        nodes.append(_timing(n_, node))
    links, seen = [], set()
    for x in _dicts(shot.get("links")):
        a = ids.get(_short(x.get("from"), 48)) or ids.get(_short(x.get("from"), 48).lower())
        z = ids.get(_short(x.get("to"), 48)) or ids.get(_short(x.get("to"), 48).lower())
        if not a or not z or a == z or frozenset((a, z)) in seen:
            notes.append(f"web: string {x.get('from')!r} -> {x.get('to')!r} dropped")
            continue
        if len(links) >= MAX_STRINGS:
            notes.append(f"web: more than {MAX_STRINGS} strings")
            break
        seen.add(frozenset((a, z)))
        link = {"from": a, "to": z}
        if _short(x.get("label"), 30):
            link["label"] = _short(x.get("label"), 30)
        links.append(_timing(x, link))
    out["nodes"], out["links"] = nodes, links
    c = shot.get("center")
    if c and (ids.get(_short(c, 48)) or ids.get(_short(c, 48).lower())):
        out["center"] = ids.get(_short(c, 48)) or ids.get(_short(c, 48).lower())
    return out


def _fix_stack(shot: dict, notes: list) -> dict:
    """Piles of cash side by side, as tall as the money: stacks {label, value (a plain number), text}."""
    out = _title(shot, {"kind": "stack"})
    stacks = []
    for x in _list(shot.get("stacks") or shot.get("items")):
        if not isinstance(x, dict):
            continue
        label, v = _short(x.get("label"), 40), x.get("value")
        if isinstance(v, str):
            n = _amount(v)
            if n is not None and not x.get("text"):
                x = dict(x, text=v)
            v = n
        v = _dollars(v, x.get("text"))
        if not label or not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            notes.append(f"stack: {x!r} needs a label and a positive number")
            continue
        if len(stacks) >= MAX_STACKS:
            notes.append(f"stack: more than {MAX_STACKS} stacks")
            break
        st = {"label": label, "value": v}
        if _printed(x.get("text"), 24):
            st["text"] = _printed(x.get("text"), 24)
        stacks.append(_timing(x, st))
    out["stacks"] = stacks
    return out


def _fix_document(shot: dict, notes: list) -> dict:
    """A typed document (memo, letter, email, receipt, contract) whose lines type on; lines can be
    highlighted or blacked out; a stamp can land at the end."""
    style = str(shot.get("style") or "memo").lower()
    out = _title(shot, {"kind": "document", "style": style if style in DOC_STYLES else "memo"})
    if _short(shot.get("heading"), 40):
        out["heading"] = _short(shot.get("heading"), 40)
    meta = []
    for m in _list(shot.get("meta"))[:4]:
        if isinstance(m, dict):
            m = [m.get("label") or m.get("key"), m.get("value") or m.get("text")]
        if isinstance(m, (list, tuple)) and len(m) >= 2 and _short(m[0], 14) and _short(m[1], 60):
            meta.append([_short(m[0], 14), _short(m[1], 60)])
    out["meta"] = meta
    lines = []
    for ln in _texts(shot.get("lines")):
        if isinstance(ln, (list, tuple)) and len(ln) >= 2:   # ["Booking fee", "$4"]
            ln = {"text": ln[0], "amount": ln[1]}
        ln = {"text": ln} if isinstance(ln, str) else dict(ln) if isinstance(ln, dict) else None
        text = _quoted((ln or {}).get("text"), 110)
        if not text:
            continue
        if len(lines) >= MAX_LINES:
            notes.append(f"document: more than {MAX_LINES} lines")
            break
        row = {"text": text}
        if _printed(ln.get("amount"), 18):
            row["amount"] = _printed(ln.get("amount"), 18)
        mark = str(ln.get("mark") or "").lower()
        if mark in ("highlight", "redact"):
            row["mark"] = mark
        elif mark in ("redacted", "black", "blackout", "censor"):
            row["mark"] = "redact"
        elif mark in ("highlighted", "marker", "yellow"):
            row["mark"] = "highlight"
        lines.append(_timing(ln, row))
    out["lines"] = lines
    # the bottom line: the items add up to it, and it lands big at the end
    tot = shot.get("total")
    tot = {"amount": tot} if isinstance(tot, (str, int, float)) and not isinstance(tot, bool) else tot
    if isinstance(tot, dict) and _printed(tot.get("amount"), 18):
        out["total"] = _timing(tot, {"label": _short(tot.get("label"), 24) or "TOTAL", "amount": _printed(tot.get("amount"), 18)})
    stamp = shot["stamp"].get("text") if isinstance(shot.get("stamp"), dict) else shot.get("stamp")
    if _short(stamp, 18):
        out["stamp"] = _short(stamp, 18).upper()
    return out


# ---------------------------------------------------------------- receipts split, spreadsheets, headlines, fine print, two sides, scale, plans

def _fix_split(shot: dict, notes: list) -> dict:
    """Your receipt: a till receipt of everyday items (text, amount) that prints, then a total, then
    where each dollar of it goes: parts {label, value (a share: cents of a dollar or a percent), text}."""
    out = _title(shot, {"kind": "split"})
    if _short(shot.get("heading"), 30):
        out["heading"] = _short(shot.get("heading"), 30).upper()
    items = []
    for x in _list(shot.get("items")):
        x = {"text": x[0], "amount": x[1]} if isinstance(x, (list, tuple)) and len(x) >= 2 else x   # ["Cereal", "$4.99"]
        if not isinstance(x, dict) or not _short(x.get("text"), 30) or not _printed(x.get("amount"), 12):
            continue
        if len(items) >= MAX_RECEIPT:
            notes.append(f"split: more than {MAX_RECEIPT} items")
            break
        items.append(_timing(x, {"text": _short(x.get("text"), 30), "amount": _printed(x.get("amount"), 12)}))
    out["items"] = items
    tot = shot.get("total")
    tot = {"amount": tot} if isinstance(tot, (str, int, float)) and not isinstance(tot, bool) else tot
    if isinstance(tot, dict) and _printed(tot.get("amount"), 14):
        out["total"] = _timing(tot, {"label": _short(tot.get("label"), 16) or "TOTAL", "amount": _printed(tot.get("amount"), 14)})
    sp = shot.get("split") if isinstance(shot.get("split"), dict) else {"parts": shot.get("parts")}
    parts = []
    for x in _dicts(sp.get("parts")):
        v = _amount(x.get("value"))
        if not _short(x.get("label"), 32) or v is None or v <= 0:
            notes.append(f"split: part {x!r} needs a label and a positive share")
            continue
        if len(parts) >= MAX_PARTS:
            notes.append(f"split: more than {MAX_PARTS} parts")
            break
        text = _printed(x.get("text"), 14) or (_printed(x["value"], 14) if isinstance(x.get("value"), str) else "")
        if re.search(r"[%¢]", text) and _amount(text) and abs(v * 100 / _amount(text) - 1) < .02:
            v = round(v * 100, 4)   # (.15 beside "15¢" is 15 of the 100: drawn as it was, the bar was all but empty)
        part = {"label": _short(x.get("label"), 32), "value": v}
        if text:   # ("15¢" written as the value is how it is shown)
            part["text"] = text
        parts.append(_timing(x, part))
    if parts:
        out["split"] = {"title": _short(sp.get("title"), 50) or "Where each dollar goes", "parts": parts}
    if not items and parts:   # nothing to print: the parts are the receipt
        out["items"] = [{"text": p["label"], "amount": p.get("text") or f"{p['value']:g}"} for p in parts]
    return out


def _fix_sheet(shot: dict, notes: list) -> dict:
    """The maths on a spreadsheet: rows {label, value (as shown), formula (=B1*0.015), mark: "answer"}
    filling in one by one, the formula typed in the bar, the cells it uses outlined."""
    out = _title(shot, {"kind": "sheet"})
    rows = []
    for x in _dicts(shot.get("rows")):
        if not _short(x.get("label"), 48) or not _printed(x.get("value"), 18):
            notes.append(f"sheet: row {x!r} needs a label and a value")
            continue
        if len(rows) >= MAX_ROWS:
            notes.append(f"sheet: more than {MAX_ROWS} rows")
            break
        row = {"label": _short(x.get("label"), 48), "value": _printed(x.get("value"), 18)}
        f = _short(x.get("formula"), 40)
        if f:
            row["formula"] = f if f.startswith("=") else "=" + f
            if any(int(r) > len(rows) for r in re.findall(r"[A-Za-z](\d+)", row["formula"]) if r.isdigit()):
                notes.append(f"sheet: {row['formula']!r} uses a row below it")
        if str(x.get("mark") or "").lower() in ("answer", "result", "total", "highlight"):
            row["mark"] = "answer"
        rows.append(_timing(x, row))
    if rows and not any(r.get("mark") for r in rows) and rows[-1].get("formula"):
        rows[-1]["mark"] = "answer"
    out["rows"] = rows
    return out


def _fix_headlines(shot: dict, notes: list) -> dict:
    """Real headlines from the sources, pinned up one over another: items {outlet, text, date}."""
    out = _title(shot, {"kind": "headlines"})
    items = []
    for x in _dicts(shot.get("items")):
        text = _quoted(x.get("text") or x.get("headline"), 110)
        if not text or not _short(x.get("outlet"), 40):
            notes.append(f"headlines: {x!r} needs the outlet and the headline")
            continue
        if len(items) >= MAX_HEADLINES:
            notes.append(f"headlines: more than {MAX_HEADLINES}")
            break
        it = {"outlet": _short(x.get("outlet"), 40), "text": text}
        if _short(x.get("date"), 24):
            it["date"] = _short(x.get("date"), 24)
        items.append(_timing(x, it))
    out["items"] = items
    return out


def _fix_fineprint(shot: dict, notes: list) -> dict:
    """A page of small print and a magnifying glass over the one clause that matters: lines {text,
    clause: true} (the words of the real document); the rest of the page is unreadable grey."""
    out = _title(shot, {"kind": "fineprint"})
    if _short(shot.get("heading"), 50):
        out["heading"] = _short(shot.get("heading"), 50)
    if _short(shot.get("source"), 60):
        out["source"] = _short(shot.get("source"), 60)
    lines = []
    src = _texts(shot.get("lines")) or ([shot["clause"]] if shot.get("clause") else [])
    for x in src:
        x = {"text": x} if isinstance(x, str) else dict(x) if isinstance(x, dict) else {}
        text = _quoted(x.get("text"), 220)
        if not text:
            continue
        if len(lines) >= MAX_FINE:
            break
        ln = {"text": text}
        if x.get("clause") or x.get("mark") in ("clause", "highlight") or text == _quoted(shot.get("clause"), 220):
            ln["clause"] = True
        lines.append(_timing(x, ln))
    marked = [ln for ln in lines if ln.get("clause")]
    for ln in marked[1:]:
        ln.pop("clause")
    if lines and not marked:
        lines[-1]["clause"] = True
    out["lines"] = lines
    return out


def _fix_versus(shot: dict, notes: list) -> dict:
    """Two sides: a heading each (left, right), points {side, text} landing in turn, a verdict stamped
    between them at the end."""
    out = _title(shot, {"kind": "versus", "left": _short(shot.get("left") if not isinstance(shot.get("left"), dict) else shot["left"].get("label"), 36) or "The claim",
                        "right": _short(shot.get("right") if not isinstance(shot.get("right"), dict) else shot["right"].get("label"), 36) or "The record"})
    pts = []
    raw = _dicts(shot.get("points"))
    for side in ("left", "right"):   # {"left": {"label", "points": [...]}} too
        if isinstance(shot.get(side), dict):
            raw += [dict(p, side=side) if isinstance(p, dict) else {"side": side, "text": p} for p in _list(shot[side].get("points"))]
    count = {"left": 0, "right": 0}
    for x in raw:
        side = "left" if str(x.get("side")).lower() in ("left", "l", "claim", "a") else "right"
        text = _short(x.get("text"), 70)
        if not text:
            continue
        if count[side] >= MAX_SIDE:
            notes.append(f"versus: more than {MAX_SIDE} points a side")
            continue
        count[side] += 1
        pts.append(_timing(x, {"side": side, "text": text}))
    out["points"] = pts
    v = shot.get("verdict")
    v = {"text": v} if isinstance(v, str) else v
    if isinstance(v, dict) and _short(v.get("text"), 22):
        out["verdict"] = _timing(v, {"text": _short(v.get("text"), 22).upper()})
    return out


def _fix_scale(shot: dict, notes: list) -> dict:
    """How big an amount of money is, as cash: a ladder from one $100 bill up to the pile that size.
    amounts: [{value (US dollars, a plain number), text, label}] (one)."""
    out = _title(shot, {"kind": "scale"})
    am = []
    for x in _dicts(shot.get("amounts")) or ([shot] if shot.get("value") is not None else []):
        v = _dollars(x.get("value"), x.get("text"))
        if v is None or v < 1000:
            notes.append(f"scale: {x.get('value')!r} needs to be a dollar amount of at least $1,000")
            continue
        a = {"value": v, "text": _printed(x.get("text"), 18), "label": _short(x.get("label"), 50) or ""}
        am.append(_timing(x, a))
        break
    out["amounts"] = am
    return out


def _fix_blueprint(shot: dict, notes: list) -> dict:
    """A plan drawn in white on blueprint paper: zones {id, label, x, y, w, h} on a 100 x 60 grid,
    arrows {from, to, label} between zones, notes {zone, text} in marker, a highlight zone."""
    out = _title(shot, {"kind": "blueprint"})
    zones, ids = [], set()
    for x in _dicts(shot.get("zones")):
        zid, label = str(x.get("id") or x.get("label") or "").strip(), _short(x.get("label"), 30)
        try:
            X, Y, Wd, Ht = (float(num(x.get(k), None)) for k in ("x", "y", "w", "h"))
        except TypeError:
            notes.append(f"blueprint: zone {x!r} needs x, y, w, h on the 100 x 60 grid")
            continue
        X, Y = max(0, min(96, X)), max(0, min(56, Y))
        Wd, Ht = max(4, min(100 - X, Wd)), max(4, min(60 - Y, Ht))
        if not zid or not label or zid in ids:
            continue
        if len(zones) >= MAX_ZONES:
            notes.append(f"blueprint: more than {MAX_ZONES} zones")
            break
        # (a zone mostly on top of another one is a mistake: it is dropped)
        if any(min(X + Wd, z["x"] + z["w"]) - max(X, z["x"]) > .6 * min(Wd, z["w"]) and min(Y + Ht, z["y"] + z["h"]) - max(Y, z["y"]) > .6 * min(Ht, z["h"]) for z in zones):
            notes.append(f"blueprint: zone {zid!r} overlaps another")
            continue
        ids.add(zid)
        zones.append(_timing(x, {"id": zid, "label": label, "x": X, "y": Y, "w": Wd, "h": Ht}))
    out["zones"] = zones
    by_label = {z["label"].lower(): z["id"] for z in zones}

    def zone(v):   # arrows and notes may name a zone by its label, or by an id written as a number
        v = str(v or "").strip()
        return v if v in ids else by_label.get(_short(v, 30).lower())
    out["arrows"], out["notes"] = [], []
    for a in _dicts(shot.get("arrows")):
        i, j = zone(a.get("from")), zone(a.get("to"))
        if not i or not j or i == j or len(out["arrows"]) >= MAX_ARROWS:
            notes.append(f"blueprint: arrow {a.get('from')!r} -> {a.get('to')!r} dropped")
            continue
        out["arrows"].append(_timing(a, {"from": i, "to": j, "label": _short(a.get("label"), 24)}))
    for n in _dicts(shot.get("notes")):
        if not zone(n.get("zone")) or not _short(n.get("text"), 40) or len(out["notes"]) >= 3:
            notes.append(f"blueprint: note on {n.get('zone')!r} dropped")
            continue
        out["notes"].append(_timing(n, {"zone": zone(n["zone"]), "text": _short(n.get("text"), 40)}))
    if zone(shot.get("highlight")):
        out["highlight"] = zone(shot["highlight"])
    return out


def _fix_thread(shot: dict, notes: list) -> dict:
    """A phone text thread: messages {from, me, text} arriving one by one."""
    out = _title(shot, {"kind": "thread", "contact": _short(shot.get("contact") or shot.get("with"), 30)})
    msgs = []
    for x in _dicts(shot.get("messages") or shot.get("lines")):
        text = _short(x.get("text"), 110)
        if not text:
            continue
        if len(msgs) >= MAX_MESSAGES:
            notes.append(f"thread: more than {MAX_MESSAGES} messages")
            break
        msgs.append(_timing(x, {"from": _short(x.get("from") or x.get("who"), 24), "me": bool(x.get("me")), "text": text}))
    out["messages"] = msgs
    return out


def _fix_broadcast(shot: dict, notes: list) -> dict:
    """A TV news broadcast: a channel bug, an anchor name, a ticker, a headline and chyron lines."""
    out = _title(shot, {"kind": "broadcast", "channel": _short(shot.get("channel"), 18).upper() or "NEWS",
                        "anchor": _short(shot.get("anchor"), 30)})
    out["ticker"] = [t for t in (_short(x, 90) for x in _texts(shot.get("ticker"))) if t][:6]
    lines = []
    for x in _texts(shot.get("lines")):
        x = x if isinstance(x, dict) else {"text": x}
        text = _short(x.get("text"), 70)
        if text and len(lines) < 4:
            lines.append(_timing(x, {"text": text}))
    if not lines and _short(shot.get("headline"), 70):
        lines = [{"text": _short(shot.get("headline"), 70)}]
    if lines and _short(shot.get("headline"), 70) and lines[0]["text"] != _short(shot.get("headline"), 70):
        out["headline"] = _short(shot.get("headline"), 70)
    out["lines"] = lines
    return out


def _fix_desktop(shot: dict, notes: list) -> dict:
    """A retro computer screen: windows {title, lines, button} opening one after another."""
    out = _title(shot, {"kind": "desktop", "os": "win98"})
    wins = []
    for x in _dicts(shot.get("windows")):
        lines = [t for t in (_short(l, 60) for l in _texts(x.get("lines"))) if t][:5]
        if not lines and not _short(x.get("title"), 30):
            continue
        if len(wins) >= MAX_WINDOWS:
            notes.append(f"desktop: more than {MAX_WINDOWS} windows")
            break
        wins.append(_timing(x, {"title": _short(x.get("title"), 30) or "Message", "lines": lines,
                                "button": _short(x.get("button"), 12)}))
    out["windows"] = wins
    return out


def _fix_comic(shot: dict, notes: list) -> dict:
    """A comic strip: 3-4 panels {caption, balloon, icon}."""
    out = _title(shot, {"kind": "comic"})
    panels = []
    for x in _dicts(shot.get("panels")):
        cap = _short(x.get("caption"), 90)
        if not cap and not _short(x.get("balloon"), 60):
            continue
        if len(panels) >= MAX_PANELS:
            notes.append(f"comic: more than {MAX_PANELS} panels")
            break
        icon = _closest(x.get("icon"), icons(), "") if x.get("icon") else ""
        panels.append(_timing(x, {"caption": cap, "balloon": _short(x.get("balloon"), 60), "icon": icon}))
    out["panels"] = panels
    return out


def _fix_footage(shot: dict, notes: list) -> dict:
    """An archival clip: a search for the Internet Archive's public-domain films and a caption. The pipeline fills
    "clip" and "credit" when it has found one (footage.gather); without a find it becomes a board photo."""
    q = _short(shot.get("query"), 80)
    out = {"kind": "footage", "query": q}
    if _short(shot.get("caption"), 60):
        out["caption"] = _short(shot.get("caption"), 60)
    for k in ("clip", "credit", "offset"):
        if shot.get(k) is not None:
            out[k] = shot[k]
    return out


MAX_MESSAGES, MAX_WINDOWS, MAX_PANELS = 6, 3, 4
FIXERS = {"thread": _fix_thread, "broadcast": _fix_broadcast, "desktop": _fix_desktop, "comic": _fix_comic,
          "footage": _fix_footage, "timeline": _fix_timeline, "chart": _fix_chart, "web": _fix_web, "stack": _fix_stack, "document": _fix_document,
          "split": _fix_split, "sheet": _fix_sheet, "headlines": _fix_headlines, "fineprint": _fix_fineprint,
          "versus": _fix_versus, "scale": _fix_scale, "blueprint": _fix_blueprint}
# where each one's content is (empty without it)
CONTENT = {"thread": "messages", "broadcast": "lines", "desktop": "windows", "comic": "panels", "timeline": "events", "chart": "points", "web": "nodes", "stack": "stacks", "document": "lines",
           "split": "items", "sheet": "rows", "headlines": "items", "fineprint": "lines", "versus": "points",
           "scale": "amounts", "blueprint": "zones"}
