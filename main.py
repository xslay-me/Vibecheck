"""Entry point for VibeCheck desktop companion app."""

from __future__ import annotations

import os
import sys
import traceback

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

import config
from config import DetectionState
from detector import DetectorWorker
from watcher import ScreenWatcher
from widget import VibeCheckWidget


def _verify_mascot_assets() -> None:
    """Ensure all 4 Milo mascot image files exist before starting the UI."""
    missing = [
        f"{state.value}: {path}"
        for state, path in config.MASCOT_IMAGES.items()
        if not path.exists()
    ]
    if missing:
        raise FileNotFoundError(
            "One or more Milo mascot assets could not be found:\n" + "\n".join(missing)
        )


def main() -> int:
    """Initialize Qt application, frosted-white pill widget, watcher, and detector."""
    if hasattr(Qt.HighDpiScaleFactorRoundingPolicy, "PassThrough"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QApplication(sys.argv)
    app.setApplicationName("VibeCheck")
    app.setQuitOnLastWindowClosed(True)

    try:
        _verify_mascot_assets()
        widget = VibeCheckWidget(
            mock_mode=config.MOCK_MODE,
            sensitivity=config.DEFAULT_SENSITIVITY,
        )
    except Exception as exc:
        QMessageBox.critical(
            None,
            "VibeCheck Startup Error",
            f"Could not initialize VibeCheck:\n{exc}",
        )
        return 1

    watcher = ScreenWatcher(sensitivity=config.DEFAULT_SENSITIVITY)
    detector = DetectorWorker(mock_mode=config.MOCK_MODE)

    # Wire context-aware watcher -> widget & detector
    watcher.context_active.connect(lambda: widget.set_context_active(True))
    watcher.inactive_context.connect(lambda: widget.set_context_active(False))
    watcher.watch_started.connect(widget.start_watch_sequence)
    watcher.watch_progress.connect(widget.set_watch_progress)
    watcher.scan_skipped.connect(widget.restore_after_skipped_scan)
    watcher.frames_ready.connect(detector.submit_frames)
    watcher.status_error.connect(
        lambda msg: widget.set_detection_state(DetectionState.IDLE, caption_text=msg)
    )

    # Wire detector -> widget
    detector.analysis_started.connect(widget.set_analyzing)
    detector.result_ready.connect(widget.apply_result)

    # Wire widget micro-interactions -> workers
    widget.pause_toggled.connect(watcher.set_paused)
    widget.rescan_requested.connect(watcher.force_rescan)
    widget.mode_changed.connect(detector.set_mock_mode)
    widget.api_key_updated.connect(detector.set_api_key)
    widget.sensitivity_changed.connect(watcher.set_sensitivity)

    def shutdown() -> None:
        watcher.stop()
        detector.stop()
        watcher.wait(2000)
        detector.wait(2000)
        app.quit()

    widget.quit_requested.connect(shutdown)
    app.aboutToQuit.connect(lambda: (watcher.stop(), detector.stop()))

    widget.show()
    detector.start()
    watcher.start()

    if os.environ.get("GEMINI_API_KEY") and not config.GEMINI_API_KEY:
        detector.set_api_key(os.environ["GEMINI_API_KEY"])

    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
