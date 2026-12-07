"""Settings, all overridable with environment variables (GitHub repository variables in CI)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EPISODES = Path(os.getenv("EPISODES_DIR", ROOT / "episodes"))
STATE = Path(os.getenv("STATE_DIR") or ROOT / "state")   # episode history; CI keeps it in the private repository
SCENES = ROOT / "scenes"
MUSIC = ROOT / "assets" / "music"
SFX_DIR = ROOT / "assets" / "sfx"   # optional recorded sound effects, one folder per effect (sound.py)

# Claude: the writer and fact-checker, and a cheaper model for simple jobs (choosing photos).
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
CLAUDE_MODEL_LIGHT = os.getenv("CLAUDE_MODEL_LIGHT", "claude-haiku-5-5")
# The few calls where judgment matters most: the outline (angle, structure, hook), packaging
# (titles and thumbnails) and the thumbnail pick. Opus costs about twice Sonnet per token.
CLAUDE_MODEL_PLAN = os.getenv("CLAUDE_MODEL_PLAN", "claude-opus-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "high")
LLM_BACKEND = (os.getenv("LLM_BACKEND") or "auto").strip().lower()

# The channel. The real values come from the private repository's settings.env (loaded by the
# workflow); these are generic defaults.
NICHE = os.getenv("NICHE", "business and money documentaries")
# YouTube searches for this niche's recent breakouts (small channels, big views), shown to the
# scriptwriter as what is working right now. Comma-separated in the env var.
BREAKOUT_SEARCHES = [q.strip() for q in os.getenv("BREAKOUT_SEARCHES", "business documentary").split(",") if q.strip()]
TARGET_MINUTES = float(os.getenv("TARGET_MINUTES", "14"))   # spoken length of an episode (12-16 is the plan)
WORDS_PER_MINUTE = 190                                      # the narrator's pace at RATE with pauses capped at MAX_PAUSE (Christopher at +15%: 163 a minute with Edge's own pauses, 196 capped)

# Voice (edge = Microsoft's free read-aloud voices; azure = the same voices, official, needs a key).
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge")
VOICE = os.getenv("VOICE", "en-US-ChristopherNeural")   # chosen from samples: steadier and more authoritative than Brian
RATE = os.getenv("TTS_RATE", "+15%")  # quicker than the voice's default pace
BEAT_GAP = float(os.getenv("BEAT_GAP", "0.2"))        # silence after a beat voiced on its own (Azure)
CHAPTER_GAP = float(os.getenv("CHAPTER_GAP", "0.4"))  # extra silence after a chapter card
MAX_PAUSE = float(os.getenv("MAX_PAUSE", "0.42"))   # the longest silence left between sentences (Edge leaves ~0.8 s)

# Video.
FPS = 30   # the video is 1920x1080
CRF = os.getenv("CRF", "20")
X264_PRESET = os.getenv("X264_PRESET", "veryfast")

# Audio mix.
MUSIC_VOLUME = float(os.getenv("MUSIC_VOLUME", "0.10"))
TARGET_LUFS = float(os.getenv("TARGET_LUFS", "-14"))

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
