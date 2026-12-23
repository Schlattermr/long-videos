"""Free-licensed photos for the episodes (adapted from short-videos).

Searches Wikipedia (the lead photo of the subject's article), Wikimedia Commons, Openverse (which
indexes Flickr and more, with licenses), the Library of Congress (no known restrictions) and, for
generic things, Pexels (PEXELS_API_KEY) and Pixabay (PIXABAY_API_KEY), whose own licences ask for no credit;
requests are spaced out per site and wait as long as a site asks when it says to slow down.
From these it keeps only photos anyone may reuse commercially with credit:
public domain, CC0 and CC BY first, CC BY-SA only when those turn up fewer than two (its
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
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

import requests

from .config import USER_AGENT as UA
OPENVERSE = "https://api.openverse.org/v1"
COMMONS = "https://commons.wikimedia.org/w/api.php"
SAFE = "cc0,pdm,by"           # reuse with credit, no share-alike
FALLBACK = "cc0,pdm,by,by-sa"
MIN_SIDE = 700                # smaller looks soft on a 1080p frame
MIN_FILE = 400                # the downloaded file's shorter side: less is an icon or a "not available" placeholder

_token = {"value": None, "until": 0}


_last = {}        # host -> when we last asked it
# Seconds between requests to one host. Wikimedia's image server turns away bursts and full-size
# originals from scripts (429), so it gets the most room; the search APIs a little.
GAP = {"upload.wikimedia.org": 2.0, "commons.wikimedia.org": 1.0, "api.openverse.org": 1.0,
       "www.loc.gov": 1.0, "tile.loc.gov": 1.0, "api.pexels.com": 0.5,
       "en.wikipedia.org": 0.5, "pixabay.com": 0.7}
MAX_WAIT = 120    # longest we wait when a site asks us to slow down
COOL_OFF = 900    # seconds a site that kept refusing is left alone (the other sources carry on)
_cool = {}        # host -> until when
_dropped = {}     # host -> requests in a row that got no answer at all
_dead = set()     # picture URLs that turned out not to exist: asked for once a run
_locks = defaultdict(threading.Lock)   # one request at a time per host, however many searches run at once


def _get(url: str, params: dict, headers: dict, tries: int = 5, timeout: int = 30):
    """GET, one request at a time per host (GAP apart), and when the site says we're going too
    fast (429 or 503) waiting as long as it asks (up to MAX_WAIT), or 10, 20, 40, 80 s when it
    doesn't say, before trying again. Returns the last response."""
    host = url.split("/")[2]
    with _locks[host]:
        return _get_one(host, url, params, headers, tries, timeout)


def _get_one(host, url, params, headers, tries, timeout):
    if _cool.get(host, 0) > time.time():
        raise RuntimeError(f"{host} told us to slow down and still did after waiting: left alone for now")
    for k in range(tries):
        if host in GAP:
            time.sleep(max(0.0, _last.get(host, 0) + GAP[host] - time.time()))
        try:
            r = requests.get(url, params=params, headers=headers, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout):
            if k or tries == 1:
                _dropped[host] = _dropped.get(host, 0) + 1
                if _dropped[host] >= 2:   # down or hanging: at a minute a request, a few dozen pictures would take hours
                    _cool[host] = time.time() + COOL_OFF
                    print(f"{host} doesn't answer; leaving it alone for {COOL_OFF // 60} minutes", flush=True)
                raise
            time.sleep(3)   # one dropped connection isn't the end of a search: asked once more
            continue
        finally:
            _last[host] = time.time()
        _dropped[host] = 0
        if r.status_code not in (429, 503):
            return r
        if k == tries - 1:
            _cool[host] = time.time() + COOL_OFF   # still refused after every wait: stop asking it for a while
            print(f"{host} still refuses; leaving it alone for {COOL_OFF // 60} minutes", flush=True)
            return r
        try:   # as long as it asks, and longer each time
            wait = min(MAX_WAIT, max(int(r.headers.get("retry-after") or 0), 10 * 2 ** k))
        except ValueError:   # retry-after can be a date
            wait = min(MAX_WAIT, 10 * 2 ** k)
        print(f"{host} asked us to slow down ({r.status_code}); waiting {wait}s", flush=True)
        time.sleep(wait)
    return r


