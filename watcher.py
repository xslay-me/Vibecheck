"""Context-aware background screen watcher with dynamic multi-monitor capture."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import io
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import mss
import numpy as np
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

import config

_MONITOR_DEFAULTTONEAREST = 2
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.wintypes.DWORD),
    ]


@dataclass(frozen=True)
class ForegroundWindowContext:
    """Snapshot of the active Windows foreground window and its screen geometry."""

    title: str
    process_name: str
    window_rect: Optional[dict[str, int]] = None
    monitor_rect: Optional[dict[str, int]] = None


def _rect_to_dict(rect: _RECT) -> dict[str, int]:
    return {
        "left": int(rect.left),
        "top": int(rect.top),
        "width": max(0, int(rect.right - rect.left)),
        "height": max(0, int(rect.bottom - rect.top)),
    }


def _get_process_name_for_hwnd(user32, kernel32, hwnd: int) -> str:
    """Resolve the executable basename (e.g. 'chrome.exe') for a Win32 HWND."""
    pid = ctypes.wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""

    hproc = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        buf_len = ctypes.wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(buf_len)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def get_foreground_window_context() -> ForegroundWindowContext:
    """Inspect the active foreground window title, browser process, and monitor/window rect."""
    if sys.platform != "win32":
        return ForegroundWindowContext(title="", process_name="")

    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.GetForegroundWindow.restype = ctypes.wintypes.HWND
        user32.GetWindowTextLengthW.argtypes = [ctypes.wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [ctypes.wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetWindowRect.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(_RECT)]
        user32.GetWindowRect.restype = ctypes.wintypes.BOOL
        user32.MonitorFromWindow.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.DWORD]
        user32.MonitorFromWindow.restype = ctypes.wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [ctypes.wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        user32.GetMonitorInfoW.restype = ctypes.wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.POINTER(ctypes.wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = ctypes.wintypes.DWORD

        kernel32.OpenProcess.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.DWORD]
        kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [
            ctypes.wintypes.HANDLE,
            ctypes.wintypes.DWORD,
            ctypes.c_wchar_p,
            ctypes.POINTER(ctypes.wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = ctypes.wintypes.BOOL
        kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
        kernel32.CloseHandle.restype = ctypes.wintypes.BOOL

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ForegroundWindowContext(title="", process_name="")

        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            tbuf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, tbuf, length + 1)
            title = tbuf.value or ""

        proc_name = _get_process_name_for_hwnd(user32, kernel32, hwnd)

        win_rect: Optional[dict[str, int]] = None
        rc = _RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            win_rect = _rect_to_dict(rc)

        mon_rect: Optional[dict[str, int]] = None
        hmon = user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                mon_rect = _rect_to_dict(mi.rcMonitor)

        return ForegroundWindowContext(
            title=title,
            process_name=proc_name,
            window_rect=win_rect,
            monitor_rect=mon_rect,
        )
    except Exception:
        return ForegroundWindowContext(title="", process_name="")


def get_foreground_window_title() -> str:
    """Return the active Windows foreground window title, or empty string on error."""
    return get_foreground_window_context().title


def is_shortform_window(
    title: str,
    process_name: Optional[str] = None,
    keywords: tuple[str, ...] = config.ACTIVE_WINDOW_KEYWORDS,
    allowed_browsers: frozenset[str] = config.BROWSER_PROCESS_NAMES,
) -> bool:
    """Return True if foreground window is a known browser playing short-form video."""
    if not title:
        return False
    if process_name is not None:
        if not process_name or process_name.lower() not in allowed_browsers:
            return False
    lowered = title.lower()
    return any(kw.lower() in lowered for kw in keywords)


def _intersect_rects(a: dict[str, int], b: dict[str, int]) -> Optional[dict[str, int]]:
    """Return intersection of two {left, top, width, height} dicts, or None if disjoint."""
    left = max(a["left"], b["left"])
    top = max(a["top"], b["top"])
    right = min(a["left"] + a["width"], b["left"] + b["width"])
    bottom = min(a["top"] + a["height"], b["top"] + b["height"])
    if right <= left or bottom <= top:
        return None
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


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

    - Checks the Windows foreground window title and browser process before every tick.
    - Dynamically resolves the capture region from the active browser's monitor/window.
    - On a new reel swipe, collects 4 evenly spaced frames over `WATCH_DURATION_SECONDS`,
      automatically restarting the watch window if a mid-watch swipe jump occurs.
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
        window_context_provider: Optional[Callable[[], ForegroundWindowContext]] = None,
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
        self._title_provider = window_title_provider
        self._context_provider = window_context_provider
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
    def _build_capture_region(bounds: dict[str, int]) -> dict[str, int]:
        """Compute the center vertical video bounding box inside target monitor/window bounds."""
        area_w = bounds["width"]
        area_h = bounds["height"]
        cap_w = min(area_w, max(240, int(area_w * config.CAPTURE_REGION_WIDTH_RATIO)))
        cap_h = min(area_h, max(320, int(area_h * config.CAPTURE_REGION_HEIGHT_RATIO)))
        left = bounds["left"] + max(0, (area_w - cap_w) // 2)
        top = bounds["top"] + max(0, (area_h - cap_h) // 2)
        return {"left": left, "top": top, "width": cap_w, "height": cap_h}

    @staticmethod
    def _resolve_active_region(sct, ctx: ForegroundWindowContext) -> dict[str, int]:
        """Pick the best mss capture region using the foreground window/monitor dynamically."""
        monitors = sct.monitors
        fallback = monitors[1] if len(monitors) > 1 else monitors[0]
        target = fallback

        if ctx.monitor_rect and ctx.monitor_rect.get("width", 0) > 0:
            # Match against mss monitor list to respect current virtual-screen coordinates
            best_overlap = 0
            for mon in monitors[1:] or monitors:
                inter = _intersect_rects(mon, ctx.monitor_rect)
                if inter:
                    area = inter["width"] * inter["height"]
                    if area > best_overlap:
                        best_overlap = area
                        target = mon

        if ctx.window_rect and ctx.window_rect.get("width", 0) >= 240 and ctx.window_rect.get("height", 0) >= 320:
            inter = _intersect_rects(target, ctx.window_rect)
            if inter and inter["width"] >= 240 and inter["height"] >= 320:
                target = inter

        return ScreenWatcher._build_capture_region(target)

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

    def _get_window_context(self) -> ForegroundWindowContext:
        """Obtain current foreground window context via injected test hook or Win32."""
        if self._context_provider is not None:
            return self._context_provider()
        if self._title_provider is not None:
            return ForegroundWindowContext(title=self._title_provider(), process_name="chrome.exe")
        return get_foreground_window_context()

    def _is_context_valid(
        self,
        last_was_active: bool,
        ctx: Optional[ForegroundWindowContext] = None,
    ) -> tuple[bool, ForegroundWindowContext]:
        """Validate foreground browser + short-form keyword, ignoring VibeCheck itself."""
        ctx = ctx or self._get_window_context()
        if ctx.title.strip().lower() == "vibecheck":
            return last_was_active, ctx
        return is_shortform_window(ctx.title, process_name=ctx.process_name), ctx

    def _run_watch_window(
        self,
        sct,
        region_resolver: Callable[[ForegroundWindowContext], dict[str, int]],
        bypass_context_check: bool = False,
        initial_ctx: Optional[ForegroundWindowContext] = None,
    ) -> tuple[list[bytes], list[int], Optional[np.ndarray], bool]:
        """Collect 4 evenly spaced frames over WATCH_DURATION_SECONDS with progress updates.

        Automatically restarts from 0% if a sharp mid-watch swipe jump (`diff >= threshold`)
        occurs after the initial reel settles, preventing mixed frames from two reels.
        """
        scale = self._watch_duration / config.WATCH_DURATION_SECONDS
        capture_offsets = [t * scale for t in config.WATCH_FRAME_TIMESTAMPS]
        mid_check_interval = min(config.WATCH_MID_SWIPE_CHECK_SEC * scale, self._watch_duration / 4.0)

        frames: list[bytes] = []
        hashes: list[int] = []
        last_gray: Optional[np.ndarray] = None
        baseline_watch_gray: Optional[np.ndarray] = None
        last_mid_check_at: float = 0.0
        active_ctx = initial_ctx or self._get_window_context()

        self.watch_started.emit()
        self.watch_progress.emit(0.0)

        start = time.monotonic()
        next_idx = 0
        progress_step = min(config.WATCH_PROGRESS_INTERVAL_SEC, self._watch_duration / 20.0)

        while not self._stop_event.is_set():
            if not bypass_context_check:
                if self.is_paused():
                    return [], [], last_gray, False
                ctx = self._get_window_context()
                valid, ctx = self._is_context_valid(True, ctx)
                if not valid:
                    return [], [], last_gray, False
                if ctx.title.strip().lower() != "vibecheck":
                    active_ctx = ctx

            if self._force_event.is_set():
                return [], [], last_gray, False

            elapsed = time.monotonic() - start
            progress = min(1.0, elapsed / self._watch_duration)
            self.watch_progress.emit(progress)

            region = region_resolver(active_ctx)
            threshold = config.SWIPE_SENSITIVITY_PRESETS[self.get_sensitivity()]

            # Mid-watch double-swipe detection once frame 0 has settled
            if (
                next_idx >= 1
                and baseline_watch_gray is not None
                and (elapsed - last_mid_check_at) >= mid_check_interval
                and not (next_idx < len(capture_offsets) and elapsed >= capture_offsets[next_idx])
            ):
                gray_check, _ = self._grab_downsampled_gray(sct, region)
                last_mid_check_at = elapsed
                if gray_check.shape == baseline_watch_gray.shape:
                    mid_diff = float(np.mean(np.abs(gray_check - baseline_watch_gray)))
                    if mid_diff >= threshold:
                        # Sharp swipe mid-watch: restart watch sequence cleanly on the new reel
                        frames.clear()
                        hashes.clear()
                        next_idx = 0
                        baseline_watch_gray = None
                        last_gray = gray_check
                        last_mid_check_at = 0.0
                        start = time.monotonic()
                        self.watch_started.emit()
                        self.watch_progress.emit(0.0)
                        self._stop_event.wait(progress_step)
                        continue
                baseline_watch_gray = gray_check

            if next_idx < len(capture_offsets) and elapsed >= capture_offsets[next_idx]:
                gray, shot = self._grab_downsampled_gray(sct, region)
                if (
                    next_idx >= 1
                    and baseline_watch_gray is not None
                    and gray.shape == baseline_watch_gray.shape
                    and float(np.mean(np.abs(gray - baseline_watch_gray))) >= threshold
                ):
                    # Sharp swipe right on a capture boundary: restart cleanly on new reel
                    frames.clear()
                    hashes.clear()
                    next_idx = 0
                    baseline_watch_gray = None
                    last_gray = gray
                    last_mid_check_at = 0.0
                    start = time.monotonic()
                    self.watch_started.emit()
                    self.watch_progress.emit(0.0)
                    self._stop_event.wait(progress_step)
                    continue

                last_gray = gray
                baseline_watch_gray = gray
                last_mid_check_at = elapsed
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
        """Poll foreground window and dynamic screen region to watch one reel per swipe."""
        prev_gray: Optional[np.ndarray] = None
        last_region: Optional[dict[str, int]] = None
        reel_locked: bool = False
        locked_hashes: list[int] = []
        was_active_context: Optional[bool] = None
        last_valid_ctx: Optional[ForegroundWindowContext] = None
        error_reported: bool = False

        try:
            with self._mss_factory() as sct:
                def resolve_region(ctx: ForegroundWindowContext) -> dict[str, int]:
                    return self._resolve_active_region(sct, ctx)

                while not self._stop_event.is_set():
                    # Manual Force Re-scan runs regardless of lock or context
                    if self._force_event.is_set():
                        self._force_event.clear()
                        if self._stop_event.is_set():
                            break
                        reel_locked = False
                        locked_hashes = []
                        ctx = last_valid_ctx or self._get_window_context()
                        try:
                            frames, hashes, last_gray, completed = self._run_watch_window(
                                sct,
                                resolve_region,
                                bypass_context_check=True,
                                initial_ctx=ctx,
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

                    # Step 1: Context-aware foreground browser + short-form filter
                    active_now, ctx = self._is_context_valid(bool(was_active_context))
                    if not active_now:
                        if was_active_context is not False:
                            was_active_context = False
                            prev_gray = None
                            last_region = None
                            reel_locked = False
                            locked_hashes = []
                            error_reported = False
                            self.inactive_context.emit()
                        self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                        continue

                    if ctx.title.strip().lower() != "vibecheck":
                        last_valid_ctx = ctx

                    if was_active_context is not True:
                        was_active_context = True
                        prev_gray = None
                        self.context_active.emit()

                    # Step 2: Dynamically resolve active monitor/window region & sample
                    region = resolve_region(last_valid_ctx or ctx)
                    if last_region != region:
                        # Window moved/resized or DPI/monitor changed; reset diff baseline cleanly
                        last_region = region
                        prev_gray = None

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

                        if reel_locked and self._matches_locked_reel(curr_hash, locked_hashes):
                            prev_gray = gray
                            self._stop_event.wait(config.SAMPLE_INTERVAL_SEC)
                            continue

                        reel_locked = False
                        locked_hashes = []
                        try:
                            frames, hashes, last_gray, completed = self._run_watch_window(
                                sct,
                                resolve_region,
                                bypass_context_check=False,
                                initial_ctx=last_valid_ctx or ctx,
                            )
                            if completed and frames:
                                reel_locked = True
                                locked_hashes = hashes
                                prev_gray = last_gray
                                self.frames_ready.emit(frames)
                            else:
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
