"""Photos for the photo beats: searched on Wikipedia, Wikimedia Commons, Openverse, the Library of Congress,
Pexels and Pixabay (free licences only), chosen, downloaded, and credited. Results go to media/index.json, keyed by beat id."""
import json

from . import llm, photos
from .episode import Episode, beat_id


STOP = {"the", "a", "an", "of", "in", "and", "store", "photo", "image", "portrait", "picture", "at", "or"}

# A word after a person's name that makes the picture something named after them (the Icahn Center
# for Science, the Perelman Performing Arts Center), not them.
NAMED_AFTER = {"center", "centre", "hall", "building", "school", "foundation", "institute", "library", "museum",
               "stadium", "arena", "university", "college", "hospital", "street", "avenue", "plaza", "award", "prize",
               "pavilion", "theater", "theatre", "wing", "auditorium", "park", "bridge", "tower", "house", "performing"}


def split_query(q: str) -> list:
    """A photo idea as searches: 'X or Y' and 'X / Y' become two, parenthetical asides go, and
    posters, logos and cover art (copyrighted) are dropped."""
    import re
    out = []
    for part in re.split(r"\s+or\s+|\s+/\s+|;", re.sub(r"\([^)]*\)", " ", str(q or ""))):
        part = " ".join(part.split()).strip(" ,.-")
        if part and len(part.split()) <= 2 and not any(w[:1].isupper() for w in part.split()) and out:
            part = " ".join(out[0].split()[:2] + [part])   # 'Merrill Lynch headquarters or sign': the sign is Merrill Lynch's
        if part and not re.search(r"\b(poster|logo|cover art|film still|movie still)s?\b", part, re.I):
            out.append(part)
    return out


def named_after(name: str, title: str, query: str) -> bool:
    """The title names something called after this person or thing (a building, a prize), and
    the query didn't ask for that."""
    import re
    toks = re.findall(r"[a-z0-9]+", _fold(title))
    asked = words(query)
    if asked & {"headquarters", "office", "building"}:   # "Federal Trade Commission Building" is its headquarters
        asked = asked | {"building", "tower", "center", "centre", "plaza", "house", "hall"}
    for i, t in enumerate(toks):
        if t == name and any(x in NAMED_AFTER and x not in asked for x in toks[i + 1:i + 4]):
            return True
    return False


def relevance(query: str, title: str) -> float:
    """Share of the query's words found as whole words in the photo's title: a rough first
    filter (Claude's look at the actual pictures is the real check)."""
    import re
    q = [w for w in re.findall(r"[a-z0-9]+", _fold(query)) if w not in STOP]
    t = words(title)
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
    junk = ("broken image", "illustration", "drawing", "diagram", "logo", "map of", "postcard", "t-shirt", "screenshot")
    cands = [c for c in cands if not any(j in c["title"].lower() for j in junk) and photos.same_file(c) not in used]
    q = beat["visual"].get("query", "")
    q = (split_query(q) or [q])[0]
    # A named subject (Michael Eisner, the Palais Brongniart): when some candidates name it, the
    # ones that don't are dropped (a SXSW panel is not a photo of Eisner just because he was there).
    names = named(q)
    if names:
        cands = [c for c in cands if not named_after(names[0], c["title"], q)]   # the Icahn Center is not Icahn
        hits = [c for c in cands if names[0] in words(c["title"])]
        if hits:
            cands = hits
    # most relevant first; among equals the subject's own Wikipedia photo, then search order
    # (a Commons file that only comes 500 pixels wide goes behind an equal: it is soft at board size)
    cands = sorted(cands, key=lambda c: (-relevance(q, c["title"]), "/500px-" in (c.get("url") or ""), c.get("source") != "wikipedia"))
    clear = lambda c: relevance(q, c["title"]) >= 0.5
    if not llm.available() and cands and not clear(cands[0]):
        return None, None   # nothing that is clearly the right thing: a text card is better than a wrong photo
    files = []
    for c in cands:
        if len(files) >= (5 if llm.available() else 1):
            break
        f = photos.download(c, _cache)
        if f and _fresh(c, f, used, prints):
            files.append((c, f))
    if not files or not llm.available():
        return files[0] if files else (None, None)
    # one candidate is looked at too: taken unseen, the Delta episode aired "Philadelphia Skyline: broken image"
    # and a massage therapist named Richard Anderson as Delta's CEO
    try:
        blocks = [{"type": "text", "text": (
            f"Narration: {beat.get('say', '')}\nWhat the picture should show: {beat['visual'].get('query')}\n"
            f"{beat['visual'].get('want', '')}\nPick the photo that best shows this. A named person, place, building "
            "or product must be that very one, and the main subject of the picture (not someone beside them, a relative, "
            "a book about them, or an event they attended, or someone else with the same name). A blurry, streaked, glitched "
            "or half-loaded picture never fits. Reply with JSON "
            '{"pick": <number>, "fits": true|false, "focus": [x, y]}. fits=false if none of them actually shows it. '
            "focus: where in the picked photo the part that must stay in view is centred, as fractions of its width and "
            "height from the top-left (a person's face, a group's faces, the building, the product): the photo is cropped "
            "to a frame of another shape around it, and it must never cut off a head.")}]
        for i, (c, f) in enumerate(files, 1):
            blocks += [{"type": "text", "text": f"Photo {i}: {c['title']}"}, llm.image_block(f)]
        ans = llm.ask_json("You choose photos for a documentary. Be strict about what is really in the picture.",
                           blocks, light=True)
        if not ans.get("fits", True):
            return None, None
        c, f = files[max(1, min(len(files), int(ans.get("pick", 1)))) - 1]
        try:   # where the crop centres (faces never cut off)
            fx, fy = (float(v) for v in ans.get("focus") or [])
            c["_focus"] = [round(min(1.0, max(0.0, fx)), 3), round(min(1.0, max(0.0, fy)), 3)]
        except (TypeError, ValueError):
            pass
        return c, f
    except Exception as e:
        # nobody looked: as without Claude, only one whose title clearly names the subject
        print(f"  photo choice by Claude failed ({str(e)[:120]}); taking the first if its title fits", flush=True)
        return files[0] if clear(files[0][0]) else (None, None)


