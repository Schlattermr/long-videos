"""python -m longform make [--topic "..."] [--slug ...]   the whole episode, resuming where it stopped
python -m longform render <slug>                          voice, photos, segments, assembly and package only
                                                          (for a script written or edited by hand)
python -m longform plan [--topic ...] --slug S             the first night: topic to outline and packaging
python -m longform prepare [--topic ...] --slug S --shards N   everything up to the render, and shards.json
                                                               (picks up after plan when its files are there)
python -m longform render-shard <slug> <k>                     render one machine's share of the segments, then
                                                               look at them and repair broken shots there
python -m longform finish <slug>                               the machines' repairs merged in; join, mix, package
python -m longform takes <slug>                                whether the saved voice takes cover the episode: whole or part
python -m longform stage <slug> <stage>                   one stage: topic competition research script humanize factcheck shots sums
                                                          voice voicecheck media plan segments assemble
"""
import argparse
import json
import sys
import time
from datetime import date

from . import channel_stats, cinema, competition, fingerprint, humanize, looks, shots, visual_check, voice_check, media, package, render, scenes, sums, voice, write
from .config import STATE
from .episode import Episode, slugify


def record(ep: Episode, meta: dict):
    p = STATE / "episodes.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    done = json.loads(p.read_text()) if p.exists() else []
    topic = ep.load("topic.json")["topic"] if ep.has("topic.json") else meta["title"]
    script = ep.load("script.json")
    look_name = looks.look_for(ep.slug, script)["name"]
    fp = fingerprint.of(script)   # measured on the finished script, with the look it really got
    fp["choices"]["look"] = look_name
    dev = script.get("device") if isinstance(script.get("device"), dict) else {}
    # a redo of an episode (a reuse run: a new slug, the same story) replaces it, as do copies left by earlier redos:
    # each copy took a slot of the last few episodes, so the looks and formats rotated past one episode, not two
    done = [d for d in done if d["slug"] != ep.slug and d.get("title") != meta["title"]]
    seen = set()
    done = [d for d in reversed(done) if not (d.get("title") in seen or seen.add(d.get("title")))][::-1]
    done = done + [
        {"slug": ep.slug, "topic": topic, "title": meta["title"], "date": date.today().isoformat(),
         "seconds": meta["seconds"], "look": look_name, "structure": script.get("structure", ""),
         "format": script.get("format", ""), "delivery": script.get("delivery", ""), "hook_type": script.get("hook_type", ""),
         "intro_type": script.get("intro_type", ""), "ending_type": script.get("ending_type", ""),
         "device": dev.get("kind", ""), "media": script.get("media") or [], "fingerprint": fp}]
    p.write_text(json.dumps(done, indent=1, ensure_ascii=False))
    cinema.remember(ep)   # the 3D shots it used, so later episodes design different ones
    # The narration with its times, kept privately (STATE is committed to the private repository),
    # so the channel's retention can be read against what was being said (channel_stats.brief).
    from .episode import beat_id
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    lines = [{"start": t["start"], "seconds": t["seconds"], "chapter": t["chapter"], "say": beats[t["id"]].get("say", "")}
             for t in ep.load("timeline.json") if beats.get(t["id"], {}).get("say")]
    (STATE / "scripts").mkdir(parents=True, exist_ok=True)
    (STATE / "scripts" / f"{ep.slug}.json").write_text(json.dumps(
        {"title": meta["title"], "title_format": ep.load("script.json").get("title_format", ""),
         "hook": ep.load("script.json").get("hook", ""), "lines": lines}, indent=1, ensure_ascii=False))


def takes(ep: Episode) -> str:
    """"whole" when every chapter that is spoken has its saved voice take, "part" when some were never voiced. Stops when a
    saved ElevenLabs take doesn't fit the script and voice settings now: that chapter would be voiced, and paid for, again."""
    chapters, state = {}, "whole"
    for ci, _, b in ep.beats():
        if b.get("say", "").strip():
            chapters.setdefault(ci, []).append(b["say"].strip())
    for ci, texts in chapters.items():
        args = (ep.dir / "audio", f"take-{ci:02d}", texts)
        if not (ep.dir / "audio" / f"take-{ci:02d}.raw.mp3").exists():
            state = "part"
        elif voice.TTS_PROVIDER == "elevenlabs" and not (voice.kept_take(*args, voice=voice.ELEVENLABS_VOICE_ID)
                                                          or voice._untimed(*args, voice=voice.ELEVENLABS_VOICE_ID)):
            sys.exit(f"chapter {ci}'s saved take was made with another voice, model or setting, or for other words: put the "
                     "ELEVENLABS_ settings back as they were when it was voiced, and run this again")
    return state


