"""Narration, one audio file per beat.

Voicing each beat on its own means every beat's length is known exactly, so the picture is
cut to the voice with no alignment step, and a failed or re-written beat is re-voiced alone.

Two providers (TTS_PROVIDER):

edge (the default) is Microsoft's free read-aloud voices: no key needed.

elevenlabs (ELEVENLABS_API_KEY + ELEVENLABS_VOICE_ID) is the realistic voice. It is paid by the character (eleven_v4
measured 0.35 to 0.40 credits each; see ELEVENLABS_CREDITS_PER_CHAR), so it is used
sparingly: each chapter is one request, a beat that is already voiced is never voiced again, the
characters left are checked before an episode starts, and there is no fallback to another voice
(a different voice halfway through an episode is worse than stopping). It returns when each word
is spoken, so pictures still land on words exactly as with Edge.
"""
import asyncio
import base64
import bisect
import hashlib
import json
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from . import delivery, variety
from .config import (BEAT_GAP, DELIVERY_TAGS, ELEVENLABS_MODEL, ELEVENLABS_SPEED, ELEVENLABS_STABILITY, ELEVENLABS_VOICE_ID,
                     MAX_PAUSE, NARRATION_TEMPO, RATE, TTS_PROVIDER, VOICE)
from .episode import Episode, beat_id


def duration(path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def _edge(text: str, out: Path, voice: str, rate: str, pitch: str = "+0Hz"):
    import edge_tts

    async def go():
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
        await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, proxy=proxy).save(str(out))
    asyncio.run(go())


class TTSFatal(RuntimeError):
    """A failure that trying again can't fix (a bad key, no characters left, text too long for the
    model). The run stops at once: no retries to spend, and no other voice stepped in."""


class MaybeMade(RuntimeError):
    """ElevenLabs kept answering with a server error: the audio was most likely never made, but a later run looks first."""


class LostReply(TTSFatal):
    """ElevenLabs probably made (and billed) the audio, but its answer never arrived and it isn't in the account's
    history yet. Sending the words again could pay for them twice, so the run stops."""


ELEVEN_API = os.getenv("ELEVENLABS_API_URL") or "https://api.elevenlabs.io"
ELEVEN_MAX_TEXT = {"eleven_v4": 100000, "eleven_v3": 5000, "eleven_multilingual_v2": 10000}   # characters a request
_used = {"characters": 0}   # sent to ElevenLabs by this run (what the plan bills)
_used_lock = threading.Lock()


def _alignment_words(alignment: dict) -> list:
    """ElevenLabs' per-character times as [(word, start_seconds)]: one entry for each run of non-space
    characters, as the script's own words split, so the beats line up word for word."""
    words, cur, t0, depth = [], [], 0.0, 0
    for ch, start in zip(alignment.get("characters") or [], alignment.get("character_start_times_seconds") or []):
        if ch == "[" or depth:   # an audio tag ([short pause]) is performed, not spoken: no word, whether or not the alignment lists it
            if cur:
                words.append(("".join(cur), t0))
                cur = []
            depth = max(0, depth + (ch == "[") - (ch == "]"))
            continue
        if ch.isspace():
            if cur:
                words.append(("".join(cur), t0))
                cur = []
        else:
            if not cur:
                t0 = start
            cur.append(ch)
    if cur:
        words.append(("".join(cur), t0))
    return [(w, round(t, 3)) for w, t in words if _norm(w)]


def _eleven_problem(r) -> tuple:
    """(code, message) from an ElevenLabs error reply."""
    try:
        d = r.json().get("detail")
    except (ValueError, AttributeError):
        d = None
    if isinstance(d, dict):
        return str(d.get("status") or d.get("code") or r.status_code), str(d.get("message") or d)
    if isinstance(d, list):
        return "validation", "; ".join(str(x.get("msg", x)) if isinstance(x, dict) else str(x) for x in d)
    return str(r.status_code), (r.text or "")[:200]


