"""Post a finished episode to YouTube through Zernio (zernio.com), as short-videos does.

    python -m longform.zernio_post            (EPISODE_DIR = the episode's final/ folder)

Uses Zernio's API v2 (api.zernio.com/v2). Uploads the video, the thumbnail and the captions to
Zernio's storage, then creates one YouTube post: the title, the description (with chapters and
sources), the tags, the custom thumbnail, English captions, the Education category and YouTube's
"altered or synthetic content" box ticked.

By default it is scheduled, not posted at once, so there is time to watch it and cancel it in
Zernio's dashboard (Zernio keeps its own copy of the files). Zernio uploads it to YouTube, as a private
video, up to 15 minutes early: after that it can only be stopped in YouTube Studio.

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
                    for an episode already posted does nothing (one whose publishing failed is posted again)
"""
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

API = "https://api.zernio.com/v2"


class ZernioError(RuntimeError):
    def __init__(self, message: str, status: int = 0, code: str = "", param: str = ""):
        super().__init__(message)
        self.status, self.code, self.param = status, code, param


def _call(method: str, path: str, key: str, tries: int = 4, full: bool = False, **kw):
    """One v2 request. Retries what v2 marks retryable (429, 503...), waiting Retry-After, and a lost
    connection, a timeout or a gateway's own error page: every POST here carries an Idempotency-Key, so
    one that did get through isn't done twice (Zernio remembers a key for 24 hours; for longer, see already_there).
    With full=True returns (status, headers, body)."""
    headers = {"Authorization": f"Bearer {key}", **kw.pop("headers", {})}
    for attempt in range(tries):
        try:
            r = requests.request(method, f"{API}{path}", headers=headers, timeout=120, **kw)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == tries - 1:
                raise ZernioError(f"{method} {path}: no answer from Zernio after {tries} tries ({type(e).__name__})") from e
            time.sleep(5 * 2 ** attempt)
            continue
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code < 400:
            return (r.status_code, r.headers, data) if full else data
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        if (err.get("retryable") or err.get("code") == "idempotency_conflict" or (r.status_code in (502, 503, 504) and not err)) and attempt < tries - 1:
            try:
                wait = float(r.headers.get("Retry-After") or 0)
            except ValueError:
                wait = 0
            time.sleep(min(max(wait, 5 * 2 ** attempt), 300))
            continue
        msg = err.get("message") or data.get("error") or data.get("message") or r.text[:300]
        extra = f" [{err.get('code')}" + (f", {err.get('param')}" if err.get("param") else "") + \
            (f", request {err.get('requestId')}" if err.get("requestId") else "") + "]" if err.get("code") else ""
        raise ZernioError(f"{method} {path}: {r.status_code} {msg}{extra}", r.status_code,
                          err.get("code") or "", err.get("param") or "")


def _pages(path: str, key: str, params: dict = None, most: int = 1000):
    """Every row of a v2 cursor list."""
    params, n = dict(params or {}), 0
    while True:
        page = _call("GET", path, key, params=params)
        for row in page.get("data") or []:
            yield row
            n += 1
            if n >= most:
                return
        nxt = (page.get("pagination") or {})
        if not nxt.get("hasMore") or not nxt.get("nextCursor"):
            return
        params["cursor"] = nxt["nextCursor"]


def youtube_account(key: str, wanted: str = "") -> dict:
    """The connected YouTube channel to post to. With several and no YOUTUBE_ACCOUNT, stop rather
    than guess (a long documentary on the Shorts channel would be hard to undo)."""
    accs = [a for a in _pages("/accounts", key, {"platform": "youtube", "limit": 100})
            if a.get("platform") == "youtube" and a.get("status", "connected") == "connected"]
    if not accs:
        raise ZernioError("No connected YouTube channel in this Zernio account (see the setup notes; a channel "
                          "that shows as disconnected in Zernio has to be reconnected)")
    def label(a):
        return f"{a.get('displayName') or '?'} (@{a.get('username') or '?'}, id {a.get('id')})"
    if wanted:
        w = wanted.lower()
        hits = [a for a in accs if w == str(a.get("id", "")).lower()
                or w in str(a.get("username") or "").lower() or w in str(a.get("displayName") or "").lower()]
        if len(hits) != 1:
            raise ZernioError(f"YOUTUBE_ACCOUNT={wanted!r} matches {len(hits)} channels; connected: "
                              + "; ".join(label(a) for a in accs))
        return hits[0]
    if len(accs) > 1:
        raise ZernioError("Several YouTube channels are connected; set the repository variable YOUTUBE_ACCOUNT to "
                          "one of: " + "; ".join(label(a) for a in accs))
    return accs[0]


