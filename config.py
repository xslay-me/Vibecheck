"""Configuration constants, Milo mascot asset mappings, and user settings for VibeCheck.

Settings load in priority order:
  1. Environment variables (or .env file in the project root)
  2. user_config.json (auto-created when configured via the in-app UI)
  3. Hardcoded defaults (MOCK_MODE=True, GEMINI_API_KEY="")
"""

from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path


class DetectionState(str, Enum):
    """Detection states corresponding to Milo's visual expressions and UI ring colors."""

    IDLE = "idle"
    SCANNING = "scanning"
    REAL = "real"
    AI = "ai_detected"


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent
MASCOT_DIR: Path = BASE_DIR / "Milo App Mascot"
USER_CONFIG_PATH: Path = BASE_DIR / "user_config.json"
ENV_FILE_PATH: Path = BASE_DIR / ".env"

MASCOT_IMAGES: dict[DetectionState, Path] = {
    DetectionState.IDLE: MASCOT_DIR / "milo normal body.png",
    DetectionState.SCANNING: MASCOT_DIR / "scanning.png",
    DetectionState.REAL: MASCOT_DIR / "Milo real video reaction.png",
    DetectionState.AI: MASCOT_DIR / "Milo reacting to AI.png",
}


# ---------------------------------------------------------------------------
# .env & user_config.json helpers
# ---------------------------------------------------------------------------
def _load_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=value .env file (ignores comments and blank lines)."""
    env: dict[str, str] = {}
    if not path.is_file():
        return env
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key:
                env[key] = value
    except Exception:
        pass
    return env


def _load_user_config(path: Path) -> dict:
    """Read user_config.json if it exists, returning {} on any error."""
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_user_config(data: dict, path: Path = USER_CONFIG_PATH) -> bool:
    """Write settings to user_config.json. Returns True on success."""
    try:
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return True
    except Exception:
        return False


def load_user_config(path: Path = USER_CONFIG_PATH) -> dict:
    """Public accessor for the current user_config.json contents."""
    return _load_user_config(path)


# ---------------------------------------------------------------------------
# Resolve settings: env vars > .env file > user_config.json > defaults
# ---------------------------------------------------------------------------
_dotenv = _load_env_file(ENV_FILE_PATH)
_user_cfg = _load_user_config(USER_CONFIG_PATH)


def _resolve_str(key: str, default: str = "") -> str:
    """Resolve a string setting from env > .env > user_config.json > default."""
    val = os.environ.get(key, "").strip()
    if val:
        return val
    val = _dotenv.get(key, "").strip()
    if val:
        return val
    val = str(_user_cfg.get(key, "")).strip()
    if val:
        return val
    return default


def _resolve_bool(key: str, default: bool = True) -> bool:
    """Resolve a boolean setting from env > .env > user_config.json > default."""
    for source in (os.environ.get(key, "").strip(), _dotenv.get(key, "").strip()):
        if source:
            return source.lower() not in ("0", "false", "no", "off")
    if key in _user_cfg:
        return bool(_user_cfg[key])
    return default


# ---------------------------------------------------------------------------
# Dual-mode detection engine
# ---------------------------------------------------------------------------
GEMINI_API_KEY: str = _resolve_str("GEMINI_API_KEY")
MOCK_MODE: bool = _resolve_bool("MOCK_MODE", default=not bool(GEMINI_API_KEY))
GEMINI_MODEL: str = "gemini-2.5-flash"
GEMINI_API_URL: str = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)
GEMINI_TIMEOUT_SEC: float = 20.0

# ---------------------------------------------------------------------------
# Context-aware active window filter (case-insensitive substring matches)
# ---------------------------------------------------------------------------
ACTIVE_WINDOW_KEYWORDS: tuple[str, ...] = (
    "shorts",
    "reels",
    "instagram",
    "tiktok",
    "youtube",
)

# ---------------------------------------------------------------------------
# Multi-frame temporal watch window (once per reel)
# ---------------------------------------------------------------------------
SAMPLE_INTERVAL_SEC: float = 0.5
WATCH_DURATION_SECONDS: float = 4.5
WATCH_FRAME_TIMESTAMPS: tuple[float, ...] = (0.8, 2.0, 3.2, 4.4)
WATCH_FRAME_COUNT: int = len(WATCH_FRAME_TIMESTAMPS)
WATCH_PROGRESS_INTERVAL_SEC: float = 0.06
MOCK_INFERENCE_DELAY_SEC: float = 0.35

# Sensitivity presets map to mean grayscale pixel delta thresholds (0-255 scale)
SWIPE_SENSITIVITY_PRESETS: dict[str, float] = {
    "high": 11.5,
    "medium": 17.5,
    "low": 25.0,
}
DEFAULT_SENSITIVITY: str = "medium"
DHASH_DIFF_THRESHOLD: int = 8

# Center vertical video sampling region (ratios of primary monitor dimensions)
CAPTURE_REGION_WIDTH_RATIO: float = 0.32
CAPTURE_REGION_HEIGHT_RATIO: float = 0.78
DOWNSAMPLE_WIDTH: int = 96
DOWNSAMPLE_HEIGHT: int = 160
CAPTURE_MAX_HEIGHT: int = 768
JPEG_QUALITY: int = 85

# ---------------------------------------------------------------------------
# Frosted-white floating pill geometry & layout
# ---------------------------------------------------------------------------
PILL_WIDTH: int = 256
PILL_HEIGHT: int = 64
PILL_RADIUS: int = 32
SCREEN_MARGIN_RIGHT: int = 24
SCREEN_MARGIN_BOTTOM: int = 28

AVATAR_SIZE: int = 48
RING_WIDTH: float = 2.6

# State ring colors
STATE_RING_COLORS: dict[DetectionState, str] = {
    DetectionState.IDLE: "#94A3B8",
    DetectionState.SCANNING: "#0284C7",
    DetectionState.REAL: "#10B981",
    DetectionState.AI: "#F43F5E",
}

# High-contrast dark-ink typography colors on frosted white glass
STATE_TITLE_COLORS: dict[DetectionState, str] = {
    DetectionState.IDLE: "#0F172A",
    DetectionState.SCANNING: "#0F172A",
    DetectionState.REAL: "#059669",
    DetectionState.AI: "#E11D48",
}

STATE_DEFAULT_TITLES: dict[DetectionState, str] = {
    DetectionState.IDLE: "Standby",
    DetectionState.SCANNING: "Watching Reel...",
    DetectionState.REAL: "Real",
    DetectionState.AI: "AI Gen",
}

STATE_DEFAULT_CAPTIONS: dict[DetectionState, str] = {
    DetectionState.IDLE: "Open Shorts or Reels",
    DetectionState.SCANNING: "Watching half the reel...",
    DetectionState.REAL: "Consistent motion & physics",
    DetectionState.AI: "Temporal hand/bg morphing",
}