def eleven_speech(text: str, voice: str = "", previous_text: str = "", next_text: str = "") -> tuple:
    """One ElevenLabs request: (mp3 bytes, [(word, start_seconds)]). previous_text and next_text are the
    narration just before and after, which the voice uses to carry its tone across a cut."""
    key = os.getenv("ELEVENLABS_API_KEY")
    voice = voice or ELEVENLABS_VOICE_ID
    if not key:
        raise TTSFatal("ELEVENLABS_API_KEY is not set")
    if not voice:
        raise TTSFatal("ELEVENLABS_VOICE_ID is not set (elevenlabs.io > Voices > the voice's ID)")
    cap = ELEVEN_MAX_TEXT.get(ELEVENLABS_MODEL)
    if cap and len(text) > cap:
        raise TTSFatal(f"{len(text):,} characters is over {ELEVENLABS_MODEL}'s {cap:,} a request")
    body = {"text": text, "model_id": ELEVENLABS_MODEL,
            "voice_settings": {"stability": ELEVENLABS_STABILITY, "speed": ELEVENLABS_SPEED}}
    context = {k: v for k, v in (("previous_text", previous_text), ("next_text", next_text)) if v}
    last, since, doubt = "", time.time(), False

    def lost(why):   # the words may be paid for already: look for them, never send them again
        print(f"  ElevenLabs' answer was lost ({why[:120]}); looking for the audio in the account's history", flush=True)
        got, readable = eleven_history(text, voice, since, waits=HISTORY_WAITS)
        if got:
            with _used_lock:
                _used["characters"] += len(text)
            return got
        raise LostReply(f"ElevenLabs' answer was lost ({why[:160]}) and the audio "
                        + ("is not in the account's history yet" if readable else "could not be looked up (the API key needs "
                           "the History: read permission)") + "; not sending the same words again, which could pay for them twice")

    for attempt in range(4):
        wait = 3 * (attempt + 1) ** 2
        try:
            r = requests.post(f"{ELEVEN_API}/v1/text-to-speech/{voice}/with-timestamps",
                              params={"output_format": "mp3_44100_128"}, headers={"xi-api-key": key},
                              json=body | context, timeout=300)
        except requests.RequestException as e:
            last = str(e)[:160]
            if not _never_sent(e):
                return lost(last or type(e).__name__)
        else:
            if r.ok:
                try:
                    data = r.json()
                    audio = base64.b64decode(data["audio_base64"])
                    if len(audio) < 1000:
                        raise ValueError("no audio in it")
                    words = _alignment_words(data.get("alignment") or data.get("normalized_alignment") or {})
                except (ValueError, KeyError, TypeError, AttributeError) as e:   # made and billed, but unreadable here
                    return lost(f"unreadable answer: {e}")
                with _used_lock:
                    _used["characters"] += len(text)
                return audio, words
            code, msg = _eleven_problem(r)
            last = f"{r.status_code} {code}: {msg}"[:240]
            if context and r.status_code in (400, 422) and re.search(r"previous_text|next_text", msg):
                context = {}   # this model doesn't take them: the same request without
                continue
            if r.status_code == 408 or (r.status_code > 500 and r.status_code != 503):   # a gateway gave up waiting (502, 504, 524...): the voice behind it may well have finished
                return lost(last)
            if r.status_code not in (429, 500, 503):
                raise TTSFatal(f"ElevenLabs refused the request ({last})")
            if r.status_code == 429:   # too many at once, or too fast
                try:
                    wait = max(wait, float(r.headers.get("Retry-After") or 0))
                except ValueError:
                    pass
        time.sleep(wait)
        if last.startswith(("500 ", "503 ")):   # the voice may have been made all the same: looked for (free) before it is sent again
            doubt = True
            got, readable = eleven_history(text, voice, since, waits=SOON)
            if not (got or readable):   # can't tell whether it was made: nothing is sent again until the history can be read
                return lost(last)
            if got:
                with _used_lock:
                    _used["characters"] += len(text)
                return got
    raise (MaybeMade if doubt else RuntimeError)(f"ElevenLabs failed after retries ({last})")


HISTORY_WAITS = (0, 15, 45, 90, 150)   # seconds before each look for a lost answer (a long chapter may still be being read)
SOON = (0, 10, 20)   # ... and after a server error, when it was most likely never made


def _never_sent(e: Exception) -> bool:
    """Whether a request failed before it reached the service, so nothing can have been made or billed."""
    return (isinstance(e, (requests.exceptions.ConnectTimeout, requests.exceptions.ProxyError))
            or bool(re.search(r"NewConnectionError|NameResolutionError|Failed to establish a new connection|"
                              r"CERTIFICATE_VERIFY_FAILED", str(e))))


def eleven_history(text: str, voice: str, since: float, waits: tuple = (0,)) -> tuple:
    """((mp3 bytes, [(word, start)]) or None, whether the history could be read at the last look): the audio ElevenLabs already made of
    this text with this voice since a time. Reading the history costs nothing. The word times are [] when it has none."""
    head, readable = {"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, False
    voice = voice or ELEVENLABS_VOICE_ID
    for wait in waits:
        time.sleep(wait)
        readable = False
        try:
            after = ""
            for _ in range(10):   # pages of 100, newest first
                r = requests.get(f"{ELEVEN_API}/v1/history?page_size=100&voice_id={voice}&date_after_unix={int(since) - 120}{after}",
                                 headers=head, timeout=60)
                page = r.json() if r.ok else {}
                if not isinstance(page.get("history"), list):
                    break
                for it in page["history"]:
                    if (_said(it.get("text") or "") == _said(text)   # (the same words, however the history writes them)
                            and it.get("voice_id") in (None, voice) and it.get("model_id") in (None, ELEVENLABS_MODEL)
                            and (it.get("date_unix") or since) >= since - 120):
                        a = requests.get(f"{ELEVEN_API}/v1/history/{it['history_item_id']}/audio", headers=head, timeout=300)
                        if a.ok and len(a.content) >= 1000:
                            al = it.get("alignments") or {}
                            print("  found it: using the audio that was already made", flush=True)
                            return (a.content, _alignment_words(al.get("alignment") or al.get("normalized_alignment") or {})), True
                        raise RuntimeError(f"its audio could not be downloaded ({a.status_code})")
                if not page.get("has_more") or not page.get("last_history_item_id"):
                    readable = True
                    break
                after = f"&start_after_history_item_id={page['last_history_item_id']}"
        except Exception as e:
            readable = False
            print(f"  history not read ({str(e)[:120]})", flush=True)
    return None, readable


def eleven_remaining():
    """(characters left this billing period, whether going over is allowed), or None when the key
    can't read the subscription (a key limited to speech only): then there is no check."""
    try:
        r = requests.get(f"{ELEVEN_API}/v1/user/subscription", headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
                         timeout=30)
        d = r.json() if r.ok else {}
        return d["character_limit"] - d["character_count"], d.get("max_credit_limit_extension") not in (0, None)
    except Exception:
        return None


def _eleven_words(text: str, out: Path, voice: str, before: str = "", after: str = "") -> list:
    """One take with ElevenLabs saved to out, returning each spoken word's start: [(word, start)] ([] when the service
    sent no times: the audio is paid for all the same, so voice_chapter keeps it and times it another way)."""
    audio, words = eleven_speech(text, voice, before, after)
    out.write_bytes(audio)
    return words


def _eleven(text: str, out: Path, voice: str, rate: str):
    """One piece of text; rate is Edge's, unused here. (An episode is only ever voiced a whole chapter at a time.)"""
    out.write_bytes(eleven_speech(text, voice)[0])


PROVIDERS = {"edge": _edge, "elevenlabs": _eleven}


def check_provider(provider: str = TTS_PROVIDER):
    if provider not in PROVIDERS:
        raise RuntimeError(f"TTS_PROVIDER={provider!r} is not a voice provider: use edge or elevenlabs")


def speak(text: str, out: Path, provider: str = TTS_PROVIDER, voice: str = VOICE, rate: str = RATE,
          pitch: str = "+0Hz") -> Path:
    """One piece of narration with the provider, retried on failure; never another voice (a different
    voice partway through an episode is worse than stopping). rate and pitch are Edge's."""
    check_provider(provider)
    if provider == "elevenlabs" and os.getenv("VOICE_NO_NEW") == "1":
        raise TTSFatal("this run may not voice anything new (VOICE_NO_NEW=1: an episode redone from its saved takes)")
    errors = []
    name = provider
    for attempt in range(4):
        try:
            tmp = out.with_suffix(".tmp.mp3")
            PROVIDERS[name](text, tmp, voice, rate, **({"pitch": pitch} if name == "edge" else {}))
            if tmp.stat().st_size < 1000:
                raise RuntimeError("empty audio")
            # Trim the silence the services add at both ends; the pipeline adds its own gaps.
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-af",
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                            "-ar", "48000", "-ac", "1", str(out)], check=True)
            tmp.unlink(missing_ok=True)
            return out
        except TTSFatal:
            raise
        except Exception as e:
            errors.append(f"{name}: {e}")
            if name == "elevenlabs":
                break   # eleven_speech has already retried what can be retried
            time.sleep(3 * (attempt + 1) ** 2)
    raise RuntimeError("; ".join(errors[-4:]))