def upload(path: Path, content_type: str, key: str) -> str:
    """Upload to Zernio's storage (presigned PUT, up to 5 GB), then confirm it. Returns the public URL."""
    size = path.stat().st_size
    idem = hashlib.sha256(f"upload|{path.name}|{size}|{path.stat().st_mtime_ns}".encode()).hexdigest()[:40]
    target = _call("POST", "/media/uploads", key, headers={"Idempotency-Key": idem},
                   json={"filename": path.name, "contentType": content_type, "size": size})
    for attempt in range(3):   # a dropped upload starts again from the first byte, to the same place
        try:
            with open(path, "rb") as f:
                r = requests.put(target["uploadUrl"], data=f, headers={"Content-Type": content_type}, timeout=3600)
            if r.status_code < 400:
                break
            why = f"{r.status_code} {r.text[:200]}"
        except (requests.ConnectionError, requests.Timeout) as e:
            why = type(e).__name__
        if attempt == 2:
            raise ZernioError(f"upload of {path.name} failed: {why}")
        print(f"  upload of {path.name} failed ({why[:120]}); trying again", flush=True)
        time.sleep(10 * (attempt + 1))
    _call("POST", f"/media/uploads/{target['id']}/complete", key, headers={"Idempotency-Key": idem + "-done"})
    return target["url"]


YOUTUBE_THUMB_LIMIT = 2_000_000   # YouTube refuses custom thumbnails over 2 MB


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
    if "T" in s or "-" in s[:10]:   # an exact time (a date in it); one already past posts right away
        t = datetime.fromisoformat(s)
        t = (t if t.tzinfo else t.replace(tzinfo=tz)).astimezone(tz)
        return None if t < now + timedelta(minutes=5) else t
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?\s*([ap]\.?m\.?)?", s.lower())   # 15:00, 9:30, 3pm, 3:30 pm
    if not m:
        raise ValueError(f"POST_TIME={s!r} is not a clock time (like 15:00) or an exact ISO time")
    hour = int(m.group(1)) % 12 + (12 if m.group(4) and m.group(4)[0] == "p" else 0) if m.group(4) else int(m.group(1))
    clock = dtime(hour, int(m.group(2) or 0), int(m.group(3) or 0))
    # counted in real hours: the night the clocks change, wall-clock hours are one more or one fewer
    earliest = (now.astimezone(timezone.utc) + timedelta(hours=review_hours)).astimezone(tz)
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


def youtube_tags(tags) -> list:
    """YouTube's limits: 100 characters a tag, 500 in all (counted as YouTube does, with separators)."""
    out, total = [], 0
    for t in tags or []:
        t = str(t).replace("<", "").replace(">", "").replace(",", " ").strip()[:100]
        t = " ".join(t.split())
        if not t or t in out:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 500:
            break
        out.append(t)
        total += cost
    return out


def _fit(text: str, limit: int = 5000) -> str:
    """The description within YouTube's 5,000 bytes (not characters), cut at the end of a line."""
    if len(text.encode()) <= limit:
        return text
    cut = text.encode()[:limit].decode(errors="ignore")
    return cut.rsplit("\n", 1)[0]


