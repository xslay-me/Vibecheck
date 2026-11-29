"""Context-aware background screen watcher with multi-frame temporal watch window."""

from __future__ import annotations

import ctypes
import io
import sys
import threading
import time
from typing import Callable, Optional

import mss
import numpy as np
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

import config


def get_foreground_window_title() -> str:
    """Return the active Windows foreground window title, or empty string on error/non-Win32."""
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or ""
    except Exception:
        return ""


def is_shortform_window(
    title: str,
    keywords: tuple[str, ...] = config.ACTIVE_WINDOW_KEYWORDS,
) -> bool:
    """Return True if the foreground window title indicates short-form video playback."""
    if not title:
        return False
    lowered = title.lower()
    return any(kw.lower() in lowered for kw in keywords)


def _compute_dhash(gray: np.ndarray) -> int:
    """Compute a 64-bit difference hash (dHash) from a 2D uint8 grayscale array."""
    pil_small = Image.fromarray(gray, mode="L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = np.asarray(pil_small, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = diff.flatten()
    hash_val = 0
    for bit in bits:
        hash_val = (hash_val << 1) | int(bit)
    return hash_val


def _hamming_distance(a: int, b: int) -> int:
    """Return bit-level Hamming distance between two 64-bit hashes."""
    return (a ^ b).bit_count()


class ScreenWatcher(QThread):
    """Context-aware background screen watcher with a 4.5s multi-frame watch window.

    - Checks the Windows foreground window title before every tick and stays in
      low-CPU standby when the user is outside Shorts/Reels/Instagram/TikTok/YouTube.
    - On a new reel swipe, locks onto the reel, captures 4 evenly spaced frames over
      `WATCH_DURATION_SECONDS` while emitting smooth progress (0.0 -> 1.0), and sends
      the 4-frame bundle once to DetectorWorker.
    - Stays strictly locked on that reel until a genuine new swipe occurs (ignoring
      replays/loops of the same reel) or the user clicks Force Re-scan.
    """

    context_active = pyqtSignal()
    inactive_context = pyqtSignal()
    watch_started = pyqtSignal()
    watch_progress = pyqtSignal(float)
    scan_skipped = pyqtSignal()
    frames_ready = pyqtSignal(list)  # list[bytes] of 4 JPEG frames
    status_error = pyqtSignal(str)

    def __init__(
        self,
        sensitivity: str = config.DEFAULT_SENSITIVITY,
        watch_duration: float = config.WATCH_DURATION_SECONDS,
        window_title_provider: Optional[Callable[[], str]] = None,
        mss_factory: Optional[Callable] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._force_event = threading.Event()
        self._paused: bool = False
        self._sensitivity: str = (
            sensitivity if sensitivity in config.SWIPE_SENSITIVITY_PRESETS else config.DEFAULT_SENSITIVITY
        )
        self._watch_duration: float = max(0.2, float(watch_duration))
        self._title_provider = window_title_provider or get_foreground_window_title
        self._mss_factory = mss_factory or getattr(mss, "MSS", mss.mss)

    def set_paused(self, paused: bool) -> None:
        """Pause or resume background screen watching."""
        with self._lock:
            self._paused = paused

    def is_paused(self) -> bool:
        """Return whether watching is currently paused."""
        with self._lock:
            return self._paused

    def set_sensitivity(self, sensitivity: str) -> None:
        """Update swipe sensitivity ('high', 'medium', 'low')."""
        if sensitivity in config.SWIPE_SENSITIVITY_PRESETS:
            with self._lock:
                self._sensitivity = sensitivity

    def get_sensitivity(self) -> str:
        """Return the active swipe sensitivity preset."""
        with self._lock:
            return self._sensitivity

    def force_rescan(self) -> None:
        """Unlock the current reel and immediately run a multi-frame watch sequence."""
        self._force_event.set()

    def stop(self) -> None:
        """Signal the watcher loop to exit cleanly."""
        self._stop_event.set()
        self._force_event.set()

    @staticmethod
    def _build_capture_region(monitor: dict[str, int]) -> dict[str, int]:
        """Compute the center vertical video bounding box for the primary monitor."""
        mon_w = monitor["width"]
        mon_h = monitor["height"]
        cap_w = max(240, int(mon_w * config.CAPTURE_REGION_WIDTH_RATIO))
        cap_h = max(320, int(mon_h * config.CAPTURE_REGION_HEIGHT_RATIO))
        left = monitor["left"] + (mon_w - cap_w) // 2
        top = monitor["top"] + (mon_h - cap_h) // 2
        return {"left": left, "top": top, "width": cap_w, "height": cap_h}

    @staticmethod
    def _grab_downsampled_gray(sct, region: dict[str, int]) -> tuple[np.ndarray, object]:
        """Grab raw BGRA screenshot and compute a fast downsampled float32 grayscale array."""
        shot = sct.grab(region)
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape((shot.height, shot.width, 4))
        step_y = max(1, shot.height // config.DOWNSAMPLE_HEIGHT)
        step_x = max(1, shot.width // config.DOWNSAMPLE_WIDTH)
        sampled = bgra[::step_y, ::step_x, :3].astype(np.float32)
        gray = 0.114 * sampled[:, :, 0] + 0.587 * sampled[:, :, 1] + 0.299 * sampled[:, :, 2]
        return gray, shot

    @staticmethod
    def _encode_jpeg(shot) -> bytes:
        """Convert an mss screenshot to an RGB JPEG capped at CAPTURE_MAX_HEIGHT."""
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if img.height > config.CAPTURE_MAX_HEIGHT:
            ratio = config.CAPTURE_MAX_HEIGHT / float(img.height)
            new_w = max(1, int(round(img.width * ratio)))
            img = img.resize((new_w, config.CAPTURE_MAX_HEIGHT), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=config.JPEG_QUALITY, optimize=True)
        return buf.getvalue()

    def _is_context_valid(self, last_was_active: bool) -> bool:
        """Check foreground window title, ignoring VibeCheck's own floating pill title."""
        title = self._title_provider()
        if title.strip().lower() == "vibecheck":
            return last_was_active
        return is_shortform_window(title)

    def _run_watch_window(
        self,
        sct,
        region: dict[str, int],
        bypass_context_check: bool = False,
    ) -> tuple[list[bytes], list[int], Optional[np.ndarray], bool]:
        """Collect 4 evenly spaced frames over WATCH_DURATION_SECONDS with progress updates.

        Returns (frames_jpeg, frame_hashes, last_gray, completed).
        """
        scale = self._watch_duration / config.WATCH_DURATION_SECONDS
        capture_offsets = [t * scale for t in config.WATCH_FRAME_TIMESTAMPS]

        frames: list[bytes] = []
        hashes: list[int] = []
        last_gray: Optional[np.ndarray] = None

        self.watch_started.emit()
        self.watch_progress.emit(0.0)

        start = time.monotonic()
        next_idx = 0
        progress_step = min(config.WATCH_PROGRESS_INTERVAL_SEC, self._watch_duration / 20.0)

        while not self._stop_event.is_set():
            if not bypass_context_check:
                if self.is_paused() or not self._is_context_valid(True):
                    return [], [], last_gray, False

            if self._force_event.is_set():
                # Restart requested mid-watch
                return [], [], last_gray, False

            elapsed = time.monotonic() - start
            progress = min(1.0, elapsed / self._watch_duration)
            self.watch_progress.emit(progress)

            if next_idx < len(capture_offsets) and elapsed >= capture_offsets[next_idx]:
                gray, shot = self._grab_downsampled_gray(sct, region)
                last_gray = gray
                hashes.append(_compute_dhash(gray.astype(np.uint8)))
                frames.append(self._encode_jpeg(shot))
                next_idx += 1

            if elapsed >= self._watch_duration and next_idx >= len(capture_offsets):
                self.watch_progress.emit(1.0)
                return frames, hashes, last_gray, True

            next_target = (
                capture_offsets[next_idx]
                if next_idx < len(capture_offsets)
                else self._watch_duration
            )
            sleep_for = min(progress_step, max(0.01, next_target - elapsed))
            self._stop_event.wait(sleep_for)

        return [], [], last_gray, False

    @staticmethod
    def _matches_locked_reel(frame_hash: int, locked_hashes: list[int]) -> bool:
        """Return True if a frame hash closely matches any captured frame of the locked reel."""
        return any(
            _hamming_distance(frame_hash, h) < config.DHASH_DIFF_THRESHOLD
            for h in locked_hashes
        )

    def run(self) -> None:
        """Poll foreground window and screen center region to watch one reel per swipe."""
        prev_gray: Optional[np.ndarray] = None
        reel_locked: bool = False
        locked_hashes: list[int] = []
        was_active_context: Optional[bool] = None
        error_reported: bool = False

        try:
            with self._mss_factory() as sct:
                monitors = sct.monitors
                primary = monitors[1] if len(monitors) > 1 else monitors[0]
                region = self._build_capture_region(primary)

                while not self._stop_event.is_set():
                    # Manual Force Re-scan runs regardless of lock or context
                    if self._force_event.is_set():
                        self._force_event.clear()
                        if self._stop_event.is_set():
                            break
                        reel_locked = False
                        locked_hashes = []
                        try:
                            frames, hashes, last_gray, completed = self._run_watch_window(
                                sct, region, bypass_context_check=True
                            )
                            error_reported = False
                            if completed and frames:
                                reel_locked = True
                                locked_hashes = hashes
                                prev_gray = last_gray
                                self.frames_ready.emit(frames)
                        except Exception as exc:
                            self.status_error.emit(f"Capture failed: {exc}")
                        self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                        continue

                    if self.is_paused():
                        prev_gray = None
                        reel_locked = False
                        locked_hashes = []
                        error_reported = False
                        self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                        continue

                    # Step 1: Context-aware foreground window filter
                    active_now = self._is_context_valid(bool(was_active_context))
                    if not active_now:
                        if was_active_context is not False:
                            was_active_context = False
                            prev_gray = None
                            reel_locked = False
                            locked_hashes = []
                            error_reported = False
                            self.inactive_context.emit()
                        self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                        continue

                    if was_active_context is not True:
                        was_active_context = True
                        prev_gray = None
                        self.context_active.emit()

                    # Step 2: Sample downsampled center vertical video region
                    try:
                        gray, _shot = self._grab_downsampled_gray(sct, region)
                        if error_reported:
                            error_reported = False
                            self.scan_skipped.emit()
                    except Exception:
                        if not error_reported:
                            error_reported = True
                            self.status_error.emit("Waiting for active screen...")
                        self._stop_event.wait(1.5)
                        continue

                    if prev_gray is None or prev_gray.shape != gray.shape:
                        prev_gray = gray
                        self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                        continue

                    diff = float(np.mean(np.abs(gray - prev_gray)))
                    threshold = config.SWIPE_SENSITIVITY_PRESETS[self.get_sensitivity()]

                    if diff >= threshold:
                        curr_hash = _compute_dhash(gray.astype(np.uint8))

                        # If current reel is locked, ignore replay/loop back to a known frame
                        if reel_locked and self._matches_locked_reel(curr_hash, locked_hashes):
                            prev_gray = gray
                            self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                            continue

                        # Genuine new reel swipe detected: unlock and watch 4 frames over 4.5s
                        reel_locked = False
                        locked_hashes = []
                        try:
                            frames, hashes, last_gray, completed = self._run_watch_window(
                                sct, region, bypass_context_check=False
                            )
                            if completed and frames:
                                reel_locked = True
                                locked_hashes = hashes
                                prev_gray = last_gray
                                self.frames_ready.emit(frames)
                            else:
                                # Aborted by pause, window switch, or force rescan
                                prev_gray = last_gray
                        except Exception:
                            if not error_reported:
                                error_reported = True
                                self.status_error.emit("Waiting for active screen...")
                            prev_gray = None
                            self._stop_event.wait(1.5)
                        continue

                    prev_gray = gray
                    self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
        except Exception as exc:
            self.status_error.emit(f"Watcher stopped: {exc}")