_cache = None


def _fold(text) -> str:
    """Lower case without accents: Citroën and Citroen are one name."""
    import unicodedata
    text = str(text).lower().translate(str.maketrans({"ø": "o", "ł": "l", "ß": "ss", "æ": "ae", "đ": "d", "’": "'"}))
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def words(text: str) -> set:
    """The words of a title; one ending in s also without it (McDonalds, McDonald's: both "mcdonald")."""
    import re
    w = set(re.findall(r"[a-z0-9]+", _fold(text)))
    return w | {x[:-1] for x in w if len(x) > 4 and x.endswith("s")}


GENERIC_NOUNS = {"castle", "hotel", "headquarters", "building", "park", "company", "village", "tower", "station", "bank",
                 "store", "office", "factory", "plant", "airport", "street", "square", "center", "centre", "hall", "house",
                 "museum", "stadium", "bridge", "inc", "corporation", "group", "ltd", "portrait", "photo", "logo", "entrance"}


def named(query: str) -> list:
    """The word a photo of the query's main subject must carry in its title, as a one-item list
    ([] for a generic query): the main subject is the first run of capitalised words ('Michael
    Eisner', 'Sleeping Beauty Castle', 'BNP Paribas'), and its word is the last of its first three
    that isn't a common noun or a year ('eisner', 'beauty', 'paribas')."""
    import re
    toks = re.findall(r"[A-Za-z0-9][\w'.-]*", str(query))
    run = []
    for i, t in enumerate(toks):
        if t[:1].isupper() or t[:1].isdigit() and run:
            run.append(t)
        elif run and t.lower() in ("de", "of", "la", "le", "du", "the", "and", "&"):
            continue
        elif run:
            break
    if not run or _generic(query):
        return []
    # a single word as words() splits a title: "McDonald's" is looked for as mcdonald, "Coca-Cola" as cola
    # (whole, they were in no title: every photo of them was turned away)
    keys = []
    for t in run[:3]:
        t = re.sub(r"'s$", "", _fold(t).strip(".'"))
        parts = [x for x in re.findall(r"[a-z0-9]+", t) if len(x) > 1 and not x[:1].isdigit()]
        if parts and t not in GENERIC_NOUNS and not t[:1].isdigit():
            keys.append(parts[-1])
    return keys[-1:]


def scout(ep: Episode, queries: list) -> list:
    """Before the chapters are written: which photo subjects actually have free photos, searched
    all at once. [(query, how many candidates)] for those that have any (saved to media/scout.json),
    so the script asks only for photos that exist and doesn't ask for one subject more often than
    there are pictures of it."""
    from concurrent.futures import ThreadPoolExecutor
    qs = list(dict.fromkeys(x for q in queries for x in split_query(q)))[:40]
    with ThreadPoolExecutor(max_workers=6) as pool:
        found = list(pool.map(lambda q: photos.search(q, n=6, generic=_generic(q)), qs))
    out = []
    for q, cands in zip(qs, found):
        names = named(q)
        good = [c for c in cands if (not names or (names[0] in words(c["title"]) and not named_after(names[0], c["title"], q)))
                and relevance(q, c["title"]) >= .3]
        if good:
            out.append((q, len(good)))
    ep.save("media/scout.json", [{"query": q, "photos": n} for q, n in out])
    print(f"  photo scouting: {len(out)} of {len(qs)} subjects have free photos", flush=True)
    return out


