"""Sound design, from recordings only (config.SFX_DIRS: assets/sfx/<effect>/ and the private repository's
sfx/<effect>/; several files per folder take turns so a sound doesn't repeat): a whoosh on a whip pan, a paper slap when something lands, a stamp
thud, a pen scratch when handwriting appears, a pin for photos, an impact for chapter cards,
typewriter keys for timelines, a till for money, a click when a note or label pops up, and a
camera flash when a photo flashes onto the board. An effect with no recordings plays nothing.
And the chain that makes the free voice sound like a narrator (presence EQ, compression, de-essing).

The events come from segments.sound_events (timed to the frame, and thinned out so the effects
stay occasional accents), so the sounds land exactly on what you see.
"""
import functools
import re
import wave
from pathlib import Path

import numpy as np

SR = 48000
# EQ out some mud, lift presence and air, tame the S's, then compress gently: closer, fuller, more even.
VOICE_CHAIN = ("highpass=f=70,equalizer=f=220:t=q:w=1:g=-2,equalizer=f=3400:t=q:w=1.3:g=3,"
               "equalizer=f=9000:t=q:w=1:g=1.5,deesser=i=0.35,"
               "acompressor=threshold=-20dB:ratio=3:attack=5:release=90:makeup=3")
LEVEL = {"whoosh": .18, "slap": .20, "stamp": .38, "scratch": .07, "pin": .20, "impact": .40,
         "typewriter": .12, "cash": .25, "click": .13, "flash": .10}
MAX_SECONDS = 2.5   # longer recordings are cut (with a short fade) so they don't run over the narration
MAX_FOR = {"flash": 0.45}   # a camera flash is a click and a short tail: its long ring-out sat on top of the narrator's words


def _recorded() -> dict:
    """{effect: [samples, ...]} from <effect>/*.wav|mp3|ogg|flac in config.SFX_DIRS, peak-normalised to
    the effect's level. Several files in one folder are used in turn, so a sound doesn't repeat."""
    import subprocess
    from .config import SFX_DIRS
    out = {}
    for folder in sorted(p for d in SFX_DIRS if d.is_dir() for p in d.iterdir() if p.is_dir()):
        clips = []
        for f in sorted(folder.iterdir()):
            if f.suffix.lower() not in (".wav", ".mp3", ".ogg", ".flac"):
                continue
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-t", str(MAX_FOR.get(folder.name, MAX_SECONDS)), "-ac", "1", "-ar", str(SR),
                                "-f", "f32le", "-"], capture_output=True)
            x = np.frombuffer(r.stdout, dtype="<f4").astype(np.float64)
            if r.returncode or len(x) < SR // 50:
                print(f"  sound effect {f.name} skipped (unreadable)", flush=True)
                continue
            on = int(np.argmax(np.abs(x) > .25 * np.max(np.abs(x))))   # start at the sound, not the silence before it
            x = x[max(0, on - int(.005 * SR)):]
            fade = min(len(x), int(.02 * SR))
            x[-fade:] *= np.linspace(1, 0, fade)
            clips.append(x / (np.max(np.abs(x)) or 1) * LEVEL.get(folder.name, .25))
        if clips:
            out[folder.name] = out.get(folder.name, []) + clips
    missing = sorted(set(LEVEL) - set(out))
    if missing:
        print(f"::warning::No recordings for these sound effects, so they stay silent: {', '.join(missing)} (most are kept in "
              "the private repository's sfx/ folder)", flush=True)
    return out


OPENING, QUIET_OPENING_DB = 100, 10   # a track starts at its first 5 s (100 steps of 50 ms) within 10 dB of its own level
# The music evened out before it goes under the voice: within a track the loud passages are 14 dB over the quiet ones, so no
# one volume did for both (at the one that kept the loudest off the words, the rest could not be heard: 36 dB under the voice).
MUSIC_LEVEL = "dynaudnorm=f=500:g=15:p=0.5:m=6:r=0.1,acompressor=threshold=-24dB:ratio=3:attack=50:release=1000"
MUSIC_LUFS = -20.0   # every track is brought to this loudness before MUSIC_VOLUME (it is the library's median)