def save_usage(ep: Episode):
    """Append this run's Claude usage to the episode's usage.json, with a total per stage."""
    from . import llm
    if not llm.USAGE:
        return
    old = ep.load("usage.json")["calls"] if ep.has("usage.json") else []
    calls = old + llm.USAGE
    llm.USAGE.clear()
    total = {}
    for c in calls:
        t = total.setdefault(c["stage"] or "other", {"calls": 0, "input": 0, "cached": 0, "output": 0, "web_searches": 0})
        for k in ("input", "cached", "output", "web_searches"):
            t[k] += c.get(k) or 0
        t["calls"] += 1
    ep.save("usage.json", {"by_stage": total, "calls": calls})
    print("Claude usage:", json.dumps(total), flush=True)


def produce(ep: Episode) -> dict:
    t0 = time.time()
    theme = scenes.pick_theme(ep.slug, ep.load("script.json").get("theme_name", ""))
    steps = [("shot check", lambda: shots.lint(ep)), ("sums check", lambda: sums.check(ep)), ("voice", lambda: voice.voice_episode(ep)), ("narration check", lambda: voice_check.check(ep)),
             ("photos", lambda: media.gather(ep)),
             ("timeline", lambda: render.plan(ep))]
    for name, fn in steps:
        s = time.time()
        print(f"== {name}", flush=True)
        fn()
        print(f"   {name} took {time.time() - s:.0f}s", flush=True)
    print("== segments and assembly", flush=True)
    built = render.assemble(ep)
    meta = package.package(ep, theme, built)
    visual_check.check(ep)
    record(ep, meta)
    print(f"Done in {time.time() - t0:.0f}s: {meta['video']} ({meta['seconds'] / 60:.1f} min)", flush=True)
    return meta


