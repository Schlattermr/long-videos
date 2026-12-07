"""Narration, one audio file per beat.

Voicing each beat on its own means every beat's length is known exactly, so the picture is
cut to the voice with no alignment step, and a failed or re-written beat is re-voiced alone.

Providers: edge (Microsoft's free read-aloud voices) and azure (the same voices through
Microsoft's official service; AZURE_SPEECH_KEY + AZURE_SPEECH_REGION, 0.5M characters a
month free). Each is the other's fallback, so a run doesn't die on one outage.
"""
import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

import requests

from .config import BEAT_GAP, MAX_PAUSE, RATE, TTS_PROVIDER, VOICE
from .episode import Episode, beat_id


def duration(path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def _edge(text: str, out: Path, voice: str, rate: str):
    import edge_tts

    async def go():
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
        await edge_tts.Communicate(text, voice, rate=rate, proxy=proxy).save(str(out))
    asyncio.run(go())


def _azure(text: str, out: Path, voice: str, rate: str):
    key, region = os.getenv("AZURE_SPEECH_KEY"), os.getenv("AZURE_SPEECH_REGION")
    if not key or not region:
        raise RuntimeError("AZURE_SPEECH_KEY / AZURE_SPEECH_REGION not set")
    lang = "-".join(voice.split("-")[:2])
    ssml = (f'<speak version="1.0" xml:lang="{lang}"><voice name="{voice}">'
            f'<prosody rate="{rate}">{escape(text)}</prosody></voice></speak>')
    r = requests.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml.encode(),
                      headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                               "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3"}, timeout=60)
    r.raise_for_status()
    out.write_bytes(r.content)


PROVIDERS = {"edge": _edge, "azure": _azure}


def speak(text: str, out: Path, provider: str = TTS_PROVIDER, voice: str = VOICE, rate: str = RATE) -> Path:
    order = [provider] + [p for p in PROVIDERS if p != provider]
    errors = []
    for name in order:
        if name == "azure" and not os.getenv("AZURE_SPEECH_KEY"):
            continue
        for attempt in range(4):
            try:
                tmp = out.with_suffix(".tmp.mp3")
                PROVIDERS[name](text, tmp, voice, rate)
                if tmp.stat().st_size < 1000:
                    raise RuntimeError("empty audio")
                # Trim the silence the services add at both ends; the pipeline adds its own gaps.
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-af",
                                "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                                "silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                                "-ar", "48000", "-ac", "1", str(out)], check=True)
                tmp.unlink(missing_ok=True)
                return out
            except Exception as e:
                errors.append(f"{name}: {e}")
                time.sleep(3 * (attempt + 1) ** 2)
    raise RuntimeError("; ".join(errors[-4:]))


def _edge_words(text: str, out: Path, voice: str, rate: str) -> list:
    """One take with Edge, returning each spoken word's start in seconds: [(word, start)]."""
    import edge_tts

    words = []

    async def go():
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
        c = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary", proxy=proxy)
        with open(out, "wb") as f:
            async for ch in c.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    words.append((ch["text"], ch["offset"] / 1e7))
    asyncio.run(go())
    return words


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _beat_starts(beat_texts: list, words: list) -> list:
    """Where each beat's first word is spoken: the script's words aligned to the service's."""
    import difflib

    script, owner = [], []
    for i, t in enumerate(beat_texts):
        for w in t.split():
            if _norm(w):
                script.append(_norm(w))
                owner.append(i)
    spoken = [_norm(w) for w, _ in words]
    pos = {}
    for a, b, n in difflib.SequenceMatcher(None, script, spoken, autojunk=False).get_matching_blocks():
        for k in range(n):
            if owner[a + k] not in pos or pos[owner[a + k]] > b + k:
                pos[owner[a + k]] = b + k
    starts, last = [], 0.0
    for i in range(len(beat_texts)):
        st = words[pos[i]][1] if i in pos else last
        starts.append(max(st, last))
        last = starts[-1]
    starts[0] = 0.0
    return starts


def tighten(take: Path, words: list, max_pause: float = MAX_PAUSE) -> tuple:
    """Shorten every silence in a take longer than max_pause to max_pause (half kept at each end, so
    no breath or tail is clipped) and move the word times to match. Returns (wav, words)."""
    import wave

    import numpy as np

    wav = take.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(take), "-ar", "48000", "-ac", "1", str(wav)], check=True)
    with wave.open(str(wav)) as f:
        sr, x = f.getframerate(), np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    hop = sr // 100   # 10 ms
    n = len(x) // hop
    if n < 10:
        return wav, words
    rms = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(axis=1)) / 32768
    quiet = rms < 10 ** (-42 / 20)
    keep, cuts, k = [], [], 0   # cuts: (time where a cut starts, seconds removed)
    while k < n:
        if not quiet[k]:
            k += 1
            continue
        j = k
        while j < n and quiet[j]:
            j += 1
        a, b = k * hop / sr, j * hop / sr
        if b - a > max_pause and k > 0 and j < n:
            cuts.append((a + max_pause / 2, (b - a) - max_pause))
        k = j
    if not cuts:
        return wav, words
    out, pos = [], 0
    for at, gone in cuts:
        s0 = int(at * sr)
        out.append(x[pos:s0])
        pos = s0 + int(gone * sr)
    out.append(x[pos:])
    y = np.concatenate(out)
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr); f.writeframes(y.tobytes())
    def moved(t):
        return t - sum(g if t >= at + g else max(0.0, t - at) for at, g in cuts if t > at)
    return wav, [(w, round(moved(t), 3)) for w, t in words]


