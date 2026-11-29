"""Configuration constants, Milo mascot asset mappings, and user settings for VibeCheck.

Settings load in priority order:
  1. Non-empty OS environment variables (`os.environ`)
  2. `user_config.json` (auto-created when configured via the in-app UI)
  3. Non-empty `.env` file values
  4. Hardcoded defaults (`GEMINI_API_KEY=""`, `MOCK_MODE=True`)
"""

from __future__ import annotations

import json
import os
import sys
from enum import Enum
from pathlib import Path
from typing import Mapping, Optional


class DetectionState(str, Enum):
    """Detection states corresponding to Milo's visual expressions and UI ring colors."""

    IDLE = "idle"
    SCANNING = "scanning"
    REAL = "real"
    AI = "ai_detected"


# ---------------------------------------------------------------------------
# Paths (PyInstaller --onefile safe)
# ---------------------------------------------------------------------------
BUNDLE_DIR: Path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR: Path = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
BASE_DIR: Path = APP_DIR

MASCOT_DIR: Path = BUNDLE_DIR / "Milo App Mascot"
USER_CONFIG_PATH: Path = APP_DIR / "user_config.json"
ENV_FILE_PATH: Path = APP_DIR / ".env"

MASCOT_IMAGES: dict[DetectionState, Path] = {
    DetectionState.IDLE: MASCOT_DIR / "milo normal body.png",
    DetectionState.SCANNING: MASCOT_DIR / "scanning.png",
    DetectionState.REAL: MASCOT_DIR / "Milo real video reaction.png",
    DetectionState.AI: MASCOT_DIR / "Milo reacting to AI.png",
}

_PLACEHOLDER_VALUES: frozenset[str] = frozenset(
    {
        "your_google_ai_studio_api_key_here",
        "your_api_key_here",
        "changeme",
        "replace_me",
    }
)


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
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("\"'").strip()
            if key and value:
                env[key] = value
    except Exception:
        pass
    return env


def _load_user_config(path: Path) -> dict:
    """Read user_config.json if it exists, returning {} on any error."""
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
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


def _is_meaningful(value: str) -> bool:
    """Return True if value is non-empty and not a known template placeholder."""
    cleaned = value.strip()
    return bool(cleaned) and cleaned.lower() not in _PLACEHOLDER_VALUES


# ---------------------------------------------------------------------------
# Resolve settings: os.environ > user_config.json > .env > defaults
# ---------------------------------------------------------------------------
_dotenv = _load_env_file(ENV_FILE_PATH)
_user_cfg = _load_user_config(USER_CONFIG_PATH)


def _resolve_str(
    key: str,
    default: str = "",
    *,
    env: Optional[Mapping[str, str]] = None,
    user_cfg: Optional[Mapping[str, object]] = None,
    dotenv: Optional[Mapping[str, str]] = None,
) -> str:
    """Resolve a string setting: os.environ > user_config.json > .env > default."""
    env_map = os.environ if env is None else env
    ucfg_map = _user_cfg if user_cfg is None else user_cfg
    dotenv_map = _dotenv if dotenv is None else dotenv

    val = str(env_map.get(key, "")).strip()
    if _is_meaningful(val):
        return val

    if key in ucfg_map:
        val = str(ucfg_map.get(key, "")).strip()
        if _is_meaningful(val):
            return val

    val = str(dotenv_map.get(key, "")).strip()
    if _is_meaningful(val):
        return val

    return default


def _resolve_bool(
    key: str,
    default: bool = True,
    *,
    env: Optional[Mapping[str, str]] = None,
    user_cfg: Optional[Mapping[str, object]] = None,
    dotenv: Optional[Mapping[str, str]] = None,
) -> bool:
    """Resolve a boolean setting: os.environ > user_config.json > .env > default."""
    env_map = os.environ if env is None else env
    ucfg_map = _user_cfg if user_cfg is None else user_cfg
    dotenv_map = _dotenv if dotenv is None else dotenv

    env_val = str(env_map.get(key, "")).strip()
    if env_val:
        return env_val.lower() not in ("0", "false", "no", "off")

    if key in ucfg_map:
        raw = ucfg_map[key]
        if isinstance(raw, str):
            return raw.strip().lower() not in ("0", "false", "no", "off")
        return bool(raw)

    dotenv_val = str(dotenv_map.get(key, "")).strip()
    if dotenv_val:
        return dotenv_val.lower() not in ("0", "false", "no", "off")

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
# Context-aware active window filter (browser process + short-form keywords)
# ---------------------------------------------------------------------------
BROWSER_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "opera.exe",
        "opera_gx.exe",
        "brave.exe",
        "firefox.exe",
        "vivaldi.exe",
        "arc.exe",
    }
)

ACTIVE_WINDOW_KEYWORDS: tuple[str, ...] = (
    "shorts",
    "reels",
    "instagram",
    "tiktok",
)

# ---------------------------------------------------------------------------
# Multi-frame temporal watch window (once per reel)
# ---------------------------------------------------------------------------
SAMPLE_INTERVAL_SEC: float = 0.5
WATCH_DURATION_SECONDS: float = 4.5
WATCH_FRAME_TIMESTAMPS: tuple[float, ...] = (0.8, 2.0, 3.2, 4.4)
WATCH_FRAME_COUNT: int = len(WATCH_FRAME_TIMESTAMPS)
WATCH_PROGRESS_INTERVAL_SEC: float = 0.06
WATCH_MID_SWIPE_CHECK_SEC: float = 0.35
MOCK_INFERENCE_DELAY_SEC: float = 0.35

# Sensitivity presets map to mean grayscale pixel delta thresholds (0-255 scale)
SWIPE_SENSITIVITY_PRESETS: dict[str, float] = {
    "high": 11.5,
    "medium": 17.5,
    "low": 25.0,
}
DEFAULT_SENSITIVITY: str = "medium"
DHASH_DIFF_THRESHOLD: int = 8

# Center vertical video sampling region (ratios of active monitor/window dimensions)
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
