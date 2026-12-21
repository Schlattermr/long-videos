"""Assembling the episode: the timeline, the segments (segments.py), the narration, the
music, the captions.

  timeline.json   each beat's start and length (rounded to whole frames)
  segments/NN-kind.mp4   the rendered segments, joined without re-encoding
  build/narration.wav, build/mix.wav, build/video.mp4
  final/episode.mp4, final/captions.srt
"""
import functools
import random
import re
import subprocess
from pathlib import Path

from . import cinema, segments, shots, sound, variety
from .config import CHAPTER_GAP, CHAPTER_HOLD, FPS, MUSIC, MUSIC_ACT_SECONDS, MUSIC_CARVE_DB, MUSIC_VOLUME, TARGET_LUFS
from .episode import Episode, beat_id, num


def ff(*args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-1500:]}")


def is_chapter_card(beat: dict) -> bool:
    return any(it.get("type") == "chapter" for it in (beat.get("shot") or {}).get("items", []))


def plan(ep: Episode) -> list:
    """Each beat lasts exactly as long as its narration (the pauses between sentences are inside
    the audio: one take per chapter); silent beats (chapter cards, the title) hold."""
    timing = ep.load("audio/timing.json")
    out, t = [], 0.0
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
        kind = segments.seg_kind(beat.get("shot"))
        spoken = timing.get(bid, {}).get("seconds", 0.0)
        dur = spoken if spoken else max(num(beat.get("hold")) or 2.0, shots.INTRO_SECONDS)
        dur += min(2.0, max(0.0, num((beat.get("edit") or {}).get("pause"))))   # a pause to let a line land
        if is_chapter_card(beat):
            dur = max(dur, CHAPTER_HOLD) + CHAPTER_GAP
        frames = max(1, round(dur * FPS))
        out.append({"id": bid, "chapter": ci, "start": round(t, 3), "seconds": frames / FPS, "frames": frames,
                    "kind": kind, "spoken": spoken})
        t += frames / FPS
    ep.save("timeline.json", out)
    return out


def narration(ep: Episode, timeline: list) -> Path:
    """Each beat's voice padded with silence to exactly its clip's length, joined."""
    parts = []
    for t in timeline:
        seg = ep.path("build", "seg", t["id"] + ".wav")
        wav = ep.dir / "audio" / (t["id"] + ".wav")
        if t["spoken"] and wav.exists():
            ff("-i", wav, "-af", f"apad=whole_dur={t['seconds']},atrim=0:{t['seconds']}", "-ar", 48000, "-ac", 1, seg)
        else:
            ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", t["seconds"], seg)
        parts.append(seg)
    lst = ep.path("build", "narration.txt")
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    out = ep.path("build", "narration.wav")
    ff("-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", out)
    return out


@functools.lru_cache(maxsize=None)
def _seconds(track: Path) -> float:
    """A track's length in seconds (ffprobe), 0 when it can't be read."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(track)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def music_acts(ep: Episode) -> list:
    """[(start, end, mood)]: the chapters grouped into acts. A chapter's mood is its "music_mood"
    (a folder under assets/music), else the episode's, else documentary. Consecutive chapters of
    one mood share an act, so the music changes when the mood does, not at every chapter, unless the
    act would pass MUSIC_ACT_SECONDS. The cold open runs into chapter 1's act."""
    script = ep.load("script.json")
    default = script.get("music_mood", "documentary")
    timeline = ep.load("timeline.json")
    starts = {}
    for t in timeline:
        starts.setdefault(t["chapter"], t["start"])
    end = max(t["start"] + t["seconds"] for t in timeline)
    chapters = script["chapters"]
    spans = []
    for ci, ch in enumerate(chapters):
        if ci == 0 and len(chapters) > 1:
            continue   # the cold open runs into chapter 1's track
        mood = ch.get("music_mood") or default
        spans.append([0.0 if ci == 1 else starts.get(ci, 0.0), mood if (MUSIC / mood).exists() else "documentary"])
    for k, sp in enumerate(spans):
        sp.insert(1, spans[k + 1][0] if k + 1 < len(spans) else end)
    acts = []
    for a, b, mood in spans:
        if acts and acts[-1][2] == mood and b - acts[-1][0] <= MUSIC_ACT_SECONDS:
            acts[-1][1] = b
        else:
            acts.append([a, b, mood])
    return [tuple(x) for x in acts]


