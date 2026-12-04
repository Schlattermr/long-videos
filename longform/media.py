"""Photos for the photo beats: searched on Wikimedia Commons, Openverse, the Library of Congress
and Pexels (free licences only), chosen, downloaded, and credited. Results go to media/index.json, keyed by beat id."""
import json

from . import llm, photos
from .episode import Episode, beat_id


STOP = {"the", "a", "an", "of", "in", "and", "store", "photo", "image"}


def relevance(query: str, title: str) -> float:
    """Share of the query's words found as whole words in the photo's title: a rough first
    filter (Claude's look at the actual pictures is the real check)."""
    import re
    q = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in STOP]
    t = set(re.findall(r"[a-z0-9]+", title.lower()))
    return sum(w in t for w in q) / max(len(q), 1)


def _fresh(c: dict, path, used: set, prints: list) -> bool:
    """Not a picture this episode already shows: not the same file, nor a copy of it elsewhere
    (another size, page or collection: compared by fingerprint)."""
    if photos.same_file(c) in used:
        return False
    try:
        fp = photos.fingerprint(path)
    except Exception:
        return True
    return not any(photos.looks_same(fp, x) for x in prints)


def _choose(beat: dict, cands: list, used: set, prints: list):
    """(candidate, downloaded file): Claude looks at the candidates and picks the one that fits
    the line; without Claude, the most relevant one. Never a picture the episode already uses
    (a handwritten note is better than the same photo twice); a candidate that won't download is
    passed over for the next."""
    junk = ("illustration", "drawing", "diagram", "logo", "map of", "postcard", "t-shirt", "screenshot")
    cands = [c for c in cands if not any(j in c["title"].lower() for j in junk) and photos.same_file(c) not in used]
    q = beat["visual"].get("query", "")
    cands = sorted(cands, key=lambda c: -relevance(q, c["title"]))   # stable: search order breaks ties
    if not llm.available() and cands and relevance(q, cands[0]["title"]) < 0.5:
        return None, None   # nothing that is clearly the right thing: a text card is better than a wrong photo
    files = []
    for c in cands:
        if len(files) >= (5 if llm.available() else 1):
            break
        f = photos.download(c, _cache)
        if f and _fresh(c, f, used, prints):
            files.append((c, f))
    if len(files) <= 1 or not llm.available():
        return files[0] if files else (None, None)
    try:
        blocks = [{"type": "text", "text": (
            f"Narration: {beat.get('say', '')}\nWhat the picture should show: {beat['visual'].get('query')}\n"
            f"{beat['visual'].get('want', '')}\nPick the photo that best shows this. Reply with JSON "
            '{"pick": <number>, "fits": true|false}. fits=false if none of them actually shows it.')}]
        for i, (c, f) in enumerate(files, 1):
            blocks += [{"type": "text", "text": f"Photo {i}: {c['title']}"}, llm.image_block(f)]
        ans = llm.ask_json("You choose photos for a documentary. Be strict about what is really in the picture.",
                           blocks, light=True)
        if not ans.get("fits", True):
            return None, None
        return files[max(0, min(len(files), int(ans.get("pick", 1))) - 1)]
    except Exception as e:
        print(f"  photo choice by Claude failed ({str(e)[:120]}); taking the first", flush=True)
        return files[0]


_cache = None


def _generic(query: str) -> bool:
    """A query for a kind of thing (a warehouse, a toy aisle) rather than a named person, place
    or event: no capitalised word after the first."""
    return not any(w[:1].isupper() for w in str(query).split()[1:])


def gather(ep: Episode) -> dict:
    import shutil
    llm.STAGE["name"] = "photos"
    global _cache
    _cache = ep.dir / "media" / "candidates"
    index = ep.load("media/index.json") if ep.has("media/index.json") else {}
    used = {v.get("file_key") or v["landing"] for v in index.values() if v}
    prints = [v["print"] for v in index.values() if v and v.get("print") is not None]
    for ci, bi, beat in ep.beats():
        shot = beat.get("shot") or {}
        if shot.get("kind") == "scene":   # as segments.py: every shot that isn't a 3D scene is a board
            continue
        bid = beat_id(ci, bi, beat)
        for i, item in enumerate(shot.get("items", [])):
            key = f"{bid}:{i}"
            if not isinstance(item, dict) or item.get("type") != "photo" or key in index:
                continue
            cands = []
            for q in [item.get("query")] + list(item.get("alt_queries", [])):
                if q:
                    have = {photos.same_file(x) for x in cands}
                    cands += [c for c in photos.search(q, n=6, generic=_generic(q)) if photos.same_file(c) not in have]
                if len([c for c in cands if photos.same_file(c) not in used]) >= 4:
                    break
            pick, f = _choose({"say": beat.get("say", ""), "visual": item}, cands, used, prints) if cands else (None, None)
            path = None
            if pick and f:
                path = ep.dir / "media" / f.name
                if not path.exists():
                    shutil.copy(f, path)
            if path:
                fp = photos.fingerprint(path)
                used.add(photos.same_file(pick))
                prints.append(fp)
                index[key] = {"file": str(path.relative_to(ep.dir)), "credit": photos.credit(pick),
                              "landing": pick["landing"], "file_key": photos.same_file(pick), "print": fp,
                              "needs_credit": photos.needs_credit(pick)}
                print(f"  {key}: {pick['title'][:70]} ({pick.get('source', '')})", flush=True)
            else:
                index[key] = None  # the board writes the caption by hand instead
                print(f"  {key}: no new photo for {item.get('query')!r}; a handwritten note will stand in", flush=True)
            ep.save("media/index.json", index)
    return index


def credits(ep: Episode) -> list:
    """The photos whose licence asks for a credit (CC BY and CC BY-SA, mostly from Wikimedia Commons
    and Openverse). Public domain (the Library of Congress's), CC0 and Pexels photos need none."""
    index = ep.load("media/index.json") if ep.has("media/index.json") else {}
    seen, out = set(), []
    for v in index.values():
        if v and v.get("needs_credit", True) and v["landing"] not in seen:
            seen.add(v["landing"])
            out.append(f"{v['credit']}: {v['landing']}")
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(gather(Episode(sys.argv[1])), indent=1))
