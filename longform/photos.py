"""Free-licensed photos for the episodes (adapted from short-videos).

Searches Openverse (which indexes Wikimedia Commons, Flickr and more, with licenses) and
Wikimedia Commons directly, keeps only photos anyone may reuse commercially with credit:
public domain, CC0 and CC BY first, CC BY-SA only when nothing else turns up (its
share-alike terms are less clear for videos). Downloads candidates, and writes the credit
line each license asks for (put in the video's description).

Openverse allows anonymous use (1000 requests a day per IP address, shared on cloud
machines); set OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET (a free registration, see
docs/history-setup.md) for a much higher limit. Wikimedia asks API clients for a
descriptive User-Agent.
"""
import hashlib
import html
import os
import re
import time
from pathlib import Path

import requests

from .config import USER_AGENT as UA
OPENVERSE = "https://api.openverse.org/v1"
COMMONS = "https://commons.wikimedia.org/w/api.php"
SAFE = "cc0,pdm,by"           # reuse with credit, no share-alike
FALLBACK = "cc0,pdm,by,by-sa"
MIN_SIDE = 700                # smaller looks soft on a 1080p frame

_token = {"value": None, "until": 0}


_last = {}        # host -> when we last asked it
GAP = {"upload.wikimedia.org": 1.0}   # Wikimedia's image server turns away bursts (429)


def _get(url: str, params: dict, headers: dict, tries: int = 3):
    """GET, waiting and retrying when the site says we're going too fast (429): as long as it
    asks, or 5, 10, 20 s when it doesn't say (up to 20 s). Returns the last response."""
    host = url.split("/")[2]
    for k in range(tries):
        if host in GAP:
            time.sleep(max(0.0, _last.get(host, 0) + GAP[host] - time.time()))
            _last[host] = time.time()
        r = requests.get(url, params=params, headers=headers, timeout=25)
        if r.status_code != 429 or k == tries - 1:
            return r
        try:
            wait = min(20, int(r.headers.get("retry-after") or 5 * 2 ** k))
        except ValueError:   # retry-after can be a date
            wait = min(20, 5 * 2 ** k)
        print(f"{url.split('/')[2]} asked us to slow down; waiting {wait}s", flush=True)
        time.sleep(wait)
    return r


def _openverse_headers() -> dict:
    cid, secret = os.getenv("OPENVERSE_CLIENT_ID"), os.getenv("OPENVERSE_CLIENT_SECRET")
    if not (cid and secret):
        return {"User-Agent": UA}
    if time.time() > _token["until"]:
        r = requests.post(f"{OPENVERSE}/auth_tokens/token/", timeout=20, headers={"User-Agent": UA},
                          data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret})
        r.raise_for_status()
        j = r.json()
        _token.update(value=j["access_token"], until=time.time() + int(j.get("expires_in", 3600)) - 60)
    return {"User-Agent": UA, "Authorization": f"Bearer {_token['value']}"}


def _license_label(lic: str, version: str = "") -> str:
    lic = (lic or "").lower()
    if lic in ("pdm", "publicdomain", "public domain"):
        return "Public domain"
    if lic == "cc0":
        return "CC0"
    return f"CC {lic.upper()} {version}".strip()


# Wikimedia throttles full-size originals and asks for its standard thumbnail widths.
THUMB_WIDTHS = (1280, 960, 500)


def sized(url: str, width: int = 0) -> str:
    """A Wikimedia original -> its standard thumbnail no wider than the original (and at most
    1280px), which Wikimedia serves freely. Other URLs are returned as they are."""
    m = re.match(r"(https://upload\.wikimedia\.org/wikipedia/commons)/([0-9a-f])/([0-9a-f]{2})/([^/?]+)", url or "")
    if not m or "/thumb/" in url:
        return url
    base, a, ab, name = m.groups()
    w = next((x for x in THUMB_WIDTHS if not width or x <= width), None)
    if not w:
        return url
    ext = name.rsplit(".", 1)[-1].lower()
    if ext in ("jpg", "jpeg", "png", "gif", "webp"):
        thumb = f"{w}px-{name}"
    elif ext in ("tif", "tiff"):
        thumb = f"lossy-page1-{w}px-{name}.jpg"
    else:
        return url
    # The thumbnail server Wikimedia's own API points to (the main one throttles harder).
    return f"https://thumb.wikimedia.org/wikipedia/commons/thumb/{a}/{ab}/{name}/{thumb}"


