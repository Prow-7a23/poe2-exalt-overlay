"""Koyu obsidian ve Exalted altın PoE 2 arayüz teması ve biçimlendiriciler."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QDoubleSpinBox,
    QFrame,
    QLabel,
    QSpinBox,
    QStyle,
    QStyleOptionSpinBox,
    QWidget,
)

from ..config import get_display_currency, get_display_exalted_per_chaos
from ..models import CurrencyRates


def ensure_fusion_style(app: QApplication | None = None) -> None:
    """Use Qt's cross-platform Fusion base style so Windows 11 QWindows11Style does not inflate control widths or draw white WinUI3 slider handles."""
    inst = app if app is not None else QApplication.instance()
    if not isinstance(inst, QApplication):
        return
    st = inst.style()
    cur = st.objectName().lower() if st is not None else ""
    # Note: when a stylesheet is active, Qt wraps the base style in QStyleSheetStyle whose objectName() is "".
    if not bool(inst.property("_poe2_fusion_applied")) or (cur and cur != "fusion"):
        qss = inst.styleSheet()
        inst.setStyle("Fusion")
        if qss and inst.styleSheet() != qss:
            inst.setStyleSheet(qss)
        inst.setProperty("_poe2_fusion_applied", True)


RARITY_COLORS: dict[str, str] = {
    "Normal": "#D2D4DA",
    "Magic": "#7E8CFF",
    "Rare": "#FCE66D",
    "Unique": "#E57A35",
    "Currency": "#E6B84C",
    "Gem": "#28C7B7",
}


def rarity_color(rarity: str) -> str:
    return RARITY_COLORS.get(rarity, "#E6B84C")


