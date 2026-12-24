"""Assembling the episode: the timeline, the segments (segments.py), the narration, the
music, the captions.

  timeline.json   each beat's start and length (rounded to whole frames)
  segments/NN-kind.mp4   the rendered segments, joined without re-encoding
  build/narration.wav, build/mix.wav, build/video.mp4
  final/episode.mp4, final/captions.srt
"""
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


def _seconds(track: Path) -> float:
    """How many seconds of music a track has, without the silence at its ends; 0 when it can't be read."""
    start, end, _ = sound.track_span(track)
    return end - start


def _mood(name) -> str:
    """The music folder a script's mood names ("Tense" is tense), "" when there is none."""
    name = str(name or "").strip().lower()
    return name if name and (MUSIC / name).is_dir() else ""


def music_acts(ep: Episode) -> list:
    """[(start, end, mood)]: the chapters grouped into acts. A chapter's mood is its "music_mood"
    (a folder under assets/music), else the episode's, else documentary. Consecutive chapters of
    one mood share an act, so the music changes when the mood does, not at every chapter, unless the
    act would pass MUSIC_ACT_SECONDS. The cold open runs into chapter 1's act."""
    script = ep.load("script.json")
    default = _mood(script.get("music_mood")) or "documentary"
    timeline = ep.load("timeline.json")
    starts = {}
    for t in timeline:
        starts.setdefault(t["chapter"], t["start"])
    end = max(t["start"] + t["seconds"] for t in timeline)
    chapters = [(ci, ch) for ci, ch in enumerate(script["chapters"]) if ci in starts]   # (one with no beats takes no time)
    if len(chapters) > 1 and chapters[0][0] == 0:
        chapters.pop(0)   # the cold open runs into chapter 1's track
    spans = []
    for ci, ch in chapters:
        mood = _mood(ch.get("music_mood") or default) or "documentary"
        spans.append([starts[ci] if spans else 0.0, mood])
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
    in a row, and preferably one long enough to cover its act, and its fade into the next, so it
    doesn't loop; if none is, the longest. The script's "music_track" names the first act's track."""
    script = ep.load("script.json")
    rng = random.Random(ep.slug)
    pools, last, plan = {}, None, []
    for k, (a, b, mood) in enumerate(music_acts(ep)):
        folder = MUSIC / mood
        if not pools.get(folder):
            pools[folder] = sorted(folder.glob("*.mp3"))
            rng.shuffle(pools[folder])
        pool = pools[folder]
        others = [t for t in pool if t != last] or pool
        pick = next((t for t in others if _seconds(t) >= b - a + XFADE), None) or max(others, key=_seconds)
        wanted = script.get("music_track") if k == 0 else None
        if wanted:
            pick = next((t for t in folder.glob("*.mp3") if t.stem.lower() == str(wanted).lower()), pick)
        if pick in pool:
            pool.remove(pick)
        plan.append((a, b, pick))
        last = pick
    return plan


XFADE = 4.0   # seconds each act's track overlaps the next, fading across


def music_bed(ep: Episode, total: float) -> tuple:
    """One music file for the episode: each act's track from where its music starts (looped if the act
    is longer), at the same loudness as the others (sound.track_span), fading out over XFADE into the next (the
    last one is faded by the mix). Returns (path, credit lines)."""
    plan = music_plan(ep)
    inputs, chains, labels = [], [], []
    for k, (a, b, track) in enumerate(plan):
        dur = min(total, b + (XFADE if k < len(plan) - 1 else 0)) - a
        start, end, gain = sound.track_span(track)
        fade_in = "afade=t=in:d=%.2f," % XFADE if k else ""
        fade_out = f"afade=t=out:st={max(dur - XFADE, 0):.3f}:d={XFADE}," if k < len(plan) - 1 else ""
        loop = f"aloop=loop=-1:size={int((end - start) * 48000)}," if 0 < end - start < dur else ""
        inputs += ["-i", track]
        chains.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,atrim={start:.3f}:{end:.3f},asetpts=N/SR/TB,"
                      f"afade=t=out:st={max(end - start - .3, 0):.3f}:d=0.3,{loop}atrim=0:{dur:.3f},asetpts=N/SR/TB,volume={gain}dB,"
                      f"{fade_in}{fade_out}adelay={int(a * 1000)}:all=1[m{k}]")
        labels.append(f"[m{k}]")
    out = ep.path("build", "music.wav")
    graph = ";".join(chains) + ";" + "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0,atrim=0:{total:.3f}"
    ff(*inputs, "-filter_complex", graph, "-ar", 48000, "-ac", 2, "-c:a", "pcm_f32le", out)   # float: several tracks peak above full scale, and 16 bits would clip them
    credits = []
    for _, _, track in plan:
        c = track.with_suffix(".txt")
        line = c.read_text().strip() if c.exists() else f"Music: {track.stem}"
        if line not in credits:
            credits.append(line)
    return out, credits


