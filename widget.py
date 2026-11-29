"""Frosted-white glassmorphic floating pill widget and Milo avatar UI for VibeCheck."""

from __future__ import annotations

import math
import os
from typing import Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMenu,
    QPushButton,
    QWidget,
)

import config
from config import DetectionState
from detector import DetectionResult
from glass_effects import configure_translucent_pill


def _resolve_ui_font(pixel_size: float, weight: QFont.Weight) -> QFont:
    """Select the cleanest available modern sans-serif UI font on Windows."""
    available = set(QFontDatabase.families())
    for candidate in ("Segoe UI Variable Text", "Segoe UI Variable", "Inter", "Segoe UI"):
        if candidate in available:
            font = QFont(candidate)
            break
    else:
        font = QFont()

    font.setPointSizeF(pixel_size * 72.0 / 96.0)
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def _crop_square_pixmap(source: QPixmap, target_px: int) -> QPixmap:
    """Center-crop and scale a QPixmap smoothly into a target_px square."""
    if source.isNull():
        return QPixmap()
    side = min(source.width(), source.height())
    x = (source.width() - side) // 2
    y = (source.height() - side) // 2
    cropped = source.copy(x, y, side, side)
    return cropped.scaled(
        target_px,
        target_px,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )


class _HoverControlsBar(QWidget):
    """Light frosted-glass action bar for Pause/Resume, Force Re-scan, and Close."""

    pause_clicked = pyqtSignal()
    rescan_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(5)

        self.btn_pause = self._make_icon_button("⏸", "Pause watching")
        self.btn_rescan = self._make_icon_button("↻", "Force re-scan reel")
        self.btn_close = self._make_icon_button("×", "Quit VibeCheck", is_danger=True)

        self.btn_pause.clicked.connect(self.pause_clicked.emit)
        self.btn_rescan.clicked.connect(self.rescan_clicked.emit)
        self.btn_close.clicked.connect(self.close_clicked.emit)

        layout.addWidget(self.btn_pause)
        layout.addWidget(self.btn_rescan)
        layout.addWidget(self.btn_close)
        self.adjustSize()

    @staticmethod
    def _make_icon_button(symbol: str, tooltip: str, is_danger: bool = False) -> QPushButton:
        btn = QPushButton(symbol)
        btn.setFixedSize(22, 22)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setToolTip(tooltip)
        hover_bg = "rgba(225, 29, 72, 0.14)" if is_danger else "rgba(2, 132, 199, 0.14)"
        hover_border = "rgba(225, 29, 72, 0.45)" if is_danger else "rgba(2, 132, 199, 0.42)"
        hover_color = "#E11D48" if is_danger else "#0284C7"
        btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(241, 245, 249, 230);
                color: #334155;
                border: 1px solid rgba(203, 213, 225, 0.85);
                border-radius: 11px;
                font-family: "Segoe UI Symbol", "Segoe UI";
                font-size: 11px;
                font-weight: 600;
                padding: 0px;
                margin: 0px;
            }}
            QPushButton:hover {{
                background-color: {hover_bg};
                border-color: {hover_border};
                color: {hover_color};
            }}
            QPushButton:pressed {{
                background-color: rgba(226, 232, 240, 245);
            }}
            """
        )
        return btn

    def set_paused_visual(self, paused: bool) -> None:
        """Switch Pause/Resume glyph and tooltip."""
        if paused:
            self.btn_pause.setText("▶")
            self.btn_pause.setToolTip("Resume watching")
        else:
            self.btn_pause.setText("⏸")
            self.btn_pause.setToolTip("Pause watching")

    def paintEvent(self, event) -> None:
        """Draw a luminous frosted-white backdrop behind the hover buttons."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        path = QPainterPath()
        radius = rect.height() / 2.0
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, QColor(255, 255, 255, 238))
        painter.setPen(QPen(QColor(203, 213, 225, 215), 1.0))
        painter.drawPath(path)


