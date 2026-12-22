"""Is a topic already covered on YouTube? A search with no date filter, as a viewer sees it.

Uses the YouTube Data API v3 (free: 10,000 units a day; one check costs about 102: a search is
100, the video and channel lookups 1 each). The key comes from YOUTUBE_API_KEY, or, without it,
from a network secret the proxy adds to requests to www.googleapis.com.

Verdicts, judged on English long videos (8+ minutes) in the top 25 results. A search also returns
videos about something else, so the caller asks Claude which of the strongest really tell the story
and redoes the verdict with same_story():
  taken      a strong video already owns the topic: 500k+ views in the last 5 years, or 2M+ at any age
  contested  a good video exists (100k+ in the last 5 years, or 500k+ at any age): needs a clearly
             different angle
  open       nothing like that
Also reported:
  demand     the most views any video on the search ever got (any length, any age)
  pile       uploads from the last 90 days with under 1,000 views: the mass-produced pile
"""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://www.googleapis.com/youtube/v3"
TAKEN, CONTESTED, LONG_MIN = 500_000, 100_000, 8 * 60
CLASSIC_TAKEN, CLASSIC_CONTESTED = 2_000_000, 500_000   # the same bars for videos older than RECENT_YEARS
RECENT_YEARS, PILE_DAYS, PILE_VIEWS = 5, 90, 1_000


def available() -> bool:
    return bool(os.getenv("YOUTUBE_API_KEY")) or os.getenv("YOUTUBE_VIA_PROXY") == "1"