def music_plan(ep: Episode) -> list:
    """[(start, end, track)]: a track for each act (music_acts), so 14 minutes don't sit on one
    loop. Tracks are drawn without repeats (a mood that runs out starts over), never the same twice
    in a row, and preferably one long enough to cover its act so it doesn't loop; if none is, the
    longest. The script's "music_track" names the first act's track."""
    script = ep.load("script.json")
    default = script.get("music_mood", "documentary")
    rng = random.Random(ep.slug)
    pools, last, plan = {}, None, []
    for k, (a, b, mood) in enumerate(music_acts(ep)):
        folder = MUSIC / mood
        if not pools.get(folder):
            pools[folder] = sorted(folder.glob("*.mp3"))
            rng.shuffle(pools[folder])
        pool = pools[folder]
        others = [t for t in pool if t != last] or pool
        pick = next((t for t in others if _seconds(t) >= b - a), None) or max(others, key=_seconds)
        wanted = script.get("music_track") if k == 0 else None
        if wanted:
            pick = next((t for t in folder.glob("*.mp3") if t.stem.lower() == str(wanted).lower()), pick)
        if pick in pool:
            pool.remove(pick)
        plan.append((a, b, pick))
        last = pick
    return plan or [(0.0, 0.0, sorted((MUSIC / default).glob("*.mp3"))[0])]


XFADE = 4.0   # seconds each act's track overlaps the next, fading across


def music_bed(ep: Episode, total: float) -> tuple:
    """One music file for the episode: each act's track from its start (looped if the act
    is longer), fading out over XFADE into the next. Returns (path, credit lines)."""
    plan = music_plan(ep)
    inputs, chains, labels = [], [], []
    for k, (a, b, track) in enumerate(plan):
        dur = min(total, b + (XFADE if k < len(plan) - 1 else 0)) - a
        fade_in = "afade=t=in:d=%.2f," % XFADE if k else ""
        inputs += ["-stream_loop", -1, "-i", track]
        chains.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},asetpts=N/SR/TB,"
                      f"{fade_in}afade=t=out:st={max(dur - XFADE, 0):.3f}:d={XFADE},adelay={int(a * 1000)}:all=1[m{k}]")
        labels.append(f"[m{k}]")
    out = ep.path("build", "music.wav")
    graph = ";".join(chains) + ";" + "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0,atrim=0:{total:.3f}"
    ff(*inputs, "-filter_complex", graph, "-ar", 48000, "-ac", 2, out)
    credits = []
    for _, _, track in plan:
        c = track.with_suffix(".txt")
        line = c.read_text().strip() if c.exists() else f"Music: {track.stem}"
        if line not in credits:
            credits.append(line)
    return out, credits


def mix(ep: Episode, voice: Path, total: float) -> tuple:
    """The narration through the voice chain (sound.VOICE_CHAIN), the sound effects, and music
    under it all (a track per act, music_bed), ducked whenever the narrator speaks and faded at both ends;
    the whole mix normalised to YouTube's loudness (-14 LUFS)."""
    bed, credits = music_bed(ep, total)
    gone = cinema.covered(ep)   # a 3D shot replaced the picture there: its stamps and slaps go too
    events = [e for e in segments.sound_events(ep) if not any(a <= e[0] < b for a, b in gone)]
    # the 3D shots are silent: what pops in during them gets its effects, landed on the music's beat where one is near
    events += sound.snap_to_beats(cinema.sound_events(ep), music_plan(ep))
    sfx = sound.sfx_track(events, total, ep.path("build", "sfx.wav"), variety.sfx_palette(ep.slug))
    # The script's music cues: "drop" cuts the music out under a beat, "swell" lifts it (0.3 s ramps).
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    cues = []
    for t in ep.load("timeline.json"):
        cue = (beats[t["id"]].get("edit") or {}).get("music")
        if cue in ("drop", "swell"):
            cues.append(f"(1+({0.04 if cue == 'drop' else 1.9}-1)*min(max((t-{t['start']:.2f})/0.3,0),1)"
                        f"*min(max(({t['start'] + t['seconds']:.2f}-t)/0.3,0),1))")
    music_cues = f",volume='{'*'.join(cues)}':eval=frame" if cues else ""
    out = ep.path("build", "mix.wav")
    _, colour, lo, hi, db = variety.room_tone(ep.slug)
    ff("-i", voice, "-i", bed, "-i", sfx, "-f", "lavfi", "-i", f"anoisesrc=c={colour}:r=48000:a=0.5:d={total + 1}", "-filter_complex",
       f"[1:a]aresample=48000,highpass=f=45,equalizer=f=2200:t=q:w=0.7:g={MUSIC_CARVE_DB},volume={MUSIC_VOLUME}{music_cues},afade=t=in:d=2,afade=t=out:st={max(total - 4, 0)}:d=4,atrim=0:{total}[m];"
       f"[0:a]aresample=48000,{sound.VOICE_CHAIN},asplit=2[v][key];"
       f"[m][key]sidechaincompress=threshold=0.02:ratio=6:attack=80:release=600[duck];"
       f"[2:a]atrim=0:{total}[fx];"
       f"[3:a]highpass=f={lo},lowpass=f={hi},volume={db}dB[room];"
       f"[v][duck][fx][room]amix=inputs=4:duration=first:normalize=0,loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11",
       "-ar", 48000, "-ac", 2, out)
    return out, "\n".join(credits)


