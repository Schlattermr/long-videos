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
import re
from functools import lru_cache

from .config import ROOT, SCENES
from .episode import Episode, beat_id, num

REMOTION = ROOT / "remotion" / "src" / "lowpoly"
BOARD_TYPES = {"photo", "note", "stamp", "sticky", "quote", "number", "dots", "chart", "timeline", "list", "compare",
               "chapter", "title", "strike", "article"}
OVERLAY_TYPES = {"label", "tag", "counter", "stamp", "sticky", "checklist", "title"}
CAMERA = {"wide", "medium", "close", "two_shot", "over_shoulder", "low", "high"}
MOVES = {"push", "pull", "pan_left", "pan_right", "orbit", "crane_up", "crane_down", "still"}
HOLDS = {"phone", "briefcase", "newspaper", "coffee", "cash", "folder"}
MAX_ITEMS = 3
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
           "centre": "center", "middle": "center", "money": "cash", "computer": "laptop", "newspaper_stack": "newspaper"}
BASE_MARKS = ["left", "center", "right", "back_left", "back_right"]


@lru_cache(None)
def catalogue() -> dict:
    """{"sets": {set: [marks]}, "poses": [...], "props": [...]} from the renderer's source."""
    sets_src = (REMOTION / "Sets.tsx").read_text()
    body = sets_src[sets_src.index("export const SETS"):] + (REMOTION / "MoreSets.tsx").read_text().split("export const MORE_SETS", 1)[-1]
    sets = {}
    for m in re.finditer(r"^\s*(\w+): \{.*?marks: M\(\{(.*?)\}\)", body, re.M):
        sets[m.group(1)] = list(dict.fromkeys(BASE_MARKS + re.findall(r"(\w+): \[", m.group(2))))
    poses = re.findall(r"'(\w+)'", re.search(r"export const POSES[^=]*=\s*\[(.*?)\];",
                                              (REMOTION / "Person.tsx").read_text(), re.S).group(1))
    props = re.findall(r"'(\w+)'", re.search(r"export const PROP_TYPES\s*=\s*\[(.*?)\];",
                                              (REMOTION / "Variety.tsx").read_text(), re.S).group(1))
    board = set(re.findall(r"^  (\w+)\(it, b", (SCENES / "board.html").read_text(), re.M)) or BOARD_TYPES
    return {"sets": sets, "poses": poses, "props": props, "board": board}


def _closest(word, choices, default):
    w = str(word or "").strip().lower().replace(" ", "_").replace("-", "_")
    if w in choices:
        return w
    if ALIASES.get(w) in choices:
        return ALIASES[w]
    hit = difflib.get_close_matches(w, list(choices), n=1, cutoff=0.6)
    return hit[0] if hit else default


def _number(q: dict, key: str = "value") -> bool:
    """A number given as text ("$225,000", "6.1B", "about 40%") split into prefix, value and suffix.
    False if there is no number in it."""
    v = q.get(key)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return True
    m = re.match(r"\s*([^\d\-.]*)\s*(-?[\d,]*\.?\d+)\s*(.*)", str(v or ""))
    if not m:
        return False
    digits = m.group(2).replace(",", "")
    q[key] = float(digits) if "." in digits else int(digits)
    if key == "value":
        pre, suf = m.group(1).strip(), m.group(3).strip()
        q.setdefault("prefix", pre + " " if len(pre) > 1 and pre[-1].isalpha() else pre)
        q.setdefault("suffix", " " + suf if len(suf) > 1 and suf[0].isalpha() else suf)
        if "." in digits:
            q.setdefault("decimals", len(digits.split(".")[1]))
    return True


def _list(xs) -> list:
    return xs if isinstance(xs, list) else []


def _dicts(xs) -> list:
    return [x for x in _list(xs) if isinstance(x, dict)]


def _text_of(it: dict) -> str:
    for k in ("text", "label", "title", "caption", "value", "query"):
        if isinstance(it.get(k), (str, int, float)) and str(it[k]).strip():
            return str(it[k]).strip()
    return ""


