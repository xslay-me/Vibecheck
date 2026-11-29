"""Clean translucent window and drop-shadow helpers for VibeCheck's frosted-white pill."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QWidget


def configure_translucent_pill(widget: QWidget) -> None:
    """Configure crisp frameless translucency without DWM square backdrop artifacts."""
    widget.setWindowFlags(
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.Tool
    )
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)


def create_soft_shadow(
    parent: Optional[QWidget] = None,
    blur_radius: float = 14.0,
    y_offset: float = 3.0,
    alpha: int = 38,
) -> QGraphicsDropShadowEffect:
    """Create a subtle ambient drop shadow effect for child pill elements."""
    shadow = QGraphicsDropShadowEffect(parent)
    shadow.setBlurRadius(blur_radius)
    shadow.setOffset(0.0, y_offset)
    shadow.setColor(QColor(15, 23, 42, alpha))
    return shadow


def apply_frosted_glass(*_args, **_kwargs) -> bool:
    """Retained for compatibility; pure Qt translucency avoids DWM corner artifacts."""
    return False