class VibeCheckWidget(QWidget):
    """Frosted-white glassmorphic pill widget featuring Milo and live watch progress."""

    pause_toggled = pyqtSignal(bool)
    rescan_requested = pyqtSignal()
    mode_changed = pyqtSignal(bool)  # True = mock mode, False = live Gemini
    api_key_updated = pyqtSignal(str)
    sensitivity_changed = pyqtSignal(str)
    quit_requested = pyqtSignal()

    def __init__(
        self,
        mock_mode: bool = config.MOCK_MODE,
        sensitivity: str = config.DEFAULT_SENSITIVITY,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)

        self._state: DetectionState = DetectionState.IDLE
        self._paused: bool = False
        self._context_active: bool = False
        self._mock_mode: bool = mock_mode
        self._sensitivity: str = sensitivity
        self._primary_text: str = config.STATE_DEFAULT_TITLES[DetectionState.IDLE]
        self._caption_text: str = config.STATE_DEFAULT_CAPTIONS[DetectionState.IDLE]
        self._last_result: Optional[DetectionResult] = None
        self._manual_rescan_pending: bool = False
        self._active_scan_id: int = 0
        self._min_valid_scan_id: int = 0
        self._last_applied_scan_id: int = 0

        self._drag_active: bool = False
        self._drag_offset: QPoint = QPoint()
        self._has_custom_position: bool = False

        # Ring, title color, and watch progress animation state
        self._ring_color: QColor = QColor(config.STATE_RING_COLORS[DetectionState.IDLE])
        self._ring_start_color: QColor = QColor(self._ring_color)
        self._ring_target_color: QColor = QColor(self._ring_color)
        self._title_color: QColor = QColor(config.STATE_TITLE_COLORS[DetectionState.IDLE])
        self._watch_progress: float = 0.0
        self._pulse_phase: float = 0.0

        # Clean translucent pill window (no DWM square backdrop artifacts)
        configure_translucent_pill(self)
        self.setMouseTracking(True)
        self.setFixedSize(config.PILL_WIDTH, config.PILL_HEIGHT)
        self.setWindowTitle("VibeCheck")

        # High-contrast typography
        self._title_font = _resolve_ui_font(13.5, QFont.Weight.Bold)
        self._caption_font = _resolve_ui_font(10.5, QFont.Weight.Medium)

        # Load and cache Milo avatar assets (static + optional animated GIF via QMovie)
        self._avatar_pixmaps: dict[DetectionState, QPixmap] = {}
        self._avatar_movies: dict[DetectionState, QMovie] = {}
        self._load_mascot_assets()

        # Smooth ring color transition animation
        self._color_anim = QVariantAnimation(self)
        self._color_anim.setDuration(260)
        self._color_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._color_anim.setStartValue(0.0)
        self._color_anim.setEndValue(1.0)
        self._color_anim.valueChanged.connect(self._on_color_step)

        # Smooth watch-progress smoothing animation
        self._progress_anim = QVariantAnimation(self)
        self._progress_anim.setDuration(90)
        self._progress_anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._progress_anim.valueChanged.connect(self._on_progress_step)

        # Gentle glow pulse animation during SCANNING
        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setDuration(1400)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.valueChanged.connect(self._on_pulse_step)

        # Hover controls overlay
        self._hover_bar = _HoverControlsBar(self)
        bar_x = config.PILL_WIDTH - self._hover_bar.width() - 8
        bar_y = (config.PILL_HEIGHT - self._hover_bar.height()) // 2
        self._hover_bar.move(bar_x, bar_y)
        self._hover_bar.hide()

        self._hover_opacity = QGraphicsOpacityEffect(self._hover_bar)
        self._hover_opacity.setOpacity(0.0)
        self._hover_bar.setGraphicsEffect(self._hover_opacity)

        self._hover_fade = QPropertyAnimation(self._hover_opacity, b"opacity", self)
        self._hover_fade.setDuration(160)
        self._hover_fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_fade.finished.connect(self._on_hover_fade_finished)

        self._hover_bar.pause_clicked.connect(self._toggle_pause)
        self._hover_bar.rescan_clicked.connect(self._on_rescan_clicked)
        self._hover_bar.close_clicked.connect(self.quit_requested.emit)

        self.move_to_bottom_right()

    def _load_mascot_assets(self) -> None:
        """Preload Milo's 4 mascot images/GIFs at HiDPI resolution for crisp 48x48 rendering."""
        screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        target_px = max(96, int(math.ceil(config.AVATAR_SIZE * max(dpr, 2.0))))

        for state, asset_path in config.MASCOT_IMAGES.items():
            if not asset_path.exists():
                raise FileNotFoundError(
                    f"Missing Milo mascot asset for '{state.value}': {asset_path}"
                )

            if asset_path.suffix.lower() == ".gif":
                movie = QMovie(str(asset_path))
                movie.setScaledSize(QSize(target_px, target_px))
                movie.frameChanged.connect(self._on_movie_frame)
                self._avatar_movies[state] = movie
            else:
                pix = QPixmap(str(asset_path))
                if pix.isNull():
                    raise ValueError(f"Failed to decode Milo mascot image: {asset_path}")
                cropped = _crop_square_pixmap(pix, target_px)
                cropped.setDevicePixelRatio(max(dpr, 2.0))
                self._avatar_pixmaps[state] = cropped

    def _on_movie_frame(self) -> None:
        if self._state in self._avatar_movies:
            self.update()

    def move_to_bottom_right(self) -> None:
        """Place the floating pill cleanly in the bottom-right work area of the primary screen."""
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.right() - self.width() - config.SCREEN_MARGIN_RIGHT + 1
        y = avail.bottom() - self.height() - config.SCREEN_MARGIN_BOTTOM + 1
        self.move(x, y)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._has_custom_position:
            self.move_to_bottom_right()

    def set_detection_state(
        self,
        state: DetectionState,
        primary_text: Optional[str] = None,
        caption_text: Optional[str] = None,
    ) -> None:
        """Transition Milo's avatar, ring color, typography color, and text smoothly."""
        prev_movie = self._avatar_movies.get(self._state)
        if prev_movie and self._state != state:
            prev_movie.stop()

        self._state = state
        new_movie = self._avatar_movies.get(state)
        if new_movie:
            new_movie.start()

        self._primary_text = (
            primary_text if primary_text is not None else config.STATE_DEFAULT_TITLES[state]
        )
        self._caption_text = (
            caption_text if caption_text is not None else config.STATE_DEFAULT_CAPTIONS[state]
        )
        self._title_color = QColor(config.STATE_TITLE_COLORS[state])

        # Animate ring color transition
        self._ring_start_color = QColor(self._ring_color)
        self._ring_target_color = QColor(config.STATE_RING_COLORS[state])
        self._color_anim.stop()
        self._color_anim.start()

        # Stop any active progress tween before changing state
        self._progress_anim.stop()

        if state == DetectionState.SCANNING:
            if self._pulse_anim.state() != QVariantAnimation.State.Running:
                self._pulse_anim.start()
        else:
            self._pulse_anim.stop()
            self._pulse_phase = 0.0
            self._watch_progress = 0.0

        self.update()

    def set_context_active(self, active: bool) -> None:
        """Respond to foreground window transitions between Shorts/Reels and other apps."""
        self._context_active = active
        if self._paused:
            return
        if active:
            if self._last_result is not None:
                self.apply_result(self._last_result)
            else:
                self.set_detection_state(
                    DetectionState.IDLE,
                    primary_text="Watching Reel...",
                    caption_text="Ready for next swipe",
                )
        else:
            self._manual_rescan_pending = False
            self._min_valid_scan_id = max(self._min_valid_scan_id, self._active_scan_id + 1)
            self._last_result = None
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Standby",
                caption_text="Open Shorts or Reels",
            )

    def start_watch_sequence(self) -> None:
        """Enter the 4.5-second multi-frame watch state with progress arc at 0%."""
        self._active_scan_id += 1
        self._progress_anim.stop()
        self._watch_progress = 0.0
        self.set_detection_state(
            DetectionState.SCANNING,
            primary_text="Watching Reel...",
            caption_text="Watching half the reel...",
        )

    def set_watch_progress(self, progress: float) -> None:
        """Smoothly update the circular progress arc (0.0 -> 1.0) during the watch window."""
        clamped = max(0.0, min(1.0, float(progress)))
        if self._state != DetectionState.SCANNING:
            self.set_detection_state(
                DetectionState.SCANNING,
                primary_text="Watching Reel...",
                caption_text="Watching half the reel...",
            )
        self._progress_anim.stop()
        self._progress_anim.setStartValue(self._watch_progress)
        self._progress_anim.setEndValue(clamped)
        self._progress_anim.start()

    def set_analyzing(self) -> None:
        """Display the brief post-watch multi-frame forensic analysis status."""
        self._progress_anim.stop()
        self._watch_progress = 1.0
        self.set_detection_state(
            DetectionState.SCANNING,
            primary_text="Analyzing...",
            caption_text="Checking 4 temporal frames",
        )

    def mark_scan_submitted(self, scan_id: int) -> None:
        """Record the latest scan_id dispatched to DetectorWorker."""
        self._active_scan_id = max(self._active_scan_id, scan_id)

    def invalidate_pending_scans(self) -> None:
        """Reject any earlier in-flight scan verdicts until a newer scan runs."""
        self._min_valid_scan_id = max(self._min_valid_scan_id, self._active_scan_id + 1)

    def apply_result(self, result: DetectionResult) -> None:
        """Apply a DetectionResult emitted by DetectorWorker, ignoring stale/paused verdicts."""
        if self._paused:
            return
        if not self._context_active and not self._manual_rescan_pending:
            return
        if result.scan_id and (
            result.scan_id < self._min_valid_scan_id
            or result.scan_id < self._last_applied_scan_id
        ):
            return

        self._manual_rescan_pending = False
        if result.scan_id:
            self._last_applied_scan_id = result.scan_id

        if result.is_error:
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Standby" if not self._context_active else "Watching Reel...",
                caption_text=result.reason,
            )
            return

        self._last_result = result
        if result.state == DetectionState.REAL:
            title = f"Real • {result.confidence}%"
        elif result.state == DetectionState.AI:
            title = f"AI Gen • {result.confidence}%"
        else:
            title = config.STATE_DEFAULT_TITLES[result.state]

        self.set_detection_state(result.state, primary_text=title, caption_text=result.reason)

    def restore_after_skipped_scan(self) -> None:
        """Return cleanly to prior state if a watch sequence was skipped or recovered."""
        if self._paused:
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Paused",
                caption_text="Screen watching paused",
            )
        elif not self._context_active:
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Standby",
                caption_text="Open Shorts or Reels",
            )
        elif self._last_result is not None:
            self.apply_result(self._last_result)
        else:
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Watching Reel...",
                caption_text="Ready for next swipe",
            )

    def _on_color_step(self, value: float) -> None:
        t = float(value)
        r = int(self._ring_start_color.red() + (self._ring_target_color.red() - self._ring_start_color.red()) * t)
        g = int(self._ring_start_color.green() + (self._ring_target_color.green() - self._ring_start_color.green()) * t)
        b = int(self._ring_start_color.blue() + (self._ring_target_color.blue() - self._ring_start_color.blue()) * t)
        self._ring_color = QColor(r, g, b)
        self.update()

    def _on_progress_step(self, value: float) -> None:
        self._watch_progress = float(value)
        self.update()

    def _on_pulse_step(self, value: float) -> None:
        self._pulse_phase = float(value)
        self.update()

    def _on_hover_fade_finished(self) -> None:
        if self._hover_opacity.opacity() <= 0.01:
            self._hover_bar.hide()

    def set_paused(self, paused: bool) -> None:
        """Set pause state consistently across UI controls, scan state, and signals."""
        if self._paused == paused:
            return
        self._paused = paused
        self._hover_bar.set_paused_visual(paused)
        if paused:
            self._manual_rescan_pending = False
            self._min_valid_scan_id = max(self._min_valid_scan_id, self._active_scan_id + 1)
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Paused",
                caption_text="Screen watching paused",
            )
        else:
            self.restore_after_skipped_scan()
        self.pause_toggled.emit(paused)

    def _toggle_pause(self) -> None:
        self.set_paused(not self._paused)

    def _on_rescan_clicked(self) -> None:
        if self._paused:
            self.set_paused(False)
        self._manual_rescan_pending = True
        self.start_watch_sequence()
        self.rescan_requested.emit()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._hover_bar.show()
        self._hover_bar.raise_()
        self._hover_fade.stop()
        self._hover_fade.setStartValue(self._hover_opacity.opacity())
        self._hover_fade.setEndValue(1.0)
        self._hover_fade.start()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._hover_fade.stop()
        self._hover_fade.setStartValue(self._hover_opacity.opacity())
        self._hover_fade.setEndValue(0.0)
        self._hover_fade.start()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_active = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_active and (event.buttons() & Qt.MouseButton.LeftButton):
            self._has_custom_position = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_active:
            self._drag_active = False
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            event.accept()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        """Display a crisp frosted-white right-click context menu."""
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: rgba(255, 255, 255, 246);
                color: #0F172A;
                border: 1px solid rgba(203, 213, 225, 0.92);
                border-radius: 12px;
                padding: 5px 4px;
                font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 22px 6px 14px;
                border-radius: 7px;
                margin: 1px 4px;
            }
            QMenu::item:selected {
                background-color: rgba(2, 132, 199, 0.12);
                color: #0284C7;
            }
            QMenu::separator {
                height: 1px;
                background: rgba(203, 213, 225, 0.70);
                margin: 4px 10px;
            }
            """
        )

        act_mock = menu.addAction("Mock Mode (Offline Demo)")
        act_mock.setCheckable(True)
        act_mock.setChecked(self._mock_mode)

        act_live = menu.addAction("Live Gemini Vision API")
        act_live.setCheckable(True)
        act_live.setChecked(not self._mock_mode)

        act_set_key = menu.addAction("Set Gemini API Key...")

        menu.addSeparator()

        sens_menu = menu.addMenu("Swipe Sensitivity")
        sens_menu.setStyleSheet(menu.styleSheet())
        sens_actions = {}
        for key, label in (
            ("high", "High (Subtle swipes)"),
            ("medium", "Medium (Balanced)"),
            ("low", "Low (Large jumps)"),
        ):
            act = sens_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._sensitivity == key)
            sens_actions[act] = key

        menu.addSeparator()
        act_pause = menu.addAction("Resume Watching" if self._paused else "Pause Watching")
        act_rescan = menu.addAction("Force Re-scan Now")
        act_reset_pos = menu.addAction("Snap to Bottom-Right")
        menu.addSeparator()
        act_quit = menu.addAction("Quit VibeCheck")

        chosen = menu.exec(global_pos)
        if chosen is None:
            return

        if chosen == act_mock and not self._mock_mode:
            self._mock_mode = True
            self.mode_changed.emit(True)
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text=self._primary_text,
                caption_text="Mock mode enabled",
            )
        elif chosen == act_live and self._mock_mode:
            self._switch_to_live_mode()
        elif chosen == act_set_key:
            self._prompt_api_key()
        elif chosen in sens_actions:
            new_sens = sens_actions[chosen]
            self._sensitivity = new_sens
            self.sensitivity_changed.emit(new_sens)
        elif chosen == act_pause:
            self._toggle_pause()
        elif chosen == act_rescan:
            self._on_rescan_clicked()
        elif chosen == act_reset_pos:
            self._has_custom_position = False
            self.move_to_bottom_right()
        elif chosen == act_quit:
            self.quit_requested.emit()

    def _switch_to_live_mode(self) -> None:
        has_key = bool(config.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "").strip())
        if not has_key:
            if not self._prompt_api_key():
                return
        self._mock_mode = False
        self.mode_changed.emit(False)
        self.set_detection_state(
            DetectionState.IDLE,
            primary_text="Watching Reel..." if self._context_active else "Standby",
            caption_text="Live Gemini Vision active",
        )

    def _prompt_api_key(self) -> bool:
        """Show a password-masked dialog, persist to user_config.json, and auto-enable Live Mode."""
        dialog = QInputDialog(self)
        dialog.setWindowTitle("Gemini API Key")
        dialog.setLabelText(
            "Enter your Google AI Studio API key:\n(Get one free at aistudio.google.com)"
        )
        dialog.setTextEchoMode(QLineEdit.EchoMode.Password)
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        screen = QApplication.primaryScreen()
        if screen is not None:
            dialog.adjustSize()
            center = screen.availableGeometry().center()
            dialog.move(center.x() - dialog.width() // 2, center.y() - dialog.height() // 2)

        ok = dialog.exec() == QInputDialog.DialogCode.Accepted
        key = dialog.textValue()
        if ok and key.strip():
            cleaned = key.strip()
            config.GEMINI_API_KEY = cleaned

            # Persist to user_config.json so the key survives restarts
            user_cfg = config.load_user_config()
            user_cfg["GEMINI_API_KEY"] = cleaned
            user_cfg["MOCK_MODE"] = False
            config.save_user_config(user_cfg)

            # Auto-switch to Live Mode
            config.MOCK_MODE = False
            self._mock_mode = False
            self.mode_changed.emit(False)
            self.api_key_updated.emit(cleaned)
            self.set_detection_state(
                DetectionState.IDLE,
                primary_text="Watching Reel..." if self._context_active else "Standby",
                caption_text="Live Gemini Vision active",
            )
            return True
        return False

    def paintEvent(self, event) -> None:
        """Render the frosted-white pearl pill, crisp border, Milo avatar, progress arc, and text."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        w = float(self.width())
        h = float(self.height())

        # Inset 1.0px so outer border & anti-aliasing remain 100% crisp inside 256x64
        pill_rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        pill_radius = (h - 2.0) / 2.0
        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill_rect, pill_radius, pill_radius)

        painter.save()
        painter.setClipPath(pill_path)

        # 1. Multi-layered luminous frosted-white pearl glass gradient
        bg_grad = QLinearGradient(0.0, pill_rect.top(), 0.0, pill_rect.bottom())
        bg_grad.setColorAt(0.0, QColor(255, 255, 255, 235))
        bg_grad.setColorAt(1.0, QColor(244, 247, 252, 225))
        painter.fillPath(pill_path, bg_grad)

        # 2. Subtle left-edge ambient state tint matching Milo's current state
        pulse_boost = 0.0
        if self._state == DetectionState.SCANNING:
            pulse_boost = 0.5 - 0.5 * math.cos(self._pulse_phase * 2.0 * math.pi)
        tint_alpha = int(28 + 18 * pulse_boost) if self._state != DetectionState.IDLE else 16

        left_tint = QRadialGradient(32.0, h / 2.0, 120.0)
        c_tint = QColor(self._ring_color)
        c_tint.setAlpha(tint_alpha)
        left_tint.setColorAt(0.0, c_tint)
        left_tint.setColorAt(0.6, QColor(self._ring_color.red(), self._ring_color.green(), self._ring_color.blue(), int(tint_alpha * 0.25)))
        left_tint.setColorAt(1.0, QColor(self._ring_color.red(), self._ring_color.green(), self._ring_color.blue(), 0))
        painter.fillPath(pill_path, left_tint)

        # 3. Subtle top pearl gloss sheen
        sheen = QLinearGradient(0.0, pill_rect.top(), 0.0, h * 0.48)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 165))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(pill_rect.left(), pill_rect.top(), pill_rect.width(), h * 0.48), sheen)

        painter.restore()

        # 4. Crisp inner white highlight rim (rgba(255, 255, 255, 0.95))
        inner_rect = pill_rect.adjusted(1.1, 1.1, -1.1, -1.1)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner_rect, pill_radius - 1.1, pill_radius - 1.1)
        painter.setPen(QPen(QColor(255, 255, 255, 242), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(inner_path)

        # 5. Cool-silver outer glass border (1.2px rgba(203, 213, 225, 0.85))
        painter.setPen(QPen(QColor(203, 213, 225, 217), 1.2))
        painter.drawPath(pill_path)

        # 6. Left: Milo Avatar Pod (48x48) + animated circular progress / verdict ring
        avatar_size = float(config.AVATAR_SIZE)
        avatar_x = 8.0
        avatar_y = (h - avatar_size) / 2.0
        avatar_rect = QRectF(avatar_x, avatar_y, avatar_size, avatar_size)

        # Soft ambient halo around avatar ring
        halo_alpha = int(42 + 48 * pulse_boost) if self._state == DetectionState.SCANNING else 36
        halo_color = QColor(self._ring_color)
        halo_color.setAlpha(halo_alpha)
        painter.setPen(QPen(halo_color, config.RING_WIDTH + 2.4))
        painter.drawEllipse(avatar_rect)

        # Circular avatar crop
        avatar_clip = QPainterPath()
        avatar_clip.addEllipse(avatar_rect.adjusted(1.6, 1.6, -1.6, -1.6))
        painter.save()
        painter.setClipPath(avatar_clip)
        painter.fillPath(avatar_clip, QColor(241, 245, 249, 255))

        movie = self._avatar_movies.get(self._state)
        if movie and not movie.currentPixmap().isNull():
            frame_pix = _crop_square_pixmap(movie.currentPixmap(), int(avatar_size * 2))
            painter.drawPixmap(avatar_rect.toRect(), frame_pix)
        else:
            pix = self._avatar_pixmaps.get(self._state)
            if pix and not pix.isNull():
                painter.drawPixmap(avatar_rect.toRect(), pix)
        painter.restore()

        if self._state == DetectionState.SCANNING:
            # Track ring + glowing animated circular progress arc (0 -> 360 deg)
            track_pen = QPen(QColor(2, 132, 199, 48), config.RING_WIDTH)
            painter.setPen(track_pen)
            painter.drawEllipse(avatar_rect)

            span_deg = max(12.0, self._watch_progress * 360.0)
            arc_pen = QPen(QColor("#0284C7"), config.RING_WIDTH + 0.4)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.drawArc(avatar_rect, 90 * 16, -int(round(span_deg * 16)))
        else:
            ring_pen = QPen(self._ring_color, config.RING_WIDTH)
            ring_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(ring_pen)
            painter.drawEllipse(avatar_rect)

        # 7. Center/Right: Status Dot + High-Contrast Dark-Ink Readout
        text_left = int(avatar_x + avatar_size + 12)
        text_right = int(w - 14)
        avail_w = max(40, text_right - text_left)

        # Tiny tinted status dot beside title
        dot_radius = 3.2
        dot_cx = float(text_left) + dot_radius
        dot_cy = 23.0
        dot_halo = QColor(self._ring_color)
        dot_halo.setAlpha(60)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_halo)
        painter.drawEllipse(QRectF(dot_cx - 5.2, dot_cy - 5.2, 10.4, 10.4))
        painter.setBrush(self._ring_color)
        painter.drawEllipse(QRectF(dot_cx - dot_radius, dot_cy - dot_radius, dot_radius * 2, dot_radius * 2))

        title_x = int(text_left + 12)
        title_avail = max(30, text_right - title_x)
        painter.setFont(self._title_font)
        fm_title = QFontMetrics(self._title_font)
        elided_title = fm_title.elidedText(self._primary_text, Qt.TextElideMode.ElideRight, title_avail)
        painter.setPen(self._title_color)
        title_rect = QRectF(float(title_x), 13.0, float(title_avail), 20.0)
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

        painter.setFont(self._caption_font)
        fm_cap = QFontMetrics(self._caption_font)
        elided_cap = fm_cap.elidedText(self._caption_text, Qt.TextElideMode.ElideRight, avail_w)
        painter.setPen(QColor("#475569"))  # Cool Slate
        cap_rect = QRectF(float(text_left), 34.0, float(avail_w), 17.0)
        painter.drawText(cap_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_cap)