@functools.lru_cache(maxsize=None)
def track_span(track: Path) -> tuple:
    """(start, end, gain in dB) of a music track: where the music itself starts and ends in the file (seconds), and what
    brings it to MUSIC_LUFS. Tracks open with up to 2.6 s of silence and end with up to 20 s of it, heard as a hole
    at the episode's opening, at a change of track and at every loop; and they were mastered 22 LU apart, so at one
    MUSIC_VOLUME some were loud and some could not be heard at all. One opens with 107 s of soft piano before the part it
    was chosen for: a 66 s "epic" act played only that, unheard. (0, 0, 0) when it can't be read."""
    import subprocess
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(track), "-vn", "-af", "ebur128", "-ac", "1", "-ar", "8000",
                        "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, dtype="<f4").astype(np.float64)
    hop = 400   # 50 ms
    n = len(x) // hop
    if r.returncode or not n or not np.any(x):
        return 0.0, 0.0, 0.0
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    level = np.sqrt((x ** 2).mean())
    heard = np.flatnonzero(rms > level * 10 ** (-30 / 20))   # within 30 dB of the track's own level
    first = int(heard[0])
    if n > OPENING:   # a long quiet opening is skipped: under a narrator it is silence
        over = np.convolve(rms ** 2, np.ones(OPENING) / OPENING, "valid")
        first = max(first, int(np.flatnonzero(over >= level ** 2 * 10 ** (-QUIET_OPENING_DB / 10))[0]))
    loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr.decode(errors="replace"))
    gain = MUSIC_LUFS - float(loud[-1]) if loud and float(loud[-1]) > -60 else 0.0
    return max(0.0, (first - 1) * .05), min(len(x) / 8000, (int(heard[-1]) + 2) * .05), round(gain, 2)


_BEATS: dict = {}


def beat_times(track: Path) -> tuple:
    """(beat times in seconds into the music, its length) from librosa's beat tracker, both over the part of the track
    that plays (track_span). The track is decoded with ffmpeg (no other decoder needed). ((), 0.0) when librosa is missing or the track can't be read."""
    import subprocess
    key = str(track)
    if key in _BEATS:
        return _BEATS[key]
    out: tuple = ((), 0.0)
    try:
        import librosa
        sr = 22050
        a, b, _ = track_span(track)
        # all of it (up to 15 min): its length is the loop period, so a cut-short decode put beats where there are none
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", key, "-ss", f"{a:.3f}", "-t", f"{min(900.0, b - a):.3f}", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                           capture_output=True, timeout=120)
        y = np.frombuffer(r.stdout, dtype="<f4")
        if not r.returncode and len(y) > sr * 5:
            _, frames = librosa.beat.beat_track(y=y, sr=sr)
            out = (tuple(float(t) for t in librosa.frames_to_time(frames, sr=sr)), len(y) / sr)
    except Exception as e:   # no librosa, no ffmpeg, a bad file: the effects keep their own times
        print(f"  beats of {Path(track).name} not found ({type(e).__name__}: {str(e)[:100]})", flush=True)
    _BEATS[key] = out
    return out


def snap_to_beats(events: list, plan: list, window: float = .12) -> list:
    """Each (seconds, effect) moved onto the nearest beat of the music playing then, when one is within `window`
    seconds (a slap or click that lands on the beat sounds intended; a miss by a tenth of a second sounds sloppy).
    `plan` is render.music_plan: [(start, end, track)] per act. The music loops, so its beats repeat every track
    length. Events with no beat near, or no librosa, keep their times."""
    out = []
    for t, kind in events:
        act = next((p for p in plan if p[0] <= t < p[1]), plan[-1] if plan else None)
        if act is None or not act[2]:
            out.append((t, kind))
            continue
        beats, length = beat_times(act[2])
        if not beats or length <= 0:
            out.append((t, kind))
            continue
        local = t - act[0]
        base = (local // length) * length
        near = min((base + b + k * length for b in beats for k in (-1, 0, 1)), key=lambda x: abs(x - local))
        out.append((act[0] + near if abs(near - local) <= window and near >= 0 else t, kind))
    return sorted(out)


def sfx_track(events: list, seconds: float, out: Path, palette: dict = None) -> Path:
    """A stereo WAV of every effect at its time. Whooshes pan across, the rest sit near the centre."""
    rec = _recorded()
    palette = palette or {}
    used = {k: palette.get("offset", 0) for k in rec}   # each folder starts on this episode's file
    gain = palette.get("gain") or {}
    n = int(seconds * SR) + SR
    L, R = np.zeros(n), np.zeros(n)
    rng = np.random.default_rng(3)
    for t, kind in events:
        if kind not in rec:   # no recording for this effect: silence
            continue
        x = rec[kind][used.get(kind, 0) % len(rec[kind])] * gain.get(kind, 1.0)   # the folder's files in turn
        used[kind] = used.get(kind, 0) + 1
        i = max(0, int(t * SR))
        if i >= n:
            continue
        x = x[: n - i]
        if kind == "whoosh":
            pan = np.linspace(-.8, .8, len(x)) * (1 if rng.random() < .5 else -1)
        else:
            pan = np.full(len(x), rng.uniform(-.25, .25))
        L[i:i + len(x)] += x * np.sqrt((1 - pan) / 2)
        R[i:i + len(x)] += x * np.sqrt((1 + pan) / 2)
    pcm = (np.clip(np.stack([L, R], axis=1), -1, 1) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out
