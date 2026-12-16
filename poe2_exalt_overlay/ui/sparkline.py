"""7 günlük fiyat trendi için özel QPainter sparkline bileşeni."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class SparklineWidget(QWidget):
    """poe.ninja 7 günlük eğri verisini çizer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: list[float] = []
        self._change_pct: float | None = None
        self.setMinimumSize(110, 42)
        self.setMaximumHeight(48)

    def set_data(self, values: list[float | None] | None, change_pct: float | None = None) -> None:
        cleaned = [float(v) for v in (values or []) if v is not None]
        self._points = cleaned
        self._change_pct = change_pct
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()

        if len(self._points) < 2:
            painter.setPen(QColor("#6E778E"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Trend yok")
            painter.end()
            return

        lo = min(self._points)
        hi = max(self._points)
        span = (hi - lo) if hi > lo else 1.0

        pad_x = 6.0
        pad_y = 6.0
        plot_w = max(10.0, w - 2 * pad_x)
        plot_h = max(10.0, h - 2 * pad_y)

        pts: list[QPointF] = []
        n = len(self._points)
        for i, val in enumerate(self._points):
            x = pad_x + (i / (n - 1)) * plot_w
            norm = (val - lo) / span
            y = pad_y + (1.0 - norm) * plot_h
            pts.append(QPointF(x, y))

        positive = (self._change_pct >= 0) if self._change_pct is not None else (self._points[-1] >= self._points[0])
        stroke_col = QColor("#3DDC84") if positive else QColor("#F46060")

        line_path = QPainterPath(pts[0])
        for p in pts[1:]:
            line_path.lineTo(p)

        fill_path = QPainterPath(line_path)
        fill_path.lineTo(pts[-1].x(), h - 2.0)
        fill_path.lineTo(pts[0].x(), h - 2.0)
        fill_path.closeSubpath()

        grad = QLinearGradient(0, pad_y, 0, h)
        c_top = QColor(stroke_col)
        c_top.setAlpha(70)
        c_bot = QColor(stroke_col)
        c_bot.setAlpha(0)
        grad.setColorAt(0.0, c_top)
        grad.setColorAt(1.0, c_bot)
        painter.fillPath(fill_path, grad)

        painter.setPen(QPen(stroke_col, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(line_path)

        # Son nokta vurgusu
        painter.setBrush(stroke_col)
        painter.setPen(QPen(QColor("#10131B"), 1.5))
        painter.drawEllipse(pts[-1], 3.2, 3.2)

        painter.end()