def mix(ep: Episode, voice: Path, total: float) -> tuple:
    """The narration through the voice chain (sound.VOICE_CHAIN), the sound effects, and music
    under it all (a track per act, music_bed), evened out (sound.MUSIC_LEVEL), ducked a little whenever the narrator speaks and faded at both ends;
    the whole mix normalised to YouTube's loudness (-14 LUFS)."""
    bed, credits = music_bed(ep, total)
    gone = cinema.covered(ep)   # a 3D shot replaced the picture there: its stamps and slaps go too
    # the 3D shots are silent: what pops in during them gets its effects, landed on the music's beat where one is near
    popped = cinema.sound_events(ep)
    events = segments._thin(segments.sound_events(ep, gone) + popped)   # (the two kept apart from each other too)
    popped = [e for e in events if any(a <= e[0] < b for a, b in gone)]
    events = [e for e in events if e not in popped] + sound.snap_to_beats(popped, music_plan(ep))
    sfx = sound.sfx_track(events, total, ep.path("build", "sfx.wav"), variety.sfx_palette(ep.slug))
    # The script's music cues: "drop" cuts the music out under a beat, "swell" lifts it (0.3 s ramps).
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    spans = []   # [cue, start, end]: neighbouring beats with the same cue are one (the music came back for 0.6 s between two drops)
    for t in ep.load("timeline.json"):
        cue = (beats[t["id"]].get("edit") or {}).get("music")
        if cue in ("drop", "swell"):
            end = t["start"] + t["seconds"]
            if spans and spans[-1][0] == cue and abs(spans[-1][2] - t["start"]) < .01:
                spans[-1][2] = end
            else:
                spans.append([cue, t["start"], end])
    cues = [f"(1+({0.04 if cue == 'drop' else 1.9}-1)*min(max((t-{a:.2f})/0.3,0),1)*min(max(({b:.2f}-t)/0.3,0),1))"
            for cue, a, b in spans]
    music_cues = f",volume='{'*'.join(cues)}':eval=frame" if cues else ""
    out = ep.path("build", "mix.wav")
    _, colour, lo, hi, db = variety.room_tone(ep.slug)
    ff("-i", voice, "-i", bed, "-i", sfx, "-f", "lavfi", "-i", f"anoisesrc=c={colour}:r=48000:a=0.5:d={total + 1}", "-filter_complex",
       f"[1:a]aresample=48000,highpass=f=45,equalizer=f=2200:t=q:w=0.7:g={MUSIC_CARVE_DB},{sound.MUSIC_LEVEL},volume={MUSIC_VOLUME}{music_cues},afade=t=in:d=2,afade=t=out:st={max(total - 4, 0)}:d=4,atrim=0:{total}[m];"
       f"[0:a]aresample=48000,{sound.VOICE_CHAIN},asplit=2[v][key];"
       f"[m][key]sidechaincompress=threshold=0.02:ratio=2:attack=80:release=600[duck];"
       f"[2:a]atrim=0:{total}[fx];"
       f"[3:a]highpass=f={lo},lowpass=f={hi},volume={db}dB[room];"
       f"[v][duck][fx][room]amix=inputs=4:duration=first:normalize=0,loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11",
       "-ar", 48000, "-ac", 2, out)
    return out, "\n".join(credits)


# ---------------------------------------------------------------- captions

def _ts(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


# a full stop that doesn't end the sentence: a title or an initial, or a short form with the sentence going on after it
_NOT_END = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|Mt|Ft|Jr|Sr|Prof|Gen|Sen|Rep|Gov|Lt|Col|Capt|Sgt|Rev|vs|[A-Z])\.$")
_SHORT_FORM = re.compile(r"\b(?:Inc|Co|Corp|Ltd|Bros|No|[ap]\.m)\.$")
_NUMBER_WORDS = set("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                    "eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion "
                    "trillion point percent dollars dollar cents".split())


def _in_number(words: list, k: int) -> bool:
    """Whether a cut before words[k] would split a figure ("$4.5 | billion", "forty one | point three", "hundred | and ten",
    "a | hundred") or a name ("Little | Rock")."""
    def num(w):
        return bool(re.search(r"\d", w)) or any(p in _NUMBER_WORDS for p in re.findall(r"[a-z]+", w.lower())[:1])
    a, b = words[k - 1], words[k]
    if re.search(r"[,.;:!?]$", a):
        return False
    if a[:1].isupper() and b[:1].isupper() or (a.lower() == "a" and re.match(r"(?:hundred|thousand|million|billion|trillion|half|quarter)\b", b)):
        return True
    return (num(a) and num(b)) or (a == "and" and num(b) and num(words[k - 2])) \
        or (b == "and" and num(a) and k + 1 < len(words) and num(words[k + 1]))


def _chunks(text: str) -> list:
    """A beat's narration as subtitle lines: sentences, long ones split every 12 words (sooner, not to split a figure or a name)."""
    sents = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        if sents and (_NOT_END.search(sents[-1]) or (_SHORT_FORM.search(sents[-1]) and re.match(r"[a-z\d]", s))):
            sents[-1] += " " + s
        else:
            sents.append(s)
    chunks = []
    for sent in sents:
        words = sent.split()
        while len(words) > 14:   # keep subtitle lines short
            cut = next((k for k in range(12, 5, -1) if not _in_number(words, k)), 12)
            chunks.append(" ".join(words[:cut]))
            words = words[cut:]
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
        starts, least = [], min(0.3, t["spoken"] / len(chunks))   # in order, each at least 0.3 s on screen (a line too short for that shares its time)
        for k, (w, e) in enumerate(zip(timed, even)):
            s = max(w if w is not None else e, starts[-1] + least if starts else 0.0)
            starts.append(min(s, t["spoken"] - least * (len(chunks) - k)))
        ends = starts[1:] + [t["spoken"]]
        for c, a, b in zip(chunks, starts, ends):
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
