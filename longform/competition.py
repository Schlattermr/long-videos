"""What we're up against for this episode, from YouTube (needs YOUTUBE_API_KEY; skipped without it).

After the topic is picked, for the strong videos that already tell this story (topic.json's
coverage, reviewed by write.review_coverage):
  - their titles, length, chapters and tags (to tell it differently and borrow the right tags),
  - their top comments, which Claude reads for what viewers say was missing, wrong or wanted
    (the research and script cover it: the angle the existing videos left open),
  - their thumbnails, which Claude looks at to choose a thumbnail colour and layout that stand out.
And for the whole niche: recent breakout videos (far more views than their channel has
subscribers), so the scriptwriter sees which titles are working now.

Saved as competition.json. About 3 units for comments plus ~102 per breakout search.
"""
import collections
import urllib.request

from . import coverage, llm
from .config import BREAKOUT_SEARCHES, USER_AGENT
from .episode import Episode

MAX_VIDEOS = 3          # competitors read in full
COMMENTS_PER_VIDEO = 20
MAX_BREAKOUTS = 12


def _download(url: str, path) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            path.write_bytes(r.read())
        return path.stat().st_size > 1000
    except Exception as e:
        print(f"  thumbnail download failed ({str(e)[:80]})", flush=True)
        return False


def _insights(topic: dict, rivals: list) -> dict:
    """What viewers of the existing videos say is missing, wrong or wanted."""
    text = "\n\n".join(f"Video: {r['title']} ({r['views']:,} views)\n" +
                       "\n".join(f"- ({likes} likes) {c}" for c, likes in r["comments"]) for r in rivals if r["comments"])
    if not text:
        return {}
    try:
        ans = _ask_insights(topic, text)
        return ans if isinstance(ans, dict) else {}
    except Exception as e:
        print(f"  comment insights skipped ({str(e)[:120]})", flush=True)
        return {}


def _ask_insights(topic: dict, text: str) -> dict:
    return llm.ask_json(
        "You read YouTube comments to find what a new documentary on the same story should do better.",
        f"Our episode: {topic.get('topic')}\n{topic.get('angle', '')}\n\nTop comments on the existing videos:\n{text}\n\n"
        "Ignore jokes, praise for the creator and off-topic chatter. Reply with JSON: "
        '{"missing":["what viewers say was left out or want to know, specific"],'
        '"wrong":["what viewers say was wrong or misleading"],'
        '"loved":["what viewers praised about how it was told"],'
        '"angle":"one sentence: the angle these videos left open"}', light=True)


def _thumb_advice(ep: Episode, rivals: list, breakouts: list) -> dict:
    """Claude looks at the competitors' (and breakouts') thumbnails and says how ours can stand out."""
    folder = ep.path("competition")
    folder.mkdir(parents=True, exist_ok=True)
    blocks = []
    for i, v in enumerate(rivals + breakouts[:3]):
        f = folder / f"thumb-{v['id']}.jpg"
        if v.get("thumb") and (f.exists() or _download(v["thumb"], f)):
            kind = "competitor on our topic" if i < len(rivals) else "recent breakout in our niche"
            blocks += [{"type": "text", "text": f"Thumbnail {len(blocks) // 2 + 1} ({kind}): {v['title']} - {v['views']:,} views"},
                       llm.image_block(f)]
    if not blocks:
        return {}
    blocks.append({"type": "text", "text": (
        "Our thumbnail is one bold picture (usually a glossy generated image, sometimes a real photo) with the "
        "subject on one side, and on the other side one big number and up to 3 huge words, mostly in yellow. Looking at these, how should ours stand out next to the competitors in search results, while "
        "keeping what makes the breakouts clickable? Reply with JSON: "
        '{"competitors_look":"their colours, faces, text, layout","stand_out":"what ours should do differently",'
        '"color":"#hex accent colour for the number, unlike the competitors\'","side":"left|right (where our text '
        'goes; pick the side the competitors don\'t use)","text_tip":"what the words should say or avoid"}')})
    try:
        ans = llm.ask_json("You are a YouTube thumbnail designer for documentaries.", blocks, light=True)
        return ans if isinstance(ans, dict) else {}
    except Exception as e:   # advice is a bonus: never stop the episode for it
        print(f"  thumbnail advice skipped ({str(e)[:120]})", flush=True)
        return {}