def format_exalted_raw(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if value >= 1000:
        return f"{value:,.0f} Ex"
    if value >= 100:
        return f"{value:.1f} Ex"
    if value >= 10:
        return f"{value:.1f} Ex"
    if value >= 1:
        return f"{value:.2f} Ex"
    return f"{value:.3f} Ex"


def format_chaos(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if value >= 1000:
        return f"{value:,.0f} C"
    if value >= 100:
        return f"{value:.1f} C"
    if value >= 10:
        return f"{value:.1f} C"
    if value >= 1:
        return f"{value:.2f} C"
    return f"{value:.3f} C"


def format_chaos_full(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if value >= 1000:
        return f"{value:,.0f} Chaos"
    if value >= 10:
        return f"{value:.1f} Chaos"
    if value >= 1:
        return f"{value:.2f} Chaos"
    return f"{value:.3f} Chaos"


def format_exalted(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if get_display_currency() == "chaos":
        ex_per_c = get_display_exalted_per_chaos()
        if ex_per_c > 0:
            return format_chaos(value / ex_per_c)
    return format_exalted_raw(value)


def format_exalted_full(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if get_display_currency() == "chaos":
        ex_per_c = get_display_exalted_per_chaos()
        if ex_per_c > 0:
            return format_chaos_full(value / ex_per_c)
    if value >= 1000:
        return f"{value:,.0f} Exalted"
    if value >= 10:
        return f"{value:.1f} Exalted"
    if value >= 1:
        return f"{value:.2f} Exalted"
    return f"{value:.3f} Exalted"


def format_divine(value: float | None) -> str:
    if value is None or value <= 0:
        return "—"
    if value >= 10:
        return f"{value:.1f} Div"
    if value >= 0.1:
        return f"{value:.2f} Div"
    return f"{value:.3f} Div"


def format_b_o(exalted_val: float, rates: CurrencyRates | None = None) -> str:
    if get_display_currency() == "chaos":
        ex_per_c = (
            float(rates.exalted_per_chaos)
            if (rates is not None and rates.exalted_per_chaos > 0)
            else get_display_exalted_per_chaos()
        )
        if ex_per_c > 0:
            if exalted_val <= 0:
                return "~b/o 1 chaos"
            c_val = exalted_val / ex_per_c
            if c_val >= 10:
                rounded = int(round(c_val))
                return f"~b/o {rounded} chaos"
            if c_val >= 1:
                rounded = round(c_val, 1)
                if rounded == int(rounded):
                    return f"~b/o {int(rounded)} chaos"
                return f"~b/o {rounded} chaos"
            if c_val >= 0.5:
                return f"~b/o {round(c_val, 1)} chaos"
            return "~b/o 1 chaos"
    if exalted_val <= 0:
        return "~b/o 1 exalted"
    if exalted_val >= 10:
        rounded = int(round(exalted_val))
        return f"~b/o {rounded} exalted"
    if exalted_val >= 1:
        rounded = round(exalted_val, 1)
        if rounded == int(rounded):
            return f"~b/o {int(rounded)} exalted"
        return f"~b/o {rounded} exalted"
    return "~b/o 1 exalted"


def create_exalt_icon(size: int = 64) -> QIcon:
    """Harici görsel dosyası gerektirmeyen altın Exalted amblemi üretir."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Dış koyu madalyon
    bg_grad = QLinearGradient(0, 0, size, size)
    bg_grad.setColorAt(0.0, QColor("#1E2331"))
    bg_grad.setColorAt(1.0, QColor("#0C0E14"))
    painter.setBrush(bg_grad)
    painter.setPen(QPen(QColor("#E6B84C"), max(2.0, size * 0.05)))
    pad = size * 0.08
    painter.drawEllipse(int(pad), int(pad), int(size - 2 * pad), int(size - 2 * pad))

    # İç altın elmas / Exalted yüzü motifi
    c = size / 2.0
    r = size * 0.28
    gold_grad = QLinearGradient(c - r, c - r, c + r, c + r)
    gold_grad.setColorAt(0.0, QColor("#FFE394"))
    gold_grad.setColorAt(0.55, QColor("#E6B84C"))
    gold_grad.setColorAt(1.0, QColor("#9C7221"))
    painter.setBrush(gold_grad)
    painter.setPen(QPen(QColor("#FFF0BF"), max(1.0, size * 0.02)))

    poly = QPolygonF([
        QPointF(c, c - r),
        QPointF(c + r * 0.88, c),
        QPointF(c, c + r),
        QPointF(c - r * 0.88, c),
    ])
    painter.drawPolygon(poly)

    # Merkez vurgu noktası
    painter.setBrush(QColor("#141822"))
    painter.setPen(Qt.PenStyle.NoPen)
    ir = r * 0.28
    painter.drawEllipse(QPointF(c, c), ir, ir)

    painter.end()
    return QIcon(pm)


def _paint_stepper_buttons(widget: QAbstractSpinBox) -> None:
    """SpinBox sağında PoE 2 tarzı net eksi (−) ve artı (+) butonlarını çizer."""
    if widget.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.NoButtons:
        return
    opt = QStyleOptionSpinBox()
    widget.initStyleOption(opt)
    style = widget.style()
    down_rect = style.subControlRect(QStyle.ComplexControl.CC_SpinBox, opt, QStyle.SubControl.SC_SpinBoxDown, widget)
    up_rect = style.subControlRect(QStyle.ComplexControl.CC_SpinBox, opt, QStyle.SubControl.SC_SpinBoxUp, widget)

    painter = QPainter(widget)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        specs = (
            (down_rect, QStyle.SubControl.SC_SpinBoxDown, QAbstractSpinBox.StepEnabledFlag.StepDownEnabled, False),
            (up_rect, QStyle.SubControl.SC_SpinBoxUp, QAbstractSpinBox.StepEnabledFlag.StepUpEnabled, True),
        )
        for rect, subctrl, step_flag, is_plus in specs:
            if not rect.isValid() or rect.width() < 6 or rect.height() < 6:
                continue
            enabled = widget.isEnabled() and bool(opt.stepEnabled & step_flag)
            is_active = bool(opt.activeSubControls & subctrl)
            sunken = enabled and is_active and bool(opt.state & QStyle.StateFlag.State_Sunken)
            hovered = enabled and is_active and bool(opt.state & QStyle.StateFlag.State_MouseOver)

            if not enabled:
                fill_hex, border_hex, glyph_hex = "#121620", "#242B3C", "#4D566C"
            elif sunken:
                fill_hex, border_hex, glyph_hex = "#141822", "#F3CA63", "#FFF2C2"
            elif hovered:
                fill_hex, border_hex, glyph_hex = "#2D2516", "#D4A43C", "#FFE69A"
            else:
                fill_hex, border_hex, glyph_hex = "#1D2333", "#384460", "#E8C872"

            box = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setBrush(QColor(fill_hex))
            painter.setPen(QPen(QColor(border_hex), 1.0))
            painter.drawRoundedRect(box, 3.5, 3.5)

            cx = box.center().x()
            cy = box.center().y()
            half = max(2.8, min(box.width(), box.height()) * 0.24)
            glyph_pen = QPen(QColor(glyph_hex), 1.8)
            glyph_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(glyph_pen)
            painter.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
            if is_plus:
                painter.drawLine(QPointF(cx, cy - half), QPointF(cx, cy + half))
    finally:
        painter.end()


class DarkSpinBox(QSpinBox):
    """Koyu temada net görünür side-by-side (− / +) butonlu QSpinBox."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StepperSpin")
        self.setMouseTracking(True)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        _paint_stepper_buttons(self)


class DarkDoubleSpinBox(QDoubleSpinBox):
    """Koyu temada net görünür side-by-side (− / +) butonlu QDoubleSpinBox."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StepperSpin")
        self.setMouseTracking(True)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        _paint_stepper_buttons(self)


DARK_QSS = """
QWidget {
    background-color: #0E1016;
    color: #E7EAF2;
    font-family: "Segoe UI", "Microsoft YaHei UI", "Microsoft JhengHei UI", "Malgun Gothic", "Yu Gothic UI", "Leelawadee UI", "Noto Sans CJK TC", "Noto Sans CJK SC", "Noto Sans CJK KR", "Noto Sans CJK JP", "Noto Sans Thai", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 12px;
}

QFrame#OverlayRoot {
    background-color: #10131B;
    border: 1px solid #5F4A20;
    border-radius: 10px;
}

QFrame#HeroCard, QFrame#SurfaceCard {
    background-color: #161B26;
    border: 1px solid #2A3142;
    border-radius: 8px;
}

QFrame#GoldCard {
    background-color: #181D29;
    border: 1px solid #6E5623;
    border-radius: 8px;
}

QFrame#WarningBanner {
    background-color: #2A2013;
    border: 1px solid #916A28;
    border-radius: 6px;
}