def _board_item(it: dict, titles: dict, chapter: int, notes: list) -> dict | None:
    cat = catalogue()
    t = it.get("type")
    if t not in cat["board"]:
        new = _closest(t, cat["board"], "note")
        if new == "note" or t is None:
            text = _text_of(it)
            if not text:
                notes.append(f"dropped an empty {t!r} item")
                return None
            it = {"type": "note", "text": text, **({"at": it["at"]} if "at" in it else {}), **({"on": it["on"]} if "on" in it else {})}
        else:
            it = {**it, "type": new}
        notes.append(f"item type {t!r} -> {it['type']!r}")
        t = it["type"]
    if t == "number" and not _number(it):
        notes.append(f"number {it.get('value')!r} has no digits: shown as a note")
        it = {"type": "note", "text": str(it.get("label") or (it.get("value") if isinstance(it.get("value"), str) else ""))}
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
        evs = []
        for e in _list(it.get("events")):
            if isinstance(e, dict):
                e = [e.get("year") or e.get("date") or e.get("label"), e.get("event") or e.get("text")]
            if isinstance(e, (list, tuple)) and len(e) >= 2 and e[1]:
                evs.append([str(e[0]), str(e[1])])
        if not evs:
            notes.append("timeline without events: dropped")
            return None
        if evs != it.get("events"):
            it["events"] = evs
    elif t == "list":
        rows = [{"text": r} if isinstance(r, str) else r for r in _list(it.get("items"))]
        rows = [r for r in rows if isinstance(r, dict) and r.get("text")]
        if not rows:
            notes.append("list without items: shown as a note")
            it = {"type": "note", "text": it.get("title") or ""}
        else:
            it["items"] = rows
    elif t == "compare":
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
        if len(text) > 420:   # keep whole words, and show that it goes on
            text = text[:420].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        it["text"] = text
        hl = str(it.get("highlight") or "").strip()
        if hl and hl.lower() not in text.lower():   # the marker can only cross words that are there
            notes.append(f"article highlight {hl[:40]!r} isn't in its text: no highlight")
            it.pop("highlight", None)
        if not it.get("source"):   # not a quotation either: plain handwriting, no quote marks
            notes.append("article without a source: shown as a note")
            it = {"type": "note", "text": it.get("headline") or text, **({"at": it["at"]} if "at" in it else {}),
                  **({"on": it["on"]} if "on" in it else {})}
    elif t == "chapter":
        if not it.get("title") and 0 <= chapter < len(titles["chapters"]):
            it["title"] = titles["chapters"][chapter]
        it.setdefault("number", chapter)
    elif t == "title" and not it.get("title"):
        it["title"] = titles["episode"]
    if it.get("type") == "note" and not str(it.get("text") or "").strip():
        return None
    return it