def _split_boundary(text: str, start: float, seconds: float) -> list:
    """One of Edge's word boundaries as the script's own words: it times "$1.4 billion" or "in 1999" as one word, which
    then matched none of the script's. Each word starts in proportion to the letters before it."""
    parts, out, done = text.split(), [], 0
    for w in parts:
        out.append((w, round(start + seconds * done / sum(map(len, parts)), 6)))
        done += len(w)
    return out


def _edge_words(text: str, out: Path, voice: str, rate: str, pitch: str = "+0Hz") -> list:
    """One take with Edge, returning each spoken word's start in seconds: [(word, start)]."""
    import edge_tts

    words = []

    async def go():
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
        c = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary", proxy=proxy)
        with open(out, "wb") as f:
            async for ch in c.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    words.extend(_split_boundary(ch["text"], ch["offset"] / 1e7, ch.get("duration", 0) / 1e7))
    asyncio.run(go())
    return words


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _take_words(text: str, out: Path, voice: str, before: str = "", after: str = "", rate: str = "", pitch: str = "+0Hz") -> list:
    """One take of a chapter with the chosen provider, returning [(word, start_seconds)]."""
    if TTS_PROVIDER == "elevenlabs":
        return _eleven_words(text, out, voice, before, after)
    return _edge_words(text, out, voice, rate or RATE, pitch)


def edge_rate(percent: int) -> str:
    return f"{'+' if percent >= 0 else '-'}{abs(int(percent))}%"


def edge_pitch(hz: int) -> str:
    return f"{'+' if hz >= 0 else '-'}{abs(int(hz))}Hz"


def _beat_starts(beat_texts: list, words: list, seconds: float = 0) -> list:
    """Where each beat's first word is spoken: the script's words aligned to the service's. seconds: the take's length,
    shared by the beats after the last word the service timed."""
    import difflib

    script, owner = [], []
    spoken = [_norm(w) for w, _ in words]
    letters = [_norm(t) for t in beat_texts]
    # The usual case: the same letters in the same order, though not always split into the same words (Edge times
    # "well" and "known" apart where the script has "well-known"). Each beat starts at the word its first letter is in.
    if "".join(letters) == "".join(spoken) and all(letters):
        ends, total = [], 0
        for w in spoken:
            total += len(w)
            ends.append(total)
        firsts = [sum(map(len, letters[:i])) for i in range(len(letters))]
        return [0.0] + [words[bisect.bisect_right(ends, f)][1] for f in firsts[1:]]
    for i, t in enumerate(beat_texts):
        for w in t.split():
            if _norm(w):
                script.append(_norm(w))
                owner.append(i)
    pos = {}
    for a, b, n in difflib.SequenceMatcher(None, script, spoken, autojunk=False).get_matching_blocks():
        for k in range(n):
            if owner[a + k] not in pos or pos[owner[a + k]] > b + k:
                pos[owner[a + k]] = b + k
    n = len(beat_texts)
    starts = [words[pos[i]][1] if i in pos else None for i in range(n)]
    starts[0], last = 0.0, 0.0
    for i in range(n):   # a match earlier than the beat before it is out of order: treated as unmatched
        if starts[i] is not None:
            if starts[i] < last:
                starts[i] = None
            else:
                last = starts[i]
    # A beat none of whose words were matched (a number read out differently, say) starts in proportion to the
    # text between its matched neighbours, so it still gets its share of the take rather than none at all.
    end = max(seconds, words[-1][1] + 0.4 if words else 0.0)
    i = 1
    while i < n:
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < n and starts[j] is None:
            j += 1
        t0 = starts[i - 1]
        t1 = starts[j] if j < n else max(end, t0)
        weights = [max(1, len(beat_texts[k])) for k in range(i - 1, j)]
        done = 0
        for k in range(i, j):
            done += weights[k - i]
            starts[k] = t0 + (t1 - t0) * done / sum(weights)
        i = j
    return starts