def _openverse_headers() -> dict:
    cid, secret = os.getenv("OPENVERSE_CLIENT_ID"), os.getenv("OPENVERSE_CLIENT_SECRET")
    if not (cid and secret):
        return {"User-Agent": UA}
    if time.time() > _token["until"]:
        try:
            r = requests.post(f"{OPENVERSE}/auth_tokens/token/", timeout=20, headers={"User-Agent": UA},
                              data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret})
            r.raise_for_status()
            j = r.json()
            _token.update(value=j["access_token"], until=time.time() + int(j.get("expires_in", 3600)) - 60)
        except Exception as e:   # a wrong or expired key: searched without one, not left out
            print(f"Openverse key refused ({str(e)[:120]}); searching without it", flush=True)
            _token.update(value=None, until=time.time() + COOL_OFF)
    if not _token["value"]:
        return {"User-Agent": UA}
    return {"User-Agent": UA, "Authorization": f"Bearer {_token['value']}"}


def _license_label(lic: str, version: str = "") -> str:
    lic = (lic or "").lower()
    if lic in ("pdm", "publicdomain", "public domain"):
        return "Public domain"
    if lic == "cc0":
        return "CC0"
    return f"CC {lic.upper()} {version}".strip()


# Wikimedia's standard thumbnail widths (mediawiki.org "Common thumbnail sizes"): it rate-limits
# scripts that ask for full-size originals or other widths, so only these are requested
# (the original once, last, when every one of them fails: see _smaller).
THUMB_WIDTHS = (1920, 1280, 960, 500)
_WM = re.compile(r"https?://upload\.wikimedia\.org/wikipedia/commons/(?:thumb/)?([0-9a-f])/([0-9a-f]{2})/([^/?#]+)")


def sized(url: str, width: int = 0) -> str:
    """Any Wikimedia Commons file URL (an original, a thumbnail of any width) -> its standard
    thumbnail: the largest standard width not wider than the original (1280 when the width
    isn't known). Other URLs are returned as they are."""
    m = _WM.match(url or "")
    if not m:
        return url
    a, ab, name = m.groups()
    w = next((x for x in THUMB_WIDTHS if x <= width), None) if width else 1280
    ext = name.rsplit(".", 1)[-1].lower()
    if not w or ext not in ("jpg", "jpeg", "png", "gif", "webp", "tif", "tiff"):
        return url.split("?")[0]
    # (a name over 160 bytes is "thumbnail" in its thumbnails' names: MediaWiki's FileRepo::nameForThumb)
    short = name if len(unquote(name).encode()) <= 160 else f"thumbnail.{name.rsplit('.', 1)[-1]}"
    thumb = f"lossy-page1-{w}px-{short}.jpg" if ext in ("tif", "tiff") else f"{w}px-{short}"
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{a}/{ab}/{name}/{thumb}"


def same_file(c: dict) -> str:
    """What identifies the picture itself: the Commons file name when it is one (Openverse and
    Commons list the same file under different pages), else its page. A copy Commons calls "(cropped)" is the
    picture it was cut from (one episode showed both)."""
    m = _WM.match(c.get("url") or "")
    return ("commons:" + re.sub(r"[ _]*\(cropped[^)]*\)", "", unquote(m.group(3)).lower())) if m else (c.get("landing") or c.get("url") or "")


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


def _artist(value: str) -> str:
    """Commons' author field as a name, "unknown" when it says so. Its templates repeat the text in a hidden
    element ("Unknown authorUnknown author" was printed in a description)."""
    name = _clean(re.sub(r"<(\w+)[^>]*display:\s*none[^>]*>.*?</\1>", "", value or "", flags=re.S | re.I))
    half = len(name) // 2
    if name and name[:half].strip() == name[half:].strip():   # said twice without the hidden mark
        name = name[:half].strip()
    return "unknown" if not name or re.fullmatch(r"(author )?(unknown|anonymous)( (author|artist|photographer))?", name, re.I) else name


def commons(query: str, n: int = 8, allow_sa: bool = False) -> list:
    """Wikimedia Commons file search, often better than Openverse for named people and places."""
    try:
        r = _get(COMMONS, {
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": max(n * 4, 30), "prop": "imageinfo",
            "iiprop": "url|extmetadata|size"}, {"User-Agent": UA})
        if r.status_code == 429:
            print(f"Wikimedia Commons rate limit reached ({query!r})", flush=True)
            return []
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", {}).values()
    except Exception as e:
        print(f"Commons search failed for {query!r}: {e}", flush=True)
        return []
    return _commons_files(pages, n, allow_sa)