def voice_chapter(texts: list, wavs: list, voice: str, folder: Path, name: str = "take") -> list:
    """The chapter's beats spoken in one take (natural pacing between sentences), cut at the
    start of each beat's first word into one file per beat. Returns each beat's length and its
    words with their times from the start of the beat (so pictures can land on a word)."""
    take = folder / f"{name}.mp3"   # one file per chapter, so chapters can be voiced at the same time
    words = []
    for attempt in range(4):
        try:
            words = _edge_words(" ".join(texts), take, voice, RATE)
            if take.stat().st_size > 1000 and words:
                break
        except Exception as e:
            print(f"  chapter take failed ({str(e)[:120]}); retrying", flush=True)
        time.sleep(3 * (attempt + 1) ** 2)
    if not words:
        raise RuntimeError("no chapter take")
    mp3 = take
    take, words = tighten(mp3, words)   # Edge's long gaps between sentences, cut down
    mp3.unlink(missing_ok=True)
    total = duration(take)
    starts = _beat_starts(texts, words) + [total]
    beat_words = [[(w, round(t - starts[i] + (0.06 if i else 0), 3)) for w, t in words if starts[i] <= t + 1e-6 < starts[i + 1]]
                  for i in range(len(wavs))]
    lead = 0.06  # cut just before the word so its attack isn't clipped
    out = []
    for i, wav in enumerate(wavs):
        a = max(0.0, starts[i] - (lead if i else 0)), max(0.0, starts[i + 1] - lead) if i + 1 < len(wavs) else total
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(take), "-ss", f"{a[0]:.3f}", "-to", f"{a[1]:.3f}",
                        "-ar", "48000", "-ac", "1", str(wav)], check=True)
        out.append((round(duration(wav), 3), beat_words[i]))
    take.unlink(missing_ok=True)
    return out


def voice_episode(ep: Episode, workers: int = 2) -> dict:
    """audio/<beat>.wav for every beat, and audio/timing.json: each beat's spoken length.

    Edge (the default): each chapter in one take, cut per beat at the word boundaries, so the
    narration flows like one read with no stitched-in pauses. Azure: one file per beat."""
    timing_path = "audio/timing.json"
    timing = ep.load(timing_path) if ep.has(timing_path) else {}
    script = ep.load("script.json")
    voice = script.get("voice") or VOICE
    tag = f"{voice} {RATE} take pause{MAX_PAUSE}"
    chapters = {}
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
        text = beat.get("say", "").strip()
        if not text:
            timing[bid] = {"seconds": 0.0, "text": ""}
        else:
            chapters.setdefault(ci, []).append((bid, text))
    if TTS_PROVIDER == "edge":
        def take(job):
            ci, items, key = job
            print(f"Voicing chapter {ci} ({len(items)} beats) in one take with {voice} at {RATE}", flush=True)
            try:
                secs = voice_chapter([t for _, t in items], [ep.path("audio", b + ".wav") for b, _ in items], voice,
                                     ep.dir / "audio", name=f"take-{ci:02d}")
                return ci, items, key, secs
            except Exception as e:
                print(f"  chapter {ci}: one-take voicing failed ({str(e)[:160]}); voicing it beat by beat", flush=True)
                return ci, items, key, None
        jobs = []
        for ci, items in chapters.items():
            key = hashlib.sha1(json.dumps([tag, items]).encode()).hexdigest()[:12]
            if not all(timing.get(b, {}).get("take") == key and ep.path("audio", b + ".wav").exists() for b, _ in items):
                jobs.append((ci, items, key))
        # Chapters are independent takes: CHAPTER_WORKERS at once (the same audio, a few minutes sooner).
        with ThreadPoolExecutor(max_workers=max(1, int(os.getenv("CHAPTER_WORKERS", "3")))) as pool:
            for ci, items, key, secs in pool.map(take, jobs):
                if secs:
                    for (b, t), (sec, ws) in zip(items, secs):
                        timing[b] = {"seconds": sec, "text": t, "voice": tag, "take": key, "words": ws}
                    ep.save(timing_path, timing)
    todo = [(b, t, ep.path("audio", b + ".wav")) for items in chapters.values() for b, t in items
            if not (timing.get(b, {}).get("text") == t and timing[b].get("voice") in (tag, f"{voice} {RATE}")
                    and ep.path("audio", b + ".wav").exists())]

    def one(job):
        bid, text, wav = job
        speak(text, wav, voice=voice)
        return bid, {"seconds": round(duration(wav), 3) + BEAT_GAP, "text": text, "voice": f"{voice} {RATE}"}

    if todo:
        print(f"Voicing {len(todo)} beats one by one with {voice}", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for bid, info in pool.map(one, todo):
            timing[bid] = info
            ep.save(timing_path, timing)
    ep.save(timing_path, timing)
    return timing
