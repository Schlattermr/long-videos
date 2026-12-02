"""How the channel's own videos are doing, from the YouTube Analytics API (free), fed back into
topic picking, packaging and the outline so the channel learns from its own results.

Needs a one-time sign-in to the channel's Google account (the private repo's setup notes):
YT_OAUTH_CLIENT_ID, YT_OAUTH_CLIENT_SECRET and YT_OAUTH_REFRESH_TOKEN, with the scopes
yt-analytics.readonly and youtube.readonly. Without them this does nothing.

refresh() writes STATE/channel-stats.json, once a run: per video, views, watch time, average
view percentage, thumbnail impressions and click-through rate (where the API gives them), the
traffic sources, and the retention curve's hook (share still watching at 30 seconds) and its
biggest drop. brief() turns it into a few lines for the prompts.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

from .config import STATE

ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
DATA = "https://www.googleapis.com/youtube/v3"
DETAIL_VIDEOS = 8   # retention and traffic sources for the newest this many videos


def available() -> bool:
    return all(os.getenv(k) for k in ("YT_OAUTH_CLIENT_ID", "YT_OAUTH_CLIENT_SECRET", "YT_OAUTH_REFRESH_TOKEN"))


def _token() -> str:
    body = urllib.parse.urlencode({"client_id": os.environ["YT_OAUTH_CLIENT_ID"],
                                   "client_secret": os.environ["YT_OAUTH_CLIENT_SECRET"],
                                   "refresh_token": os.environ["YT_OAUTH_REFRESH_TOKEN"],
                                   "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data=body, timeout=60) as r:
        return json.load(r)["access_token"]


def _get(url: str, token: str, **params) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _rows(reply: dict) -> list:
    names = [h["name"] for h in reply.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in reply.get("rows", []) or []]


def _secs(iso: str) -> int:
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
    return ((d * 24 + h) * 60 + mi) * 60 + s


def refresh() -> dict:
    if not available():
        return {}
    token = _token()
    start, end = (date.today() - timedelta(days=365)).isoformat(), date.today().isoformat()
    base = dict(ids="channel==MINE", startDate=start, endDate=end, dimensions="video", sort="-views", maxResults=50)
    core = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained"
    try:   # thumbnail impressions and click-through rate, where the API offers them
        rows = _rows(_get(ANALYTICS, token, metrics=core + ",videoThumbnailImpressions,videoThumbnailImpressionsClickRate", **base))
    except urllib.error.HTTPError:
        rows = _rows(_get(ANALYTICS, token, metrics=core, **base))
    if not rows:
        stats = {"updated": end, "videos": []}
        _save(stats)
        return stats
    ids = [r["video"] for r in rows]
    meta = {}
    for i in range(0, len(ids), 50):
        for v in _get(f"{DATA}/videos", token, part="snippet,contentDetails", id=",".join(ids[i:i + 50])).get("items", []):
            meta[v["id"]] = {"title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"][:10],
                             "seconds": _secs(v["contentDetails"]["duration"])}
    videos = []
    for r in rows:
        m = meta.get(r["video"], {})
        videos.append({"id": r["video"], "title": m.get("title", ""), "published": m.get("published", ""),
                       "seconds": m.get("seconds", 0), "views": int(r.get("views", 0)),
                       "avg_view_pct": round(float(r.get("averageViewPercentage", 0)), 1),
                       "avg_view_seconds": int(r.get("averageViewDuration", 0)),
                       "subs_gained": int(r.get("subscribersGained", 0)),
                       "impressions": int(r["videoThumbnailImpressions"]) if "videoThumbnailImpressions" in r else None,
                       "ctr": round(float(r["videoThumbnailImpressionsClickRate"]) * 100, 2)
                       if "videoThumbnailImpressionsClickRate" in r else None})
    for v in sorted(videos, key=lambda v: v["published"], reverse=True)[:DETAIL_VIDEOS]:
        f = dict(ids="channel==MINE", startDate=start, endDate=end, filters=f"video=={v['id']}")
        try:
            curve = _rows(_get(ANALYTICS, token, metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", **f))
            pts = [(float(c["elapsedVideoTimeRatio"]), float(c["audienceWatchRatio"])) for c in curve]
            if pts and v["seconds"]:
                at30 = min(pts, key=lambda p: abs(p[0] * v["seconds"] - 30))
                v["still_watching_at_30s_pct"] = round(at30[1] * 100, 1)
                drops = [(pts[k][0], pts[k - 1][1] - pts[k][1]) for k in range(2, len(pts))]   # skip the opening
                worst = max(drops, key=lambda d: d[1], default=None)
                if worst:
                    v["biggest_drop_at"] = f"{int(worst[0] * v['seconds'] // 60)}:{int(worst[0] * v['seconds'] % 60):02d}"
            src = _rows(_get(ANALYTICS, token, metrics="views", dimensions="insightTrafficSourceType", sort="-views", **f))
            total = sum(int(s["views"]) for s in src) or 1
            v["traffic"] = {s["insightTrafficSourceType"]: round(100 * int(s["views"]) / total) for s in src[:4]}
        except urllib.error.HTTPError as e:
            print(f"  analytics detail for {v['id']} skipped ({e.code})", flush=True)
    stats = {"updated": end, "videos": videos}
    _save(stats)
    return stats


def _save(stats: dict):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "channel-stats.json").write_text(json.dumps(stats, indent=1, ensure_ascii=False))


def load() -> dict:
    p = STATE / "channel-stats.json"
    return json.loads(p.read_text()) if p.exists() else {}


def brief() -> str:
    """The channel's results as a few lines for a prompt ('' before there are any)."""
    vids = [v for v in load().get("videos", []) if v.get("seconds", 0) >= 480 and v.get("views")]
    if not vids:
        return ""
    def line(v):
        parts = [f"\"{v['title']}\": {v['views']:,} views", f"{v['avg_view_pct']}% watched on average"]
        if v.get("ctr") is not None:
            parts.append(f"thumbnail CTR {v['ctr']}%")
        if v.get("still_watching_at_30s_pct") is not None:
            parts.append(f"{v['still_watching_at_30s_pct']}% still watching at 0:30")
        if v.get("biggest_drop_at"):
            parts.append(f"biggest drop at {v['biggest_drop_at']}")
        if v.get("traffic"):
            parts.append("from " + ", ".join(f"{k.lower()} {p}%" for k, p in v["traffic"].items()))
        return "- " + "; ".join(parts)
    best = sorted(vids, key=lambda v: -v["views"])
    out = ["How this channel's own long videos have done (YouTube Analytics; learn from it: repeat what the best did, "
           "avoid what the weakest did):"] + [line(v) for v in best[:6]]
    if len(best) > 6:
        out += ["Weakest:"] + [line(v) for v in best[-3:]]
    return "\n".join(out) + "\n"