def openverse(query: str, licenses: str = SAFE, n: int = 8) -> list:
    try:
        r = _get(f"{OPENVERSE}/images/", {"q": query, "license": licenses, "page_size": n, "mature": "false"},
                 _openverse_headers())
        if r.status_code == 429:
            print(f"Openverse rate limit reached ({query!r}); set OPENVERSE_CLIENT_ID/SECRET for more", flush=True)
            return []
        r.raise_for_status()
    except Exception as e:
        print(f"Openverse search failed for {query!r}: {e}", flush=True)
        return []
    out = []
    for x in r.json().get("results", []):
        if min(x.get("width") or 0, x.get("height") or 0) < MIN_SIDE or not x.get("url"):
            continue
        out.append({"url": sized(x["url"], x.get("width") or 0), "title": x.get("title") or "Untitled", "creator": x.get("creator") or "unknown",
                    "license": _license_label(x.get("license"), x.get("license_version") or ""),
                    "landing": x.get("foreign_landing_url") or x["url"], "source": x.get("source", "")})
    return out


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text or ""))).strip()


def commons(query: str, n: int = 8, allow_sa: bool = False) -> list:
    """Wikimedia Commons file search, often better than Openverse for named people and places."""
    try:
        r = _get(COMMONS, {
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": n, "prop": "imageinfo",
            "iiprop": "url|extmetadata|size", "iiurlwidth": 1280}, {"User-Agent": UA})
        if r.status_code == 429:
            print(f"Wikimedia Commons rate limit reached ({query!r})", flush=True)
            return []
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", {}).values()
    except Exception as e:
        print(f"Commons search failed for {query!r}: {e}", flush=True)
        return []
    out = []
    for p in sorted(pages, key=lambda p: p.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        lic = _clean(meta.get("LicenseShortName", {}).get("value", ""))
        low = lic.lower()
        ok = ("public domain" in low or low in ("pd", "cc0") or low.startswith("cc0")
              or (low.startswith("cc by") and ("sa" not in low or allow_sa)))
        if not ok or min(ii.get("width") or 0, ii.get("height") or 0) < MIN_SIDE:
            continue
        out.append({"url": ii.get("thumburl") or ii.get("url"), "title": p.get("title", "").removeprefix("File:").rsplit(".", 1)[0],
                    "creator": _clean(meta.get("Artist", {}).get("value", "")) or "unknown",
                    "license": "Public domain" if "public domain" in low else lic,
                    "landing": ii.get("descriptionurl") or ii.get("url"), "source": "wikimedia"})
    return out


FREE = "cc0,pdm"  # need no credit at all


def needs_credit(c: dict) -> bool:
    return c.get("license") not in ("Public domain", "CC0")


def search(query: str, n: int = 6, free_only: bool = False) -> list:
    """Candidates for one query: Commons and Openverse, no duplicates; share-alike only if
    the safe licenses found too little. free_only: only photos that need no credit (public
    domain, CC0: e.g. US government photos), unless that finds nothing."""
    seen, out = set(), []
    if free_only:
        for c in [c for c in commons(query) if not needs_credit(c)] + openverse(query, FREE):
            if c["landing"] not in seen:
                seen.add(c["landing"])
                out.append(c)
        if out:
            return out[:n]
    for batch in (commons(query), openverse(query)):
        for c in batch:
            key = c["landing"]
            if key not in seen:
                seen.add(key)
                out.append(c)
    if len(out) < 2:
        for c in commons(query, allow_sa=True) + openverse(query, FALLBACK):
            if c["landing"] not in seen:
                seen.add(c["landing"])
                out.append(c)
    return out[:n]


def download(c: dict, folder: Path) -> Path | None:
    """Fetch a candidate, shrink it to at most 2400px, save as JPEG. None if it fails."""
    from io import BytesIO

    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    out = folder / (hashlib.sha1(c["url"].encode()).hexdigest()[:16] + ".jpg")
    if out.exists():
        return out
    try:
        r = _get(c["url"], {}, {"User-Agent": UA}, tries=4)
        r.raise_for_status()
        im = Image.open(BytesIO(r.content)).convert("RGB")
        im.thumbnail((2400, 2400))
        im.save(out, "JPEG", quality=88)
        return out
    except Exception as e:
        print(f"Couldn't download {c['url'][:90]}: {str(e)[:120]}", flush=True)
        return None


def credit(c: dict) -> str:
    """The attribution: title, creator, license (public domain needs none, but it's kind)."""
    creator = c["creator"] if c["creator"] and c["creator"] != "unknown" else ""
    title = c["title"][:70]
    if c["license"] == "Public domain":
        return f"\"{title}\" (public domain)"
    return f"\"{title}\"" + (f" by {creator[:50]}" if creator else "") + f", {c['license']}"