def _generic(query: str) -> bool:
    """A query for a kind of thing (a warehouse, a toy aisle) rather than a named person, place
    or event: no capitalised word after the first."""
    return not any(w[:1].isupper() for w in str(query).split()[1:])


def photo_slots(bid: str, shot: dict) -> list:
    """[(media/index.json key, {query, alt_queries, caption})] for a shot's photos: a board's photo
    items ("<beat>:<n>") and a string web's people and companies ("<beat>:web:<id>")."""
    shot = shot if isinstance(shot, dict) else {}
    if shot.get("kind") == "web":
        return [(f"{bid}:web:{n['id']}", {"query": n["photo"], "caption": n.get("label", "")})
                for n in shot.get("nodes") or [] if isinstance(n, dict) and n.get("id") and isinstance(n.get("photo"), str)]
    return [(f"{bid}:{i}", it) for i, it in enumerate(shot.get("items") or [])
            if isinstance(it, dict) and it.get("type") == "photo"]


def gather(ep: Episode) -> dict:
    import shutil
    llm.STAGE["name"] = "photos"
    try:   # archival clips for the footage beats first: one with nothing found becomes a photo beat, searched below
        from . import footage
        footage.gather(ep)
    except Exception as e:
        print(f"  footage skipped ({str(e)[:160]})", flush=True)
    global _cache
    _cache = ep.dir / "media" / "candidates"
    index = ep.load("media/index.json") if ep.has("media/index.json") else {}
    # every query searched first, all at once (each site still one request at a time); the
    # choosing below then runs in order, so no photo is used twice
    from concurrent.futures import ThreadPoolExecutor
    photos.forget_empty()
    todo = []
    for ci, bi, beat in ep.beats():
        shot = beat.get("shot") or {}
        if shot.get("kind") == "scene":
            continue
        for key, item in photo_slots(beat_id(ci, bi, beat), shot):
            if index.get(key) and index[key].get("query", item.get("query")) != item.get("query"):
                index.pop(key)   # the script now asks for another picture here
            if key not in index:
                todo += [x for q in [item.get("query")] + list(item.get("alt_queries") or []) if isinstance(q, str) for x in split_query(q)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda q: photos.search(q, n=6, generic=_generic(q)), dict.fromkeys(todo)))
    used = {v.get("file_key") or v["landing"] for v in index.values() if v}
    prints = [v["print"] for v in index.values() if v and v.get("print") is not None]
    for ci, bi, beat in ep.beats():
        shot = beat.get("shot") or {}
        if shot.get("kind") == "scene":   # as segments.py: every shot that isn't a 3D scene is a board
            continue
        bid = beat_id(ci, bi, beat)
        for key, item in photo_slots(bid, shot):
            if key in index:
                continue
            cands, seen, pick, f = [], set(), None, None
            asks = [x for q in [item.get("query")] + list(item.get("alt_queries") or []) if isinstance(q, str) for x in split_query(q)]
            for k, q in enumerate(asks):
                cands += [c for c in photos.search(q, n=6, generic=_generic(q)) if photos.same_file(c) not in seen]
                seen |= {photos.same_file(c) for c in cands}
                if k < len(asks) - 1 and len([c for c in cands if photos.same_file(c) not in used]) < 4:
                    continue   # too few to choose from: the next search's too
                if cands:
                    pick, f = _choose({"say": beat.get("say", ""), "visual": item}, cands, used, prints)
                if pick:
                    break
                cands = []   # none of these shows it: the broader search (it was never tried when the first found four wrong ones)
            path = None
            if pick and f:
                path = ep.dir / "media" / f.name
                if not path.exists():
                    shutil.copy(f, path)
            if path:
                fp = photos.fingerprint(path)
                used.add(photos.same_file(pick))
                prints.append(fp)
                index[key] = {"file": str(path.relative_to(ep.dir)), "query": item.get("query"), "credit": photos.credit(pick),
                              "landing": pick["landing"], "file_key": photos.same_file(pick), "print": fp,
                              "needs_credit": photos.needs_credit(pick)}
                if pick.get("_focus"):
                    index[key]["focus"] = pick["_focus"]
                print(f"  {key}: {pick['title'][:70]} ({pick.get('source', '')})", flush=True)
            else:
                index[key] = None  # the board writes the caption by hand instead
                print(f"  {key}: no new photo for {item.get('query')!r}; a handwritten note will stand in", flush=True)
            ep.save("media/index.json", index)
    return index


def credits(ep: Episode) -> list:
    """The photos whose licence asks for a credit (CC BY and CC BY-SA, mostly from Wikimedia Commons
    and Openverse). Public domain (the Library of Congress's), CC0, Pexels and Pixabay photos need none."""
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