QFrame#WarningBanner QLabel {
    color: #F3CA63;
    background: transparent;
}

QFrame#ErrorBanner {
    background-color: #2A1518;
    border: 1px solid #8A353D;
    border-radius: 6px;
}

QFrame#ErrorBanner QLabel {
    color: #F48B8B;
    background: transparent;
}

QLabel#MutedLabel {
    color: #8E97AD;
    background: transparent;
}

QLabel#GoldHeroValue {
    color: #F3CA63;
    font-size: 24px;
    font-weight: 700;
    background: transparent;
}

QLabel#BadgePill, QLabel#SubBadge {
    background-color: #202636;
    border: 1px solid #303950;
    border-radius: 4px;
    padding: 3px 8px;
    color: #CFD6E6;
    font-size: 11px;
}

QLabel#GoldPill {
    background-color: #2A2313;
    border: 1px solid #755B24;
    border-radius: 4px;
    padding: 3px 8px;
    color: #F3CA63;
    font-weight: 600;
    font-size: 11px;
}

QPushButton {
    background-color: #1E2433;
    border: 1px solid #323B52;
    border-radius: 6px;
    padding: 3px 10px;
    color: #E7EAF2;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #272F42;
    border-color: #556386;
}

QPushButton:pressed {
    background-color: #171C28;
}

QPushButton#GoldButton {
    background-color: #B98B2E;
    border: 1px solid #E6B84C;
    color: #0C0E14;
    font-weight: 700;
}

QPushButton#GoldButton:hover {
    background-color: #D4A43C;
}

QPushButton#GoldButton:disabled {
    background-color: #4A3B1E;
    border-color: #5B4824;
    color: #8E846C;
}

QPushButton#ChipButton {
    background-color: #191F2C;
    border: 1px solid #2F384E;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    color: #AEB7CC;
}

QPushButton#ChipButton:focus {
    border-color: #C89B3C;
}

QPushButton#ChipButton:checked {
    background-color: #2E2514;
    border-color: #C89B3C;
    color: #F5CF76;
    font-weight: 600;
}

QFrame#SubNavStrip {
    background-color: #131722;
    border: 1px solid #262E42;
    border-radius: 6px;
}

QPushButton#SubNavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 600;
    color: #9DA7BE;
}

QPushButton#SubNavBtn:hover {
    background-color: #1D2434;
    border-color: #3E4A66;
    color: #E5EBF8;
}

QPushButton#SubNavBtn:checked {
    background-color: #2A2213;
    border-color: #C89B3C;
    color: #F5CF76;
    font-weight: 700;
}