def fix_shot(shot: dict, cast: dict, titles: dict, chapter: int) -> tuple:
    """(the shot in a shape the renderers draw correctly, [what was changed])."""
    cat = catalogue()
    notes = []
    shot = dict(shot) if isinstance(shot, dict) else {}
    if shot.get("kind") == "scene":
        if not isinstance(shot.get("opts"), dict):
            shot.pop("opts", None)
        s = shot.get("set")
        shot["set"] = _closest(s, cat["sets"], "office")
        if shot["set"] != s:
            notes.append(f"set {s!r} -> {shot['set']!r}")
        marks = cat["sets"][shot["set"]]
        names = {str(v.get("name", "")).lower(): k for k, v in cast.items() if isinstance(v, dict)}
        actors, taken = [], set()
        for a in _dicts(shot.get("cast")):
            a = dict(a)
            if a.get("id") not in cast:   # an id that isn't in the cast: match it by name, else drop it
                hit = difflib.get_close_matches(str(a.get("id", "")).lower(), list(names) + list(cast), n=1, cutoff=0.6)
                new = names.get(hit[0], hit[0]) if hit else None
                notes.append(f"cast {a.get('id')!r} -> {new!r}" if new else f"dropped {a.get('id')!r} (not in the cast)")
                if not new or any(x["id"] == new for x in actors):
                    continue
                a["id"] = new
            if any(x["id"] == a["id"] for x in actors):
                continue
            m = _closest(a.get("mark"), marks, "center")
            if m in taken:   # two people on one spot would stand inside each other
                free = [x for x in marks if x not in taken]
                m = free[0] if free else m
                notes.append(f"{a['id']} moved to {m!r} (spot taken)")
            taken.add(m)
            a["mark"] = m
            a["pose"] = _closest(a.get("pose"), cat["poses"], "stand")
            a["then"] = [dict(c, pose=_closest(c.get("pose"), cat["poses"], "stand")) for c in _dicts(a.get("then"))]
            if isinstance(a.get("walk"), str):   # "walk": "left" means walk to that mark
                a["walk"] = {"to": a["walk"]}
            if isinstance(a.get("walk"), dict):
                a["walk"] = dict(a["walk"], to=_closest(a["walk"].get("to"), marks, "center"),
                                 seconds=min(max(num(a["walk"].get("seconds"), 2.2), 0.5), 6.0))
            elif "walk" in a:
                a.pop("walk")
            if not isinstance(a.get("laugh"), (dict, bool, type(None))):
                a["laugh"] = True
            if a.get("holds") and a["holds"] not in HOLDS:
                notes.append(f"{a['id']} can't hold {a['holds']!r}")
                a.pop("holds")
            actors.append(a)
        ids = {a["id"] for a in actors}
        for a in actors:
            if a.get("face") not in (None, "camera") and a["face"] not in ids - {a["id"]}:
                a.pop("face")
        shot["cast"] = actors
        props = []
        for p in _dicts(shot.get("props")):
            t = _closest(p.get("type"), cat["props"], None)
            if not t:
                notes.append(f"dropped prop {p.get('type')!r}")
                continue
            props.append(dict(p, type=t, at=_closest(p.get("at"), marks, "center")))
        shot["props"] = props
        cam = shot.get("camera")
        cam = dict(cam) if isinstance(cam, dict) else {"preset": cam} if isinstance(cam, str) else {}
        cam["preset"] = _closest(cam.get("preset"), CAMERA, "medium" if actors else "wide")
        ids = [a["id"] for a in actors]
        if cam.get("subject") not in ids:
            cam["subject"] = ids[0] if ids else None
        if cam.get("other") not in ids or cam.get("other") == cam.get("subject"):
            cam["other"] = next((i for i in ids if i != cam.get("subject")), None)
        if cam["preset"] in ("two_shot", "over_shoulder") and not cam.get("other"):
            cam["preset"] = "medium"
        if not ids and cam["preset"] in ("medium", "close", "low"):
            cam["preset"] = "wide"
        if cam.get("move") and cam["move"] not in MOVES:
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
                p = {"type": "label", "text": _text_of(p), "place": p.get("place", "bottom_left")}
            if p["type"] == "counter" and "from" in p and not _number(p, "from"):
                p.pop("from")
            if p["type"] == "checklist":
                p["items"] = [{"text": r} if isinstance(r, str) else r for r in _list(p.get("items"))
                              if (isinstance(r, str) and r.strip()) or (isinstance(r, dict) and r.get("text"))]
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
            if it:
                items.append(it)
        if len(items) > MAX_ITEMS:   # the board's layout has room for three
            notes.append(f"{len(items)} items: kept the first {MAX_ITEMS}")
            items = items[:MAX_ITEMS]
        shot["items"] = items
    return shot, notes


