"""How the channel's own videos are doing, fed back into topic picking, packaging and the
outline so the channel learns from its own results.

Read through Zernio's API v2 (the same ZERNIO_API_KEY that posts; YOUTUBE_ACCOUNT picks the channel when
the Zernio account has several): the channel's YouTube posts with their views, and for the newest
ones the retention curve, from which come the average share watched, the hook (share still
watching at 30 seconds), the biggest drop and how retention compares with similar videos.
If Zernio's analytics aren't available on the plan, this does nothing.

refresh() writes STATE/channel-stats.json, once a run; brief() turns it into lines for prompts.
"""
import json
import os
import re
from datetime import date, timedelta

from .config import STATE

LONG_S = 240   # an episode, not a Short (at most 3 minutes): one planned at 8 minutes can come out a little under
DETAIL_VIDEOS = 8   # retention curves for the newest this many videos


def available() -> bool:
    return bool(os.getenv("ZERNIO_API_KEY"))


def _video_id(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else ""


def refresh() -> dict:
    if not available():
        return {}
    from . import zernio_post as z
    key = os.environ["ZERNIO_API_KEY"]
    account = z.youtube_account(key, (os.getenv("YOUTUBE_ACCOUNT") or "").strip())
    start, end = (date.today() - timedelta(days=365)).isoformat(), date.today().isoformat()
    try:   # Zernio API v2: the stored metrics of the channel's posts, newest first
        rows = list(z._pages("/metrics/posts", key, {"accountId": account["id"], "fromDate": start, "toDate": end,
                                                     "sort": "published-desc", "include": "post", "limit": 50},
                             most=50))
    except z.ZernioError as e:
        if e.status in (402, 403):
            print(f"  Zernio: analytics aren't included on this plan; skipping ({str(e)[:120]})", flush=True)
            return {}
        raise
    videos = []
    for p in rows:
        vid = p.get("platformPostId") or _video_id(p.get("platformPostUrl") or "")
        if not vid:
            continue
        a, post = p.get("metrics") or {}, p.get("post") or {}
        # the post text's first line, so older videos without a retention call still match their
        # saved script and its title format (the retention call below gives the real title)
        title = str(post.get("title") or (post.get("content") or "").strip().split("\n")[0])[:150]
        videos.append({"id": vid, "title": title, "published": (p.get("publishedAt") or "")[:10], "seconds": 0,
                       "views": int(a.get("views") or 0), "likes": int(a.get("likes") or 0),
                       "comments": int(a.get("comments") or 0), "impressions": a.get("impressions"),
                       "avg_view_pct": None, "ctr": None})
    for v in videos[:DETAIL_VIDEOS]:
        try:
            r = z._call("GET", "/metrics/insights", key,
                        params={"accountId": account["id"], "platformPostId": v["id"], "groupBy": "retention"})
        except Exception as e:
            print(f"  retention for {v['id']} skipped ({str(e)[:120]})", flush=True)
            continue
        info = (r.get("meta") or {}).get("video") or {}
        v["title"], v["seconds"] = info.get("title") or v["title"], int(info.get("durationSeconds") or 0)
        pts = []
        for row in r.get("data") or []:
            m = row.get("metrics") or {}
            try:
                x = float(row.get("dimension") if row.get("dimension") is not None else m.get("elapsedVideoTimeRatio"))
            except (TypeError, ValueError):
                continue
            watch = m.get("audienceWatchRatio")
            if watch is None:
                continue
            pts.append((x, float(watch), m.get("relativeRetentionPerformance")))
        pts.sort()
        if not pts:
            keys = sorted({k for row in r.get("data") or [] for k in (row.get("metrics") or {})})
            print(f"  retention for {v['id']}: no usable curve (metrics seen: {keys})", flush=True)
            continue
        v["avg_view_pct"] = round(100 * sum(p[1] for p in pts) / len(pts), 1)
        rel = [p[2] for p in pts if p[2] is not None]
        if rel:
            v["vs_similar_videos"] = round(sum(rel) / len(rel), 2)   # 0 worst, 0.5 median, 1 best
        if v["seconds"]:
            at30 = min(pts, key=lambda p: abs(p[0] * v["seconds"] - 30))
            v["still_watching_at_30s_pct"] = round(at30[1] * 100, 1)
            drops = [(pts[k][0], pts[k - 1][1] - pts[k][1]) for k in range(2, len(pts))]   # skip the opening
            worst = max(drops, key=lambda d: d[1], default=None)
            if worst:
                t = worst[0] * v["seconds"]
                v["biggest_drop_at"] = f"{int(t // 60)}:{int(t % 60):02d}"
                v["biggest_drop_s"] = round(t, 1)
    stats = {"updated": end, "source": "zernio", "videos": videos}
    _save(stats)
    return stats


def _save(stats: dict):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "channel-stats.json").write_text(json.dumps(stats, indent=1, ensure_ascii=False))