def _get(path: str, **params) -> dict:
    key = os.getenv("YOUTUBE_API_KEY")
    if key:
        params["key"] = key
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _seconds(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def fetch(query: str, n: int = 25) -> list:
    """The top n videos for a search, by relevance, with views, length, date and channel size."""
    ids = [it["id"]["videoId"] for it in
           _get("search", part="snippet", q=query, type="video", maxResults=n, order="relevance",
                regionCode="US", relevanceLanguage="en").get("items", []) if it["id"].get("videoId")]
    if not ids:
        return []
    vids = _get("videos", part="snippet,statistics,contentDetails", id=",".join(ids)).get("items", [])
    chans = _channels({v["snippet"]["channelId"] for v in vids})
    return [_video(v, chans) for v in vids]


def _video(v: dict, chans: dict) -> dict:
    sn = v["snippet"]
    thumbs = sn.get("thumbnails", {})
    return {"id": v["id"], "title": sn["title"], "channel": sn["channelTitle"],
            "subs": chans.get(sn["channelId"], 0), "views": int((v.get("statistics") or {}).get("viewCount") or 0),
            "seconds": _seconds((v.get("contentDetails") or {}).get("duration")), "date": sn["publishedAt"][:10],
            "lang": (sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "").lower(),
            "tags": sn.get("tags", [])[:30], "chapters": chapters(sn.get("description", "")),
            "thumb": (thumbs.get("maxres") or thumbs.get("high") or thumbs.get("medium") or {}).get("url", ""),
            "url": f"https://www.youtube.com/watch?v={v['id']}"}


def chapters(description: str) -> list:
    """The chapter list in a video description ('0:00 Intro' lines), as [[seconds, title]]."""
    out = []
    for m in re.finditer(r"^\s*\(?((?:\d+:)?\d{1,2}:\d{2})\)?\s*[-–—:|]?\s*(.+?)\s*$", description, re.M):
        parts = [int(x) for x in m.group(1).split(":")]
        out.append([sum(x * 60 ** i for i, x in enumerate(reversed(parts))), m.group(2)[:80]])
    return out if len(out) >= 3 and out[0][0] == 0 else []


def _channels(ids) -> dict:
    ids = list(ids)
    out = {}
    for i in range(0, len(ids), 50):
        out |= {c["id"]: int((c.get("statistics") or {}).get("subscriberCount") or 0) for c in
                _get("channels", part="statistics", id=",".join(ids[i:i + 50])).get("items", [])}
    return out


def comments(video_id: str, n: int = 20) -> list:
    """The top comments of a video by relevance, as [text, likes]; [] if comments are off. 1 unit."""
    try:
        items = _get("commentThreads", part="snippet", videoId=video_id, maxResults=n, order="relevance",
                     textFormat="plainText").get("items", [])
        out = [[c["snippet"]["topLevelComment"]["snippet"]["textDisplay"][:500],
                int(c["snippet"]["topLevelComment"]["snippet"].get("likeCount") or 0)] for c in items]
    except Exception:
        return []
    return sorted(out, key=lambda c: -c[1])


def breakouts(searches: list, days: int = 90, n: int = 25) -> list:
    """Recent long videos in the niche that far outran their channel: 50k+ views and at least 2x the
    channel's subscribers, best ratio first (a channel that hides its subscribers counts as 0 and can't be
    judged: it would top every list). About 102 units per search."""
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = {}
    for q in searches:
        ids = [it["id"]["videoId"] for it in _get("search", part="snippet", q=q, type="video", maxResults=n,
                                                  order="viewCount", publishedAfter=after, regionCode="US",
                                                  relevanceLanguage="en").get("items", []) if it["id"].get("videoId")]
        if not ids:
            continue
        vids = _get("videos", part="snippet,statistics,contentDetails", id=",".join(ids)).get("items", [])
        chans = _channels({v["snippet"]["channelId"] for v in vids})
        for v in vids:
            x = _video(v, chans)
            if x["seconds"] >= LONG_MIN and _english(x) and x["views"] >= 50_000 and x["subs"] and x["views"] >= 2 * x["subs"]:
                found[x["id"]] = x | {"ratio": round(x["views"] / x["subs"], 1), "search": q}
    return sorted(found.values(), key=lambda x: -x["ratio"])


def _english(video: dict) -> bool:
    return not video.get("lang") or video["lang"].startswith("en")


def judge(videos: list, today: datetime = None) -> dict:
    """The verdict for a search's results (see the module notes). Only English long videos count
    towards the verdict; demand and the pile count every result. "best" keeps the 5 strongest, so
    same_story() can drop the ones about something else and recompute the verdict."""
    today = today or datetime.now(timezone.utc)
    recent = (today - timedelta(days=365 * RECENT_YEARS)).date().isoformat()
    fresh = (today - timedelta(days=PILE_DAYS)).date().isoformat()
    def bars(v):
        return (TAKEN, CONTESTED) if v["date"] >= recent else (CLASSIC_TAKEN, CLASSIC_CONTESTED)
    strong = sorted((v for v in videos if v["seconds"] >= LONG_MIN and v["views"] >= bars(v)[1] and _english(v)),
                    key=lambda v: -v["views"])
    return {"demand": max((v["views"] for v in videos), default=0),
            "pile": sum(v["date"] >= fresh and v["views"] < PILE_VIEWS for v in videos),
            "best": [{k: v[k] for k in ("id", "title", "channel", "views", "subs", "date", "seconds", "tags", "chapters",
                                        "thumb", "url") if k in v} for v in strong[:5]],
            "verdict": _verdict(strong, recent)}


def _verdict(strong: list, recent: str) -> str:
    bars = [(TAKEN, CONTESTED) if v["date"] >= recent else (CLASSIC_TAKEN, CLASSIC_CONTESTED) for v in strong]
    if any(v["views"] >= t for v, (t, _) in zip(strong, bars)):
        return "taken"
    return "contested" if any(v["views"] >= c for v, (_, c) in zip(strong, bars)) else "open"


def same_story(result: dict, keep: list, today: datetime = None) -> dict:
    """The result with only the best videos whose indexes are in keep (the ones that really tell
    the story; a search also returns videos about something else), and the verdict redone."""
    today = today or datetime.now(timezone.utc)
    recent = (today - timedelta(days=365 * RECENT_YEARS)).date().isoformat()
    best = [b for i, b in enumerate(result["best"]) if i in set(keep)]
    return result | {"best": best, "verdict": _verdict(best, recent), "dropped": [b["title"] for b in result["best"] if b not in best]}


def check(query: str) -> dict:
    return {"query": query} | judge(fetch(query))


def line(r: dict) -> str:
    best = r["best"][0] if r["best"] else None
    return (f"{r['verdict']:9} demand {r['demand']:>11,}  pile {r['pile']:>2}  "
            + (f"best: {best['views']:,} '{best['title'][:50]}' ({best['channel']}, {best['date'][:4]})" if best else "best: none"))