def tighten(take: Path, words: list, max_pause: float = MAX_PAUSE) -> tuple:
    """Shorten every silence in a take longer than max_pause to max_pause (half kept at each end, so
    no breath or tail is clipped) and move the word times to match; silence a stray sound the take stops in.
    Returns (wav, words)."""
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
    # A take can stop a moment into a sound that isn't in the script, after the pause that follows its last word (3 of 24
    # ElevenLabs takes): a tick before the next chapter. It is silenced; the pause keeps its length.
    k = n
    while k > 0 and not quiet[k - 1]:
        k -= 1
    j = k
    while j > 0 and quiet[j - 1]:
        j -= 1
    stray = 0 < n - k <= 10 and k - j >= 15   # (at most 0.1 s of sound, after at least 0.15 s of quiet)
    if stray:
        x = x.copy()
        x[(k - 3) * hop:] = 0
        quiet[k:] = True
    cuts, k = [], 0   # cuts: (time where a cut starts, seconds removed)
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
    if not cuts and not stray:
        return wav, words
    out, pos = [], 0
    for at, gone in cuts:
        s0 = int(at * sr)
        out.append(x[pos:s0])
        pos = s0 + int(gone * sr)
    out.append(x[pos:])
    # Both sides of every seam fade (15 ms) so the join is silent: a hard splice in the room tone left a click
    # in the middle of each shortened pause.
    ramp = int(.015 * sr)
    for k, piece in enumerate(out):
        piece = piece.astype(np.float32)
        r = min(ramp, len(piece) // 2)
        if k > 0 and r:
            piece[:r] *= np.linspace(0, 1, r, dtype=np.float32)
        if k < len(out) - 1 and r:
            piece[-r:] *= np.linspace(1, 0, r, dtype=np.float32)
        out[k] = piece.astype(np.int16)
    y = np.concatenate(out)
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr); f.writeframes(y.tobytes())
    def moved(t):
        return t - sum(g if t >= at + g else max(0.0, t - at) for at, g in cuts if t > at)
    return wav, [(w, round(moved(t), 3)) for w, t in words]


def _onsets(wav: Path, starts: list, back: float = 0.5, floor_db: float = -48.0, pause: float = 0.12, words: list = ()) -> list:
    """Each beat's cut moved back to where its first word really starts. ElevenLabs' character times
    can run late (in one episode "So" was timed 0.3 s after its "S" began), and a cut at that
    time left the start of the word on the end of the beat before: "so-o", with a gap in the middle.
    From the aligned time, look back (at most `back` seconds) for the pause before the word: the latest quiet
    stretch of at least `pause` seconds, else the longest quiet stretch there is; the cut goes where it ends.
    (Stopping at the first quiet moment cut "Still" between its "s" and its "t": the "s" stayed on the end
    of the line before, and one episode said "s... still".) A start already in a pause stays where it is. words: the take's words and their times: the look back stops at the
    word before, whose own pause is not this beat's (a short last word run into the next beat was cut off with it)."""
    import wave

    import numpy as np

    with wave.open(str(wav)) as f:
        sr, x = f.getframerate(), np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    hop = sr // 100   # 10 ms
    n = len(x) // hop
    if n < 10:
        return starts
    rms = np.sqrt((x[:n * hop].astype(np.float32).reshape(n, hop) ** 2).mean(axis=1)) / 32768
    loud = rms >= 10 ** (floor_db / 20)
    need = max(1, int(round(pause * 100)))
    out = list(starts)
    for i in range(1, len(out)):
        if out[i] is None:
            continue
        k = min(n - 1, int(out[i] * 100))
        lo = max(0, k - int(back * 100), int((out[i - 1] or 0) * 100) + 1)
        prev = max((t for _, t in words if t < starts[i] - 1e-6), default=None)
        if prev is not None and int(prev * 100) >= lo:
            lo = int(prev * 100)
            for _ in range(10):   # (its time can be a moment early, inside the pause before it)
                if lo < k and not loud[lo]:
                    lo += 1
        if not loud[k]:   # in a quiet moment: a real pause, or only the gap inside a word (between "s" and "till")
            q0, q1 = k, k
            while q0 > lo and not loud[q0 - 1]:
                q0 -= 1
            while q1 < n and not loud[q1]:
                q1 += 1
            if q1 - q0 >= need or q0 <= lo:
                continue
            k = q0 - 1   # the sound just before belongs to this word: look on back past it
        runs, j = [], k   # quiet stretches between lo and k: (first frame, frame after it)
        while j > lo:
            if loud[j - 1]:
                j -= 1
                continue
            e = j
            while j > lo and not loud[j - 1]:
                j -= 1
            runs.append((j, e))
        if not runs:   # the word runs on from the last one: leave the cut alone
            continue
        good = [r for r in runs if r[1] - r[0] >= need or r[0] == lo]
        r = good[0] if good else max(runs, key=lambda r: r[1] - r[0])
        out[i] = round(r[1] / 100, 3)
    return out


def _said(text: str) -> str:
    """What a line says, as compared with a take: no audio tags, no punctuation, no case, and no spaces (Edge splits
    some words its own way). What changes a number stays: its currency or percent sign and its decimal point ("$1.5"
    is not "15%")."""
    text = re.sub(r"\[[^\]]*\]", " ", str(text)).lower()
    return re.sub(r"((?<=\d)[.:/](?=\d)|[$£€¥%])|[^a-z0-9]", lambda m: m[1] or "", text)


def _voice_settings(voice: str, extra: str = "") -> str:
    """What makes a take sound the way it does, apart from its words and tags: a change here voices it again.
    (RATE is Edge's alone; ElevenLabs takes are stamped with its default, as the ones already saved were.)
    extra: the chapter's own delivery (variety.tag_for), empty for the default one, so older takes are still theirs."""
    return hashlib.sha1(json.dumps([voice, TTS_PROVIDER, ELEVENLABS_MODEL, ELEVENLABS_SPEED, ELEVENLABS_STABILITY,
                                    "+15%" if TTS_PROVIDER == "elevenlabs" else RATE] + ([extra] if extra else [])).encode()).hexdigest()[:16]