QPushButton#IconCloseBtn {
    background-color: transparent;
    border: none;
    color: #8E97AD;
    font-size: 14px;
    font-weight: 700;
    padding: 2px 6px;
}

QPushButton#IconCloseBtn:hover {
    color: #F46060;
    background-color: #251B21;
    border-radius: 4px;
}

QPushButton#IconActionBtn {
    background-color: transparent;
    border: 1px solid transparent;
    color: #8E97AD;
    font-size: 13px;
    font-weight: 700;
    padding: 1px 5px;
    border-radius: 4px;
}

QPushButton#IconActionBtn:hover {
    color: #F3CA63;
    background-color: #222838;
    border-color: #5F4A20;
}

QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #141822;
    border: 1px solid #2D3548;
    border-radius: 5px;
    padding: 3px 6px;
    color: #E7EAF2;
    selection-background-color: #C89B3C;
    selection-color: #0E1016;
}

QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border-color: #C89B3C;
}

QSpinBox#StepperSpin, QDoubleSpinBox#StepperSpin {
    padding: 3px 46px 3px 6px;
}

QSpinBox#StepperSpin::down-button, QDoubleSpinBox#StepperSpin::down-button {
    subcontrol-origin: border;
    subcontrol-position: center right;
    right: 23px;
    width: 20px;
    height: 22px;
    border: none;
    background: transparent;
}

QSpinBox#StepperSpin::up-button, QDoubleSpinBox#StepperSpin::up-button {
    subcontrol-origin: border;
    subcontrol-position: center right;
    right: 2px;
    width: 20px;
    height: 22px;
    border: none;
    background: transparent;
}

QSpinBox#StepperSpin::up-arrow, QSpinBox#StepperSpin::down-arrow,
QDoubleSpinBox#StepperSpin::up-arrow, QDoubleSpinBox#StepperSpin::down-arrow {
    image: none;
    width: 0px;
    height: 0px;
}

QCheckBox {
    spacing: 5px;
    background: transparent;
}

QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 1px solid #485370;
    background-color: #131721;
}

QCheckBox::indicator:hover {
    border-color: #C89B3C;
}

QCheckBox::indicator:checked {
    background-color: #D4A43C;
    border-color: #F3CA63;
}

QCheckBox::indicator:disabled {
    background-color: #10131B;
    border-color: #252C3D;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: #11151E;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #303950;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #11151E;
    height: 8px;
    border-radius: 4px;
}

QScrollBar::handle:horizontal {
    background: #303950;
    border-radius: 4px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QTableWidget {
    background-color: #121620;
    alternate-background-color: #161B27;
    border: 1px solid #272E40;
    border-radius: 6px;
    gridline-color: #202636;
    selection-background-color: #2D2618;
    selection-color: #F5CF76;
}

QHeaderView::section {
    background-color: #191E2B;
    color: #9DA7BE;
    border: none;
    border-right: 1px solid #262E42;
    border-bottom: 1px solid #2D3548;
    padding: 4px 7px;
    font-weight: 600;
    font-size: 11px;
}

QSplitter::handle {
    background-color: #1C2232;
    border-radius: 2px;
}

QSplitter::handle:horizontal {
    width: 6px;
    margin: 2px 1px;
}

QSplitter::handle:vertical {
    height: 6px;
    margin: 1px 2px;
}

QSplitter::handle:hover {
    background-color: #C89B3C;
}

QSplitter#OverlaySplitter::handle:vertical {
    height: 8px;
    margin: 2px 36px;
    background-color: #252C3E;
    border: 1px solid #35405A;
    border-radius: 4px;
}

QSplitter#OverlaySplitter::handle:vertical:hover {
    background-color: #C89B3C;
    border-color: #F3CA63;
}

QTabWidget::pane {
    border: 1px solid #262D3E;
    border-radius: 6px;
    background-color: #10131B;
}

QTabBar::tab {
    background-color: #161B26;
    color: #939DB5;
    border: 1px solid #262D3E;
    border-bottom: none;
    padding: 5px 11px;
    font-size: 12px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    margin-right: 3px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1E2434;
    color: #F3CA63;
    border-color: #6E5623;
}

QFrame#SuccessBanner {
    background-color: #12281D;
    border: 1px solid #2E8B57;
    border-radius: 6px;
}

QFrame#SuccessBanner QLabel {
    color: #6EE7A8;
    background: transparent;
}