def fallback(shot: dict, say: str, cast: dict) -> dict:
    """The plain version of a shot that always renders: the same kind (so the segments around it
    don't change), one person standing in the same set, or one clean note on the board with the
    beat's main words."""
    if (shot or {}).get("kind") == "scene":
        who = next((a["id"] for a in _dicts(shot.get("cast")) if a.get("id") in cast), None)
        return {"kind": "scene", "set": _closest(shot.get("set"), catalogue()["sets"], "office"),
                "camera": {"preset": "medium" if who else "wide", "move": "push", **({"subject": who} if who else {})},
                "cast": [{"id": who, "mark": "center", "pose": "think"}] if who else []}
    texts = []
    for it in (shot or {}).get("items") or []:
        if not isinstance(it, dict) or it.get("type") in ("photo", "chapter", "title"):
            continue
        q = dict(it)
        if q.get("type") == "number" and _number(q):   # "$6.1B revenue", written by hand
            v = f"{q['value']:,.{int(num(q.get('decimals'), 0))}f}" if isinstance(q["value"], float) else f"{q['value']:,}"
            texts.append(f"{q.get('prefix', '')}{v}{q.get('suffix', '')} {q.get('label', '')}".strip())
        else:
            texts.append(_text_of(q))
    text = next((t for t in texts if 2 < len(t) <= 60), "") or " ".join(str(say).split()[:8]).rstrip(",.;:") + "…"
    return {"kind": "board", "items": [{"type": "note", "text": text}]}


INTRO_SECONDS, OUTRO_SECONDS = 1.2, 7.0   # the way in is only the fade up: the hook confirms the click at once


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
        th = sc.get("thumbnail") or {}
        # the picture they clicked on, when it's a 3D scene, fading up as the hook says what they clicked for
        first = dict(th["shot"], kind="scene") if th.get("kind") == "scene" and isinstance(th.get("shot"), dict) else None
        first = first or next((b.get("shot") for ch in chs for b in ch.get("beats", [])
                               if isinstance(b, dict) and (b.get("shot") or {}).get("kind") == "scene"), None)
        if first:
            cast = [{"id": a["id"], "mark": a.get("mark"), "pose": "stand" if a.get("walk") else a.get("pose", "stand"),
                     **({"holds": a["holds"]} if a.get("holds") else {})}
                    for a in first.get("cast") or [] if isinstance(a, dict) and a.get("id")]
            intro = {"kind": "scene", "set": first.get("set"), "opts": first.get("opts") or {}, "cast": cast,
                     "props": first.get("props") or [], "camera": dict(first["camera"] if isinstance(first.get("camera"), dict) else {"preset": "wide"}, move="push"), "one_angle": True}
            chs[0].setdefault("beats", []).insert(0, {"id": "intro", "hold": INTRO_SECONDS, "shot": intro,
                                                      "edit": {"music": "swell"}})
    if "outro" not in ids:
        chs[-1].setdefault("beats", []).append({"id": "outro", "hold": OUTRO_SECONDS, "shot": {
            "kind": "board", "recap": True,
            "items": [{"type": "title", "kicker": "Thanks for watching", "title": sc.get("title", ""), "at": 0.05}]}})


def lint(ep: Episode) -> list:
    """Fix every shot in script.json; returns (and saves to shots.json) what was changed."""
    sc = ep.load("script.json")
    bookends(sc)
    cast = sc.get("cast") or {}
    titles = {"episode": sc.get("title", ""), "chapters": [c.get("title", "") for c in sc.get("chapters", [])]}
    report = []
    for ci, ch in enumerate(sc.get("chapters", [])):
        for bi, b in enumerate(ch.get("beats", [])):
            fixed, notes = fix_shot(b.get("shot") or {}, cast, titles, ci)
            if fixed["kind"] == "board" and not fixed["items"] and str(b.get("say") or "").strip():
                fixed = fallback(fixed, b["say"], cast)   # an empty board: the line's first words as a note
                notes.append("empty board: a note from the line")
            if notes or fixed != b.get("shot"):
                b["shot"] = fixed
            if notes:
                report.append({"beat": beat_id(ci, bi, b), "fixes": notes})
    ep.save("script.json", sc)
    ep.save("shots.json", report)
    n = sum(len(r["fixes"]) for r in report)
    print(f"  shot check: {n} fix(es) in {len(report)} beat(s)", flush=True)
    for r in report[:20]:
        print(f"    {r['beat']}: {'; '.join(r['fixes'])}", flush=True)
    return report


__all__ = ["lint", "fix_shot", "fallback", "catalogue", "num"]