# ---------------------------------------------------------------- captions

def _ts(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _chunks(text: str) -> list:
    """A beat's narration as subtitle lines: sentences, long ones split every 12 words."""
    chunks = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        words = sent.split()
        while len(words) > 14:   # keep subtitle lines short
            chunks.append(" ".join(words[:12]))
            words = words[12:]
        if words:
            chunks.append(" ".join(words))
    return chunks


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _chunk_starts(chunks: list, words: list) -> list:
    """Where each subtitle line starts, in seconds from the beat's start, from the voice
    service's word times ([word, seconds]): each line's first word lined up with the spoken
    words. None for a line that couldn't be placed."""
    import difflib
    script, first = [], []
    for c in chunks:
        first.append(len(script))
        script += [_norm(w) for w in c.split() if _norm(w)]
    spoken = [_norm(str(w[0])) for w in words]
    at = {}
    for a, b, n in difflib.SequenceMatcher(None, script, spoken, autojunk=False).get_matching_blocks():
        for k in range(n):
            at[a + k] = float(words[b + k][1])
    out = []
    for i, f in enumerate(first):
        stop = first[i + 1] if i + 1 < len(first) else len(script)
        # the line's first matched word; a few unmatched words before it shift it back a little
        hit = next(((j, at[j]) for j in range(f, stop) if j in at), None)
        out.append(None if hit is None else max(0.0, hit[1] - 0.35 * (hit[0] - f)))
    return out


def captions(ep: Episode, timeline: list) -> Path:
    """An SRT for YouTube (uploaded as subtitles, not burned in): each beat's sentences. Each line
    appears when its first word is spoken (the voice service's word times, saved with the
    narration) and stays until the next line; without word times, lines share the beat's spoken
    time in proportion to their length."""
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    timing = ep.load("audio/timing.json") if ep.has("audio/timing.json") else {}
    lines, n = [], 0
    for t in timeline:
        text = beats[t["id"]].get("say", "").strip()
        if not text or not t["spoken"]:
            continue
        chunks = _chunks(text)
        total = sum(len(c) for c in chunks) or 1
        even, acc = [], 0.0
        for c in chunks:
            even.append(acc)
            acc += t["spoken"] * len(c) / total
        words = (timing.get(t["id"]) or {}).get("words") or []
        timed = _chunk_starts(chunks, words) if words else [None] * len(chunks)
        starts = []
        for k, (w, e) in enumerate(zip(timed, even)):
            s = w if w is not None else e
            starts.append(max(s, starts[-1] + 0.3) if starts else s)   # in order, each at least 0.3 s on screen
        ends = starts[1:] + [t["spoken"]]
        for c, a, b in zip(chunks, starts, ends):
            a, b = min(a, t["spoken"] - 0.3), min(max(b, a + 0.3), t["spoken"])
            n += 1
            lines.append(f"{n}\n{_ts(t['start'] + a)} --> {_ts(t['start'] + b)}\n{c}\n")
    out = ep.path("final", "captions.srt")
    out.write_text("\n".join(lines))
    return out


# ---------------------------------------------------------------- the episode

def _picture(ep: Episode) -> list:
    """The segment files (only the changed ones are rendered again) with the 3D shots over their beats. Before the mix:
    a shot that won't splice is dropped here (cinema.DROPPED), and the mix must then keep its beats' own effects."""
    return cinema.splice(ep, segments.render_all(ep))


def _join(ep: Episode, audio: Path, parts: list) -> Path:
    """The segments joined and put with the mix."""
    lst = ep.path("build", "segments.txt")
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    video = ep.path("build", "video.mp4")
    ff("-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", video)
    final = ep.path("final", "episode.mp4")
    from . import device
    try:
        if device.apply(ep, video, audio, final, segments.ENC) and _sound_ok(final):   # the episode's signature element
            return final
    except Exception as e:   # a corner element is never worth losing the episode
        print(f"  device overlay skipped ({str(e)[:200]})", flush=True)
    ff("-i", video, "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
       "-movflags", "+faststart", "-shortest", final)
    if not _sound_ok(final):
        raise RuntimeError(f"{final} has no sound track as long as its picture: refusing to ship it")
    return final


def _sound_ok(final: Path) -> bool:
    """The finished file has a sound track that runs (within a second) as long as its picture."""
    def dur(sel):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries", "stream=duration",
                            "-of", "default=nw=1:nk=1", str(final)], capture_output=True, text=True).stdout.split()
        try:
            return float(r[0].strip(","))
        except (IndexError, ValueError):   # no such stream, or N/A
            return 0.0
    v, a = dur("v:0"), dur("a:0")
    if not (a > 0 and abs(a - v) < 1):
        print(f"  {final.name}: sound {a:.1f}s against picture {v:.1f}s", flush=True)
    return a > 0 and abs(a - v) < 1


