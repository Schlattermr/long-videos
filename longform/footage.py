"""Archival footage: real clips of the period, from the Internet Archive's public-domain films (the Prelinger Archives,
NASA, and anything marked public domain or CC0), for a beat the script marks {"kind": "footage", "query": ...}.

gather() runs with the photos. Each footage beat gets a short clip cut from a film that matches the search
(shot["clip"], shot["credit"]); a beat nothing was found for becomes a board photo with the same search, so the
episode never waits on this. Clips are cut small (720p) and kept in media/footage/.
"""
import json
import re
import subprocess

import requests

from . import llm
from .config import USER_AGENT
from .episode import Episode, beat_id

SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata/{}"
DOWNLOAD = "https://archive.org/download/{}/{}"
MAX_CLIPS = 5            # per episode
MAX_BYTES = 120_000_000  # the longest source file fetched
CLIP_SECONDS = 40        # what is kept of a film
OK_COLLECTIONS = {"prelinger", "nasa"}
HEADERS = {"User-Agent": USER_AGENT}


def public_domain(meta: dict) -> bool:
    """Whether an item's licence lets us use it: a public domain or CC0 licence URL, or a collection that is
    (the Prelinger Archives, NASA)."""
    lic = str(meta.get("licenseurl") or "").lower()
    if "publicdomain" in lic or "/zero/" in lic or "creativecommons.org/publicdomain" in lic:
        return True
    cols = meta.get("collection") or []
    cols = [cols] if isinstance(cols, str) else cols
    return bool(OK_COLLECTIONS & {str(c).lower() for c in cols})


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) > 2}


def search(query: str, rows: int = 20) -> list:
    """Candidate films for a search, public domain only, the best match first: [{identifier, title, ...}]."""
    q = " ".join(re.findall(r"[A-Za-z0-9']+", query)[:8])
    if not q:
        return []
    params = {"q": f"({q}) AND mediatype:movies AND (collection:prelinger OR collection:nasa OR licenseurl:*publicdomain*)",
              "fl[]": ["identifier", "title", "licenseurl", "collection", "downloads", "year"],
              "rows": rows, "output": "json", "sort[]": "downloads desc"}
    r = requests.get(SEARCH, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    docs = r.json().get("response", {}).get("docs", [])
    want = _words(query)
    out = [d for d in docs if public_domain(d)]
    out.sort(key=lambda d: (-len(want & _words(d.get("title", ""))), -int(d.get("downloads") or 0)))
    return out[:6]   # archive.org already matched the words (titles, descriptions); the title overlap only ranks


def pick_file(files: list) -> dict | None:
    """The smallest sensible MP4 of an item (an archive.org derivative), under MAX_BYTES."""
    good = [f for f in files if str(f.get("name", "")).lower().endswith(".mp4") and 1_000_000 < int(f.get("size") or 0) <= MAX_BYTES]
    return min(good, key=lambda f: int(f["size"])) if good else None


def duration(path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def fetch(item: dict, dest) -> dict | None:
    """Download an item's MP4 and cut CLIP_SECONDS of it to dest (starting a little way in, past the titles).
    Returns {"credit", "landing", "seconds"} or None."""
    ident = item["identifier"]
    meta = requests.get(META.format(ident), headers=HEADERS, timeout=30).json()
    if not public_domain(meta.get("metadata", {})):
        return None
    f = pick_file(meta.get("files", []))
    if not f:
        return None
    raw = dest.with_suffix(".src.mp4")
    with requests.get(DOWNLOAD.format(ident, requests.utils.quote(f["name"])), headers=HEADERS, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(raw, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    total = duration(raw)
    if total < 4:
        raw.unlink(missing_ok=True)
        return None
    start = min(total * 0.18, max(0.0, total - CLIP_SECONDS))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.2f}", "-i", str(raw), "-t", str(CLIP_SECONDS),
                    "-vf", "scale=-2:720,fps=30", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                    "-pix_fmt", "yuv420p", str(dest)], check=True)
    raw.unlink(missing_ok=True)
    title = str(item.get("title") or ident).strip()
    return {"credit": f"{title}, via the Internet Archive (public domain)", "landing": f"https://archive.org/details/{ident}",
            "seconds": round(min(CLIP_SECONDS, total - start), 2)}


def fits(clip, say: str, query: str, caption: str = "") -> bool:
    """Whether a cut clip really shows what the line is about: Claude looks at four stills from it. A film is matched
    on its catalogue words, so without this a "jet fuel" search can air a 1950s cartoon or a lecture's title card.
    No Claude, or no answer: not used (a board photo is checked too, a clip no one has looked at is not)."""
    if not llm.available():
        return False
    import tempfile
    from pathlib import Path
    total = duration(clip)
    if total < 2:
        return False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            blocks = [{"type": "text", "text": (
                f"Narration: {say}\nWhat the archival clip should show: {query}\n"
                + (f"Its caption on screen: {caption}\n" if caption else "")
                + "These are four stills from a public-domain film clip, in order. Does the clip clearly show this subject "
                "(the real thing, the period, the place, the activity), so a viewer would see it matches the line? It does "
                "not fit if it is a title card, credits, a black or blank screen, a cartoon or animation (unless that is "
                "the subject), mostly text, a person talking to camera about something else, or simply a different "
                "subject with the same words. Reply with JSON {\"fits\": true|false, \"why\": \"...\"}.")}]
            shown = min(total, 14.0)   # a beat shows the clip from its start: look at what will actually air
            for k, f in enumerate((.04, .3, .6, .9)):
                png = Path(tmp) / f"s{k}.png"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{shown * f:.2f}", "-i", str(clip), "-frames:v", "1",
                                str(png)], check=True)
                blocks += [{"type": "text", "text": f"Still {k + 1}"}, llm.image_block(png)]
            ans = llm.ask_json("You check archival footage for a documentary. Be strict: a wrong clip is worse than none.",
                               blocks, light=True)
        ok = bool(ans.get("fits")) if isinstance(ans, dict) else False
        if not ok:
            print(f"  footage: clip for {query!r} doesn't fit ({str(ans.get('why') if isinstance(ans, dict) else '')[:100]})", flush=True)
        return ok
    except Exception as e:
        print(f"  footage: the clip check failed ({str(e)[:120]}); not used", flush=True)
        return False