def gather(ep: Episode) -> dict:
    if ep.has("competition.json"):
        return ep.load("competition.json")
    if not coverage.available():
        return {}
    llm.STAGE["name"] = "competition"
    topic = ep.load("topic.json")
    best = (topic.get("coverage") or {}).get("best", [])[:MAX_VIDEOS]
    rivals = []
    for b in best:
        rivals.append({k: b.get(k) for k in ("id", "title", "channel", "views", "subs", "date", "seconds", "chapters",
                                             "tags", "thumb", "url")}
                      | {"comments": coverage.comments(b["id"], COMMENTS_PER_VIDEO) if b.get("id") else []})
    try:
        outs = coverage.breakouts(BREAKOUT_SEARCHES)[:MAX_BREAKOUTS]
    except Exception as e:
        print(f"  breakout search failed: {e}", flush=True)
        outs = []
    tag_count = collections.Counter(t.lower() for r in rivals for t in (r.get("tags") or []))
    out = {
        "rivals": rivals,
        "insights": _insights(topic, rivals) if llm.available() else {},
        "tags": [t for t, _ in tag_count.most_common(25)],
        "breakouts": [{k: b[k] for k in ("id", "title", "channel", "views", "subs", "ratio", "date", "seconds", "thumb", "url")}
                      for b in outs],
    }
    out["thumbnail"] = _thumb_advice(ep, rivals, out["breakouts"]) if llm.available() else {}
    ep.save("competition.json", out)
    print(f"  competition: {len(rivals)} rivals, {sum(len(r['comments']) for r in rivals)} comments, "
          f"{len(out['breakouts'])} breakouts", flush=True)
    return out


def brief(ep: Episode, for_research: bool = False) -> str:
    """The competition, as text for the research or script prompt ('' when there is none)."""
    c = ep.load("competition.json") if ep.has("competition.json") else {}
    if not c:
        return ""
    ins = c.get("insights") or {}
    for k in ("missing", "wrong", "loved"):   # as Claude wrote them: a null, or one string, is possible
        v = ins.get(k) or []
        ins[k] = [str(x) for x in (v if isinstance(v, list) else [v]) if x]
    if for_research:
        asks = ins.get("missing", []) + ins.get("wrong", [])
        return ("Viewers of the existing videos on this story said these were missing or wrong; find sourced facts "
                "that answer them:\n" + "\n".join(f"- {a}" for a in asks) + "\n") if asks else ""
    lines = []
    if c.get("rivals"):
        lines.append("The videos that already tell this story (our episode must not feel like a copy):")
        for r in c["rivals"]:
            ch = "; ".join(t for _, t in (r.get("chapters") or [])[:10])
            lines.append(f"- \"{r['title']}\" ({r['channel']}, {r['views']:,} views, {round((r.get('seconds') or 0) / 60)} min)"
                         + (f" chapters: {ch}" if ch else ""))
        lines.append("Give ours a clearly different angle, title wording and chapter structure.")
    if ins:
        for k, label in (("missing", "Viewers said these were missing (cover them)"),
                         ("wrong", "Viewers said these were wrong (get them right, from the fact sheet)"),
                         ("loved", "Viewers loved")):
            if ins.get(k):
                lines.append(f"{label}: " + "; ".join(ins[k]))
        if ins.get("angle"):
            lines.append(f"The angle they left open: {ins['angle']}")
    if c.get("breakouts"):
        lines.append("Recent breakouts in our niche (small channels, big views): title FORMATS that are proven to work "
                     "right now. Steal the format (the sentence frame, e.g. 'How I Accidentally ___', 'The ___ That "
                     "___', 'Why ___ Is Secretly ___') and fill it with our story; never copy their words or topic:")
        lines += [f"- \"{b['title']}\" ({b['views']:,} views, channel {b['subs']:,} subs)" for b in c["breakouts"][:10]]
    if c.get("tags"):
        lines.append("Tags the existing videos use (pick the relevant ones for ours, plus our own): " + ", ".join(c["tags"]))
    th = c.get("thumbnail") or {}
    if th.get("stand_out"):
        lines.append(f"Thumbnail: the competitors look like this: {th.get('competitors_look', '')}. Ours should: "
                     f"{th['stand_out']} {th.get('text_tip', '')}")
    return "\n".join(lines) + "\n"
