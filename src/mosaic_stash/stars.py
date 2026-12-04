"""Five stars, by halves, for Stash's rating (rating100 = stars × 20)."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

STAR_COLOR = QColor("#f5b301")
STAR_SIZE = 20  # pixels


def star_polygon(rect):
    cx, cy = rect.center().x(), rect.center().y() + rect.height() * 0.05
    outer, inner = rect.width() / 2, rect.width() / 2 * 0.45
    points = []
    for i in range(10):
        angle = math.pi / 2 + i * math.pi / 5
        radius = outer if i % 2 == 0 else inner
        points.append(QPointF(cx + radius * math.cos(angle), cy - radius * math.sin(angle)))
    return QPolygonF(points)


def to_stars(rating100):
    """Stash's 0–100 as stars by halves; 0 when not rated."""
    return round((rating100 or 0) / 10) / 2


def to_rating100(stars):
    """Stars as Stash's 0–100; None (no rating) for 0."""
    return int(round(stars * 20)) or None


class Stars(QWidget):
    """Click a star: that many. Click the same again: half a star less (5, then 4.5).
    Right-click: no rating."""

    rated = Signal(float)  # the new value, 0 to 5, after a click

    def __init__(self):
        super().__init__()
        self.value = 0.0
        self.setFixedSize(STAR_SIZE * 5 + 8, STAR_SIZE + 4)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def set_value(self, value):
        if value != self.value:
            self.value = value
            self.update()

    def star_rect(self, n):
        return QRectF(2 + n * (STAR_SIZE + 1), 2, STAR_SIZE, STAR_SIZE)

    def mousePressEvent(self, event):
        if not self.isEnabled():
            return
        if event.button() == Qt.RightButton:
            new = 0.0
        elif event.button() == Qt.LeftButton:
            star = min(int((event.position().x() - 2) // (STAR_SIZE + 1)), 4) + 1
            new = star - 0.5 if self.value == star else float(star)
        else:
            return
        self.set_value(new)
        self.rated.emit(new)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = STAR_COLOR if self.isEnabled() else QColor("gray")
        outline = QPen(color.darker(130), 1.2)
        for n in range(5):
            rect = self.star_rect(n)
            star = star_polygon(rect)
            filled = min(max(self.value - n, 0), 1)
            if filled:
                painter.save()
                painter.setClipRect(QRectF(rect.left(), rect.top(), rect.width() * filled, rect.height()))
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawPolygon(star)
                painter.restore()
            painter.setPen(outline)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(star)