QPushButton#RowTradeBtn {
    background-color: #1C2333;
    border: 1px solid #35425E;
    border-radius: 4px;
    padding: 2px 6px;
    color: #C7D4EE;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#RowTradeBtn:hover {
    background-color: #252E42;
    border-color: #C89B3C;
    color: #F5CF76;
}

QPushButton#RowHideoutBtn {
    background-color: #132C20;
    border: 1px solid #2F8A5B;
    border-radius: 4px;
    padding: 2px 6px;
    color: #6EE7A8;
    font-size: 11px;
    font-weight: 700;
}

QPushButton#RowHideoutBtn:hover {
    background-color: #1A3B2B;
    border-color: #3DDC84;
    color: #B4F8D2;
}

QPushButton#RowHideoutBtn:disabled {
    background-color: #151C1B;
    border-color: #283532;
    color: #5E736D;
}

QPushButton#RowWhisperBtn {
    background-color: #262113;
    border: 1px solid #7A5F26;
    border-radius: 4px;
    padding: 2px 6px;
    color: #F3CA63;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#RowWhisperBtn:hover {
    background-color: #332B18;
    border-color: #C89B3C;
    color: #FFE49E;
}

/* === 4. Ekipman Paperdoll & Çift Mod Affix Arama Stüdyosu === */
QFrame#ModeSwitchFrame {
    background-color: #090C12;
    border: 1px solid #2A3244;
    border-radius: 5px;
}

QPushButton#ModeTabBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 3px 10px;
    color: #8D96A8;
    font-size: 12px;
    font-weight: 700;
}

QPushButton#ModeTabBtn:hover {
    color: #E2E7F0;
    background-color: #161C28;
}

QPushButton#ModeTabBtn:checked {
    background-color: #2B2314;
    border: 1px solid #C89B3C;
    color: #F6DC93;
    font-weight: 700;
}

QPushButton#MiniViewBtn {
    background-color: #101520;
    border: 1px solid #283145;
    border-radius: 4px;
    padding: 2px 8px;
    color: #8D96A8;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#MiniViewBtn:checked {
    background-color: #262014;
    border-color: #B88D38;
    color: #F2D37D;
}

QPushButton#PaperdollExtraChip {
    background-color: #0E131D;
    border: 1px solid #283145;
    border-radius: 4px;
    padding: 4px 8px;
    color: #B8C2D4;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#PaperdollExtraChip:hover {
    border-color: #7082A8;
    background-color: #151C2A;
    color: #ECEFF5;
}

QPushButton#PaperdollExtraChip[active="true"] {
    background-color: #282012;
    border-color: #D7BE7A;
    color: #F5DF98;
}

QFrame#FilterStudioCard {
    background-color: #0D111A;
    border: 1px solid #232B3B;
    border-radius: 5px;
}

QPushButton#QuickStatChip {
    background-color: #121723;
    border: 1px solid #2A344B;
    border-radius: 4px;
    padding: 2px 8px;
    color: #B6C2D9;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#QuickStatChip:hover {
    background-color: #252014;
    border-color: #C89B3C;
    color: #F5DC92;
}

QPushButton#GoldOutlineBtn {
    background-color: #181D29;
    border: 1px solid #967736;
    border-radius: 4px;
    padding: 2px 9px;
    color: #EBD18A;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#GoldOutlineBtn:hover {
    background-color: #2A2315;
    border-color: #DFBA5C;
    color: #FFF0BE;
}

QLineEdit#FilterBoundEdit {
    background-color: #090C12;
    border: 1px solid #2A3244;
    border-radius: 4px;
    padding: 2px 5px;
    color: #ECE6D8;
    font-size: 11px;
    font-weight: 600;
}

QLineEdit#FilterBoundEdit:focus {
    border-color: #C89B3C;
}

/* === Faz 1: Grade Pills, Verdict Pills, Jackpot Glow, Waystone Badges & Quick Replies === */
QLabel#GradePillS {
    background-color: #2E2410;
    border: 1px solid #F3CA63;
    border-radius: 4px;
    padding: 2px 7px;
    color: #FBE18D;
    font-size: 11px;
    font-weight: 700;
}

QLabel#GradePillA {
    background-color: #112A20;
    border: 1px solid #3DDC84;
    border-radius: 4px;
    padding: 2px 7px;
    color: #7CF0B0;
    font-size: 11px;
    font-weight: 700;
}

QLabel#GradePillB {
    background-color: #132136;
    border: 1px solid #60A5FA;
    border-radius: 4px;
    padding: 2px 7px;
    color: #93C5FD;
    font-size: 11px;
    font-weight: 700;
}