def kept_take(folder: Path, name: str, texts: list, key: str = "", voice: str = "", extra: str = "") -> list:
    """The words of the kept raw take of a chapter when it can be used again: made with these very settings (key), or
    saying exactly the chapter's words (a run redoing an episode writes the audio tags afresh, so its key differs,
    but the take already says every word: voicing it again would pay twice for the same chapter), with the same
    voice and settings (takes saved before the settings were recorded were made by a run of the same episode).
    [] if not."""
    raw, meta = folder / f"{name}.raw.mp3", folder / f"{name}.raw.json"
    if not (raw.exists() and meta.exists()):
        return []
    try:
        saved = json.loads(meta.read_text())
        words = [(w, t) for w, t in saved.get("words") or []]
    except (OSError, ValueError, TypeError):
        return []
    same_voice = saved.get("voice") in (None, _voice_settings(voice, extra))
    # (its script, or in takes saved without it the words timed, which can be spelled out: "five dollars" for "$5")
    said = {_said(saved.get("text") or ""), _said(" ".join(w for w, _ in words))} - {""}
    if words and (saved.get("key") == key or (same_voice and _said(" ".join(texts)) in said)):
        return words
    return []


def _untimed(folder: Path, name: str, texts: list, key: str = "", voice: str = "", extra: str = "") -> bool:
    """Whether the chapter's audio is here and paid for but without its word times (time_take finds them)."""
    raw, meta = folder / f"{name}.raw.mp3", folder / f"{name}.raw.json"
    try:
        saved = json.loads(meta.read_text())
        return (raw.exists() and not saved.get("words") and bool(saved.get("text"))
                and (saved.get("key") == key or (saved.get("voice") == _voice_settings(voice, extra)
                                                 and _said(saved["text"]) == _said(" ".join(texts)))))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def time_take(take: Path, texts: list) -> list:
    """Word times for audio that came without them, for free: Whisper (voice_check's, on Cloudflare) says when it hears
    each word, and the script's words are lined up with those. A word it wrote its own way (a figure) is placed
    between its neighbours. Raises when too little of the script is heard to trust it."""
    import difflib

    from . import voice_check
    heard = voice_check.word_times(take)
    script = [w for t in texts for w in t.split() if _norm(w)]
    at = {}
    for a, b, n in difflib.SequenceMatcher(None, [_norm(w) for w in script], [_norm(w) for w, _ in heard],
                                           autojunk=False).get_matching_blocks():
        at.update({a + k: heard[b + k][1] for k in range(n)})
    last = 0.0
    for i in sorted(at):   # times only go forward
        if at[i] < last:
            del at[i]
        else:
            last = at[i]
    if not script or len(at) < .6 * len(script):
        raise RuntimeError(f"only {len(at)} of {len(script)} words could be timed")
    known = [(-1, 0.0)] + sorted(at.items()) + [(len(script), max(duration(take) - .3, last))]
    out = []
    for (i, t0), (j, t1) in zip(known, known[1:]):
        if i >= 0:
            out.append((script[i], round(t0, 3)))
        size = [len(script[k]) for k in range(max(i, 0), j)]   # the unmatched words' share of the time, by their letters
        for k in range(i + 1, j):
            out.append((script[k], round(t0 + (t1 - t0) * sum(size[:k - max(i, 0)]) / sum(size), 3)))
    return out


def _tempo(meta: Path) -> float:
    """The tempo a kept take is played at: the one it was first cut with (a take from before there was one: as read), so an
    episode redone from its takes keeps its timing, and with it the 3D shots already paid for."""
    try:
        return float(json.loads(meta.read_text()).get("tempo") or 1)
    except (OSError, ValueError, AttributeError, TypeError):
        return 1.0


def pace(wav: Path, words: list, tempo: float) -> tuple:
    """A take played at another tempo, its pitch kept: (wav, words with their times moved to match)."""
    if abs(tempo - 1) < .005:
        return wav, words
    out = wav.with_suffix(".pace.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-af", f"atempo={tempo}", "-ar", "48000", "-ac", "1", str(out)], check=True)
    out.replace(wav)
    return wav, [(w, round(t / tempo, 3)) for w, t in words]


