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
WORDS_PER_MINUTE = 192                                      # the narrator's pace at RATE (measured: 2,237 words in 697 s)

# Voice (edge = Microsoft's free read-aloud voices; azure = the same voices, official, needs a key).
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge")
VOICE = os.getenv("VOICE", "en-US-BrianMultilingualNeural")
RATE = os.getenv("TTS_RATE", "+20%")  # quicker than the voice's default pace
BEAT_GAP = float(os.getenv("BEAT_GAP", "0.2"))        # silence after a beat voiced on its own (Azure)
CHAPTER_GAP = float(os.getenv("CHAPTER_GAP", "0.4"))  # extra silence after a chapter card

# Video.
W, H, FPS = 1920, 1080, 30
CRF = os.getenv("CRF", "20")
X264_PRESET = os.getenv("X264_PRESET", "veryfast")
SCENE_WORKERS = int(os.getenv("SCENE_WORKERS", "2"))  # graphic scenes rendered at once
SCENE_QUALITY = os.getenv("SCENE_QUALITY", "standard")  # HyperFrames quality: draft for quick tests

# Audio mix.
MUSIC_VOLUME = float(os.getenv("MUSIC_VOLUME", "0.10"))
TARGET_LUFS = float(os.getenv("TARGET_LUFS", "-14"))

# Wikimedia (and others) want a way to reach the operator in the user agent: a URL or an email.
# The project's public repository page is that URL (GitHub Actions sets GITHUB_REPOSITORY);
# CONTACT (in the private settings.env), when set, is added as well.
_REPO_URL = f"https://github.com/{os.getenv('GITHUB_REPOSITORY')}" if os.getenv("GITHUB_REPOSITORY") else ""
USER_AGENT = ("long-videos-pipeline/1.0 (" + "; ".join(x for x in (_REPO_URL, os.getenv("CONTACT")) if x)
              + ("; " if _REPO_URL or os.getenv("CONTACT") else "") + "faceless documentary research) python-requests")
