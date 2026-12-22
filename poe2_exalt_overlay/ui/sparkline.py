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


def reconstruct_price_history(
    sparkline: list[float | None] | None,
    current_exalted: float,
    change_7d: float | None = None,
) -> list[float]:
    """poe.ninja / poe2db 7 günlük eğri noktalarını gerçek Exalted değer serisine çevirir.

    ``poe.ninja`` genellikle ilk günü ``0`` kabul eden göreli % değişim serisi döndürür
    (örn. ``[0, -8.5, 12.0, ...]``). Bu durumda son değer ``current_exalted`` olacak
    biçimde geçmiş günlerin Exalted fiyatları yeniden hesaplanır.
    """
    pts = [float(v) for v in (sparkline or []) if v is not None]
    if len(pts) < 2:
        return []
    cur = float(current_exalted or 0.0)
    if cur <= 0:
        return pts

    first, last = pts[0], pts[-1]
    looks_like_pct = (
        abs(first) < 0.01
        or any(p < 0 for p in pts)
        or (change_7d is not None and abs(last - change_7d) <= 1.5 and abs(first) < 2.0)
    )
    if looks_like_pct:
        end_mult = 1.0 + last / 100.0
        if end_mult > 0.05:
            base = cur / end_mult
            return [max(0.0, base * (1.0 + p / 100.0)) for p in pts]
        # Aşırı düşüşte sıfıra bölünmeyi önle
        return [max(0.0, cur * (1.0 + (p - last) / 100.0)) for p in pts]

    # Pozitif mutlak veya ölçeklenebilir seri: son noktayı güncel Exalted değerine sabitle
    if last > 0:
        scale = cur / last
        return [max(0.0, p * scale) for p in pts]
    return pts


def _fmt_chart_ex(val: float) -> str:
    if val >= 1000:
        return f"{val:,.0f}"
    if val >= 100:
        return f"{val:.0f}"
    if val >= 10:
        return f"{val:.1f}"
    return f"{val:.2f}"


