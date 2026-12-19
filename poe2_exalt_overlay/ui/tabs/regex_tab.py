"""PoE 2 Stash / Vendor RegEx Builder tab widget."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...i18n import t
from ...regex_builder import (
    REGEX_CHIPS,
    STASH_REGEX_LIMIT,
    RegexChip,
    RegexGroup,
    RegexResult,
    build_stash_regex,
)

_GROUP_ORDER: tuple[tuple[RegexGroup, str, int], ...] = (
    ("waystone", "dash.regex.grp_waystone", 4),
    ("tablet", "dash.regex.grp_tablet", 4),
    ("gear", "dash.regex.grp_gear", 4),
)

_DANGER_CHIP_QSS = """
QPushButton#ChipButton[negate="true"]:checked {
    background-color: #2E191B;
    border-color: #C84B55;
    color: #F79A9E;
    font-weight: 600;
}
"""

_PROGRESS_BAR_BASE_QSS = """
QProgressBar {
    background-color: #11151E;
    border: 1px solid #2A3142;
    border-radius: 3px;
    height: 6px;
}
QProgressBar::chunk {
    background-color: %s;
    border-radius: 2px;
}
"""


class RegexTabWidget(QWidget):
    """Interactive PoE 2 stash/vendor RegEx builder with EN/TR toggle and 250-char guard."""

    regex_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._regex_lang: str = "en"
        self._chip_buttons: dict[str, QPushButton] = {}
        self._group_labels: dict[RegexGroup, QLabel] = {}
        self._copied_active: bool = False
        self._last_result: RegexResult = build_stash_regex([], lang="en", limit=STASH_REGEX_LIMIT)

        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(1500)
        self._copied_timer.timeout.connect(self._reset_copy_button)

        self._build_ui()
        self.retranslate_ui()
        self._rebuild_regex()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Header + EN/TR client regex toggle
        hdr_card = QFrame()
        hdr_card.setObjectName("SurfaceCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(12, 8, 12, 8)
        hdr_lay.setSpacing(8)

        self.header_lbl = QLabel()
        hdr_font = QFont(self.header_lbl.font())
        hdr_font.setPointSize(max(10, hdr_font.pointSize() + 1))
        hdr_font.setBold(True)
        self.header_lbl.setFont(hdr_font)
        self.header_lbl.setStyleSheet("background: transparent; color: #F3CA63;")
        hdr_lay.addWidget(self.header_lbl, 1)

        self.active_count_pill = QLabel("0")
        self.active_count_pill.setObjectName("BadgePill")
        hdr_lay.addWidget(self.active_count_pill)

        self.lang_lbl = QLabel()
        self.lang_lbl.setObjectName("MutedLabel")
        hdr_lay.addWidget(self.lang_lbl)

        self.lang_group = QButtonGroup(self)
        self.lang_group.setExclusive(True)

        self.lang_en_btn = QPushButton("EN")
        self.lang_en_btn.setObjectName("ChipButton")
        self.lang_en_btn.setCheckable(True)
        self.lang_en_btn.setChecked(True)
        self.lang_en_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_en_btn.setMinimumWidth(46)

        self.lang_tr_btn = QPushButton("TR")
        self.lang_tr_btn.setObjectName("ChipButton")
        self.lang_tr_btn.setCheckable(True)
        self.lang_tr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_tr_btn.setMinimumWidth(46)

        self.lang_group.addButton(self.lang_en_btn, 0)
        self.lang_group.addButton(self.lang_tr_btn, 1)
        self.lang_group.idToggled.connect(self._on_lang_toggled)

        hdr_lay.addWidget(self.lang_en_btn)
        hdr_lay.addWidget(self.lang_tr_btn)
        root.addWidget(hdr_card)

        # Scrollable chip groups (laptop-friendly)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_body = QWidget()
        scroll_body.setStyleSheet("background: transparent;")
        groups_lay = QVBoxLayout(scroll_body)
        groups_lay.setContentsMargins(0, 0, 2, 0)
        groups_lay.setSpacing(8)

        grouped: dict[RegexGroup, list[RegexChip]] = {
            "waystone": [],
            "tablet": [],
            "gear": [],
        }
        for chip in REGEX_CHIPS:
            grouped[chip.group].append(chip)

        for grp_key, _title_key, cols in _GROUP_ORDER:
            card = QFrame()
            card.setObjectName("SurfaceCard")
            card_lay = QVBoxLayout(card)
            card_lay.setContentsMargins(12, 8, 12, 10)
            card_lay.setSpacing(6)

            grp_title = QLabel()
            grp_title.setStyleSheet(
                "background: transparent; color: #CFD6E6; font-weight: 700; font-size: 11px;"
            )
            self._group_labels[grp_key] = grp_title
            card_lay.addWidget(grp_title)

            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(6)
            grid.setVerticalSpacing(6)
            for idx, chip in enumerate(grouped[grp_key]):
                btn = QPushButton()
                btn.setObjectName("ChipButton")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                if chip.negate:
                    btn.setProperty("negate", "true")
                    btn.setStyleSheet(_DANGER_CHIP_QSS)
                btn.toggled.connect(self._rebuild_regex)
                self._chip_buttons[chip.key] = btn
                row, col = divmod(idx, cols)
                grid.addWidget(btn, row, col)
            for col in range(cols):
                grid.setColumnStretch(col, 1)
            card_lay.addLayout(grid)
            groups_lay.addWidget(card)

        groups_lay.addStretch(1)
        scroll.setWidget(scroll_body)
        root.addWidget(scroll, 1)

        # Custom terms card
        custom_card = QFrame()
        custom_card.setObjectName("SurfaceCard")
        custom_lay = QHBoxLayout(custom_card)
        custom_lay.setContentsMargins(12, 8, 12, 8)
        custom_lay.setSpacing(8)

        self.custom_input = QLineEdit()
        self.custom_input.textChanged.connect(self._rebuild_regex)
        custom_lay.addWidget(self.custom_input, 1)
        root.addWidget(custom_card)

        # Output card (counter + progress bar + readonly output + copy/clear)
        out_card = QFrame()
        out_card.setObjectName("SurfaceCard")
        out_lay = QVBoxLayout(out_card)
        out_lay.setContentsMargins(12, 10, 12, 10)
        out_lay.setSpacing(6)

        meter_row = QHBoxLayout()
        meter_row.setSpacing(8)
        self.char_count_lbl = QLabel(f"0 / {STASH_REGEX_LIMIT}")
        self.char_count_lbl.setStyleSheet(
            "background: transparent; color: #3DDC84; font-weight: 700; font-size: 11px;"
        )
        meter_row.addWidget(self.char_count_lbl)

        self.length_bar = QProgressBar()
        self.length_bar.setRange(0, STASH_REGEX_LIMIT)
        self.length_bar.setValue(0)
        self.length_bar.setTextVisible(False)
        self.length_bar.setFixedHeight(8)
        self.length_bar.setStyleSheet(_PROGRESS_BAR_BASE_QSS % "#3DDC84")
        meter_row.addWidget(self.length_bar, 1)
        out_lay.addLayout(meter_row)

        self.limit_banner = QFrame()
        self.limit_banner.setObjectName("ErrorBanner")
        banner_lay = QHBoxLayout(self.limit_banner)
        banner_lay.setContentsMargins(8, 4, 8, 4)
        self.limit_warn_lbl = QLabel()
        self.limit_warn_lbl.setWordWrap(True)
        banner_lay.addWidget(self.limit_warn_lbl)
        self.limit_banner.setVisible(False)
        out_lay.addWidget(self.limit_banner)

        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(8)

        self.output_edit = QLineEdit()
        self.output_edit.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(max(9, mono.pointSize()))
        self.output_edit.setFont(mono)
        self.output_edit.setStyleSheet(
            "QLineEdit { background-color: #0B0E14; border: 1px solid #303950;"
            " color: #F5CF76; padding: 6px 8px; border-radius: 5px; }"
        )
        cmd_row.addWidget(self.output_edit, 1)

        self.copy_btn = QPushButton()
        self.copy_btn.setObjectName("GoldButton")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setMinimumWidth(112)
        self.copy_btn.clicked.connect(self._on_copy_clicked)
        cmd_row.addWidget(self.copy_btn)

        self.clear_btn = QPushButton()
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_selection)
        cmd_row.addWidget(self.clear_btn)

        out_lay.addLayout(cmd_row)
        root.addWidget(out_card)

    def _on_lang_toggled(self, btn_id: int, checked: bool) -> None:
        if not checked:
            return
        self._regex_lang = "tr" if btn_id == 1 else "en"
        self._update_chip_tooltips()
        self._rebuild_regex()

    def _update_chip_tooltips(self) -> None:
        for chip in REGEX_CHIPS:
            sample_pat = chip.pattern_tr if self._regex_lang == "tr" else chip.pattern_en
            self._chip_buttons[chip.key].setToolTip(sample_pat)

    def _parse_custom_terms(self) -> list[str]:
        raw = self.custom_input.text()
        if not raw.strip():
            return []
        return [part.strip() for part in raw.split(",") if part.strip()]

    def _rebuild_regex(self) -> None:
        selected = [chip.key for chip in REGEX_CHIPS if self._chip_buttons[chip.key].isChecked()]
        res = build_stash_regex(
            selected,
            lang=self._regex_lang,
            custom_terms=self._parse_custom_terms(),
            limit=STASH_REGEX_LIMIT,
        )
        self._last_result = res
        self.output_edit.setText(res.pattern)
        self.active_count_pill.setText(str(len(res.active_keys)))

        self.char_count_lbl.setText(f"{res.length} / {res.limit}")
        self.length_bar.setMaximum(res.limit)
        self.length_bar.setValue(min(res.length, res.limit))

        if res.exceeds_limit:
            color = "#F46060"
        elif res.length >= int(res.limit * 0.8):
            color = "#F3CA63"
        else:
            color = "#3DDC84"

        self.char_count_lbl.setStyleSheet(
            f"background: transparent; color: {color}; font-weight: 700; font-size: 11px;"
        )
        self.length_bar.setStyleSheet(_PROGRESS_BAR_BASE_QSS % color)
        self.limit_banner.setVisible(res.exceeds_limit)
        self.copy_btn.setEnabled(bool(res.pattern))
        self.regex_changed.emit(res.pattern)

    def _on_copy_clicked(self) -> None:
        pattern = self._last_result.pattern
        if not pattern:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(pattern)
        self._copied_active = True
        self.copy_btn.setText(t("dash.regex.copied"))
        self._copied_timer.start()

    def _reset_copy_button(self) -> None:
        self._copied_active = False
        self.copy_btn.setText(t("dash.regex.copy"))

    def clear_selection(self) -> None:
        for btn in self._chip_buttons.values():
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
        self.custom_input.blockSignals(True)
        self.custom_input.clear()
        self.custom_input.blockSignals(False)
        self._rebuild_regex()

    def selected_keys(self) -> list[str]:
        return [chip.key for chip in REGEX_CHIPS if self._chip_buttons[chip.key].isChecked()]

    def set_selected_keys(self, keys: list[str]) -> None:
        target = set(keys)
        for key, btn in self._chip_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key in target)
            btn.blockSignals(False)
        self._rebuild_regex()

    def regex_lang(self) -> str:
        return self._regex_lang

    def set_regex_lang(self, lang: str) -> None:
        code = "tr" if str(lang or "en").strip().lower().startswith("tr") else "en"
        self._regex_lang = code
        target_btn = self.lang_tr_btn if code == "tr" else self.lang_en_btn
        target_btn.setChecked(True)
        self._update_chip_tooltips()
        self._rebuild_regex()

    def current_result(self) -> RegexResult:
        return self._last_result

    def retranslate_ui(self) -> None:
        self.header_lbl.setText(t("dash.regex.hdr"))
        self.lang_lbl.setText(t("dash.regex.lang_lbl"))
        for grp_key, title_key, _cols in _GROUP_ORDER:
            self._group_labels[grp_key].setText(t(title_key))
        for chip in REGEX_CHIPS:
            self._chip_buttons[chip.key].setText(t(f"dash.regex.chip.{chip.key}"))
        self._update_chip_tooltips()
        self.custom_input.setPlaceholderText(t("dash.regex.custom_ph"))
        self.limit_warn_lbl.setText(t("dash.regex.limit_warn"))
        self.copy_btn.setText(t("dash.regex.copied" if self._copied_active else "dash.regex.copy"))
        self.clear_btn.setText(t("dash.regex.clear"))