QLabel#GradePillC {
    background-color: #1E2433;
    border: 1px solid #475569;
    border-radius: 4px;
    padding: 2px 7px;
    color: #CBD5E1;
    font-size: 11px;
    font-weight: 600;
}

QLabel#GradePillTrash {
    background-color: #191B22;
    border: 1px solid #374151;
    border-radius: 4px;
    padding: 2px 7px;
    color: #9CA3AF;
    font-size: 11px;
    font-weight: 600;
}

QLabel#VerdictPillKeep {
    background-color: #112A20;
    border: 1px solid #2E8B57;
    border-radius: 4px;
    padding: 2px 7px;
    color: #7CF0B0;
    font-size: 11px;
    font-weight: 700;
}

QLabel#VerdictPillSell {
    background-color: #2C2311;
    border: 1px solid #C89B3C;
    border-radius: 4px;
    padding: 2px 7px;
    color: #FBE18D;
    font-size: 11px;
    font-weight: 700;
}

QLabel#VerdictPillCraft {
    background-color: #1A1A36;
    border: 1px solid #818CF8;
    border-radius: 4px;
    padding: 2px 7px;
    color: #C7D2FE;
    font-size: 11px;
    font-weight: 700;
}

QLabel#VerdictPillDisenchant {
    background-color: #29181A;
    border: 1px solid #914149;
    border-radius: 4px;
    padding: 2px 7px;
    color: #FCA5A5;
    font-size: 11px;
    font-weight: 600;
}

QFrame#HeroCard[jackpotTier="1"] {
    border: 1px solid #C89B3C;
    background-color: #1D1B17;
}

QFrame#HeroCard[jackpotTier="2"] {
    border: 2px solid #F3CA63;
    background-color: #262012;
}

QLabel#WsBadgeCritical {
    background-color: #2E1518;
    border: 1px solid #F46060;
    border-radius: 4px;
    padding: 1px 6px;
    color: #FCA5A5;
    font-size: 10px;
    font-weight: 700;
}

QLabel#WsBadgeDanger {
    background-color: #2C1C10;
    border: 1px solid #F39C4F;
    border-radius: 4px;
    padding: 1px 6px;
    color: #FDBA74;
    font-size: 10px;
    font-weight: 700;
}

QLabel#WsBadgeWarn {
    background-color: #2B2510;
    border: 1px solid #C89B3C;
    border-radius: 4px;
    padding: 1px 6px;
    color: #FDE047;
    font-size: 10px;
    font-weight: 600;
}

QLabel#WsBadgeGood {
    background-color: #10281E;
    border: 1px solid #3DDC84;
    border-radius: 4px;
    padding: 1px 6px;
    color: #7CF0B0;
    font-size: 10px;
    font-weight: 700;
}

QPushButton#QuickReplyChip {
    background-color: #182030;
    border: 1px solid #35425E;
    border-radius: 4px;
    padding: 2px 7px;
    color: #DCE5F5;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#QuickReplyChip:hover {
    background-color: #282315;
    border-color: #E6B84C;
    color: #FBE18D;
}

QPushButton#DashLiveAlertBtn[alertState="active"] {
    background-color: #10241B;
    border: 1px solid #2D6E52;
    border-radius: 5px;
    color: #6EE7A8;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 9px;
}

QPushButton#DashLiveAlertBtn[alertState="unread"],
QPushButton#GoldOutlineBtn[alertState="unread"] {
    background-color: #7A2E0E;
    border: 1px solid #FF9F1C;
    border-radius: 5px;
    color: #FFE9A8;
    font-size: 11px;
    font-weight: 800;
    padding: 2px 10px;
}

QPushButton#DashLiveAlertBtn[alertState="unread"][alertPulse="on"],
QPushButton#GoldOutlineBtn[alertState="unread"][alertPulse="on"] {
    background-color: #FF8C1A;
    border: 1px solid #FFF5C0;
    color: #140A02;
    font-weight: 800;
}

QPushButton#DashLiveAlertBtn[alertState="unread"]:hover,
QPushButton#GoldOutlineBtn[alertState="unread"]:hover {
    background-color: #C75214;
    border-color: #FFFFFF;
    color: #FFFFFF;
}

QLabel {
    selection-background-color: #C89B3C;
    selection-color: #0E1016;
}

