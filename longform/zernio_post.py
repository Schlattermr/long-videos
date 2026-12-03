"""Post a finished episode to YouTube through Zernio (zernio.com), as short-videos does.

    python -m longform.zernio_post            (EPISODE_DIR = the episode's final/ folder)

Uploads the video, the thumbnail and the captions to Zernio's storage, then creates one YouTube
post: the title, the description (with chapters and sources), the custom thumbnail, English
captions, the Education category and YouTube's "altered or synthetic content" box ticked.

By default it is scheduled, not posted at once, so there is time to watch it and cancel it in
Zernio's dashboard (Zernio keeps its own copy of the files).

Settings (environment variables; GitHub secrets and repository variables in CI):
  ZERNIO_API_KEY    API key (secret)
  EPISODE_DIR       folder with episode.mp4, thumbnail.png, captions.srt, description.txt, meta.json
                    (default: the newest episodes/*/final)
  POST_AT           when: "now"; an exact ISO time (2026-12-08T15:00:00-06:00); or a clock time
                    (default "15:00"): the first such time at least REVIEW_HOURS from now
  POST_DAY          with a clock time: only on this weekday (e.g. "thursday"), so a Tuesday run
                    posts Thursday even when it has to be rerun on Wednesday
  REVIEW_HOURS      minimum hours between the run and a clock-time post, to review it (default 18)
  POST_TIMEZONE     IANA time zone for clock times (default America/Chicago)
  YOUTUBE_ACCOUNT   which connected YouTube channel, when the Zernio account has more than one:
                    its Zernio account id, username or name (part of it is enough)
  YOUTUBE_VISIBILITY  public (default), unlisted or private
  YOUTUBE_CATEGORY  YouTube category id (default 27, Education)
  YOUTUBE_PLAYLIST  optional playlist id to add the video to
  SYNTHETIC         "true" (default) ticks YouTube's altered or synthetic content box (AI voice)
  POSTED_FILE       record of what was posted (default EPISODE_DIR/zernio-post.json): a rerun
                    for an episode already posted does nothing
"""
import hashlib
import json
import os
import sys
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

API = "https://zernio.com/api/v1"


class ZernioError(RuntimeError):
    pass


def _call(method: str, path: str, key: str, **kw) -> dict:
    r = requests.request(method, f"{API}{path}", headers={"Authorization": f"Bearer {key}", **kw.pop("headers", {})},
                         timeout=120, **kw)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400:
        raise ZernioError(f"{method} {path}: {r.status_code} {data.get('error') or data.get('message') or r.text[:300]}")
    return data


def youtube_account(key: str, wanted: str = "") -> dict:
    """The connected YouTube channel to post to. With several and no YOUTUBE_ACCOUNT, stop rather
    than guess (a long documentary on the Shorts channel would be hard to undo)."""
    accs = [a for a in _call("GET", "/accounts", key).get("accounts", [])
            if a.get("platform") == "youtube" and a.get("isActive", True) is not False]
    if not accs:
        raise ZernioError("No YouTube channel is connected in this Zernio account (see the setup notes)")
    def label(a):
        return f"{a.get('displayName') or a.get('name') or '?'} (@{a.get('username') or '?'}, id {a.get('_id')})"
    if wanted:
        w = wanted.lower()
        hits = [a for a in accs if w == str(a.get("_id", "")).lower()
                or w in str(a.get("username") or "").lower() or w in str(a.get("displayName") or a.get("name") or "").lower()]
        if len(hits) != 1:
            raise ZernioError(f"YOUTUBE_ACCOUNT={wanted!r} matches {len(hits)} channels; connected: "
                              + "; ".join(label(a) for a in accs))
        return hits[0]
    if len(accs) > 1:
        raise ZernioError("Several YouTube channels are connected; set the repository variable YOUTUBE_ACCOUNT to "
                          "one of: " + "; ".join(label(a) for a in accs))
    return accs[0]


def upload(path: Path, content_type: str, key: str) -> str:
    """Upload to Zernio's storage (presigned PUT, up to 5 GB). Returns the public URL."""
    target = _call("POST", "/media/presign", key,
                   json={"filename": path.name, "contentType": content_type, "size": path.stat().st_size})
    with open(path, "rb") as f:
        r = requests.put(target["uploadUrl"], data=f, headers={"Content-Type": content_type}, timeout=3600)
    if r.status_code >= 400:
        raise ZernioError(f"upload of {path.name} failed: {r.status_code} {r.text[:200]}")
    return target["publicUrl"]


YOUTUBE_THUMB_LIMIT = 2 * 1024 * 1024   # YouTube refuses custom thumbnails over 2 MB


def _thumbnail_file(png: Path) -> tuple:
    """The thumbnail as uploaded: the PNG, or a JPEG of it when the PNG is over YouTube's 2 MB."""
    if png.stat().st_size <= YOUTUBE_THUMB_LIMIT:
        return png, "image/png"
    from PIL import Image
    jpg = png.with_suffix(".upload.jpg")
    for q in (92, 85, 75):
        Image.open(png).convert("RGB").save(jpg, "JPEG", quality=q)
        if jpg.stat().st_size <= YOUTUBE_THUMB_LIMIT:
            break
    return jpg, "image/jpeg"


DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def when(post_at: str, tz: ZoneInfo, review_hours: float, now: datetime = None, day: str = ""):
    """None for "now", else the time to post (see POST_AT and POST_DAY)."""
    now = (now or datetime.now(tz)).astimezone(tz)
    s = (post_at or "15:00").strip()
    if s.lower() == "now":
        return None
    if "T" in s or len(s) > 5:   # an exact time; one already past posts right away
        t = datetime.fromisoformat(s)
        t = (t if t.tzinfo else t.replace(tzinfo=tz)).astimezone(tz)
        return None if t < now + timedelta(minutes=5) else t
    clock, earliest = dtime.fromisoformat(s), now + timedelta(hours=review_hours)
    weekday = None
    if day.strip():
        matches = [i for i, d in enumerate(DAYS) if d.startswith(day.strip().lower()[:3])]
        if len(matches) != 1:
            raise ValueError(f"POST_DAY={day!r} is not a weekday")
        weekday = matches[0]
    date = earliest.date()
    while True:
        t = datetime.combine(date, clock, tzinfo=tz)
        if t >= earliest and (weekday is None or t.weekday() == weekday):
            return t
        date += timedelta(days=1)


def build_post(meta: dict, description: str, urls: dict, account_id: str, at, tz: ZoneInfo, opts: dict) -> dict:
    video = {"type": "video", "url": urls["video"]}
    if urls.get("thumbnail"):
        video["thumbnail"] = urls["thumbnail"]
    if urls.get("captions"):
        video["subtitles"] = [{"url": urls["captions"], "language": "en"}]
    yt = {"title": meta["title"].replace("<", "").replace(">", "")[:100], "visibility": opts["visibility"],
          "madeForKids": False, "containsSyntheticMedia": opts["synthetic"], "categoryId": opts["category"],
          "defaultLanguage": "en", "defaultAudioLanguage": "en"}
    if opts.get("playlist"):
        yt["playlistId"] = opts["playlist"]
    body = {"content": description.replace("<", "").replace(">", "")[:5000], "mediaItems": [video],
            "platforms": [{"platform": "youtube", "accountId": account_id, "platformSpecificData": yt}]}
    if at is None:
        body["publishNow"] = True
    else:
        body["scheduledFor"] = at.isoformat()
        body["timezone"] = str(tz)
    return body


def _newest_episode() -> Path:
    from .config import EPISODES
    finals = sorted(EPISODES.glob("*/final/meta.json"), key=lambda p: p.stat().st_mtime)
    if not finals:
        sys.exit("No finished episode found (set EPISODE_DIR)")
    return finals[-1].parent


def main() -> int:
    key = os.getenv("ZERNIO_API_KEY", "").strip()
    if not key:
        sys.exit("Missing secret ZERNIO_API_KEY")
    folder = Path(os.getenv("EPISODE_DIR") or _newest_episode())
    meta = json.loads((folder / "meta.json").read_text())
    record_path = Path(os.getenv("POSTED_FILE") or folder / "zernio-post.json")
    if record_path.exists():
        print(f"Already posted: {record_path.read_text()}")
        return 0
    tz = ZoneInfo(os.getenv("POST_TIMEZONE") or "America/Chicago")
    at = when(os.getenv("POST_AT", ""), tz, float(os.getenv("REVIEW_HOURS") or 18), day=os.getenv("POST_DAY", ""))
    opts = {"visibility": (os.getenv("YOUTUBE_VISIBILITY") or "public").strip(),
            "category": (os.getenv("YOUTUBE_CATEGORY") or "27").strip(),
            "playlist": (os.getenv("YOUTUBE_PLAYLIST") or "").strip(),
            "synthetic": (os.getenv("SYNTHETIC") or "true").strip().lower() != "false"}
    account = youtube_account(key, (os.getenv("YOUTUBE_ACCOUNT") or "").strip())
    print(f"{meta['title']}: {'now' if at is None else at.strftime('%a %b %d %H:%M %Z')} -> YouTube "
          f"{account.get('displayName') or account.get('username')}", flush=True)

    urls = {"video": upload(folder / "episode.mp4", "video/mp4", key)}
    print("  video uploaded", flush=True)
    if (folder / "thumbnail.png").exists():
        urls["thumbnail"] = upload(*_thumbnail_file(folder / "thumbnail.png"), key)
    if (folder / "captions.srt").exists():
        urls["captions"] = upload(folder / "captions.srt", "application/x-subrip", key)
    desc_file = folder / "description.txt"
    description = desc_file.read_text() if desc_file.exists() else meta.get("description", "")
    body = build_post(meta, description, urls, account["_id"], at, tz, opts)
    idem = hashlib.sha256(f"longform|{meta['title']}|{meta.get('seconds')}".encode()).hexdigest()[:32]
    post = _call("POST", "/posts", key, json=body, headers={"Idempotency-Key": idem}).get("post") or {}
    record = {"postId": post.get("_id"), "scheduledFor": at.isoformat() if at else "now",
              "channel": account.get("displayName") or account.get("username"), "title": meta["title"]}
    record_path.write_text(json.dumps(record, indent=2))
    print(f"  {'Sent' if at is None else 'Scheduled'} (Zernio post {post.get('_id')}). "
          "Cancel or move it in Zernio's dashboard before then if needed.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