def build_post(meta: dict, description: str, urls: dict, account_id: str, at, tz: ZoneInfo, opts: dict,
               captions: bool = True) -> dict:
    video = {"type": "video", "url": urls["video"]}
    if captions and urls.get("captions"):
        video["subtitles"] = [{"url": urls["captions"], "language": "en"}]
    yt = {"title": meta["title"].replace("<", "").replace(">", "")[:100], "visibility": opts["visibility"],
          "madeForKids": False, "containsSyntheticMedia": opts["synthetic"], "categoryId": opts["category"],
          "defaultLanguage": "en", "defaultAudioLanguage": "en"}
    if urls.get("thumbnail"):
        yt["thumbnailUrl"] = urls["thumbnail"]
    if opts.get("playlist"):
        yt["playlistId"] = opts["playlist"]
    tags = youtube_tags(meta.get("tags"))
    if tags:
        yt["tags"] = tags
    body = {"content": _fit(description.replace("<", "").replace(">", "")), "mediaItems": [video],
            "platforms": [{"platform": "youtube", "accountId": account_id, "platformOptions": yt}]}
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
    failed = 0   # how many times Zernio has already reported that it couldn't publish this episode
    if record_path.exists():
        old = json.loads(record_path.read_text())
        if old.get("publish") == "failed":
            failed = old.get("failed") or 1
        elif not never_went_out(key, old):
            print(f"Already posted: {json.dumps(old)}")
            return 0
        print("The last attempt failed at Zernio; posting it again", flush=True)
    tz = ZoneInfo(os.getenv("POST_TIMEZONE") or "America/Chicago")
    at = when(os.getenv("POST_AT", ""), tz, float(os.getenv("REVIEW_HOURS") or 18), day=os.getenv("POST_DAY", ""))
    opts = {"visibility": (os.getenv("YOUTUBE_VISIBILITY") or "public").strip(),
            "category": (os.getenv("YOUTUBE_CATEGORY") or "27").strip(),
            "playlist": (os.getenv("YOUTUBE_PLAYLIST") or "").strip(),
            "synthetic": (os.getenv("SYNTHETIC") or "true").strip().lower() != "false"}
    account = youtube_account(key, (os.getenv("YOUTUBE_ACCOUNT") or "").strip())
    print(f"{meta['title']}: {'now' if at is None else at.strftime('%a %b %d %H:%M %Z')} -> YouTube "
          f"{account.get('displayName') or account.get('username')}", flush=True)

    # Zernio is asked first whether it already has this episode: the record beside it can be lost (a run that stopped after
    # Zernio took the post), and an Idempotency-Key is only remembered for a day and only for the very same request.
    # The episode's own name tells it apart: a redo of an earlier episode has the same title and length and may be posted.
    name = meta.get("episode") or f"{meta['title']}|{meta.get('seconds')}"
    ident = lambda: "longform-" + hashlib.sha256(f"{name}{f'|retry {failed}' if failed else ''}".encode()).hexdigest()[:32]  # noqa: E731
    while (post := already_there(key, ident())):
        if post.get("status") not in ("failed", "cancelled"):
            record_path.write_text(json.dumps({"postId": post.get("id"), "scheduledFor": post.get("scheduledFor") or "now",
                                               "channel": account.get("displayName") or account.get("username"),
                                               "title": meta["title"], "api": "v2"}, indent=2))
            print(f"Already at Zernio (post {post.get('id')}, {post.get('status')}): not posted again", flush=True)
            return 0
        failed += 1   # that one never went out: this is a new try

    urls = {"video": upload(folder / "episode.mp4", "video/mp4", key)}
    print("  video uploaded", flush=True)
    if (folder / "thumbnail.png").exists():
        urls["thumbnail"] = upload(*_thumbnail_file(folder / "thumbnail.png"), key)
    if (folder / "captions.srt").exists():
        urls["captions"] = upload(folder / "captions.srt", "application/x-subrip", key)
    desc_file = folder / "description.txt"
    description = desc_file.read_text() if desc_file.exists() else meta.get("description", "")
    idem = hashlib.sha256(f"longform|{name}{f'|retry {failed}' if failed else ''}".encode()).hexdigest()[:32]
    post_id, job = create_post(key, lambda captions: build_post(meta, description, urls, account["id"], at, tz,
                                                                  opts, captions) | {"externalId": ident()}, idem)
    record = {"postId": post_id, "scheduledFor": at.isoformat() if at else "now",
              "channel": account.get("displayName") or account.get("username"), "title": meta["title"],
              "api": "v2"}
    record_path.write_text(json.dumps(record, indent=2))
    if job:
        status = wait_for_job(key, job)
        record["publish"] = status
        record_path.write_text(json.dumps(record, indent=2))
        if status == "failed":
            record["failed"] = failed + 1
            record_path.write_text(json.dumps(record, indent=2))
            return 1
    print(f"  {'Sent' if at is None else 'Scheduled'} (Zernio post {post_id}). "
          + ("" if at is None else "To stop or move it, use Zernio's dashboard at least 20 minutes before then: Zernio uploads "
             "the video up to 15 minutes early, and after that it can only be stopped in YouTube Studio."), flush=True)
    return 0