/* --- Keyboard Focus Rings (Modern Accessibility) --- */
QPushButton:focus, QToolButton:focus {
    border-color: #F3CA63;
    outline: none;
}
QTabBar::tab:focus {
    border-bottom: 2px solid #F3CA63;
    color: #FFE9A8;
}
QCheckBox:focus {
    color: #FFE9A8;
}
QTableWidget:focus, QTableView:focus, QListWidget:focus, QTreeWidget:focus {
    border-color: #C89B3C;
}

/* --- Centralized Design-Token Property Selectors --- */
QLabel[tone="muted"]   { color: #9DA7BE; background: transparent; }
QLabel[tone="subtle"]  { color: #7F89A3; background: transparent; }
QLabel[tone="gold"]    { color: #F3CA63; background: transparent; }
QLabel[tone="success"] { color: #6EE7A8; background: transparent; }
QLabel[tone="danger"]  { color: #FF9098; background: transparent; }
QLabel[tone="info"]    { color: #A9D6FF; background: transparent; }
QLabel[tone="body"]    { color: #D4DAE8; background: transparent; }

QPushButton[variant="hero"] {
    padding: 3px 7px;
    font-size: 11px;
}
QPushButton[variant="ghost"] {
    background-color: transparent;
    border: 1px solid #2A3244;
    color: #B4BDD2;
}
QPushButton[variant="ghost"]:hover {
    background-color: #1D2333;
    border-color: #C89B3C;
    color: #FFE8A3;
}
QPushButton[variant="danger"] {
    background-color: #2A161A;
    border: 1px solid #6E3038;
    color: #FF9AA2;
}
QPushButton[variant="danger"]:hover {
    background-color: #3D1C22;
    border-color: #F46060;
    color: #FFD0D4;
}

QFrame[cardState="alert"] {
    background-color: #2A1E0E;
    border: 1px solid #F3CA63;
    border-radius: 6px;
}
QFrame[cardState="ok"] {
    background-color: #10241A;
    border: 1px solid #2E8A57;
    border-radius: 6px;
}
QFrame[cardState="danger"] {
    background-color: #261317;
    border: 1px solid #B83A44;
    border-radius: 6px;
}
"""

_NO_SELECT_OBJECT_TOKENS: tuple[str, ...] = (
    "Dot",
    "Grip",
    "Drag",
    "Icon",
    "BadgeIcon",
)

_NO_SELECT_ANCESTOR_CLASSES: frozenset[str] = frozenset(
    {
        "_ChoiceOptionRowFrame",
        "IngameDockWidget",
        "LiveVerticalDockWidget",
        "_MasterCardWidget",
        "_PediaLootRowCard",
        "_AnointNotableRow",
        "_PassiveNodeCard",
    }
)


def _is_ancestor_blocking_label_select(ancestor: QWidget) -> bool:
    """Return True if an ancestor is a clickable card/button/dock/drag-bar that must keep mouse presses."""
    if bool(ancestor.property("poe2_no_label_select")):
        return True
    if isinstance(ancestor, QAbstractButton):
        return True
    if type(ancestor).__name__ in _NO_SELECT_ANCESTOR_CLASSES:
        return True
    cur_shape = ancestor.cursor().shape()
    if cur_shape == Qt.CursorShape.SizeAllCursor:
        return True
    if isinstance(ancestor, QFrame) and cur_shape in (
        Qt.CursorShape.PointingHandCursor,
        Qt.CursorShape.SizeAllCursor,
    ):
        return True
    if ancestor.testAttribute(Qt.WidgetAttribute.WA_SetCursor) and cur_shape in (
        Qt.CursorShape.PointingHandCursor,
        Qt.CursorShape.SizeAllCursor,
    ):
        return True
    return False


def enable_selectable_labels(root: QWidget) -> int:
    """Enable mouse text selection (Ctrl+C copy) on safe informational QLabels inside `root`.

    Skips pure icon/dot/grip labels, frameless docks/drag handles, buttons, and clickable
    QFrame/custom cards (`PointingHandCursor` / `SizeAllCursor` / custom `mousePressEvent`)
    so custom click & drag interactions never regress.
    """
    if root is None:
        return 0
    if _is_ancestor_blocking_label_select(root):
        return 0

    labels: list[QLabel] = list(root.findChildren(QLabel))
    if isinstance(root, QLabel) and root not in labels:
        labels.insert(0, root)

    target_flags = (
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.LinksAccessibleByMouse
    )
    browser_flags = Qt.TextInteractionFlag.TextBrowserInteraction
    updated = 0

    for lbl in labels:
        if bool(lbl.property("poe2_no_label_select")):
            continue
        if lbl.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents):
            continue
        if not (lbl.text() or "").strip():
            continue

        obj_name = lbl.objectName() or ""
        if obj_name and any(tok in obj_name for tok in _NO_SELECT_OBJECT_TOKENS):
            continue

        # Preserve custom clickable QLabel subclasses or instance-level mousePressEvent handlers
        if (
            type(lbl).mousePressEvent is not QLabel.mousePressEvent
            or "mousePressEvent" in lbl.__dict__
        ):
            continue
        if lbl.testAttribute(Qt.WidgetAttribute.WA_SetCursor) and lbl.cursor().shape() in (
            Qt.CursorShape.PointingHandCursor,
            Qt.CursorShape.SizeAllCursor,
        ):
            continue

        blocked = False
        ancestor = lbl.parentWidget()
        while ancestor is not None:
            if _is_ancestor_blocking_label_select(ancestor):
                blocked = True
                break
            if ancestor is root:
                # Continue walking above `root` too in case `root` is a child container inside a dock/card
                ancestor = ancestor.parentWidget()
                continue
            ancestor = ancestor.parentWidget()
        if blocked:
            continue

        cur_flags = lbl.textInteractionFlags()
        if (cur_flags & browser_flags) == browser_flags:
            new_flags = cur_flags
        else:
            new_flags = cur_flags | target_flags

        cur_fp = lbl.focusPolicy()
        if cur_fp in (
            Qt.FocusPolicy.ClickFocus,
            Qt.FocusPolicy.StrongFocus,
            Qt.FocusPolicy.WheelFocus,
        ):
            new_fp = cur_fp
        elif cur_fp == Qt.FocusPolicy.TabFocus:
            new_fp = Qt.FocusPolicy.StrongFocus
        else:
            new_fp = Qt.FocusPolicy.ClickFocus

        changed = False
        if new_flags != cur_flags:
            lbl.setTextInteractionFlags(new_flags)
            changed = True
        if new_fp != cur_fp:
            lbl.setFocusPolicy(new_fp)
            changed = True
        if changed:
            updated += 1

    return updated


def repolish(widget: QWidget) -> None:
    """Re-evaluate QSS dynamic property selectors on `widget` without re-parsing inline CSS."""
    if widget is None:
        return
    st = widget.style()
    if st is not None:
        st.unpolish(widget)
        st.polish(widget)
    widget.update()


def set_widget_state(widget: QWidget, **props: object) -> bool:
    """Update one or more Qt dynamic properties and repolish only if a value actually changed."""
    if widget is None:
        return False
    changed = False
    for key, val in props.items():
        if widget.property(key) != val:
            widget.setProperty(key, val)
            changed = True
    if changed:
        repolish(widget)
    return changed


def apply_accessible_names(root: QWidget) -> int:
    """Ensure icon-only buttons and controls inside `root` expose accessible names from tooltips."""
    if root is None:
        return 0
    from PySide6.QtWidgets import QAbstractButton, QLineEdit, QComboBox

    updated = 0
    for btn in root.findChildren(QAbstractButton):
        if btn.accessibleName():
            continue
        tip = (btn.toolTip() or "").strip()
        txt = (btn.text() or "").strip()
        # Clean first line of tooltip for concise screen-reader / UIA name
        tip_first = tip.splitlines()[0].strip() if tip else ""
        if tip_first and (not txt or len(txt) <= 3 or not any(ch.isalnum() for ch in txt)):
            btn.setAccessibleName(tip_first)
            if tip and tip != tip_first and not btn.accessibleDescription():
                btn.setAccessibleDescription(tip)
            updated += 1
        elif txt and not any(ch.isalnum() for ch in txt) and btn.objectName():
            btn.setAccessibleName(btn.objectName())
            updated += 1
    for field in root.findChildren(QLineEdit):
        if not field.accessibleName():
            ph = (field.placeholderText() or field.toolTip() or "").strip()
            if ph:
                field.setAccessibleName(ph.splitlines()[0].strip())
                updated += 1
    for combo in root.findChildren(QComboBox):
        if not combo.accessibleName():
            tip = (combo.toolTip() or "").strip()
            if tip:
                combo.setAccessibleName(tip.splitlines()[0].strip())
                updated += 1
    return updated