def refresh_stats():
    """The channel's own results (through Zernio), once a run."""
    try:
        if channel_stats.available():
            n = len(channel_stats.refresh().get("videos", []))
            print(f"Channel analytics: {n} videos", flush=True)
    except Exception as e:
        print(f"Channel analytics skipped ({str(e)[:160]})", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="longform")
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--topic", default="")
    mk.add_argument("--slug", default="")
    mk.add_argument("--theme", default="")
    rd = sub.add_parser("render")
    rd.add_argument("slug")
    pl = sub.add_parser("plan")   # the first night: topic, competition, research, outline, packaging
    pl.add_argument("--topic", default="")
    pl.add_argument("--slug", required=True)
    pl.add_argument("--theme", default="")
    pr = sub.add_parser("prepare")
    pr.add_argument("--topic", default="")
    pr.add_argument("--slug", required=True)
    pr.add_argument("--theme", default="")
    pr.add_argument("--shards", type=int, default=6)
    rs = sub.add_parser("render-shard")
    rs.add_argument("slug")
    rs.add_argument("k", type=int)
    fi = sub.add_parser("finish")
    fi.add_argument("slug")
    tk = sub.add_parser("takes")
    tk.add_argument("slug")
    st = sub.add_parser("stage")
    st.add_argument("slug")
    st.add_argument("stage")
    a = ap.parse_args(argv)
    if a.cmd == "takes":
        print(takes(Episode(a.slug)))
        return
    if a.cmd != "render-shard":   # (the render machines use Claude when they have it, for the visual check)
        from . import llm
        llm.require()

    if a.cmd == "make":
        refresh_stats()
        slug = a.slug or slugify(f"{date.today().isoformat()}-{a.topic or 'auto'}")
        ep = Episode(slug)
        print(f"Episode folder: {ep.dir}", flush=True)
        write.pick_topic(ep, a.topic)
        competition.gather(ep)
        write.research(ep)
        write.script(ep, a.theme)
        humanize.humanize(ep)
        write.factcheck(ep)
        save_usage(ep)
        produce(ep)
        save_usage(ep)
    elif a.cmd == "render":
        ep = Episode(a.slug)
        produce(ep)
        save_usage(ep)
    elif a.cmd == "plan":
        refresh_stats()
        ep = Episode(a.slug)
        write.pick_topic(ep, a.topic)
        competition.gather(ep)
        write.research(ep)
        sc = write.script(ep, a.theme, outline_only=True)
        save_usage(ep)
        topic = ep.load("topic.json")
        th = sc.get("thumbnail", {})
        ep.path("plan.md").write_text("\n".join([
            f"# {sc.get('title', '')}", "", f"**Topic:** {topic.get('topic', '')}", f"**Angle:** {topic.get('angle', '')}",
            f"**Structure:** {sc.get('structure', '')}", f"**Hook:** {sc.get('hook', '')}",
            f"**Thumbnail:** {th.get('number', '')} {th.get('text', '')}", "", "## Chapters", ""]
            + [f"{i}. **{c.get('title', '')}**: {c.get('summary', '')}" for i, c in enumerate(sc.get("chapters", []))]
            + ["", "## Other titles", ""] + [f"- {t}" for t in sc.get("title_options", [])]) + "\n")
        print(f"Planned: {sc.get('title')}", flush=True)
    elif a.cmd == "prepare":
        refresh_stats()
        from . import segments
        ep = Episode(a.slug)
        write.pick_topic(ep, a.topic)
        competition.gather(ep)
        write.research(ep)
        write.script(ep, a.theme)
        humanize.humanize(ep)
        write.factcheck(ep)
        shots.lint(ep)
        sums.check(ep)
        voice.voice_episode(ep)
        voice_check.check(ep)
        media.gather(ep)
        render.plan(ep)
        if cinema.enabled():   # the 3D shots, built later by the "blender" jobs (longform/cinema.py); never stops the episode
            try:
                cinema.plan(ep)
                cinema.references(ep)
            except Exception as e:
                print(f"Cinema shots skipped: {str(e)[:300]}", flush=True)
        save_usage(ep)
        groups = segments.shards(ep, a.shards)
        ep.save("shards.json", groups)
        print(f"{len(groups)} shards: {groups}", flush=True)
    elif a.cmd == "render-shard":
        from . import segments
        cinema.ASSUME_PLANNED = True   # the planned 3D shots' beats are left empty; the finish redoes any that don't arrive
        ep = Episode(a.slug)
        groups = ep.load("shards.json")
        if a.k < len(groups):
            t0 = time.time()
            segments.render_all(ep, only=set(groups[a.k]))
            print(f"   rendering took {time.time() - t0:.0f}s", flush=True)
            t0 = time.time()
            visual_check.check_shard(ep, a.k, groups[a.k])
            print(f"   visual check and repairs took {time.time() - t0:.0f}s", flush=True)
    elif a.cmd == "finish":
        ep = Episode(a.slug)
        theme = scenes.pick_theme(ep.slug, ep.load("script.json").get("theme_name", ""))
        merged = visual_check.merge(ep)   # before the join: the segments the machines re-rendered then match
        built = render.assemble(ep)
        meta = package.package(ep, theme, built)
        if merged is None:   # no machine checked its segments: look at the joined video here
            visual_check.check(ep)
        record(ep, meta)
        save_usage(ep)   # the thumbnail ranking's and the visual check's calls, for the release notes
        print(f"Done: {meta['video']} ({meta['seconds'] / 60:.1f} min)", flush=True)
    else:
        ep = Episode(a.slug)
        fn = {"topic": lambda: write.pick_topic(ep), "competition": lambda: competition.gather(ep),
              "research": lambda: write.research(ep),
              "script": lambda: write.script(ep), "humanize": lambda: humanize.humanize(ep),
              "factcheck": lambda: write.factcheck(ep),
              "voice": lambda: voice.voice_episode(ep), "voicecheck": lambda: voice_check.check(ep),
              "media": lambda: media.gather(ep), "shots": lambda: shots.lint(ep), "sums": lambda: sums.check(ep),
              "plan": lambda: render.plan(ep), "segments": lambda: __import__("longform.segments").segments.render_all(ep),
              "assemble": lambda: render.assemble(ep)}.get(a.stage)
        if not fn:
            sys.exit(f"unknown stage {a.stage}")
        fn()


if __name__ == "__main__":
    main()