def rejoin(ep: Episode) -> Path:
    """After shots were repaired: the picture again (only the changed segments are rendered) and the
    sound effects mixed again to match it. The narration and the timing don't change, so nothing is voiced."""
    timeline = ep.load("timeline.json")
    total = sum(t["seconds"] for t in timeline)
    parts = _picture(ep)
    audio, _ = mix(ep, ep.path("build", "narration.wav"), total)
    return _join(ep, audio, parts)


def check_narration(ep: Episode, timeline: list, voice: Path) -> None:
    """Stop before the episode is joined and released if the narration has holes: every beat that has words must have
    its voice in the finished narration track, at the right place. (A narration that cut out for the rest of every
    chapter once got as far as the finished video.) Silence while a beat is spoken for more than a fifth of the
    beats, or in any three in a row, is an error."""
    import wave

    import numpy as np
    with wave.open(str(voice)) as f:
        sr = f.getframerate()
        x = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    spoken, quiet, run, worst = 0, [], 0, 0
    for t in timeline:
        if not t["spoken"]:
            continue
        seg = x[int(t["start"] * sr):int((t["start"] + min(t["spoken"], t["seconds"])) * sr)]
        hop = sr // 10
        n = len(seg) // hop
        share = float((np.sqrt((seg[:n * hop].reshape(n, hop) ** 2).mean(axis=1)) > 10 ** (-45 / 20)).mean()) if n else 0.0
        spoken += 1
        if share < 0.2 and t["spoken"] > 1.0:
            quiet.append(t["id"])
            run += 1
            worst = max(worst, run)
        else:
            run = 0
    if spoken and (len(quiet) > spoken / 5 or worst >= 3):
        raise RuntimeError(f"the narration is silent under {len(quiet)} of {spoken} spoken beats ({', '.join(quiet[:6])}...): "
                           "not joining it. Fix the voice cut (audio/*.wav) and run the finish again.")
    if quiet:
        print(f"  narration check: {len(quiet)} of {spoken} spoken beats are quiet: {', '.join(quiet[:6])}", flush=True)


def assemble(ep: Episode) -> dict:
    timeline = ep.load("timeline.json")
    total = sum(t["seconds"] for t in timeline)
    voice = narration(ep, timeline)
    check_narration(ep, timeline, voice)
    parts = _picture(ep)
    audio, music_credit = mix(ep, voice, total)
    final = _join(ep, audio, parts)
    captions(ep, timeline)
    return {"file": str(final), "seconds": round(total, 2), "music_credit": music_credit}