def _commons_files(pages, n: int, allow_sa: bool, prefix: str = "") -> list:
    """Commons file pages (with imageinfo) -> candidates: free licences only, big enough."""
    out = []
    for p in sorted(pages, key=lambda p: p.get("index", 0)):   # more are fetched than kept: most fail the licence check
        if len(out) >= n:
            break
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        lic = _clean(meta.get("LicenseShortName", {}).get("value", ""))
        low = lic.lower()
        parts = set(re.findall(r"[a-z]+", low))
        ok = ("public domain" in low or low in ("pd", "cc0") or low.startswith("cc0")
              or (low.startswith("cc by") and not parts & {"nc", "nd"} and ("sa" not in parts or allow_sa)))   # (never non-commercial or no-derivatives)
        if not ok or min(ii.get("width") or 0, ii.get("height") or 0) < MIN_SIDE:
            continue
        work = p.get("title", "").removeprefix("File:").rsplit(".", 1)[0]
        out.append({"url": sized(ii.get("url") or "", ii.get("width") or 0), "title": prefix + work, "work": work,   # (credited by its own name)
                    "creator": _artist(meta.get("Artist", {}).get("value", "")),
                    "license": "Public domain" if "public domain" in low else lic,
                    "landing": ii.get("descriptionurl") or ii.get("url"), "source": "wikimedia"})
    return out


def wikipedia(query: str, n: int = 3, allow_sa: bool = False) -> list:
    """The lead photos of the English Wikipedia articles that match the query (free files on
    Commons only): the surest picture of a named person, company, building or place. The
    article's title leads the candidate's title, so the photo is known to be of that subject."""
    try:
        r = _get("https://en.wikipedia.org/w/api.php", {
            "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": n,
            "prop": "pageimages", "piprop": "name", "pilicense": "free", "redirects": 1}, {"User-Agent": UA})
        r.raise_for_status()
        arts = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
        # (pageimage names have underscores; Commons answers with spaces)
        names = {}
        for a in arts:   # (two articles can lead with one photo: it is the better match's)
            if a.get("pageimage"):
                names.setdefault(f"File:{a['pageimage'].replace('_', ' ')}", a.get("title", ""))
        if not names:
            return []
        r = _get(COMMONS, {"action": "query", "format": "json", "titles": "|".join(names), "prop": "imageinfo",
                           "iiprop": "url|extmetadata|size"}, {"User-Agent": UA})
        r.raise_for_status()
        pages = [p for p in r.json().get("query", {}).get("pages", {}).values() if "missing" not in p]
    except Exception as e:
        print(f"Wikipedia search failed for {query!r}: {str(e)[:120]}", flush=True)
        return []
    order = list(names)
    for p in pages:
        p["index"] = order.index(p["title"]) if p.get("title") in order else 99
    out = []
    for p in pages:
        art = names.get(p.get("title"), "")
        out += [dict(c, source="wikipedia") for c in _commons_files([p], 1, allow_sa, prefix=f"{art}: " if art else "")]
    return out


def pixabay(query: str, n: int = 8) -> list:
    """Pixabay stock photos (free to use, no credit required; set PIXABAY_API_KEY, free at
    pixabay.com/api/docs): like Pexels, for generic pictures, never for named people or events."""
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return []
    try:
        r = _get("https://pixabay.com/api/", {"key": key, "q": query[:100], "image_type": "photo", "per_page": max(3, n),
                                              "safesearch": "true", "min_width": MIN_SIDE}, {"User-Agent": UA})
        r.raise_for_status()
        hits = r.json().get("hits", [])
    except Exception as e:
        print(f"Pixabay search failed for {query!r}: {str(e)[:120].replace(key, '***')}", flush=True)
        return []
    return [{"url": x.get("largeImageURL") or x.get("webformatURL"), "title": x.get("tags") or "Untitled",
             "creator": x.get("user") or "unknown", "license": "Pixabay Content License",
             "landing": x.get("pageURL") or "", "source": "pixabay"}
            for x in hits if min(x.get("imageWidth") or 0, x.get("imageHeight") or 0) >= MIN_SIDE and x.get("largeImageURL")]


# Library of Congress collections whose photos are all public domain or "no known restrictions":
# Farm Security Administration / Office of War Information (fsa, fsac), Carol Highsmith (highsm),
# Harris & Ewing (hec), National Photo Company (npcc), Bain News Service (ggbain), Detroit Publishing (det).
LOC_FREE = {"fsa", "fsac", "highsm", "hec", "npcc", "ggbain", "det"}


