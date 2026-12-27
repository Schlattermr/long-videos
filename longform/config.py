"""Settings, all overridable with environment variables (GitHub repository variables in CI). A blank one counts
as unset: a workflow passes a repository variable that isn't set as an empty string."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EPISODES = Path(os.getenv("EPISODES_DIR") or ROOT / "episodes")
STATE = Path(os.getenv("STATE_DIR") or ROOT / "state")   # episode history; CI keeps it in the private repository
SCENES = ROOT / "scenes"
MUSIC = ROOT / "assets" / "music"
# Recorded sound effects, one folder per effect (sound.py): the ones that may be shared publicly, and the rest, kept beside
# the episode history in the private repository.
SFX_DIRS = (ROOT / "assets" / "sfx", STATE.parent / "sfx")

# Claude: the writer and fact-checker, and a cheaper model for simple jobs (choosing photos).
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL") or "claude-sonnet-5-6"
CLAUDE_MODEL_LIGHT = os.getenv("CLAUDE_MODEL_LIGHT") or "claude-haiku-5-5"
# The few calls where judgment matters most: the outline (angle, structure, hook), packaging
# (titles and thumbnails) and the thumbnail pick. Opus costs about twice Sonnet per token.
CLAUDE_MODEL_PLAN = os.getenv("CLAUDE_MODEL_PLAN") or "claude-opus-5-6"
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT") or "high"
LLM_BACKEND = (os.getenv("LLM_BACKEND") or "auto").strip().lower()

# The channel. The real values come from the private repository's settings.env (loaded by the
# workflow); these are generic defaults.
NICHE = os.getenv("NICHE") or "business and money documentaries"
# YouTube searches for this niche's recent breakouts (small channels, big views), shown to the
# scriptwriter as what is working right now. Comma-separated in the env var.
BREAKOUT_SEARCHES = [q.strip() for q in (os.getenv("BREAKOUT_SEARCHES") or "business documentary").split(",") if q.strip()]
TARGET_MINUTES = float(os.getenv("TARGET_MINUTES") or "14")   # length of the finished video, cards included (8 or more, for mid-roll ads)
# The narrator's pace, which sets how many words a script gets. Edge: Christopher at +15% is 163 a minute with Edge's own
# pauses, 196 capped at MAX_PAUSE. ElevenLabs reads at a natural pace, slower: 167,
# timed on finished takes (166 on the last one), before NARRATION_TEMPO. The silent cards come on top (SILENT_SECONDS).
# How fast a voiced take is played: 0.95 = 5% slower than the narrator read it, at the same pitch. ElevenLabs' own pace
# (ELEVENLABS_SPEED 1.0) felt slightly rushed. Done here and not with ELEVENLABS_SPEED, so changing it never makes a saved
# take unusable (and paid for again). A kept take plays at the tempo it was first cut with.
NARRATION_TEMPO = min(1.2, max(0.8, float(os.getenv("NARRATION_TEMPO") or (0.95 if (os.getenv("TTS_PROVIDER") or "").strip().lower() == "elevenlabs" else 1))))
WORDS_PER_MINUTE = int(os.getenv("WORDS_PER_MINUTE") or round((167 if (os.getenv("TTS_PROVIDER") or "").strip().lower() == "elevenlabs" else 190) * NARRATION_TEMPO))

# Voice: edge (Microsoft's free read-aloud voices, the default) or elevenlabs (ElevenLabs' API, a far more
# natural voice: needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID).
TTS_PROVIDER = (os.getenv("TTS_PROVIDER") or "edge").strip().lower()
VOICE = os.getenv("VOICE") or "en-US-ChristopherNeural"   # chosen from samples: steadier and more authoritative than Brian
RATE = os.getenv("TTS_RATE") or "+15%"  # quicker than the voice's default pace
BEAT_GAP = float(os.getenv("BEAT_GAP") or "0.2")        # silence after a beat voiced on its own (when a chapter's one take fails)
CHAPTER_GAP = float(os.getenv("CHAPTER_GAP") or "0.4")  # extra silence after a chapter card
CHAPTER_HOLD = float(os.getenv("CHAPTER_HOLD") or "3.2")  # a chapter card is on screen at least this long (2.2 s was too quick to read a long title)
MAX_PAUSE = float(os.getenv("MAX_PAUSE") or ("0.75" if TTS_PROVIDER == "elevenlabs" else "0.42"))   # the longest silence left between sentences (Edge leaves ~0.8 s; ElevenLabs' pauses are natural, and 0.75 leaves room for a deliberate [pause] tag; 1.0+ read as the voice having stalled)

DELIVERY_TAGS = (os.getenv("DELIVERY_TAGS") or "1").lower() not in ("0", "false", "no", "off")   # audio tags in the narration (eleven_v4 / eleven_v3)
DELIVERY_SFX = (os.getenv("DELIVERY_SFX") or "1").lower() not in ("0", "false", "no", "off")   # allow sound-effect tags ([phone ringing]) where the narration names the sound

# ElevenLabs. The voice ID is under elevenlabs.io > Voices (a library voice must be added to your voices first).
ELEVENLABS_VOICE_ID = (os.getenv("ELEVENLABS_VOICE_ID") or "").strip()
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL") or "eleven_v4"   # eleven_v3 (5,000 characters a request) or eleven_multilingual_v2 also work
ELEVENLABS_SPEED = float(os.getenv("ELEVENLABS_SPEED") or 1.0)        # 0.7 - 1.2
ELEVENLABS_STABILITY = float(os.getenv("ELEVENLABS_STABILITY") or 0.5)  # lower = more expressive, higher = steadier (eleven_v3 takes 0, 0.5 or 1)

# Video.
FPS = 30   # the video is 1920x1080
CRF = os.getenv("CRF") or "20"
X264_PRESET = os.getenv("X264_PRESET") or "veryfast"

# Audio mix.
MUSIC_VOLUME = float(os.getenv("MUSIC_VOLUME") or "0.45")   # about 22 dB under the narrator while they speak, 15 in the pauses (at least 20 keeps speech easy to follow)
MUSIC_CARVE_DB = float(os.getenv("MUSIC_CARVE_DB") or "-4")   # dip in the music at 2.2 kHz, where the voice carries
MUSIC_ACT_SECONDS = float(os.getenv("MUSIC_ACT_SECONDS") or "300")   # same-mood chapters share one track up to this long
# A chapter's "music_mood" is a folder under assets/music; this is what the script writer is told about each.
MUSIC_MOODS = {
    "documentary": "calm, building, curious: the default underscore",
    "tense": "danger, fraud, collapse, a threat closing in",
    "somber": "loss, grief, a hard ending, quiet reflection",
    "wonder": "discovery, awe, the beauty of a place or an idea",
    "epic": "triumph, a big reveal, a turning point, the rise",
}
TARGET_LUFS = float(os.getenv("TARGET_LUFS") or "-14")

# Wikimedia (and others) want a way to reach the operator in the user agent: a URL or an email.
# The project's public repository page is that URL (GitHub Actions sets GITHUB_REPOSITORY);
# CONTACT (in the private settings.env), when set, is added as well.
def _repo() -> str:
    """owner/name of the repository this runs from: Actions says so; locally, the origin remote."""
    if os.getenv("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    import re
    import subprocess
    try:
        url = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""
    m = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    return m.group(1) if m else ""


_REPO_URL = f"https://github.com/{_repo()}" if _repo() else ""
USER_AGENT = ("long-videos-pipeline/1.0 (" + "; ".join(x for x in (_REPO_URL, os.getenv("CONTACT")) if x)
              + "; faceless documentary research)")