class PriceHistoryChartWidget(QWidget):
    """Piyasa Gezgini için etkileşimli 7 günlük fiyat grafiği (QPainter + hover crosshair)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PriceHistoryChart")
        self.setMouseTracking(True)
        self.setMinimumSize(220, 118)
        self._raw_points: list[float | None] = []
        self._values: list[float] = []
        self._change_pct: float | None = None
        self._current_ex: float = 0.0
        self._ex_per_div: float = 0.0
        self._empty_text: str = ""
        self._live_summary: tuple[float, float, float] | None = None  # min, median, max
        self._hover_idx: int = -1
        self._plot_pts: list[QPointF] = []

    def set_history(
        self,
        sparkline: list[float | None] | None,
        current_exalted: float,
        change_7d: float | None = None,
        *,
        ex_per_div: float = 0.0,
        empty_text: str = "",
        live_summary: tuple[float, float, float] | None = None,
    ) -> None:
        self._raw_points = list(sparkline or [])
        self._current_ex = float(current_exalted or 0.0)
        self._change_pct = change_7d
        self._ex_per_div = float(ex_per_div or 0.0)
        self._empty_text = empty_text
        self._live_summary = live_summary
        self._values = reconstruct_price_history(self._raw_points, self._current_ex, change_7d)
        self._hover_idx = -1
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if len(self._plot_pts) < 2:
            super().mouseMoveEvent(event)
            return
        mx = event.position().x()
        best_i = 0
        best_d = abs(self._plot_pts[0].x() - mx)
        for i in range(1, len(self._plot_pts)):
            d = abs(self._plot_pts[i].x() - mx)
            if d < best_d:
                best_d = d
                best_i = i
        if best_i != self._hover_idx:
            self._hover_idx = best_i
            self.update()
        super().mouseMoveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF
        from ..i18n import t

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            w = float(self.width())
            h = float(self.height())

            # Koyu obsidiyen kart zemini
            bg = QLinearGradient(0, 0, 0, h)
            bg.setColorAt(0.0, QColor("#12151F"))
            bg.setColorAt(1.0, QColor("#0B0D14"))
            painter.setBrush(bg)
            painter.setPen(QPen(QColor("#2C3242"), 1.0))
            painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 6.0, 6.0)

            if len(self._values) < 2:
                self._plot_pts = []
                if self._live_summary is not None:
                    lo, med, hi = self._live_summary
                    self._paint_live_range_bar(painter, w, h, lo, med, hi, t)
                else:
                    msg = self._empty_text or t("dash.mkt.chart_hint")
                    painter.setPen(QColor("#7F8AA4"))
                    f = painter.font()
                    f.setPixelSize(11)
                    painter.setFont(f)
                    painter.drawText(
                        QRectF(14, 10, max(20.0, w - 28), max(20.0, h - 20)),
                        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                        msg,
                    )
                return

            pad_l = 46.0
            pad_r = 12.0
            pad_t = 14.0
            pad_b = 24.0
            plot_w = max(40.0, w - pad_l - pad_r)
            plot_h = max(36.0, h - pad_t - pad_b)

            lo = min(self._values)
            hi = max(self._values)
            if hi <= lo:
                margin = max(0.5, lo * 0.1)
                lo = max(0.0, lo - margin)
                hi = hi + margin
            else:
                margin = (hi - lo) * 0.12
                lo = max(0.0, lo - margin * 0.5)
                hi = hi + margin * 0.6
            span = max(1e-6, hi - lo)

            # Yatay kılavuz çizgileri ve Y etiketleri (Min / Ort / Maks)
            grid_font = painter.font()
            grid_font.setPixelSize(9)
            painter.setFont(grid_font)
            for frac, val in ((0.0, hi), (0.5, (hi + lo) / 2.0), (1.0, lo)):
                gy = pad_t + frac * plot_h
                painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(pad_l, gy), QPointF(w - pad_r, gy))
                painter.setPen(QColor("#8993AC"))
                painter.drawText(
                    QRectF(4.0, gy - 7.0, pad_l - 9.0, 14.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    _fmt_chart_ex(val),
                )

            # X ekseni etiketleri (-6g .. -3g .. Bugün)
            n = len(self._values)
            x_marks = [(0, t("dash.mkt.chart_day_ago", d=6)), (n // 2, t("dash.mkt.chart_day_ago", d=3)), (n - 1, t("dash.mkt.chart_today"))]
            painter.setPen(QColor("#7D87A0"))
            for idx, lbl in x_marks:
                lx = pad_l + (idx / max(1, n - 1)) * plot_w
                align = Qt.AlignmentFlag.AlignLeft if idx == 0 else (Qt.AlignmentFlag.AlignRight if idx == n - 1 else Qt.AlignmentFlag.AlignHCenter)
                rx = lx if idx == 0 else (lx - 42.0 if idx == n - 1 else lx - 21.0)
                painter.drawText(QRectF(rx, h - pad_b + 5.0, 42.0, 14.0), align, lbl)

            pts: list[QPointF] = []
            for i, val in enumerate(self._values):
                x = pad_l + (i / (n - 1)) * plot_w
                norm = (val - lo) / span
                y = pad_t + (1.0 - norm) * plot_h
                pts.append(QPointF(x, y))
            self._plot_pts = pts

            positive = (self._change_pct >= 0) if self._change_pct is not None else (self._values[-1] >= self._values[0])
            stroke_col = QColor("#3DDC84") if positive else QColor("#F46060")

            line_path = QPainterPath(pts[0])
            for p in pts[1:]:
                line_path.lineTo(p)

            fill_path = QPainterPath(line_path)
            fill_path.lineTo(pts[-1].x(), pad_t + plot_h)
            fill_path.lineTo(pts[0].x(), pad_t + plot_h)
            fill_path.closeSubpath()

            grad = QLinearGradient(0, pad_t, 0, pad_t + plot_h)
            c_top = QColor(stroke_col)
            c_top.setAlpha(78)
            c_bot = QColor(stroke_col)
            c_bot.setAlpha(4)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            painter.fillPath(fill_path, grad)

            painter.setPen(QPen(stroke_col, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(line_path)

            # Son nokta vurgusu
            painter.setBrush(stroke_col)
            painter.setPen(QPen(QColor("#0F1219"), 1.6))
            painter.drawEllipse(pts[-1], 3.4, 3.4)

            # Hover crosshair & tooltip
            if 0 <= self._hover_idx < len(pts):
                hp = pts[self._hover_idx]
                hval = self._values[self._hover_idx]
                days_ago = max(0, int(round((n - 1 - self._hover_idx) * 6.0 / max(1, n - 1))))
                day_lbl = t("dash.mkt.chart_today") if days_ago == 0 else t("dash.mkt.chart_day_ago", d=days_ago)
                delta = ((hval - self._values[0]) / self._values[0] * 100.0) if self._values[0] > 0 else 0.0
                sign = "+" if delta > 0 else ""

                painter.setPen(QPen(QColor("#F3CA63"), 1.0, Qt.PenStyle.DotLine))
                painter.drawLine(QPointF(hp.x(), pad_t), QPointF(hp.x(), pad_t + plot_h))

                painter.setBrush(QColor("#F3CA63"))
                painter.setPen(QPen(QColor("#0B0D14"), 1.6))
                painter.drawEllipse(hp, 4.2, 4.2)

                tip = f"{day_lbl}: {_fmt_chart_ex(hval)} Ex ({sign}{delta:.1f}%)"
                if self._ex_per_div > 0 and hval >= self._ex_per_div * 0.1:
                    tip += f" · {hval / self._ex_per_div:.2f} Div"

                tf = painter.font()
                tf.setPixelSize(10)
                tf.setBold(True)
                painter.setFont(tf)
                tw = painter.fontMetrics().horizontalAdvance(tip) + 14.0
                th = 20.0
                tx = hp.x() - tw / 2.0
                tx = max(pad_l, min(w - pad_r - tw, tx))
                ty = max(4.0, hp.y() - th - 8.0)
                box = QRectF(tx, ty, tw, th)
                painter.setBrush(QColor(22, 26, 38, 238))
                painter.setPen(QPen(QColor("#C8A458"), 1.0))
                painter.drawRoundedRect(box, 4.0, 4.0)
                painter.setPen(QColor("#F8E6B5"))
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, tip)
        finally:
            painter.end()

    def _paint_live_range_bar(
        self,
        painter: QPainter,
        w: float,
        h: float,
        lo: float,
        med: float,
        hi: float,
        t,
    ) -> None:
        from PySide6.QtCore import QRectF

        f = painter.font()
        f.setPixelSize(10)
        painter.setFont(f)
        painter.setPen(QColor("#8E97AD"))
        painter.drawText(
            QRectF(12, 10, w - 24, 18),
            Qt.AlignmentFlag.AlignCenter,
            t("dash.mkt.chart_no_data"),
        )

        bar_l = 24.0
        bar_r = w - 24.0
        bar_y = h * 0.54
        bar_w = max(40.0, bar_r - bar_l)

        bar_grad = QLinearGradient(bar_l, bar_y, bar_r, bar_y)
        bar_grad.setColorAt(0.0, QColor("#3DDC84"))
        bar_grad.setColorAt(0.5, QColor("#F3CA63"))
        bar_grad.setColorAt(1.0, QColor("#F46060"))
        painter.setBrush(bar_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(bar_l, bar_y - 4.0, bar_w, 8.0), 4.0, 4.0)

        span = max(1e-6, hi - lo)
        med_frac = 0.5 if hi <= lo else max(0.0, min(1.0, (med - lo) / span))
        mx = bar_l + med_frac * bar_w
        painter.setBrush(QColor("#F8E6B5"))
        painter.setPen(QPen(QColor("#1A1206"), 1.5))
        painter.drawEllipse(QPointF(mx, bar_y), 6.0, 6.0)

        f.setPixelSize(10)
        f.setBold(True)
        painter.setFont(f)
        painter.setPen(QColor("#3DDC84"))
        painter.drawText(QRectF(bar_l, bar_y + 12, 90, 18), Qt.AlignmentFlag.AlignLeft, f"{t('dash.mkt.chart_min')}: {_fmt_chart_ex(lo)} Ex")
        painter.setPen(QColor("#F3CA63"))
        painter.drawText(QRectF(bar_l, bar_y + 12, bar_w, 18), Qt.AlignmentFlag.AlignHCenter, f"{t('dash.mkt.chart_avg')}: {_fmt_chart_ex(med)} Ex")
        painter.setPen(QColor("#F46060"))
        painter.drawText(QRectF(bar_r - 90, bar_y + 12, 90, 18), Qt.AlignmentFlag.AlignRight, f"{t('dash.mkt.chart_max')}: {_fmt_chart_ex(hi)} Ex")

