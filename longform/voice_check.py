"""Check the narration against the script before rendering: Whisper (Cloudflare Workers AI,
the same free daily allowance as the thumbnails) transcribes each voiced chapter, and the words
are lined up with the script's.

A beat whose script words mostly aren't heard (a cut-off take, a skipped or garbled line) gets
its chapter voiced again, once. Small differences (a name spelled differently, numbers written
as digits) are expected from transcription and only reported. Writes audio/voice-check.json;
the release notes summarise it. Without Cloudflare credentials this does nothing.
"""
import base64
import difflib
import hashlib
import json
import os
import re
import subprocess

from .episode import Episode, beat_id

MODEL = os.getenv("CF_WHISPER_MODEL") or "@cf/openai/whisper-large-v3-turbo"
MIN_COVERAGE = 0.6   # a beat with fewer of its words heard than this is a problem
MIN_WORDS = 5        # shorter beats are too short to judge
NUMBER_WORDS = set(("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                    "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred "
                    "thousand million billion trillion point percent and "
                    # the rest of what Whisper folds into a figure: "$5", "1990s", "20th", "1905", "$3.50"
                    "dollar dollars cent cents hundreds thousands millions billions trillions oh "
                    "twenties thirties forties fifties sixties seventies eighties nineties "
                    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
                    "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth hundredth").split())


def available() -> bool:
    from . import imagegen
    return imagegen.available()


def _words(text: str) -> list:
    """Lower-case words, without numbers (the script spells them out; Whisper writes digits)."""
    out = []
    for w in re.findall(r"[a-z0-9']+", str(text).lower().replace("’", "'")):
        w = w.strip("'")
        if w and not any(c.isdigit() for c in w) and w not in NUMBER_WORDS:
            out.append(w)
    return out


def _whisper(audio_path) -> dict:
    import requests
    url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/ai/run/{MODEL}"
    body = {"audio": base64.b64encode(open(audio_path, "rb").read()).decode(), "language": "en"}
    r = requests.post(url, json=body, timeout=300, headers={
        "Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN') or 'proxy-injected'}"})
    reply = r.json()
    if not reply.get("success", r.ok):
        raise RuntimeError(f"Workers AI: {reply.get('errors')}")
    return reply.get("result") or {}


def word_times(audio_path) -> list:
    """[(word, start_seconds)] as Whisper hears the file (sent as a small mono copy)."""
    import tempfile
    from pathlib import Path
    if not available():
        raise RuntimeError("the transcriber's Cloudflare credentials aren't set")
    with tempfile.TemporaryDirectory() as d:
        small = Path(d) / "a.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(audio_path), "-ac", "1", "-ar", "16000", "-b:a", "32k",
                        str(small)], check=True)
        r = _whisper(small)
    words = r.get("words") or [w for s in r.get("segments") or [] for w in s.get("words") or []]
    return [(str(w["word"]).strip(), float(w["start"])) for w in words if w.get("start") is not None and str(w.get("word") or "").strip()]


def transcribe(audio_path) -> str:
    text = _whisper(audio_path).get("text") or ""
    if not text.strip():   # silent beats were caught when the take was cut: this is the transcriber's failure, not the voice's
        raise RuntimeError("Whisper returned no words")
    return text


