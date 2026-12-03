"""Photos for the photo beats: searched on Wikimedia Commons and Openverse (free licences only),
chosen, downloaded, and credited. Results go to media/index.json, keyed by beat id."""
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


def _choose(beat: dict, cands: list, used: set) -> dict | None:
    """Claude looks at the candidates and picks the one that fits the line; without Claude,
    the first unused candidate."""
    junk = ("illustration", "drawing", "diagram", "logo", "map of", "postcard", "t-shirt", "screenshot")
    cands = [c for c in cands if not any(j in c["title"].lower() for j in junk)]
    fresh = [c for c in cands if c["landing"] not in used] or cands
    q = beat["visual"].get("query", "")
    fresh = sorted(fresh, key=lambda c: -relevance(q, c["title"]))   # stable: search order breaks ties
    if not llm.available() and fresh and relevance(q, fresh[0]["title"]) < 0.5:
        return None   # nothing that is clearly the right thing: a text card is better than a wrong photo
    if len(fresh) <= 1 or not llm.available():
        return fresh[0] if fresh else None
    try:
        files = [(c, photos.download(c, _cache)) for c in fresh[:5]]
        files = [(c, f) for c, f in files if f]
        if len(files) <= 1:
            return files[0][0] if files else None
        blocks = [{"type": "text", "text": (
            f"Narration: {beat.get('say', '')}\nWhat the picture should show: {beat['visual'].get('query')}\n"
            f"{beat['visual'].get('want', '')}\nPick the photo that best shows this. Reply with JSON "
            '{"pick": <number>, "fits": true|false}. fits=false if none of them actually shows it.')}]
        for i, (c, f) in enumerate(files, 1):
            blocks += [{"type": "text", "text": f"Photo {i}: {c['title']}"}, llm.image_block(f)]
        ans = llm.ask_json("You choose photos for a documentary. Be strict about what is really in the picture.",
                           blocks, light=True)
        if not ans.get("fits", True):
            return None
        return files[max(0, min(len(files), int(ans.get("pick", 1))) - 1)][0]
    except Exception as e:
        print(f"  photo choice by Claude failed ({str(e)[:120]}); taking the first", flush=True)
        return fresh[0]


_cache = None


def gather(ep: Episode) -> dict:
    llm.STAGE["name"] = "photos"
    global _cache
    _cache = ep.dir / "media" / "candidates"
    index = ep.load("media/index.json") if ep.has("media/index.json") else {}
    used = {v["landing"] for v in index.values() if v}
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
                    cands += [c for c in photos.search(q, n=6) if c["landing"] not in {x["landing"] for x in cands}]
                if len(cands) >= 4:
                    break
            pick = _choose({"say": beat.get("say", ""), "visual": item}, cands, used) if cands else None
            path = photos.download(pick, ep.dir / "media") if pick else None
            if path:
                used.add(pick["landing"])
                index[key] = {"file": str(path.relative_to(ep.dir)), "credit": photos.credit(pick),
                              "landing": pick["landing"], "needs_credit": photos.needs_credit(pick)}
                print(f"  {key}: {pick['title'][:70]}", flush=True)
            else:
                index[key] = None  # the board writes the caption by hand instead
                print(f"  {key}: no photo for {item.get('query')!r}; a handwritten note will stand in", flush=True)
            ep.save("media/index.json", index)
    return index


def credits(ep: Episode) -> list:
    index = ep.load("media/index.json") if ep.has("media/index.json") else {}
    seen, out = set(), []
    for v in index.values():
        if v and v["landing"] not in seen:
            seen.add(v["landing"])
            out.append(f"{v['credit']}: {v['landing']}")
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(gather(Episode(sys.argv[1])), indent=1))
