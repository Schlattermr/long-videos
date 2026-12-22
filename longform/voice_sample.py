"""Hear a voice before spending an episode on it.

  python -m longform.voice_sample "Text to read."            [--out sample.wav]
  python -m longform.voice_sample --file narration.txt        [--out sample.wav]

Voiced by whatever TTS_PROVIDER is set to, and put through the same trimming and 48 kHz mono
conversion as the pipeline's own narration, so two providers compare fairly:

  TTS_PROVIDER=edge        python -m longform.voice_sample --file para.txt --out edge.wav
  TTS_PROVIDER=elevenlabs  ELEVENLABS_API_KEY=... ELEVENLABS_VOICE_ID=... python -m longform.voice_sample --file para.txt --out eleven.wav

Audio tags work here too, written by hand: "[short pause] But then the board said no." (eleven_v4 / eleven_v3
only; the pipeline adds its own tags at voicing time, see longform/delivery.py).

With ElevenLabs, a paragraph of ~1,000 characters is a minute of audio and costs about 400 credits with
eleven_v4 (as measured on whole episodes); try eleven_v4 against eleven_v3 (ELEVENLABS_MODEL) and a few stability values
(ELEVENLABS_STABILITY) on the same paragraph before picking one.
"""
import argparse
import sys
from pathlib import Path

from . import voice
from .config import ELEVENLABS_MODEL, ELEVENLABS_STABILITY, ELEVENLABS_VOICE_ID, TTS_PROVIDER, VOICE


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text", nargs="?", help="the text to read")
    ap.add_argument("--file", help="read the text from this file")
    ap.add_argument("--out", default="sample.wav")
    a = ap.parse_args()
    text = (Path(a.file).read_text() if a.file else a.text or "").strip()
    if not text:
        sys.exit("Give some text, or --file.")
    eleven = TTS_PROVIDER == "elevenlabs"
    who = f"{ELEVENLABS_VOICE_ID or '(no ELEVENLABS_VOICE_ID)'} / {ELEVENLABS_MODEL} / stability {ELEVENLABS_STABILITY}" if eleven else VOICE
    print(f"{TTS_PROVIDER}: {who}, {len(text):,} characters", flush=True)
    out = Path(a.out)
    voice.speak(text, out, voice=ELEVENLABS_VOICE_ID if eleven else VOICE)
    print(f"Wrote {out} ({voice.duration(out):.1f} s, {len(text.split()) / max(voice.duration(out), 1) * 60:.0f} words a minute)")


if __name__ == "__main__":
    main()
