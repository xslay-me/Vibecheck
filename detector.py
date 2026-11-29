"""Non-blocking multi-frame AI forensic analyzer QThread (Mock Mode + Gemini 2.5 Flash)."""

from __future__ import annotations

import base64
import json
import os
import random
import threading
import time
from dataclasses import dataclass
from typing import Optional

import requests
from PyQt6.QtCore import QThread, pyqtSignal

import config
from config import DetectionState

_FORENSIC_PROMPT = """You are VibeCheck's multi-frame video forensics engine. You are given 4 sequential frames captured across a short-form vertical video (at t=0.8s, 2.0s, 3.2s, 4.4s). Determine whether this video is AI-generated (Sora, Veo, Kling, Runway, Midjourney video, deepfake, etc.) or authentic real-world camera footage.

Analyze BOTH spatial details and frame-to-frame temporal cues:
1. Temporal motion & physics: unnatural morphing of fingers, teeth, or background objects between frames; inconsistent eye blinks; floating/sliding feet; cloth or hair movement ignoring gravity.
2. Generative textures: overly smooth waxy skin, painterly fur or foliage micro-textures, shimmering background lines, garbled background text or signs.
3. Calibration rule: Do NOT flag standard smartphone HDR, beauty filters, low-light sensor grain, or heavy social-media video compression as AI unless clear generative artifacts or temporal physics breaks are present.

Return ONLY valid JSON matching this exact schema:
{"is_ai": true or false, "confidence": integer 50..99, "reason": "concise forensic note, max 4 words"}"""

_MOCK_REAL_SCENARIOS: list[tuple[int, str]] = [
    (96, "Consistent motion & physics"),
    (94, "Natural grain & optics"),
    (92, "Authentic temporal coherence"),
    (95, "Real shadows & depth"),
]

_MOCK_AI_SCENARIOS: list[tuple[int, str]] = [
    (92, "Temporal hand/bg morphing"),
    (89, "Waxy skin, shimmer lines"),
    (94, "Unnatural cloth & physics"),
    (88, "Garbled background artifacts"),
]


@dataclass(frozen=True)
class DetectionResult:
    """Structured forensic verdict emitted by DetectorWorker."""

    state: DetectionState
    confidence: int
    reason: str
    is_error: bool = False
    scan_id: int = 0


def _clamp_max_words(text: str, max_words: int = 4) -> str:
    """Trim forensic reason string cleanly to at most max_words words."""
    words = text.strip().split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words])


