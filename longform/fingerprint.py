"""How alike two episodes are, measured, so the plan can be held to it.

An episode's fingerprint is what a viewer takes in without reading it: the mix of kinds of picture, the board items,
the camera and poses, the sets, how the hook and the chapter titles are shaped, how each chapter opens, and the choices
the outline made (format, structure, delivery, look, device...). distance() is 0 for the same episode and 1 for none in
common. The outline is checked against the last episodes' choices before any chapter is written (too_close_plan);
the finished script's fingerprint is saved with it and the distances are printed.
"""
import re
from collections import Counter

CHOICES = ("format", "structure", "delivery", "hook_type", "intro_type", "ending_type", "look", "device_kind")
W_CHOICES, W_KINDS, W_ITEMS, W_CAMERA, W_OPENERS, W_TITLES = .30, .20, .15, .10, .15, .10
TOO_CLOSE = 0.30          # a finished script this near one of the last three is reported
PLAN_LIMIT = 3            # a plan repeating this many choices of one recent episode is sent back (or its format repeats)


def _hist(counter: Counter) -> dict:
    n = sum(counter.values()) or 1
    return {k: v / n for k, v in counter.items()}


def _l1(a: dict, b: dict) -> float:
    keys = set(a) | set(b)
    return sum(abs(a.get(k, 0) - b.get(k, 0)) for k in keys) / 2   # 0..1


def _shape(title: str) -> str:
    """A chapter title's shape, for telling 'The X' / 'N dollars' / 'Question?' patterns apart."""
    t = str(title).strip()
    if t.endswith("?"):
        return "question"
    if re.search(r"[$\d]", t):
        return "number"
    first = t.split(" ")[0].lower() if t else ""
    return {"the": "the", "how": "how", "why": "why", "a": "a"}.get(first, "other")


def device_kind(script: dict) -> str:
    d = script.get("device")
    return d.get("kind", "") if isinstance(d, dict) else ""


def of(script: dict) -> dict:
    """The fingerprint of a script (the outline alone gives only its choices)."""
    kinds, items, cams, poses, sets, openers, shapes = Counter(), Counter(), Counter(), Counter(), Counter(), [], Counter()
    for ch in script.get("chapters") or []:
        shapes[_shape(ch.get("title", ""))] += 1
        spoken = [b for b in ch.get("beats") or [] if isinstance(b, dict) and str(b.get("say") or "").strip()]
        if spoken:
            openers.append(" ".join(re.findall(r"[a-z']+", spoken[0]["say"].lower())[:2]))
        for b in ch.get("beats") or []:
            sh = b.get("shot") if isinstance(b, dict) else None
            if not isinstance(sh, dict):
                continue
            kinds[sh.get("kind") or "board"] += 1
            if sh.get("kind") == "scene":
                sets[sh.get("set")] += 1
                cams[(sh.get("camera") or {}).get("preset") or "medium"] += 1
                for a in sh.get("cast") or []:
                    if isinstance(a, dict):
                        poses[a.get("pose") or "stand"] += 1
            for it in sh.get("items") or []:
                if isinstance(it, dict) and it.get("type") not in ("chapter", "title"):
                    items[it.get("type")] += 1
    return {
        "choices": {k: (device_kind(script) if k == "device_kind" else script.get(k) or "") for k in CHOICES},
        "kinds": _hist(kinds), "items": _hist(items), "camera": _hist(cams + poses), "sets": _hist(sets),
        "openers": sorted(set(openers)), "titles": _hist(shapes),
        "hook": " ".join(str(script.get("hook") or "").split()[:3]).lower(),
    }


def distance(a: dict, b: dict) -> float:
    """0 (the same) to 1 (nothing in common) between two fingerprints."""
    ca, cb = a.get("choices") or {}, b.get("choices") or {}
    known = [k for k in CHOICES if ca.get(k) and cb.get(k)]
    d_choice = sum(ca[k] != cb[k] for k in known) / len(known) if known else 1.0
    oa, ob = set(a.get("openers") or []), set(b.get("openers") or [])
    d_open = 1 - (len(oa & ob) / len(oa | ob)) if oa | ob else 1.0
    d_cam = _l1(a.get("camera") or {}, b.get("camera") or {}) if a.get("camera") and b.get("camera") else 1.0
    return round(W_CHOICES * d_choice + W_KINDS * _l1(a.get("kinds") or {}, b.get("kinds") or {})
                 + W_ITEMS * _l1(a.get("items") or {}, b.get("items") or {}) + W_CAMERA * d_cam
                 + W_OPENERS * d_open + W_TITLES * _l1(a.get("titles") or {}, b.get("titles") or {}), 3)


def too_close_plan(outline: dict, recent: list) -> str:
    """Why an outline repeats a recent episode too much ('' if it doesn't): the format of one of the last two, or
    PLAN_LIMIT of its other choices matching one recent episode's."""
    mine = of(outline)["choices"]
    for e in recent[-2:]:
        theirs = {**(e.get("fingerprint") or {}).get("choices", {}),
                  **{k: e.get(k) for k in CHOICES if e.get(k)}}
        if mine.get("format") and mine["format"] == theirs.get("format"):
            return f"the format {mine['format']!r} was used by the episode before ({e.get('title', '')[:50]!r})"
        same = [k for k in CHOICES if mine.get(k) and mine[k] == theirs.get(k)]
        if len(same) >= PLAN_LIMIT:
            return f"it repeats {', '.join(f'{k} {mine[k]!r}' for k in same)} from {e.get('title', '')[:50]!r}"
    return ""


def report(fp: dict, recent: list, slug: str = "") -> list:
    """[(title, distance)] to the last three episodes that have fingerprints, nearest first."""
    out = []
    for e in recent[-6:]:
        if e.get("slug") != slug and e.get("fingerprint"):
            out.append((e.get("title", e.get("slug", "")), distance(fp, e["fingerprint"])))
    return sorted(out, key=lambda x: x[1])[:3]