def as_photo(shot: dict) -> dict:
    """A footage shot nothing was found for: the board's photo of the same search."""
    item = {"type": "photo", "query": shot.get("query", ""), **({"caption": shot["caption"]} if shot.get("caption") else {})}
    return {"kind": "board", "items": [item]}


def gather(ep: Episode) -> dict:
    """A clip for every footage beat (or a board photo instead). Returns {beat id: {file, credit, landing}}."""
    script = ep.load("script.json")
    index = ep.load("media/footage.json") if ep.has("media/footage.json") else {}
    changed, used = False, 0
    tried = {}
    for ci, ch in enumerate(script.get("chapters") or []):
        for bi, b in enumerate(ch.get("beats") or []):
            sh = b.get("shot") if isinstance(b, dict) else None
            if not isinstance(sh, dict) or sh.get("kind") != "footage":
                continue
            bid = beat_id(ci, bi, b)
            if sh.get("clip") and (ep.dir / sh["clip"]).exists():
                used += 1
                continue
            used += 1
            found = None
            if used <= MAX_CLIPS:
                q = sh.get("query", "")
                if q not in tried:
                    tried[q] = None
                    looked = 0
                    try:
                        for item in search(q):
                            if any(v.get("landing") == f"https://archive.org/details/{item['identifier']}" for v in index.values()):
                                continue   # no film twice in an episode
                            dest = ep.path("media", "footage", f"{bid}.mp4")
                            got = fetch(item, dest)
                            if got and fits(dest, b.get("say", ""), q, sh.get("caption", "")):
                                tried[q] = {**got, "file": str(dest.relative_to(ep.dir))}
                                break
                            dest.unlink(missing_ok=True)   # wrong film: try the next match
                            if got is not None:
                                looked += 1
                                if looked >= 3:   # three films that didn't show it: the photo will do
                                    break
                    except Exception as e:   # a clip is a bonus: never a reason to stop
                        print(f"  footage {bid}: {q!r} failed ({str(e)[:120]})", flush=True)
                found = tried.get(q)
            if found and found.get("file") and not any(v.get("file") == found["file"] for v in index.values()):
                sh["clip"], sh["credit"] = found["file"], found["credit"]
                index[bid] = dict(found)
                print(f"  footage {bid}: {found['credit'][:70]}", flush=True)
            else:
                b["shot"] = as_photo(sh)
                print(f"  footage {bid}: nothing for {sh.get('query')!r}; a board photo instead", flush=True)
            changed = True
    if changed:
        ep.save("script.json", script)
        ep.save("media/footage.json", index)
    return index


def credits(ep: Episode) -> list:
    index = ep.load("media/footage.json") if ep.has("media/footage.json") else {}
    seen, out = set(), []
    for v in index.values():
        if v.get("landing") not in seen:
            seen.add(v.get("landing"))
            out.append(f"{v['credit']}: {v['landing']}")
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(search(" ".join(sys.argv[1:])), indent=1))