class DetectorWorker(QThread):
    """Background worker thread running multi-frame Mock or Gemini Vision forensics."""

    analysis_started = pyqtSignal()
    result_ready = pyqtSignal(object)  # Emits DetectionResult

    def __init__(self, mock_mode: bool = config.MOCK_MODE, parent=None) -> None:
        super().__init__(parent)
        self._cond = threading.Condition()
        self._pending_frames: Optional[list[bytes]] = None
        self._pending_scan_id: int = 0
        self._scan_generation: int = 0
        self._stop_requested: bool = False
        self._mock_mode: bool = mock_mode
        self._mock_turn: int = 0
        self._api_key: str = config.GEMINI_API_KEY
        self._session: requests.Session = requests.Session()

    def set_mock_mode(self, enabled: bool) -> None:
        """Toggle between Mock Mode and Live Gemini Vision API."""
        with self._cond:
            self._mock_mode = enabled

    def is_mock_mode(self) -> bool:
        """Return True if Mock Mode is active."""
        with self._cond:
            return self._mock_mode

    def set_api_key(self, api_key: str) -> None:
        """Update the Gemini API key used in Live Mode."""
        with self._cond:
            self._api_key = api_key.strip()

    def invalidate(self) -> int:
        """Invalidate any pending or in-flight scan so stale results are dropped."""
        with self._cond:
            self._scan_generation += 1
            self._pending_frames = None
            self._cond.notify_all()
            return self._scan_generation

    def current_scan_id(self) -> int:
        """Return the active scan generation ID."""
        with self._cond:
            return self._scan_generation

    def submit_frames(self, frames: list[bytes]) -> int:
        """Enqueue a 4-frame reel bundle, replacing any unstarted stale bundle."""
        if not frames:
            return self.current_scan_id()
        with self._cond:
            self._scan_generation += 1
            self._pending_scan_id = self._scan_generation
            self._pending_frames = list(frames)
            self._cond.notify()
            return self._pending_scan_id

    def submit_frame(self, jpeg_bytes: bytes) -> int:
        """Convenience wrapper to enqueue a single frame as a 1-item bundle."""
        return self.submit_frames([jpeg_bytes])

    def stop(self) -> None:
        """Signal the detector thread to finish and abort any in-flight HTTP session."""
        with self._cond:
            self._stop_requested = True
            self._scan_generation += 1
            self._pending_frames = None
            self._cond.notify_all()
        try:
            self._session.close()
        except Exception:
            pass

    def run(self) -> None:
        """Consume the latest multi-frame bundle and emit a single reel verdict."""
        try:
            while True:
                with self._cond:
                    while self._pending_frames is None and not self._stop_requested:
                        self._cond.wait()
                    if self._stop_requested:
                        return
                    frames = self._pending_frames
                    scan_id = self._pending_scan_id
                    self._pending_frames = None
                    use_mock = self._mock_mode
                    api_key = self._api_key or os.environ.get("GEMINI_API_KEY", "").strip()

                self.analysis_started.emit()

                if use_mock:
                    result = self._run_mock_analysis(scan_id)
                else:
                    result = self._run_gemini_analysis(frames, api_key, scan_id)

                with self._cond:
                    if self._stop_requested:
                        return
                    is_stale = scan_id != self._scan_generation or self._pending_frames is not None

                if not is_stale:
                    self.result_ready.emit(result)
        finally:
            try:
                self._session.close()
            except Exception:
                pass

    def _run_mock_analysis(self, scan_id: int = 0) -> DetectionResult:
        """Brief post-watch inference beat after the 4.5s progress arc completes."""
        deadline = time.monotonic() + config.MOCK_INFERENCE_DELAY_SEC
        with self._cond:
            while not self._stop_requested and scan_id == self._scan_generation:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)

            if self._stop_requested or scan_id != self._scan_generation:
                return DetectionResult(DetectionState.IDLE, 0, "Interrupted", scan_id=scan_id)

        self._mock_turn += 1
        if self._mock_turn % 2 == 1:
            conf, reason = random.choice(_MOCK_REAL_SCENARIOS)
            return DetectionResult(DetectionState.REAL, conf, reason, scan_id=scan_id)
        conf, reason = random.choice(_MOCK_AI_SCENARIOS)
        return DetectionResult(DetectionState.AI, conf, reason, scan_id=scan_id)

    def _run_gemini_analysis(
        self,
        frames: list[bytes],
        api_key: str,
        scan_id: int = 0,
    ) -> DetectionResult:
        """Send all sequential JPEG frames in one Gemini 2.5 Flash multimodal request."""
        if not api_key:
            return DetectionResult(
                state=DetectionState.IDLE,
                confidence=0,
                reason="Set GEMINI_API_KEY first",
                is_error=True,
                scan_id=scan_id,
            )

        parts: list[dict] = [{"text": _FORENSIC_PROMPT}]
        for jpeg_bytes in frames:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                    }
                }
            )

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 150,
                "response_mime_type": "application/json",
            },
        }

        try:
            resp = self._session.post(
                config.GEMINI_API_URL,
                params={"key": api_key},
                json=payload,
                timeout=config.GEMINI_TIMEOUT_SEC,
            )
            resp.raise_for_status()
            data = resp.json()

            candidates = data.get("candidates") or []
            if not candidates:
                return DetectionResult(
                    state=DetectionState.IDLE,
                    confidence=0,
                    reason="No model response",
                    is_error=True,
                    scan_id=scan_id,
                )

            resp_parts = candidates[0].get("content", {}).get("parts", [])
            raw_text = "".join(part.get("text", "") for part in resp_parts).strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`").removeprefix("json").strip()

            parsed = json.loads(raw_text)
            is_ai = bool(parsed.get("is_ai", False))
            confidence = int(parsed.get("confidence", 75))
            confidence = max(50, min(99, confidence))
            reason = _clamp_max_words(str(parsed.get("reason", "")), max_words=4)
            if not reason:
                reason = (
                    config.STATE_DEFAULT_CAPTIONS[DetectionState.AI]
                    if is_ai
                    else config.STATE_DEFAULT_CAPTIONS[DetectionState.REAL]
                )

            return DetectionResult(
                state=DetectionState.AI if is_ai else DetectionState.REAL,
                confidence=confidence,
                reason=reason,
                scan_id=scan_id,
            )
        except requests.Timeout:
            return DetectionResult(
                DetectionState.IDLE, 0, "Gemini timed out", is_error=True, scan_id=scan_id
            )
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            return DetectionResult(
                DetectionState.IDLE, 0, f"API error HTTP {status}", is_error=True, scan_id=scan_id
            )
        except (ValueError, KeyError, TypeError):
            return DetectionResult(
                DetectionState.IDLE, 0, "Invalid forensic JSON", is_error=True, scan_id=scan_id
            )
        except Exception:
            return DetectionResult(
                DetectionState.IDLE, 0, "Network scan failed", is_error=True, scan_id=scan_id
            )