def never_went_out(key: str, record: dict) -> bool:
    """Whether the post on record failed or was cancelled at Zernio after it was scheduled (the record only says that Zernio
    took it). One that Zernio no longer has stops the posting: deleted there, or only hidden, which can't be told apart."""
    if record.get("publish") == "succeeded" or not record.get("postId"):
        return False
    try:
        return _call("GET", f"/posts/{record['postId']}", key).get("status") in ("failed", "cancelled")
    except ZernioError as e:
        if e.status != 404:
            raise
        sys.exit(f"::error::Zernio no longer has this episode's post ({record['postId']}), as when it is deleted in its dashboard. If "
                 "the video is not on YouTube either (look in YouTube Studio, private ones too), delete zernio-post.json from "
                 "the episode's release and run this again.")


def already_there(key: str, external_id: str) -> dict | None:
    """The post Zernio already has under our own id for this episode, or None. (Failing to ask stops the posting: better
    no post than two.)"""
    return next((p for p in _pages("/posts", key, {"externalId": external_id})
                 if p.get("externalId") in (None, external_id)), None)


def create_post(key: str, body_for, idem: str):
    """POST /posts. Returns (post id, job id or None). A post due now answers 202 with a publish job.
    If Zernio refuses the captions field, posts once more without captions (and says so)."""
    try:
        try:
            status, headers, data = _call("POST", "/posts", key, json=body_for(True),
                                          headers={"Idempotency-Key": idem}, full=True)
        except ZernioError as e:
            if e.code != "idempotency_key_reused":
                raise
            # An earlier try today used this key with other upload links or another time. main has just asked: no post came
            # of it (or it was deleted since), so this is a new request. Asked once more in case it was still being saved.
            time.sleep(30)
            body = body_for(True)
            there = already_there(key, body["externalId"]) if body.get("externalId") else None
            if there:
                return there.get("id"), None
            idem = hashlib.sha256(f"{idem}|{json.dumps(body, sort_keys=True)}".encode()).hexdigest()[:32]
            status, headers, data = _call("POST", "/posts", key, json=body, headers={"Idempotency-Key": idem}, full=True)
    except ZernioError as e:
        if not (e.code in ("unknown_field", "invalid_field_value") and "subtitle" in (e.param + str(e)).lower()):
            raise
        print(f"::warning::Zernio refused the captions ({e}); posting without them. "
              "Upload captions.srt in YouTube Studio.", flush=True)
        status, headers, data = _call("POST", "/posts", key, json=body_for(False),
                                      headers={"Idempotency-Key": idem + "-nocaptions"}, full=True)
    loc = headers.get("Location") or ""
    if status == 202:
        job = loc.rsplit("/", 1)[-1] or data.get("id")
        post_id = data.get("postId") or (job[len("job_post_"):] if job.startswith("job_post_") else None)
        return post_id, job
    return data.get("id") or loc.rsplit("/", 1)[-1], None


def wait_for_job(key: str, job: str, minutes: float = 20) -> str:
    """Follow a v2 job until it ends (or stop waiting; the upload carries on at Zernio)."""
    end = time.time() + minutes * 60
    while True:
        j = _call("GET", f"/jobs/{job}", key)
        status = j.get("status")
        if status == "succeeded":
            print("  Published.", flush=True)
            return status
        if status == "failed":
            print(f"::error::Zernio could not publish: {json.dumps(j.get('errors'))[:800]}", flush=True)
            return status
        if time.time() > end:
            print(f"  Still {status} after {minutes:.0f} minutes; Zernio finishes it on its own "
                  "(check its dashboard).", flush=True)
            return status or "unknown"
        time.sleep(30)


if __name__ == "__main__":
    sys.exit(main())