def loc(query: str, n: int = 8) -> list:
    """Library of Congress photos marked "no known restrictions" (no key needed): strong on
    American history, companies, places and people before the 1980s."""
    if _cool.get("www.loc.gov", 0) > time.time():   # timed out earlier in this run: not asked again
        return []
    try:
        # slow to answer, and often asks us to slow down: one try, and when it refuses it is left
        # alone for a while (the other sources carry on) instead of waiting minutes on it
        r = _get("https://www.loc.gov/photos/", {"q": query, "fo": "json", "c": n}, {"User-Agent": UA}, tries=1, timeout=20)
        r.raise_for_status()
        results = r.json().get("results", [])
    except Exception as e:
        if isinstance(e, (requests.Timeout, requests.ConnectionError)):
            # one timeout means it is overloaded: the rest of the run doesn't wait on it (searches
            # queued behind this one see the cool-off and skip it at once)
            _cool["www.loc.gov"] = time.time() + 3 * 3600
        print(f"Library of Congress search failed for {query!r}: {str(e)[:120]}", flush=True)
        return []
    out = []
    for x in results:   # the search results carry no rights statement: only collections that are free as a whole
        if x.get("access_restricted"):
            continue
        best, size = None, 0
        for u in x.get("image_url") or []:   # several sizes, each "...v.jpg#h=729&w=1024"
            m = re.search(r"#h=(\d+)&w=(\d+)", u)
            h, w = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            if min(h, w) > size:
                best, size = u.split("#")[0], min(h, w)
        coll = re.search(r"/service/pnp/([a-z]+)/", best or "")
        if not best or not coll or coll.group(1) not in LOC_FREE or size < MIN_SIDE * 0.8:
            continue
        out.append({"url": best, "title": _clean(str(x.get("title") or "Untitled")).strip("[]"), "creator": "Library of Congress",
                    "license": "Public domain", "landing": x.get("url") or x.get("id") or best, "source": "loc"})
    return out


def pexels(query: str, n: int = 8) -> list:
    """Pexels stock photos (free to use, no credit required; set PEXELS_API_KEY): for the generic
    pictures (a warehouse, a toy aisle, a trading floor), never for named people or events."""
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return []
    try:
        r = _get("https://api.pexels.com/v1/search", {"query": query, "per_page": n}, {"Authorization": key, "User-Agent": UA})
        r.raise_for_status()
        results = r.json().get("photos", [])
    except Exception as e:
        print(f"Pexels search failed for {query!r}: {str(e)[:120]}", flush=True)
        return []
    return [{"url": (x.get("src") or {}).get("large2x") or (x.get("src") or {}).get("original"),
             "title": x.get("alt") or "Untitled", "creator": x.get("photographer") or "unknown",
             "license": "Pexels License", "landing": x.get("url") or "", "source": "pexels"}
            for x in results if min(x.get("width") or 0, x.get("height") or 0) >= MIN_SIDE and x.get("src")]


FREE = "cc0,pdm"  # need no credit at all


def needs_credit(c: dict) -> bool:
    return c.get("license") not in ("Public domain", "CC0", "Pexels License", "Pixabay Content License")


_searched = {}   # (query, n, free_only, generic) -> candidates: a query searched once a run (scouting, then the photo stage)
_search_lock = threading.Lock()


def search(query: str, n: int = 6, free_only: bool = False, generic: bool = False) -> list:
    """Candidates for one query from every source, the same picture only once, best first:
    Wikipedia's lead photo of the subject, Commons and Openverse (Flickr and other collections),
    stock photos (Pexels, Pixabay) for generic pictures, and the Library of Congress only when the
    others find almost nothing; share-alike only if the safe licenses found too little. The
    sources are asked at the same time (each site still one request at a time). free_only: only
    photos that need no credit (public domain, CC0: e.g. US government photos), unless that finds nothing."""
    key = (query, n, free_only, generic)
    with _search_lock:
        if key in _searched:
            return list(_searched[key])
    seen, out = set(), []

    def add(batch):
        for c in batch:
            k = same_file(c)
            if c.get("url") and k not in seen and not c["url"].split("?")[0].lower().endswith(".svg"):   # (a drawing Pillow can't open)
                seen.add(k)
                out.append(c)

    def ask(*calls):   # [(fn, args)] at once, results in the order given
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            for res in [pool.submit(fn, *args) for fn, args in calls]:
                try:
                    add(res.result())
                except Exception as e:
                    print(f"photo search failed ({str(e)[:120]})", flush=True)

    if free_only:
        ask((lambda q: [c for c in commons(q) if not needs_credit(c)], (query,)), (openverse, (query, FREE)))
        if out:
            return out[:n]
    stock = [(pexels, (query,)), (pixabay, (query,))]
    if generic:   # stock photos show everyday things well: they go before the long tail
        ask((commons, (query,)), *stock, (openverse, (query,)))
    else:
        ask((wikipedia, (query,)), (commons, (query,)), (openverse, (query,)))
        if len(out) < 3:
            ask(*stock)
    if len(out) < 2:
        ask((loc, (query,)))
    if len(out) < 2:
        ask((wikipedia, (query, 3, True)), (commons, (query, 8, True)), (openverse, (query, FALLBACK)))
    out = out[:n]
    with _search_lock:
        _searched[key] = list(out)
    return out


