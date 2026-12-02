"""Assembling the episode: the timeline, the segments (segments.py), the narration, the
music, the captions.

  timeline.json   each beat's start and length (rounded to whole frames)
  segments/NN-kind.mp4   the rendered segments, joined without re-encoding
  build/narration.wav, build/mix.wav, build/video.mp4
  final/episode.mp4, final/captions.srt
"""
import json
import random
import re
import subprocess
from pathlib import Path

from . import segments, sound
from .config import CHAPTER_GAP, FPS, MUSIC, MUSIC_VOLUME, TARGET_LUFS
from .episode import Episode, beat_id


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
        kind = (beat.get("shot") or {}).get("kind", "board")
        spoken = timing.get(bid, {}).get("seconds", 0.0)
        dur = spoken if spoken else max(float(beat.get("hold") or 0), 2.0)
        dur += min(2.0, float((beat.get("edit") or {}).get("pause") or 0))   # a pause to let a line land
        if is_chapter_card(beat):
            dur += CHAPTER_GAP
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


def pick_music(ep: Episode) -> Path:
    script = ep.load("script.json")
    mood = script.get("music_mood", "documentary")
    folder = MUSIC / (mood if (MUSIC / mood).exists() else "documentary")
    tracks = sorted(folder.glob("*.mp3"))
    wanted = script.get("music_track")
    for t in tracks:
        if wanted and t.stem.lower() == str(wanted).lower():
            return t
    return random.Random(ep.slug).choice(tracks)


def mix(ep: Episode, voice: Path, total: float) -> tuple:
    """The narration through the voice chain (sound.VOICE_CHAIN), the sound effects, and music
    under it all, looped to length, ducked whenever the narrator speaks and faded at both ends;
    the whole mix normalised to YouTube's loudness (-14 LUFS)."""
    track = pick_music(ep)
    sfx = sound.sfx_track(segments.sound_events(ep), total, ep.path("build", "sfx.wav"))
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
    ff("-i", voice, "-stream_loop", -1, "-i", track, "-i", sfx, "-filter_complex",
       f"[1:a]aresample=48000,volume={MUSIC_VOLUME}{music_cues},afade=t=in:d=2,afade=t=out:st={max(total - 4, 0)}:d=4,atrim=0:{total}[m];"
       f"[0:a]aresample=48000,{sound.VOICE_CHAIN},asplit=2[v][key];"
       f"[m][key]sidechaincompress=threshold=0.02:ratio=6:attack=80:release=600[duck];"
       f"[2:a]atrim=0:{total}[fx];"
       f"[v][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11",
       "-ar", 48000, "-ac", 2, out)
    credit = track.with_suffix(".txt")
    return out, (credit.read_text().strip() if credit.exists() else f"Music: {track.stem}")


# ---------------------------------------------------------------- captions

def _ts(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def captions(ep: Episode, timeline: list) -> Path:
    """An SRT for YouTube (uploaded as subtitles, not burned in): each beat's sentences, timed
    in proportion to their length within the beat's spoken time."""
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    lines, n = [], 0
    for t in timeline:
        text = beats[t["id"]].get("say", "").strip()
        if not text or not t["spoken"]:
            continue
        chunks = []
        for sent in re.split(r"(?<=[.!?])\s+", text):
            words = sent.split()
            while len(words) > 14:   # keep subtitle lines short
                chunks.append(" ".join(words[:12]))
                words = words[12:]
            if words:
                chunks.append(" ".join(words))
        total = sum(len(c) for c in chunks) or 1
        at = t["start"]
        for c in chunks:
            d = t["spoken"] * len(c) / total
            n += 1
            lines.append(f"{n}\n{_ts(at)} --> {_ts(at + d)}\n{c}\n")
            at += d
    out = ep.path("final", "captions.srt")
    out.write_text("\n".join(lines))
    return out


# ---------------------------------------------------------------- the episode

def assemble(ep: Episode) -> dict:
    timeline = ep.load("timeline.json")
    parts = segments.render_all(ep)
    lst = ep.path("build", "segments.txt")
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    video = ep.path("build", "video.mp4")
    ff("-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", video)
    total = sum(t["seconds"] for t in timeline)
    voice = narration(ep, timeline)
    audio, music_credit = mix(ep, voice, total)
    final = ep.path("final", "episode.mp4")
    ff("-i", video, "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
       "-movflags", "+faststart", "-shortest", final)
    captions(ep, timeline)
    return {"file": str(final), "seconds": round(total, 2), "music_credit": music_credit}
