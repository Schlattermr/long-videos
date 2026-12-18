"""Sound design, from recordings only (assets/sfx/<effect>/, several files per folder take turns
so a sound doesn't repeat): a whoosh on a whip pan, a paper slap when something lands, a stamp
thud, a pen scratch when handwriting appears, a pin for photos, an impact for chapter cards,
typewriter keys for timelines, a till for money, a click when a note or label pops up, and a
camera flash when a photo flashes onto the board. An effect with no recordings plays nothing.
And the chain that makes the free voice sound like a narrator (presence EQ, compression, de-essing).

The events come from segments.sound_events (timed to the frame, and thinned out so the effects
stay occasional accents), so the sounds land exactly on what you see.
"""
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
    """{effect: [samples, ...]} from assets/sfx/<effect>/*.wav|mp3|ogg|flac, peak-normalised to
    the effect's level. Several files in one folder are used in turn, so a sound doesn't repeat."""
    import subprocess
    from .config import SFX_DIR
    out = {}
    if not SFX_DIR.exists():
        return out
    for folder in sorted(p for p in SFX_DIR.iterdir() if p.is_dir()):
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
            out[folder.name] = clips
    return out


_BEATS: dict = {}


def beat_times(track: Path) -> tuple:
    """(beat times in seconds into the track, track length) from librosa's beat tracker. The track is decoded with
    ffmpeg (no other decoder needed). ((), 0.0) when librosa is missing or the track can't be read."""
    import subprocess
    key = str(track)
    if key in _BEATS:
        return _BEATS[key]
    out: tuple = ((), 0.0)
    try:
        import librosa
        sr = 22050
        # the whole track (up to 15 min): its length is the loop period, so a cut-short decode put beats where there are none
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", key, "-t", "900", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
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