def load() -> dict:
    p = STATE / "channel-stats.json"
    try:
        stats = json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):   # a file cut off by a stopped run: no results, never no episode
        return {}
    return stats if isinstance(stats, dict) else {}


def _script_for(title: str) -> dict:
    """The saved narration (STATE/scripts, written when an episode is made) of the episode with
    this title; the closest title wins, so a small edit in YouTube Studio still matches."""
    import difflib
    folder = STATE / "scripts"
    if not title or not folder.exists():
        return {}
    best, score = {}, 0.0
    for f in folder.glob("*.json"):
        try:
            s = json.loads(f.read_text())
        except ValueError:
            continue
        r = difflib.SequenceMatcher(None, title.lower(), str(s.get("title", "")).lower()).ratio()
        if r > score:
            best, score = s, r
    return best if score >= 0.8 else {}


def said_at(script: dict, seconds: float) -> str:
    """The narration line on screen at this time ('' if none)."""
    for ln in script.get("lines", []):
        if ln["start"] <= seconds < ln["start"] + ln["seconds"]:
            return ln["say"]
    return ""


def brief() -> str:
    """The channel's results as a few lines for a prompt ('' before there are any)."""
    vids = [v for v in load().get("videos", []) if v.get("views") and (v.get("seconds", 0) >= LONG_S or not v.get("seconds"))]
    if not vids:
        return ""
    def line(v):
        parts = [f"\"{v.get('title') or v['id']}\": {v['views']:,} views"]
        if v.get("avg_view_pct") is not None:
            parts.append(f"{v['avg_view_pct']}% watched on average")
        if v.get("vs_similar_videos") is not None:
            parts.append(f"retention vs similar videos {v['vs_similar_videos']} (0.5 = median)")
        if v.get("ctr") is not None:
            parts.append(f"thumbnail CTR {v['ctr']}%")
        if v.get("still_watching_at_30s_pct") is not None:
            parts.append(f"{v['still_watching_at_30s_pct']}% still watching at 0:30")
        script = _script_for(v.get("title", ""))
        if v.get("biggest_drop_at"):
            said = said_at(script, v["biggest_drop_s"]) if script and v.get("biggest_drop_s") is not None else ""
            parts.append(f"biggest drop at {v['biggest_drop_at']}" + (f", during the line \"{said[:160]}\"" if said else ""))
        if _fmt_key(script.get("title_format", "")):
            parts.append(f"title format \"{script['title_format']}\"")
        # what was really said first: the humanizer and the fact-check can reword the planned hook
        opened = next((ln["say"] for ln in script.get("lines") or [] if ln.get("say")), "") or script.get("hook")
        if opened:
            parts.append(f"it opened with \"{opened}\"")
        if v.get("traffic"):
            parts.append("from " + ", ".join(f"{k.lower()} {p}%" for k, p in v["traffic"].items()))
        return "- " + "; ".join(parts)
    best = sorted(vids, key=lambda v: -v["views"])
    out = ["How this channel's own long videos have done (learn from it: repeat what the best did, "
           "avoid what the weakest did):"] + [line(v) for v in best[:6]]
    if len(best) > 6:
        out += ["Weakest:"] + [line(v) for v in best[6:][-3:]]
    fmts = formats(vids)
    if fmts:
        out.append("Title formats this channel has used, best average views first (a format that works gets used "
                   "again, with a new story in it, until it stops working):")
        out += [f"- \"{f}\": {n} video(s), {avg:,} views on average" for f, n, avg in fmts]
    return "\n".join(out) + "\n"


def formats(vids: list | None = None) -> list:
    """[(title format, videos, average views)] for our own long videos, best first."""
    if vids is None:
        vids = [v for v in load().get("videos", []) if v.get("views") and (v.get("seconds", 0) >= LONG_S or not v.get("seconds"))]
    by: dict = {}
    names: dict = {}
    for v in vids:
        f = _script_for(v.get("title", "")).get("title_format", "")
        k = _fmt_key(f)
        if k:   # untested ("new") titles aren't a format
            by.setdefault(k, []).append(v["views"])
            names.setdefault(k, f)
    return sorted(((names[k], len(x), round(sum(x) / len(x))) for k, x in by.items()), key=lambda r: -r[2])


def _fmt_key(f: str) -> str:
    """A title format reduced to its frame, so 'How I Accidentally ___' and 'how ___ accidentally
    [X]' count as one; '' for none or 'new'."""
    k = re.sub(r"\[[^\]]*\]|_+|\b[xyn]\b|\$n\b", "_", str(f).lower())
    k = re.sub(r"\b(i|we|they|he|she)\b", "_", k)
    k = re.sub(r"[^a-z_ ]+", " ", k)
    k = re.sub(r"\s+", " ", re.sub(r"(_\s*)+", "_ ", k)).strip()
    return "" if k in ("", "new", "_") else k