def voice_chapter(texts: list, wavs: list, voice: str, folder: Path, name: str = "take",
                  before: str = "", after: str = "", spoken: list = None, closing: bool = False,
                  delivery: tuple = None) -> list:
    """The chapter's beats spoken in one take (natural pacing between sentences), cut at the
    start of each beat's first word into one file per beat. closing: this is the episode's last chapter, so its
    last beat is settled (slowed, soft tail). delivery: (rate percent, pitch Hz, longest pause) this chapter is read
    with, or None for the default. Returns each beat's length and its words with their times from
    the start of the beat (so pictures can land on a word)."""
    take = folder / f"{name}.mp3"   # one file per chapter, so chapters can be voiced at the same time
    words, eleven = [], TTS_PROVIDER == "elevenlabs"
    # The raw take (what the voice service sent back) is kept beside the beats, with its word times: cutting it up
    # again (a fix to the cutting, a check that failed) never means paying for the voice a second time.
    full = " ".join(spoken or texts)
    rate, pitch, pause = (edge_rate(delivery[0]), edge_pitch(delivery[1]), delivery[2]) if delivery else (RATE, "+0Hz", MAX_PAUSE)
    extra = f" r{delivery[0]} p{delivery[1]} m{delivery[2]}" if delivery else ""
    key = hashlib.sha1(json.dumps([full, voice, TTS_PROVIDER, ELEVENLABS_MODEL, ELEVENLABS_SPEED, ELEVENLABS_STABILITY,
                                   RATE, before, after] + ([extra] if extra else [])).encode()).hexdigest()[:16]
    raw, meta = folder / f"{name}.raw.mp3", folder / f"{name}.raw.json"
    words = kept_take(folder, name, texts, key, voice, extra)
    if words:
        take.write_bytes(raw.read_bytes())
        print(f"  {name}: re-cutting the kept take (no new voicing)", flush=True)
    stamp = {"key": key, "voice": _voice_settings(voice, extra)}
    gone = folder / f"{name}.raw.lost.json"   # an earlier run's request whose answer never came

    def keep():   # what the service sent, on disk before anything else can fail
        raw.write_bytes(take.read_bytes())
        meta.write_text(json.dumps(stamp | {"words": words, "text": " ".join(texts), "tempo": NARRATION_TEMPO}))
        gone.unlink(missing_ok=True)

    def by_ear():
        try:
            return time_take(raw, texts)
        except Exception as e:
            raise TTSFatal(f"{name}: the audio is paid for and kept, but ElevenLabs sent no word times with it and they "
                           f"could not be found by ear ({str(e)[:160]}). Running this episode again tries only the timing: "
                           "it is not voiced (or paid for) again") from e

    if not words and eleven and gone.exists():
        try:
            was = json.loads(gone.read_text())
        except (OSError, ValueError):
            was = {}
        if was.get("voice") == stamp["voice"] and _said(was.get("text", "")) == _said(" ".join(texts)):
            print(f"  {name}: an earlier request's answer was lost; looking for its audio first", flush=True)
            # (a run started again at once: the chapter may still be being read)
            recent = time.time() - (was.get("since") or 0) < 600
            got, readable = eleven_history(was["text"], voice, was.get("since") or 0, waits=HISTORY_WAITS if recent else (0,))
            if got:
                take.write_bytes(got[0])
                words = got[1]
                keep()
            elif not readable:
                raise TTSFatal(f"{name}: an earlier request for these words may have been paid for, and the account's history "
                               "can't be read to find out. Give the ElevenLabs API key the History: read permission, then run it again")
            else:   # the history can be read and doesn't have it: it was never made, so nothing was paid
                gone.unlink(missing_ok=True)
    if not words and eleven and _untimed(folder, name, texts, key, voice, extra):
        print(f"  {name}: the kept take has no word times; timing it by ear (no new voicing)", flush=True)
        words = by_ear()
        take.write_bytes(raw.read_bytes())
        keep()
    if not words and os.getenv("VOICE_NO_NEW") == "1":   # a run redoing an episode: never pays for voice
        raise TTSFatal(f"{name}: no kept take says this chapter's words, and this run may not voice anything new "
                       "(VOICE_NO_NEW=1: an episode redone from its saved takes)")
    for attempt in range(0 if words else (1 if eleven else 4)):   # ElevenLabs bills each request: no blind retries
        since = time.time()
        if eleven:   # noted before it is sent: a run stopped while the chapter is being read finds its audio next time
            gone.write_text(json.dumps(stamp | {"text": full, "since": since}))
        try:
            words = (_take_words(full, take, voice, before, after, rate, pitch) if delivery
                     else _take_words(full, take, voice, before, after))   # spoken: the same beats with audio tags
            if eleven and not words:
                keep()
                words = by_ear()
            if take.stat().st_size > 1000 and words:
                keep()
                break
        except (LostReply, MaybeMade):   # the note stays, so a later run looks for the audio before it sends the words again
            raise
        except RuntimeError as e:   # refused, or never read: nothing was paid for
            gone.unlink(missing_ok=True)
            if eleven or isinstance(e, TTSFatal):
                raise
            print(f"  chapter take failed ({str(e)[:120]}); retrying", flush=True)
        except Exception as e:
            if eleven:
                raise
            print(f"  chapter take failed ({str(e)[:120]}); retrying", flush=True)
        time.sleep(3 * (attempt + 1) ** 2)
    if not words:
        raise RuntimeError("no chapter take")
    mp3 = take
    take, words = tighten(mp3, words, pause)   # Edge's long gaps between sentences, cut down
    take, words = pace(take, words, _tempo(meta))
    mp3.unlink(missing_ok=True)
    total = duration(take)
    starts = _onsets(take, _beat_starts(texts, words, total), words=words) + [total]
    beat_words = [[(w, round(t - starts[i] + (0.06 if i else 0), 3)) for w, t in words if starts[i] <= t + 1e-6 < starts[i + 1]]
                  for i in range(len(wavs))]
    lead = 0.06  # cut just before the word so its attack isn't clipped
    out = []
    for i, wav in enumerate(wavs):
        a = max(0.0, starts[i] - (lead if i else 0)), max(0.0, starts[i + 1] - lead) if i + 1 < len(wavs) else total
        if a[1] - a[0] < 0.02:   # nothing of the take is left for this beat: a moment of silence, not an error
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.04",
                            str(wav)], check=True)
            out.append((round(duration(wav), 3), beat_words[i]))
            continue
        fade = min(FADE, max(0.0, (a[1] - a[0]) / 4))   # a beat is cut out of a take: 12 ms fades, so the cut never clicks
        # -ss/-to go before -i: the beat's clock then starts at 0, so the fade-out time counts from the beat's start (cutting after
        # the input left the take's clock running, and every beat after the first faded out to silence)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a[0]:.3f}", "-to", f"{a[1]:.3f}", "-i", str(take),
                        "-af", f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, a[1] - a[0] - fade):.3f}:d={fade:.3f}",
                        "-ar", "48000", "-ac", "1", str(wav)], check=True)
        out.append((round(duration(wav), 3), beat_words[i]))
    take.unlink(missing_ok=True)
    check_beats(texts, wavs)
    if closing:
        out[-1] = settle(wavs[-1], out[-1][1])
    return out


def audible(wav, floor_db: float = -45.0) -> float:
    """The share of a file's 100 ms stretches that carry sound (louder than floor_db): 0 for a silent file."""
    import wave

    import numpy as np
    with wave.open(str(wav)) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        hop = f.getframerate() // 10
    n = len(x) // hop
    if n < 1:
        return 0.0
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    return float((rms > 10 ** (floor_db / 20)).mean())