def forget_empty():
    """Searches that found nothing are asked again (a site may have been down when the script
    was scouted, long before the photo stage)."""
    with _search_lock:
        for k in [k for k, v in _searched.items() if not v]:
            _searched.pop(k)


def _smaller(url: str) -> list:
    """A Wikimedia thumbnail URL, then the same picture at the smaller standard widths (a width
    larger than the original fails), and the original itself last, for a file whose thumbnails all fail."""
    m = re.match(r"(.*/)(lossy-page1-)?(\d+)px-([^/]+)$", url)
    if not m or "upload.wikimedia.org" not in url:
        return [url]
    out = [url] + [f"{m.group(1)}{m.group(2) or ''}{w}px-{m.group(4)}" for w in THUMB_WIDTHS if w < int(m.group(3))]
    if url.lower().endswith(".webp"):   # a WebP's thumbnails can be served as PNG, under the name with .png added
        out = [x for u in out for x in (u, u + ".png")]
    return out + [m.group(1).replace("/thumb/", "/").rstrip("/")]


def _upright(im):
    """The picture as it is meant to be seen, in RGB: turned the way its EXIF says, see-through parts on white
    (they came out black), 16-bit greys scaled (they came out white)."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(im)
    if im.mode.startswith("I"):
        im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if "A" in im.mode or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    return im.convert("RGB")


def download(c: dict, folder: Path) -> Path | None:
    """Fetch a candidate (a Wikimedia picture always at a standard thumbnail width), shrink it to
    at most 2400px, save as JPEG. None if it fails."""
    from io import BytesIO

    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    url = c["url"] if "/thumb/" in (c["url"] or "") else sized(c["url"])
    out = folder / (hashlib.sha1(c["url"].encode()).hexdigest()[:16] + ".jpg")
    if out.exists():
        return out
    if c["url"] in _dead:
        return None
    err, gone = "", False
    urls = _smaller(url)
    for i, u in enumerate(urls):
        try:
            gone = False
            r = _get(u, {}, {"User-Agent": UA})
            gone = r.status_code in (400, 404, 410)
            if r.status_code in (400, 404, 500) and i < len(urls) - 1:   # wider than the original: a smaller one
                continue
            r.raise_for_status()
            im = _upright(Image.open(BytesIO(r.content)))
            if min(im.size) < MIN_FILE:
                raise ValueError(f"only {im.width}x{im.height}")
            im.thumbnail((2400, 2400))
            part = out.with_suffix(".part")
            im.save(part, "JPEG", quality=88)
            part.replace(out)   # (a run stopped mid-save left half a picture that every later run used)
            return out
        except Exception as e:
            err = str(e)[:120]
            if _cool.get(u.split("/")[2], 0) > time.time():
                break   # refused after every wait, or no answer: leave this picture
    if gone:   # (even the original isn't there: Openverse still lists files that Commons has deleted or renamed)
        _dead.add(c["url"])
    print(f"Couldn't download {url}: {err}", flush=True)
    return None


def fingerprint(path: Path) -> int:
    """A 64-bit difference hash: the same picture (another copy, size or crop of the same file)
    gives nearly the same number."""
    from PIL import Image
    im = Image.open(path).convert("L").resize((9, 8))
    px = list(im.getdata())
    return sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])


def looks_same(a: int, b: int) -> bool:
    return bin(a ^ b).count("1") <= 6


def credit(c: dict) -> str:
    """The attribution: title, creator, license (public domain needs none, but it's kind)."""
    creator = c["creator"] if c["creator"] and c["creator"] != "unknown" else ""
    title = " ".join(str(c.get("work") or c["title"]).split())[:70]
    creator = " ".join(creator.split())
    if c["license"] == "Public domain":
        return f"\"{title}\" (public domain)"
    return f"\"{title}\"" + (f" by {creator[:50]}" if creator else "") + f", {c['license']}"
