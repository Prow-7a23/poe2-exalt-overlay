"""Safe PoE 2 Loot Filter (.filter) Patcher tab widget."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...filter_patcher import (
    PatchStats,
    build_filter_patch_block,
    compute_patch_stats,
    default_output_path,
    normalize_preset_key,
    patch_filter_file,
)
from ...i18n import t
from ...models import CurrencyRates, EconomyQuote
from ..theme import DarkDoubleSpinBox


class _FilterSyntaxHighlighter(QSyntaxHighlighter):
    """Lightweight PoE 2 `.filter` syntax highlighter for the live preview."""

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []

        fmt_comment = QTextCharFormat()
        fmt_comment.setForeground(QColor("#6E7A94"))

        fmt_block = QTextCharFormat()
        fmt_block.setForeground(QColor("#F3CA63"))
        fmt_block.setFontWeight(QFont.Weight.Bold)

        fmt_cond = QTextCharFormat()
        fmt_cond.setForeground(QColor("#60A5FA"))

        fmt_style = QTextCharFormat()
        fmt_style.setForeground(QColor("#6EE7A8"))

        fmt_str = QTextCharFormat()
        fmt_str.setForeground(QColor("#FFE394"))

        fmt_marker = QTextCharFormat()
        fmt_marker.setForeground(QColor("#C084FC"))
        fmt_marker.setFontWeight(QFont.Weight.Bold)

        self._rules = [
            (re.compile(r"\b(?:Show|Hide)\b"), fmt_block),
            (
                re.compile(
                    r"\b(?:Class|BaseType|Rarity|AreaLevel|ItemLevel|Quality|Sockets|StackSize)\b"
                ),
                fmt_cond,
            ),
            (
                re.compile(
                    r"\b(?:SetFontSize|SetTextColor|SetBorderColor|SetBackgroundColor|"
                    r"PlayAlertSound|MinimapIcon|PlayEffect)\b"
                ),
                fmt_style,
            ),
            (re.compile(r'"[^"]*"'), fmt_str),
            (re.compile(r"#.*$"), fmt_comment),
            (re.compile(r"^# (?:BEGIN|END) POE2-EXALT-OVERLAY.*$"), fmt_marker),
        ]

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)


class FilterTabWidget(QWidget):
    """Interactive PoE 2 `.filter` safe copy patcher styled with the dark-gold theme."""

    filter_generated = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rates: CurrencyRates | None = None
        self._quotes: list[EconomyQuote] = []
        self._preset_key: str = "custom"
        self._last_patch_block: str = ""
        self._last_stats: PatchStats = PatchStats()
        self._status_kind: str = "idle"  # "idle" | "saved" | "error"
        self._status_detail: str = ""

        self._build_ui()
        self.retranslate_ui()
        self._rebuild_preview()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Header card with title + active preset pill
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

        self.preset_pill = QLabel()
        self.preset_pill.setObjectName("GoldPill")
        self.preset_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr_lay.addWidget(self.preset_pill)
        root.addWidget(hdr_card)

        # Safe source / output paths card
        io_card = QFrame()
        io_card.setObjectName("SurfaceCard")
        io_lay = QVBoxLayout(io_card)
        io_lay.setContentsMargins(12, 10, 12, 10)
        io_lay.setSpacing(7)

        src_row = QHBoxLayout()
        src_row.setSpacing(8)
        self.src_lbl = QLabel()
        self.src_lbl.setMinimumWidth(112)
        self.src_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-weight: 600;")
        src_row.addWidget(self.src_lbl)

        self.src_edit = QLineEdit()
        self.src_edit.setPlaceholderText("C:/Users/.../Documents/My Games/Path of Exile 2/NeverSink.filter")
        self.src_edit.textChanged.connect(self._on_source_path_changed)
        src_row.addWidget(self.src_edit, 1)

        self.browse_btn = QPushButton()
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.setMinimumWidth(96)
        self.browse_btn.clicked.connect(self._on_browse_clicked)
        src_row.addWidget(self.browse_btn)
        io_lay.addLayout(src_row)

        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self.out_lbl = QLabel()
        self.out_lbl.setMinimumWidth(112)
        self.out_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-weight: 600;")
        out_row.addWidget(self.out_lbl)

        self.out_edit = QLineEdit()
        self.out_edit.setReadOnly(True)
        self.out_edit.setPlaceholderText("*_PoE2Exalt.filter")
        self.out_edit.setStyleSheet(
            "QLineEdit { background-color: #0D111A; border: 1px solid #303950;"
            " color: #6EE7A8; padding: 5px 8px; border-radius: 5px; }"
        )
        out_row.addWidget(self.out_edit, 1)
        io_lay.addLayout(out_row)

        self.safe_note_lbl = QLabel()
        self.safe_note_lbl.setWordWrap(True)
        self.safe_note_lbl.setStyleSheet(
            "background: transparent; color: #6EE7A8; font-size: 11px; padding-left: 120px;"
        )
        io_lay.addWidget(self.safe_note_lbl)
        root.addWidget(io_card)

        # Tier thresholds + build base toggle card
        opts_card = QFrame()
        opts_card.setObjectName("SurfaceCard")
        opts_lay = QHBoxLayout(opts_card)
        opts_lay.setContentsMargins(12, 8, 12, 8)
        opts_lay.setSpacing(12)

        self.s_div_lbl = QLabel()
        self.s_div_lbl.setStyleSheet("background: transparent; color: #F48B8B; font-weight: 700;")
        opts_lay.addWidget(self.s_div_lbl)

        self.s_div_spin = DarkDoubleSpinBox()
        self.s_div_spin.setRange(0.1, 1000.0)
        self.s_div_spin.setDecimals(1)
        self.s_div_spin.setSingleStep(0.5)
        self.s_div_spin.setValue(1.0)
        self.s_div_spin.setSuffix(" Div")
        self.s_div_spin.setMinimumWidth(104)
        self.s_div_spin.valueChanged.connect(self._rebuild_preview)
        opts_lay.addWidget(self.s_div_spin)

        self.a_ex_lbl = QLabel()
        self.a_ex_lbl.setStyleSheet("background: transparent; color: #F3CA63; font-weight: 700;")
        opts_lay.addWidget(self.a_ex_lbl)

        self.a_ex_spin = DarkDoubleSpinBox()
        self.a_ex_spin.setRange(1.0, 10000.0)
        self.a_ex_spin.setDecimals(0)
        self.a_ex_spin.setSingleStep(5.0)
        self.a_ex_spin.setValue(15.0)
        self.a_ex_spin.setSuffix(" Ex")
        self.a_ex_spin.setMinimumWidth(104)
        self.a_ex_spin.valueChanged.connect(self._rebuild_preview)
        opts_lay.addWidget(self.a_ex_spin)

        self.inc_bases_chk = QCheckBox()
        self.inc_bases_chk.setChecked(True)
        self.inc_bases_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.inc_bases_chk.setStyleSheet("background: transparent; color: #DCE5F5; font-weight: 600;")
        self.inc_bases_chk.toggled.connect(self._rebuild_preview)
        opts_lay.addWidget(self.inc_bases_chk)

        opts_lay.addStretch(1)
        root.addWidget(opts_card)

        # Monospace live preview card
        preview_card = QFrame()
        preview_card.setObjectName("SurfaceCard")
        prev_lay = QVBoxLayout(preview_card)
        prev_lay.setContentsMargins(12, 8, 12, 10)
        prev_lay.setSpacing(6)

        prev_hdr_row = QHBoxLayout()
        prev_hdr_row.setSpacing(8)
        self.preview_hdr_lbl = QLabel()
        self.preview_hdr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-weight: 700; font-size: 11px;"
        )
        prev_hdr_row.addWidget(self.preview_hdr_lbl, 1)

        self.stats_pill = QLabel("S: 0 · A: 0 · Bases: 0")
        self.stats_pill.setObjectName("BadgePill")
        prev_hdr_row.addWidget(self.stats_pill)
        prev_lay.addLayout(prev_hdr_row)

        self.preview_edit = QPlainTextEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(max(9, mono.pointSize()))
        self.preview_edit.setFont(mono)
        self.preview_edit.setStyleSheet(
            "QPlainTextEdit { background-color: #0B0E14; border: 1px solid #303950;"
            " color: #DCE5F5; padding: 8px; border-radius: 6px; }"
        )
        self._highlighter = _FilterSyntaxHighlighter(self.preview_edit.document())
        prev_lay.addWidget(self.preview_edit, 1)
        root.addWidget(preview_card, 1)

        # Footer action bar with status feedback + Generate Safe Copy button
        act_row = QHBoxLayout()
        act_row.setSpacing(10)

        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet("background: transparent; color: #8E97AD; font-size: 11px;")
        act_row.addWidget(self.status_lbl, 1)

        self.generate_btn = QPushButton()
        self.generate_btn.setObjectName("GoldButton")
        self.generate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.generate_btn.setMinimumWidth(180)
        self.generate_btn.setMinimumHeight(34)
        self.generate_btn.clicked.connect(self._on_generate_clicked)
        act_row.addWidget(self.generate_btn)
        root.addLayout(act_row)

    def _on_source_path_changed(self, text: str) -> None:
        raw = text.strip()
        if raw:
            self.out_edit.setText(str(default_output_path(raw)))
        else:
            self.out_edit.clear()
        self.generate_btn.setEnabled(bool(raw))
        if self._status_kind != "idle":
            self._set_status("idle")

    def _on_browse_clicked(self) -> None:
        start_dir = ""
        current = self.src_edit.text().strip()
        if current:
            parent = Path(current).parent
            if parent.exists():
                start_dir = str(parent)
        selected, _flt = QFileDialog.getOpenFileName(
            self,
            t("dash.filter.src_lbl"),
            start_dir,
            "PoE 2 Filter (*.filter);;All Files (*)",
        )
        if selected:
            self.src_edit.setText(selected)

    def _set_status(self, kind: str, detail: str = "") -> None:
        self._status_kind = kind
        self._status_detail = detail
        if kind == "saved":
            msg = t("dash.filter.saved")
            if detail:
                msg = f"{msg} — {detail}"
            self.status_lbl.setText(msg)
            self.status_lbl.setStyleSheet(
                "background: transparent; color: #6EE7A8; font-weight: 600; font-size: 11px;"
            )
        elif kind == "error":
            self.status_lbl.setText(detail)
            self.status_lbl.setStyleSheet(
                "background: transparent; color: #F48B8B; font-weight: 600; font-size: 11px;"
            )
        else:
            self.status_lbl.clear()
            self.status_lbl.setStyleSheet(
                "background: transparent; color: #8E97AD; font-size: 11px;"
            )

    def _update_preset_pill(self) -> None:
        label = t(f"dash.build.preset.{self._preset_key}")
        self.preset_pill.setText(label)

    def _rebuild_preview(self) -> None:
        high_div = float(self.s_div_spin.value())
        mid_ex = float(self.a_ex_spin.value())
        inc_bases = self.inc_bases_chk.isChecked()

        stats = compute_patch_stats(
            self._quotes,
            self._rates,
            preset_key=self._preset_key,
            high_div=high_div,
            mid_ex=mid_ex,
            include_build_bases=inc_bases,
        )
        block = build_filter_patch_block(
            self._quotes,
            self._rates,
            preset_key=self._preset_key,
            high_div=high_div,
            mid_ex=mid_ex,
            include_build_bases=inc_bases,
        )
        self._last_stats = stats
        self._last_patch_block = block
        self.stats_pill.setText(
            f"S: {stats.s_tier_count} · A: {stats.a_tier_count} · Bases: {stats.build_base_count}"
        )
        self.preview_edit.setPlainText(block)

    def _on_generate_clicked(self) -> None:
        src_raw = self.src_edit.text().strip()
        if not src_raw:
            return
        out_raw = self.out_edit.text().strip() or str(default_output_path(src_raw))
        src_path = Path(src_raw)
        out_path = Path(out_raw)

        try:
            saved_path = patch_filter_file(src_path, out_path, self._last_patch_block)
        except ValueError as exc:
            err_msg = str(exc)
            if "same as the source" in err_msg.lower():
                err_msg = t("dash.filter.err_same")
            self._set_status("error", err_msg)
            return
        except OSError as exc:
            self._set_status("error", str(exc))
            return

        self._set_status("saved", saved_path.name)
        self.filter_generated.emit(str(saved_path))

    def set_market_data(
        self,
        rates: CurrencyRates | None,
        quotes: list[EconomyQuote] | None,
    ) -> None:
        """Update cached market quotes/rates and refresh the live `.filter` preview."""
        self._rates = rates
        self._quotes = list(quotes) if quotes else []
        self._rebuild_preview()

    def set_preset_key(self, preset_key: str) -> None:
        """Update active build preset key and refresh the preset pill & preview."""
        self._preset_key = normalize_preset_key(preset_key)
        self._update_preset_pill()
        self._rebuild_preview()

    def source_path(self) -> str:
        return self.src_edit.text().strip()

    def set_source_path(self, path: str | Path) -> None:
        self.src_edit.setText(str(path))

    def output_path(self) -> str:
        return self.out_edit.text().strip()

    def current_patch_block(self) -> str:
        return self._last_patch_block

    def retranslate_ui(self) -> None:
        self.header_lbl.setText(t("dash.filter.hdr"))
        self._update_preset_pill()
        self.src_lbl.setText(t("dash.filter.src_lbl"))
        self.browse_btn.setText(t("dash.filter.browse"))
        self.out_lbl.setText(t("dash.filter.out_lbl"))
        self.safe_note_lbl.setText(t("dash.filter.safe_note"))
        self.s_div_lbl.setText(t("dash.filter.s_div"))
        self.a_ex_lbl.setText(t("dash.filter.a_ex"))
        self.inc_bases_chk.setText(t("dash.filter.inc_bases"))
        self.preview_hdr_lbl.setText(t("dash.filter.preview_hdr"))
        self.generate_btn.setText(t("dash.filter.generate"))
        self.generate_btn.setEnabled(bool(self.src_edit.text().strip()))
        if self._status_kind == "saved":
            self._set_status("saved", self._status_detail)
        elif self._status_kind == "error":
            self._set_status("error", self._status_detail)