def check_beats(texts: list, wavs: list, what: str = "chapter") -> None:
    """Every beat with words must have been cut out with its voice in it. A silent or near-silent beat means the cut
    is wrong (a fade, a bad time), not that the voice is: raised as TTSFatal so nothing is voiced again (the voice costs
    credits, and the same cut would fail again) and the episode stops before the picture is rendered to a silent
    narration."""
    bad = []
    for text, wav in zip(texts, wavs):
        words = len(text.split())
        if words >= 3 and audible(wav) < 0.25:
            bad.append(f"{Path(wav).stem} ({words} words, {audible(wav):.0%} audible)")
    if bad:
        raise TTSFatal(f"the narration cut for this {what} has silent beats: " + "; ".join(bad[:5])
                       + " (the voice itself was fine: the raw take is kept, so fixing the cut costs no credits)")


FADE = 0.012
END_TEMPO = float(os.getenv("END_TEMPO") or 0.93)   # the last line of the episode is read this much slower (1 = unchanged)


def settle(wav: Path, words: list) -> tuple:
    """The episode's last line, slowed (pitch kept) and given a soft tail, so it lands as the end of the story:
    a narrator who is finished slows down on the last words. Returns (seconds, words) for the new file."""
    if not 0.5 < END_TEMPO < 1:
        return round(duration(wav), 3), words
    slow = Path(wav).with_suffix(".end.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-af", f"atempo={END_TEMPO}", "-ar", "48000", "-ac", "1",
                    str(slow)], check=True)
    seconds = duration(slow)
    tail = min(.35, seconds / 4)   # the last third of a second ebbs away
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(slow), "-af", f"afade=t=out:st={seconds - tail:.3f}:d={tail:.3f}",
                    "-ar", "48000", "-ac", "1", str(wav)], check=True)
    slow.unlink(missing_ok=True)
    return round(duration(wav), 3), [(w, round(t / END_TEMPO, 3)) for w, t in words]