def _chapter_audio(ep: Episode, wavs: list) -> str:
    """The chapter's beats joined into one small MP3 (16 kHz mono) for transcription."""
    lst = ep.path("audio", "check-list.txt")
    lst.write_text("".join(f"file '{w}'\n" for w in wavs))
    out = ep.path("audio", "check-chapter.mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out)], check=True)
    return str(out)


def _score(beats: list, heard: str) -> list:
    """Each beat's share of script words found in the transcript, in order."""
    script, owner = [], []
    for k, (_, text) in enumerate(beats):
        ws = _words(text)
        script += ws
        owner += [k] * len(ws)
    matched = [False] * len(script)
    for block in difflib.SequenceMatcher(None, script, _words(heard), autojunk=False).get_matching_blocks():
        for j in range(block.a, block.a + block.size):
            matched[j] = True
    out = []
    for k, (bid, text) in enumerate(beats):
        idx = [j for j, o in enumerate(owner) if o == k]
        out.append({"beat": bid, "words": len(idx), "coverage": round(sum(matched[j] for j in idx) / len(idx), 2) if idx else 1.0,
                    "script": text})
    return out


def _stamp(ep: Episode) -> str:
    """Which narration a report is about: each beat's text, take and length."""
    timing = ep.load("audio/timing.json") if ep.has("audio/timing.json") else {}
    return hashlib.sha1(json.dumps({b: [t.get("text"), t.get("take"), t.get("seconds")] for b, t in timing.items()},
                                   sort_keys=True).encode()).hexdigest()[:12]


def _voice_again(ep: Episode, ci: int, beats: list) -> bool:
    """Voice a chapter afresh. When the voice service fails, its old narration is put back (it exists, and may only have
    been misheard) and False is returned."""
    from . import voice
    timing = ep.load("audio/timing.json")
    # the beats, and the kept raw take, or it would only be cut again
    files = [ep.path("audio", b + ".wav") for b, _ in beats] + [ep.path("audio", f"take-{ci:02d}.raw.{x}") for x in ("mp3", "json")]
    old = {f: f.read_bytes() for f in files if f.exists()}
    for f in old:
        f.unlink()
    ep.save("audio/timing.json", {b: t for b, t in timing.items() if b not in {b for b, _ in beats}})
    try:
        voice.voice_episode(ep)
        return True
    except Exception as e:
        print(f"  chapter {ci} could not be voiced again ({str(e)[:160]}); keeping its first take", flush=True)
        for f, data in old.items():
            f.write_bytes(data)
        ep.save("audio/timing.json", timing)
        return False


def check(ep: Episode, revoice: bool | None = None) -> dict:
    """revoice: voice a chapter again when its beats aren't heard as written. Default: yes for the free Edge voice, no
    for ElevenLabs (a second take is billed; set VOICE_CHECK_REVOICE=1 to allow it): it reports instead."""
    if revoice is None:
        from .config import TTS_PROVIDER
        revoice = TTS_PROVIDER != "elevenlabs" or os.getenv("VOICE_CHECK_REVOICE") == "1"
    if os.getenv("VOICE_NO_NEW") == "1":   # an episode redone from its saved takes: report, never voice again
        revoice = False
    done = ep.load("audio/voice-check.json") if ep.has("audio/voice-check.json") else {}
    if not available() or (done and done.get("of", _stamp(ep)) == _stamp(ep)):   # (narration changed since: checked again)
        return done
    chapters = {}
    for ci, bi, beat in ep.beats():
        text = beat.get("say", "").strip()
        if text:
            chapters.setdefault(ci, []).append((beat_id(ci, bi, beat), text))
    report = {"chapters": [], "revoiced": []}

    def run(ci, beats):
        wavs = [str(ep.path("audio", b + ".wav")) for b, _ in beats]
        heard = transcribe(_chapter_audio(ep, wavs))
        scored = _score(beats, heard)
        bad = [s for s in scored if s["words"] >= MIN_WORDS and s["coverage"] < MIN_COVERAGE]
        overall = difflib.SequenceMatcher(None, _words(" ".join(t for _, t in beats)), _words(heard), autojunk=False).ratio()
        return {"chapter": ci, "match": round(overall, 3), "problems": bad}

    for ci, beats in chapters.items():
        try:
            res = run(ci, beats)
        except Exception as e:
            print(f"  narration check skipped for chapter {ci} ({str(e)[:160]})", flush=True)
            continue
        if res["problems"] and revoice:
            print(f"  narration check: chapter {ci} has {len(res['problems'])} beat(s) not heard as written; voicing it again",
                  flush=True)
            if not _voice_again(ep, ci, beats):
                report["chapters"].append(res)
                continue
            report["revoiced"].append(ci)
            try:
                res = run(ci, beats) | {"after_revoice": True}
            except Exception as e:
                print(f"  narration re-check skipped for chapter {ci} ({str(e)[:160]})", flush=True)
        report["chapters"].append(res)
        print(f"  narration check: chapter {ci} matches the script {res['match']:.0%}"
              + (f", {len(res['problems'])} beat(s) still off" if res["problems"] else ""), flush=True)
    for f in ("check-list.txt", "check-chapter.mp3"):
        ep.path("audio", f).unlink(missing_ok=True)
    bad = [c["chapter"] for c in report["chapters"] if c["match"] < 0.4]
    if report["chapters"] and len(bad) * 2 >= len(report["chapters"]):
        # Most chapters don't sound like the script: stop here, before the render hours and the Blender bill.
        raise RuntimeError(f"the narration doesn't match the script in chapter(s) {bad} (under 40%): stopping before the render. "
                           "The voice takes are kept, so cutting them again costs no credits.")
    ep.save("audio/voice-check.json", report | {"of": _stamp(ep)})   # (only now: a run started again must not skip a failed check)
    return report


def summary(ep: Episode) -> str:
    """One line for the release notes ('' when there was no check)."""
    if not ep.has("audio/voice-check.json"):
        return ""
    r = ep.load("audio/voice-check.json")
    chs = r.get("chapters", [])
    if not chs:
        return ""
    low = min(c["match"] for c in chs)
    left = [p for c in chs for p in c.get("problems", [])]
    line = f"Narration check (Whisper): every chapter matches the script at least {low:.0%}"
    if r.get("revoiced"):
        line += f"; chapter(s) {', '.join(map(str, r['revoiced']))} were voiced again"
    if left:
        line += ". Still worth a listen: " + "; ".join(f"\"{p['script'][:70]}\"" for p in left[:3])
    return line + "."
