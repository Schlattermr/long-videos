"""Sound design: a whoosh on every whip pan, a paper slap when something lands, a stamp thud, a
pen scratch when handwriting appears, a pin for photos, an impact for chapter cards, typewriter
keys for timelines, a till for money, a pop when a note or label pops up, a camera flash on a
quick cut, a glitch when something is crossed out, a marker squeak for a highlight, and a riser
that builds into a chapter card or a stamp (it ends on the moment, so it starts before it).
All are synthesized (nothing to license) unless a recording is in assets/sfx/<effect>/ (whoosh,
slap, stamp, scratch, pin, impact, typewriter, cash, pop, flash, glitch, riser, marker), which
then replaces the synthesized sound; several files in one folder take turns. And the
chain that makes the free voice sound like a narrator (presence EQ, compression, de-essing).

The events come from segments.sound_events (every slap, stamp, scribble and whip, timed to
the frame), so the sounds land exactly on what you see.
"""
import wave
from pathlib import Path

import numpy as np

SR = 48000
# EQ out some mud, lift presence and air, tame the S's, then compress gently: closer, fuller, more even.
VOICE_CHAIN = ("highpass=f=70,equalizer=f=220:t=q:w=1:g=-2,equalizer=f=3400:t=q:w=1.3:g=3,"
               "equalizer=f=9000:t=q:w=1:g=1.5,deesser=i=0.35,"
               "acompressor=threshold=-20dB:ratio=3:attack=5:release=90:makeup=3")
LEVEL = {"whoosh": .22, "slap": .20, "stamp": .38, "scratch": .07,
         "pin": .20, "impact": .40, "typewriter": .12, "cash": .25,
         "pop": .16, "flash": .07, "glitch": .12, "riser": .14, "marker": .09}
ENDS_ON_EVENT = {"riser"}   # these finish at the event's time instead of starting there
# Effects that have no synthesized version play this one instead, until a recording is added.
FALLBACK = {"pin": "slap", "impact": "slap", "typewriter": "scratch", "cash": "slap"}
MAX_SECONDS = 2.5   # longer recordings are cut (with a short fade) so they don't run over the narration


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
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-t", str(MAX_SECONDS), "-ac", "1", "-ar", str(SR),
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


def _lowpass(x: np.ndarray, alpha) -> np.ndarray:
    """One-pole low-pass; alpha (0..1, per sample or constant) is how fast it follows."""
    a = np.broadcast_to(np.asarray(alpha, dtype=np.float64), x.shape)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc)
        y[i] = acc
    return y


def _effects(seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    out = {}
    n = int(.45 * SR); t = np.arange(n) / SR
    env = np.sin(np.pi * t / t[-1]) ** 2
    out["whoosh"] = _lowpass(rng.standard_normal(n), .02 + .25 * env) * env
    n = int(.14 * SR); t = np.arange(n) / SR
    out["slap"] = _lowpass(rng.standard_normal(n), .35) * np.exp(-t / .018) + .6 * np.sin(2 * np.pi * 120 * t) * np.exp(-t / .03)
    n = int(.32 * SR); t = np.arange(n) / SR
    out["stamp"] = np.sin(2 * np.pi * 62 * t) * np.exp(-t / .07) + .5 * rng.standard_normal(n) * np.exp(-t / .006)
    n = int(.55 * SR); t = np.arange(n) / SR
    hiss = np.diff(rng.standard_normal(n + 1))
    out["scratch"] = hiss * np.abs(np.sin(2 * np.pi * 7 * t)) * np.minimum(1, t / .03) * np.exp(-t / .5)
    n = int(.07 * SR); t = np.arange(n) / SR   # a pop: a quick falling blip with a click on the front
    f = 900 - 400 * t / t[-1]
    out["pop"] = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .02) + .4 * rng.standard_normal(n) * np.exp(-t / .002)
    n = int(.16 * SR); t = np.arange(n) / SR   # a flash: a bright burst of high noise, like a shutter
    out["flash"] = np.diff(rng.standard_normal(n + 1)) * np.exp(-t / .035) * np.minimum(1, t / .003)
    n = int(.3 * SR); t = np.arange(n) / SR   # a glitch: stuttering square tones and noise chunks
    g = np.zeros(n); k = 0
    while k < n:
        L = int(rng.uniform(.012, .04) * SR); seg = np.arange(min(L, n - k)) / SR
        g[k:k + len(seg)] = (np.sign(np.sin(2 * np.pi * rng.uniform(200, 1800) * seg)) if rng.random() < .6
                             else rng.standard_normal(len(seg))) * (0 if rng.random() < .2 else 1)
        k += L
    out["glitch"] = g * np.exp(-t / .2)
    n = int(1.6 * SR); t = np.arange(n) / SR   # a riser: noise opening up and a tone sweeping up, swelling to the end
    u = t / t[-1]
    out["riser"] = (_lowpass(rng.standard_normal(n), .01 + .3 * u ** 2) * .8 + .5 * np.sin(2 * np.pi * np.cumsum(180 + 900 * u ** 2) / SR)) * u ** 2.2 * np.minimum(1, (t[-1] - t) / .03 + .02)
    n = int(.35 * SR); t = np.arange(n) / SR   # a marker: a squeaky stroke across paper
    out["marker"] = _lowpass(np.diff(rng.standard_normal(n + 1)), .5) * np.sqrt(np.clip(np.sin(np.pi * t / t[-1]), 0, 1)) * (1 + .3 * np.sin(2 * np.pi * 2300 * t))
    for k, v in out.items():
        out[k] = v / (np.max(np.abs(v)) or 1) * LEVEL[k]
    return out


def sfx_track(events: list, seconds: float, out: Path) -> Path:
    """A stereo WAV of every effect at its time. Whooshes pan across, the rest sit near the centre."""
    fx, rec = _effects(), _recorded()
    used = {}
    n = int(seconds * SR) + SR
    L, R = np.zeros(n), np.zeros(n)
    rng = np.random.default_rng(3)
    for t, kind in events:
        if kind in rec:   # a recording, taking the folder's files in turn
            x = rec[kind][used.get(kind, 0) % len(rec[kind])]
            used[kind] = used.get(kind, 0) + 1
        else:
            x = fx.get(kind, fx.get(FALLBACK.get(kind, ""), None))
        if x is None:
            continue
        i = int(t * SR) - (len(x) if kind in ENDS_ON_EVENT else 0)
        if i < 0:
            x, i = x[-i:], 0
        if i >= n or not len(x):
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