def voice_episode(ep: Episode, workers: int = 2) -> dict:
    """audio/<beat>.wav for every beat, and audio/timing.json: each beat's spoken length.

    Each chapter is voiced in one take and cut per beat at the word boundaries, so the narration flows
    like one read with no stitched-in pauses. A chapter whose take fails is voiced beat by beat with Edge (free); with
    ElevenLabs the run stops instead, keeping every take, so the same words are never paid for twice."""
    check_provider()
    timing_path = "audio/timing.json"
    timing = ep.load(timing_path) if ep.has(timing_path) else {}
    script = ep.load("script.json")
    eleven = TTS_PROVIDER == "elevenlabs"
    voice = ELEVENLABS_VOICE_ID if eleven else (script.get("voice") or VOICE)   # a script's own voice names an Edge voice
    # (NARRATION_TEMPO is part of it: changed, the takes are cut again, which costs nothing.)
    # What a voiced beat is stamped with: change the voice, model or settings and the episode is voiced again.
    tags_on = eleven and DELIVERY_TAGS and ELEVENLABS_MODEL in delivery.MODELS
    tag = (f"eleven {voice} {ELEVENLABS_MODEL} speed{ELEVENLABS_SPEED} stability{ELEVENLABS_STABILITY} take pause{MAX_PAUSE}"
           + (" tags" if tags_on else "")
           if eleven else f"{voice} {RATE} take pause{MAX_PAUSE}") + (f" tempo{NARRATION_TEMPO}" if NARRATION_TEMPO != 1 else "")
    beat_tag = (f"eleven {voice} {ELEVENLABS_MODEL} speed{ELEVENLABS_SPEED} stability{ELEVENLABS_STABILITY}" if eleven
                else f"{voice} {RATE}")
    chapter_tag = {} if eleven else {ci: variety.tag_for(script, ci) for ci in range(len(script.get("chapters") or []))}   # the narrator's delivery per chapter
    chapters = {}
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
        text = beat.get("say", "").strip()
        if not text:
            timing[bid] = {"seconds": 0.0, "text": ""}
        else:
            chapters.setdefault(ci, []).append((bid, text))
    order, fatal = list(chapters), []
    tagged = delivery.tag_chapters(ep, chapters) if tags_on else {}   # {beat id: its text with audio tags}
    if tags_on and order:   # the episode's last line is delivered as the end of the story
        last_id, last_text = chapters[order[-1]][-1]
        tagged[last_id] = delivery.closing(tagged.get(last_id, last_text))

    def around(ci):   # the narration either side of a chapter, so ElevenLabs keeps its tone across the cut
        i = order.index(ci)
        return ((chapters[order[i - 1]][-1][1][-300:] if i else ""),
                (chapters[order[i + 1]][0][1][:300] if i + 1 < len(order) else ""))

    def take(job):
        ci, items, key = job
        if fatal:   # another chapter hit a failure that retrying can't fix: don't spend more on this one
            return ci, items, key, None
        dv = None if eleven else variety.rate_of(script, ci)
        print(f"Voicing chapter {ci} ({len(items)} beats) in one take with {voice}"
              + ("" if eleven else f" at {edge_rate(dv[0]) if dv else RATE}"), flush=True)
        try:
            before, after = around(ci) if eleven else ("", "")
            secs = voice_chapter([t for _, t in items], [ep.path("audio", b + ".wav") for b, _ in items], voice,
                                 ep.dir / "audio", name=f"take-{ci:02d}", before=before, after=after,
                                 spoken=[tagged.get(b, t) for b, t in items], closing=ci == order[-1],
                                 delivery=None if eleven else variety.rate_of(script, ci))
            return ci, items, key, secs
        except TTSFatal as e:
            fatal.append(e)
            return ci, items, key, None
        except Exception as e:
            if eleven:
                # Never beat by beat with ElevenLabs: whatever failed, the chapter may be paid for already, and beats voiced
                # one by one aren't kept for a later run. Stop; every take made so far is kept and used again.
                kept = (ep.dir / "audio" / f"take-{ci:02d}.raw.mp3").exists()
                fatal.append(TTSFatal(f"chapter {ci}: " + (f"cutting the voiced take failed ({str(e)[:200]}); the raw take is "
                                      "kept, so cutting it again costs no credits" if kept else str(e)[:300])))
                return ci, items, key, None
            print(f"  chapter {ci}: one-take voicing failed ({str(e)[:160]}); voicing it beat by beat", flush=True)
            return ci, items, key, None
    def done(ci, b, t, stamps):   # is this beat voiced as it should be, by a way of voicing in stamps?
        return (timing.get(b, {}).get("text") == t and ep.path("audio", b + ".wav").exists()
                and timing[b].get("voice") in [s + chapter_tag.get(ci, "") for s in stamps])
    jobs = []
    for ci, items in chapters.items():
        if eleven and all(done(ci, b, t, [beat_tag]) for b, t in items):
            continue   # its one take failed and it was voiced (and paid for) beat by beat: not paid for again
        key = hashlib.sha1(json.dumps([tag + chapter_tag.get(ci, ""), items, [tagged.get(b) for b, _ in items]]
                                      + ([f"end{END_TEMPO}"] if ci == order[-1] else [])).encode()).hexdigest()[:12]
        if not all(timing.get(b, {}).get("take") == key and ep.path("audio", b + ".wav").exists() for b, _ in items):
            jobs.append((ci, items, key))
    if eleven and jobs:
        # chapters whose kept take is used again cost nothing
        need = sum(len(" ".join(tagged.get(b, t) for b, t in items)) for ci, items, _ in jobs
                   if not kept_take(ep.dir / "audio", f"take-{ci:02d}", [t for _, t in items], voice=voice)
                   and not _untimed(ep.dir / "audio", f"take-{ci:02d}", [t for _, t in items], voice=voice))
        left = eleven_remaining()
        _credits_before[0] = left[0] if left else None
        # A character costs less than a credit on some models (episode 8: 12,889 characters took 5,156 credits).
        cost = round(need * CREDITS_PER_CHAR)
        print(f"ElevenLabs: {need:,} characters to voice, about {cost:,} credits"
              + (f"; {left[0]:,} credits left this month" if left else ""), flush=True)
        if left and cost > left[0]:
            if not left[1]:
                raise TTSFatal(f"this episode needs about {cost:,} ElevenLabs credits and only {left[0]:,} are left "
                               "this month (and going over is switched off): upgrade the plan, enable usage-based "
                               "billing, or wait for the reset")
            print(f"  that is about {cost - left[0]:,} over the plan: the extra is billed as usage", flush=True)
    # Chapters are independent takes: CHAPTER_WORKERS at once (the same audio, a few minutes sooner).
    with ThreadPoolExecutor(max_workers=max(1, int(os.getenv("CHAPTER_WORKERS") or 3))) as pool:
        for ci, items, key, secs in pool.map(take, jobs):
            if secs:
                for (b, t), (sec, ws) in zip(items, secs):
                    timing[b] = {"seconds": sec, "text": t, "voice": tag + chapter_tag.get(ci, ""), "take": key, "words": ws}
                ep.save(timing_path, timing)
    if fatal:   # what was voiced is saved; stop before the beat-by-beat path spends more
        _report_usage(ep, eleven)
        raise fatal[0]
    todo = [(ci, b, t, ep.path("audio", b + ".wav")) for ci, items in chapters.items() for b, t in items
            if not done(ci, b, t, [tag, beat_tag])]

    def one(job):
        ci, bid, text, wav = job
        dv = None if eleven else variety.rate_of(script, ci)   # read as its chapter is, not at the default pace and pitch
        speak(text, wav, voice=voice, **({"rate": edge_rate(dv[0]), "pitch": edge_pitch(dv[1])} if dv else {}))
        return bid, {"seconds": round(duration(wav) + BEAT_GAP, 3), "text": text, "voice": beat_tag + chapter_tag.get(ci, "")}

    if todo and eleven:
        raise TTSFatal(f"{len(todo)} beat(s) have no voice ({', '.join(b for _, b, _, _ in todo[:5])}); the takes are kept")
    if todo:
        print(f"Voicing {len(todo)} beats one by one with {voice}", flush=True)
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for bid, info in pool.map(one, todo):
                timing[bid] = info
                ep.save(timing_path, timing)
    finally:
        _report_usage(ep, eleven)
    ep.save(timing_path, timing)
    return timing


# Credits a character of text costs (ELEVENLABS_CREDITS_PER_CHAR), for the check before voicing. Each run prints
# what it really took, measured from the account's credits before and after.
CREDITS_PER_CHAR = float(os.getenv("ELEVENLABS_CREDITS_PER_CHAR") or 0.5)
_credits_before = [None]


def _report_usage(ep: Episode, eleven: bool):
    """Print the characters this run sent to ElevenLabs and add them to audio/tts-usage.json (the episode's
    running total, retakes included), so the month's allowance can be followed."""
    with _used_lock:
        n, _used["characters"] = _used["characters"], 0
    if not eleven or not n:
        return
    usage = ep.load("audio/tts-usage.json") if ep.has("audio/tts-usage.json") else {"characters": 0}
    usage["characters"] += n
    ep.save("audio/tts-usage.json", usage)
    print(f"ElevenLabs: {n:,} characters this run ({usage['characters']:,} for this episode so far)", flush=True)
    before, _credits_before[0] = _credits_before[0], None
    after = eleven_remaining() if before is not None else None
    if after and before - after[0] > 0:   # (the account's count can lag a little behind)
        used = before - after[0]
        usage["credits"] = usage.get("credits", 0) + used
        ep.save("audio/tts-usage.json", usage)
        print(f"ElevenLabs: {used:,} credits this run, {used / n:.2f} a character "
              f"(ELEVENLABS_CREDITS_PER_CHAR is {CREDITS_PER_CHAR}); {after[0]:,} credits left", flush=True)
