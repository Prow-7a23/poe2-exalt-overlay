"""PoE 2 In-Game Font Guide & Live Preview tab widget.

Provides a GGG ToS-safe workflow for customizing Path of Exile 2's in-game font
via the Windows Registry ``FontSubstitutes`` table (``Fontin`` and
``Fontin SmallCaps``), including curated presets, a searchable system font
picker, a live PoE 2 item tooltip & loot-drop preview with serif comparison,
1-click UAC apply/restore or ``.reg`` export, and a 4-step manual Regedit guide.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...font_guide import (
    FONT_SUBSTITUTES_REG_PATH,
    POE2_FONT_KEYS,
    RECOMMENDED_POE2_FONTS,
    FontPreset,
    apply_reg_file_via_uac,
    build_apply_reg_content,
    build_restore_reg_content,
    read_current_font_substitutes,
    sanitize_font_name,
    summarize_active_font,
    write_reg_file,
)
from ...i18n import t
from ..theme import enable_selectable_labels

_BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    "Windows": ("#152538", "#355E8A", "#8CC4FF"),
    "Video": ("#2C1C38", "#7B4BA8", "#D9A8FF"),
    "Modern": ("#122823", "#2D7A67", "#7CE8CC"),
    "Mono": ("#2B2313", "#8A6B28", "#F3CA63"),
}

_PRESET_CARD_QSS = """
QPushButton#FontPresetCard {
    background-color: #111622;
    border: 1px solid #283146;
    border-radius: 7px;
    padding: 0px;
    text-align: left;
}
QPushButton#FontPresetCard:hover {
    background-color: #171E2E;
    border-color: #546489;
}
QPushButton#FontPresetCard:checked {
    background-color: #211C12;
    border: 1.5px solid #E6B84C;
}
"""

_MONO_INPUT_QSS = (
    "QLineEdit { background-color: #0D1119; border: 1px solid #2B3449; border-radius: 5px; "
    "padding: 4px 8px; color: #E2E8F5; font-family: 'Consolas', 'DejaVu Sans Mono', monospace; "
    "font-size: 11px; }"
)

_REG_PREVIEW_QSS = (
    "QPlainTextEdit { background-color: #0B0F17; border: 1px solid #283146; border-radius: 6px; "
    "padding: 6px 8px; color: #B8DFCA; font-family: 'Consolas', 'DejaVu Sans Mono', monospace; "
    "font-size: 11px; }"
)

_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename_slug(font_name: str) -> str:
    slug = _SAFE_SLUG_RE.sub("-", font_name.strip()).strip("-")
    return slug or "Custom"


class _FontPresetCard(QPushButton):
    """Clickable dark-gold preset card displaying font name, badge, status, and note."""

    def __init__(
        self,
        preset: FontPreset,
        installed: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.preset = preset
        self._installed = installed
        self.setObjectName("FontPresetCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(_PRESET_CARD_QSS)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumHeight(64)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.name_lbl = QLabel(preset.name)
        self.name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.name_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.name_lbl.setStyleSheet(
            "background: transparent; color: #F0F3FA; font-size: 12px; font-weight: 700;"
        )
        top_row.addWidget(self.name_lbl, 1)

        bg, border, fg = _BADGE_STYLES.get(preset.badge, ("#202636", "#303950", "#CFD6E6"))
        self.badge_lbl = QLabel(preset.badge)
        self.badge_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.badge_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.badge_lbl.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {border}; border-radius: 4px; "
            f"padding: 1px 6px; color: {fg}; font-size: 10px; font-weight: 600;"
        )
        top_row.addWidget(self.badge_lbl, 0)

        self.installed_lbl = QLabel("✓" if installed else "•")
        self.installed_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.installed_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.installed_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.installed_lbl.setFixedWidth(14)
        self._apply_installed_style(installed)
        top_row.addWidget(self.installed_lbl, 0)

        lay.addLayout(top_row)

        self.note_lbl = QLabel()
        self.note_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.note_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.note_lbl.setWordWrap(True)
        self.note_lbl.setStyleSheet(
            "background: transparent; color: #8E97AD; font-size: 10.5px; font-weight: 400;"
        )
        lay.addWidget(self.note_lbl)

    def _apply_installed_style(self, installed: bool) -> None:
        self._installed = installed
        if installed:
            self.installed_lbl.setText("✓")
            self.installed_lbl.setStyleSheet(
                "background: transparent; color: #6EE7A8; font-size: 12px; font-weight: 700;"
            )
        else:
            self.installed_lbl.setText("•")
            self.installed_lbl.setStyleSheet(
                "background: transparent; color: #5C667E; font-size: 12px; font-weight: 700;"
            )

    def retranslate(self) -> None:
        self.note_lbl.setText(t(self.preset.note_key))


class FontGuideTabWidget(QWidget):
    """Interactive PoE 2 In-Game Font Guide & Live Preview tab."""

    font_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected_font: str = RECOMMENDED_POE2_FONTS[0].name
        self._preview_size: int = 13
        self._installed_families: list[str] = sorted(
            QFontDatabase.families(), key=str.casefold
        )
        self._installed_lower: set[str] = {f.casefold() for f in self._installed_families}
        self._preset_cards: dict[str, _FontPresetCard] = {}
        self._active_reg_subs: dict[str, str] = {}
        self._last_status_kind: str = ""
        self._last_status_text: str = ""

        self._build_ui()
        self.retranslate_ui()
        self.select_font(self._selected_font)
        self.refresh_registry_status()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------
    def selected_font(self) -> str:
        return self._selected_font

    def select_font(self, font_name: str) -> None:
        """Select a font name, syncing preset cards, combo box, preview, and guide."""
        cleaned = (font_name or "").strip()
        self._selected_font = cleaned

        if self.font_combo.currentText() != cleaned:
            self.font_combo.blockSignals(True)
            idx = self.font_combo.findText(cleaned, Qt.MatchFlag.MatchFixedString)
            if idx >= 0:
                self.font_combo.setCurrentIndex(idx)
            else:
                self.font_combo.setEditText(cleaned)
            self.font_combo.blockSignals(False)

        self._sync_preset_selection()
        self._update_installed_indicator()
        self._update_live_preview()
        self._update_guide_and_reg_preview()
        self.font_selected.emit(cleaned)

    def refresh_registry_status(self) -> None:
        """Query Windows Registry for active PoE 2 FontSubstitutes and update pill."""
        if sys.platform != "win32":
            self._active_reg_subs = {}
            self.status_pill.setText(f"● {t('font.status.non_win')}")
            self.status_pill.setStyleSheet(
                "background-color: #2A2013; border: 1px solid #916A28; "
                "border-radius: 4px; padding: 3px 10px; color: #F3CA63; "
                "font-size: 11px; font-weight: 600;"
            )
            return

        self._active_reg_subs = read_current_font_substitutes()
        active = summarize_active_font(self._active_reg_subs)
        if active:
            self.status_pill.setText(f"● {t('font.status.custom', font=active)}")
            self.status_pill.setStyleSheet(
                "background-color: #12281D; border: 1px solid #2E8B57; "
                "border-radius: 4px; padding: 3px 10px; color: #6EE7A8; "
                "font-size: 11px; font-weight: 600;"
            )
        else:
            self.status_pill.setText(f"● {t('font.status.default')}")
            self.status_pill.setStyleSheet(
                "background-color: #202636; border: 1px solid #303950; "
                "border-radius: 4px; padding: 3px 10px; color: #CFD6E6; "
                "font-size: 11px; font-weight: 600;"
            )

    def retranslate_ui(self) -> None:
        """Refresh all localized strings when the active UI language changes."""
        self.title_lbl.setText(t("font.title"))
        self.refresh_btn.setText(t("font.refresh_btn"))
        self.tos_note_lbl.setText(t("font.tos_note"))
        self.refresh_registry_status()

        self.presets_title_lbl.setText(t("font.presets_title"))
        for card in self._preset_cards.values():
            card.retranslate()

        self.system_lbl.setText(t("font.system_lbl"))
        line_edit = self.font_combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText(t("font.system_ph"))
        self._update_installed_indicator()

        self.preview_title_lbl.setText(t("font.preview_title"))
        self.compare_chk.setText(t("font.preview_compare_chk"))
        self.preview_size_lbl.setText(t("font.preview_size_lbl"))
        self.preview_tr_lbl.setText(t("font.preview_tr_sample"))

        self.actions_title_lbl.setText(t("font.actions_title"))
        self.apply_uac_btn.setText(t("font.apply_uac_btn"))
        self.save_reg_btn.setText(t("font.save_reg_btn"))
        self.restore_btn.setText(t("font.restore_btn"))
        self.save_restore_reg_btn.setText(t("font.save_restore_reg_btn"))

        self.guide_title_lbl.setText(t("font.guide_title"))
        self.step1_lbl.setText(t("font.step1"))
        self.step2_lbl.setText(t("font.step2"))
        self.step4_lbl.setText(t("font.step4"))
        self.reg_preview_lbl.setText(t("font.reg_preview_lbl"))

        copy_txt = t("font.copy_btn")
        self.copy_path_btn.setText(copy_txt)
        self.copy_fontin_btn.setText(copy_txt)
        self.copy_smallcaps_btn.setText(copy_txt)
        self.copy_font_btn.setText(copy_txt)

        self._update_guide_and_reg_preview()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()
        content.setObjectName("FontGuideScrollContent")
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(10, 10, 10, 12)
        content_lay.setSpacing(10)

        # 1) Header & Status Card
        content_lay.addWidget(self._build_header_card())

        # 2) Main 2-Column Split (Left: Font Picker, Right: Live Preview)
        split_row = QHBoxLayout()
        split_row.setContentsMargins(0, 0, 0, 0)
        split_row.setSpacing(10)
        split_row.addWidget(self._build_picker_card(), 5)
        split_row.addWidget(self._build_preview_card(), 5)
        content_lay.addLayout(split_row)

        # 3) Action Bar & 4-Step Interactive Manual Guide
        content_lay.addWidget(self._build_actions_and_guide_card())

        content_lay.addStretch(1)
        self.scroll_area.setWidget(content)
        root.addWidget(self.scroll_area, 1)

        # Make static informational labels selectable while keeping preset card labels click-through
        enable_selectable_labels(self)
        for card in self._preset_cards.values():
            for lbl in (card.name_lbl, card.badge_lbl, card.installed_lbl, card.note_lbl):
                lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
                lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def _build_header_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 14px; font-weight: 700;"
        )
        top_row.addWidget(self.title_lbl, 1)

        self.status_pill = QLabel()
        self.status_pill.setObjectName("BadgePill")
        top_row.addWidget(self.status_pill, 0)

        self.refresh_btn = QPushButton()
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh_registry_status)
        top_row.addWidget(self.refresh_btn, 0)

        lay.addLayout(top_row)

        tos_banner = QFrame()
        tos_banner.setObjectName("FontTosBanner")
        tos_banner.setStyleSheet(
            "QFrame#FontTosBanner { background-color: #10241A; border: 1px solid #2A7A4F; "
            "border-radius: 6px; }"
        )
        tos_lay = QHBoxLayout(tos_banner)
        tos_lay.setContentsMargins(10, 7, 10, 7)
        tos_lay.setSpacing(8)

        shield_lbl = QLabel("🛡")
        shield_lbl.setStyleSheet("background: transparent; color: #6EE7A8; font-size: 13px;")
        tos_lay.addWidget(shield_lbl, 0, Qt.AlignmentFlag.AlignTop)

        self.tos_note_lbl = QLabel()
        self.tos_note_lbl.setWordWrap(True)
        self.tos_note_lbl.setStyleSheet(
            "background: transparent; color: #8EF0BA; font-size: 11.5px; font-weight: 500;"
        )
        tos_lay.addWidget(self.tos_note_lbl, 1)

        lay.addWidget(tos_banner)
        return card

    def _build_picker_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        self.presets_title_lbl = QLabel()
        self.presets_title_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 12.5px; font-weight: 700;"
        )
        lay.addWidget(self.presets_title_lbl)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(7)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        for idx, preset in enumerate(RECOMMENDED_POE2_FONTS):
            installed = preset.name.casefold() in self._installed_lower
            preset_card = _FontPresetCard(preset, installed=installed)
            preset_card.clicked.connect(
                lambda _checked=False, name=preset.name: self.select_font(name)
            )
            self._preset_cards[preset.name] = preset_card
            grid.addWidget(preset_card, idx // 2, idx % 2)

        lay.addLayout(grid)

        # System font picker section
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #252E42;")
        lay.addWidget(divider)

        self.system_lbl = QLabel()
        self.system_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-size: 11.5px; font-weight: 600;"
        )
        lay.addWidget(self.system_lbl)

        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        self.font_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.font_combo.addItems(self._installed_families)
        self.font_combo.setMinimumHeight(30)

        completer = QCompleter(self._installed_families, self.font_combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.font_combo.setCompleter(completer)
        self.font_combo.currentTextChanged.connect(self._on_combo_text_changed)
        lay.addWidget(self.font_combo)

        self.installed_lbl = QLabel()
        self.installed_lbl.setWordWrap(True)
        self.installed_lbl.setStyleSheet(
            "background: transparent; color: #6EE7A8; font-size: 11px; font-weight: 600;"
        )
        lay.addWidget(self.installed_lbl)
        lay.addStretch(1)
        return card

    def _build_preview_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # Header + Compare toggle
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(8)

        self.preview_title_lbl = QLabel()
        self.preview_title_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 12.5px; font-weight: 700;"
        )
        hdr_row.addWidget(self.preview_title_lbl, 1)

        self.compare_chk = QCheckBox()
        self.compare_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compare_chk.toggled.connect(self._on_compare_toggled)
        hdr_row.addWidget(self.compare_chk, 0)

        lay.addLayout(hdr_row)

        # Size slider row
        size_row = QHBoxLayout()
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.setSpacing(8)

        self.preview_size_lbl = QLabel()
        self.preview_size_lbl.setObjectName("MutedLabel")
        size_row.addWidget(self.preview_size_lbl)

        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(11, 20)
        self.size_slider.setValue(self._preview_size)
        self.size_slider.valueChanged.connect(self._on_size_changed)
        size_row.addWidget(self.size_slider, 1)

        self.size_value_lbl = QLabel(f"{self._preview_size} pt")
        self.size_value_lbl.setObjectName("GoldPill")
        self.size_value_lbl.setFixedWidth(48)
        self.size_value_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size_row.addWidget(self.size_value_lbl)

        lay.addLayout(size_row)

        # Authentic PoE 2 Rare Item Tooltip Box
        self.preview_item_card = QFrame()
        self.preview_item_card.setObjectName("Poe2PreviewTooltip")
        self.preview_item_card.setStyleSheet(
            "QFrame#Poe2PreviewTooltip { background-color: #090C12; "
            "border: 1.5px solid #8A6B2F; border-radius: 6px; }"
        )
        tip_lay = QVBoxLayout(self.preview_item_card)
        tip_lay.setContentsMargins(0, 0, 0, 10)
        tip_lay.setSpacing(6)

        # Rare gold header bar
        rare_hdr = QFrame()
        rare_hdr.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            "stop:0 #261D0D, stop:0.5 #443315, stop:1 #261D0D); "
            "border-bottom: 1px solid #8A6B2F; border-top-left-radius: 5px; "
            "border-top-right-radius: 5px;"
        )
        rare_hdr_lay = QVBoxLayout(rare_hdr)
        rare_hdr_lay.setContentsMargins(12, 7, 12, 7)
        rare_hdr_lay.setSpacing(1)

        self.preview_item_name_lbl = QLabel("Rapture Fang")
        self.preview_item_name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_item_name_lbl.setStyleSheet("background: transparent; color: #FFFF77;")
        rare_hdr_lay.addWidget(self.preview_item_name_lbl)

        self.preview_item_base_lbl = QLabel("Holy Longsword")
        self.preview_item_base_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_item_base_lbl.setStyleSheet("background: transparent; color: #F5E599;")
        rare_hdr_lay.addWidget(self.preview_item_base_lbl)

        tip_lay.addWidget(rare_hdr)

        # Weapon stats block
        stats_box = QVBoxLayout()
        stats_box.setContentsMargins(14, 2, 14, 2)
        stats_box.setSpacing(2)

        self.preview_stat_phys_lbl = QLabel("Physical Damage: 182–314")
        self.preview_stat_phys_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_stat_phys_lbl.setStyleSheet("background: transparent; color: #D8E0F0;")
        stats_box.addWidget(self.preview_stat_phys_lbl)

        self.preview_stat_crit_lbl = QLabel("Critical Hit Chance: 8.45%")
        self.preview_stat_crit_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_stat_crit_lbl.setStyleSheet("background: transparent; color: #A8B3C9;")
        stats_box.addWidget(self.preview_stat_crit_lbl)

        self.preview_stat_dps_lbl = QLabel("DPS: 407.2")
        self.preview_stat_dps_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_stat_dps_lbl.setStyleSheet("background: transparent; color: #F3CA63;")
        stats_box.addWidget(self.preview_stat_dps_lbl)

        tip_lay.addLayout(stats_box)

        sep1 = QFrame()
        sep1.setFixedHeight(1)
        sep1.setStyleSheet("background-color: #3D311A; margin-left: 24px; margin-right: 24px;")
        tip_lay.addWidget(sep1)

        # Blue mod lines
        mods_box = QVBoxLayout()
        mods_box.setContentsMargins(14, 2, 14, 2)
        mods_box.setSpacing(3)

        self.preview_mod_lines: list[QLabel] = []
        for mod_text in (
            "+142 to Maximum Life",
            "+38% to Lightning Resistance",
            "35% increased Movement Speed",
        ):
            mod_lbl = QLabel(mod_text)
            mod_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mod_lbl.setStyleSheet("background: transparent; color: #8888FF;")
            mods_box.addWidget(mod_lbl)
            self.preview_mod_lines.append(mod_lbl)

        tip_lay.addLayout(mods_box)

        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet("background-color: #252E42; margin-left: 16px; margin-right: 16px;")
        tip_lay.addWidget(sep2)

        # Turkish / Unicode character test line
        self.preview_tr_lbl = QLabel()
        self.preview_tr_lbl.setWordWrap(True)
        self.preview_tr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_tr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; padding: 2px 12px;"
        )
        tip_lay.addWidget(self.preview_tr_lbl)

        lay.addWidget(self.preview_item_card)

        # Mini PoE 2 Loot-Drop Beam Pills
        loot_row = QHBoxLayout()
        loot_row.setContentsMargins(0, 2, 0, 0)
        loot_row.setSpacing(10)
        loot_row.addStretch(1)

        self.loot_divine_lbl = QLabel("DIVINE ORB")
        self.loot_divine_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loot_divine_lbl.setStyleSheet(
            "background-color: #F4EFE6; border: 2px solid #D93838; "
            "border-radius: 3px; padding: 5px 14px; color: #B81414;"
        )
        loot_row.addWidget(self.loot_divine_lbl)

        self.loot_exalted_lbl = QLabel("EXALTED ORB")
        self.loot_exalted_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loot_exalted_lbl.setStyleSheet(
            "background-color: #281D0A; border: 2px solid #E6B84C; "
            "border-radius: 3px; padding: 5px 14px; color: #F5CF76;"
        )
        loot_row.addWidget(self.loot_exalted_lbl)

        loot_row.addStretch(1)
        lay.addLayout(loot_row)

        # Comparison card (hidden by default; shown when compare_chk is checked)
        self.compare_card = QFrame()
        self.compare_card.setObjectName("Poe2CompareCard")
        self.compare_card.setStyleSheet(
            "QFrame#Poe2CompareCard { background-color: #0B0E15; "
            "border: 1px solid #4F4229; border-radius: 6px; }"
        )
        cmp_lay = QVBoxLayout(self.compare_card)
        cmp_lay.setContentsMargins(12, 8, 12, 8)
        cmp_lay.setSpacing(4)

        cmp_hdr = QHBoxLayout()
        cmp_hdr.setContentsMargins(0, 0, 0, 0)
        self.compare_badge_lbl = QLabel("Fontin (Default)")
        self.compare_badge_lbl.setStyleSheet(
            "background-color: #221D13; border: 1px solid #6E5623; border-radius: 4px; "
            "padding: 1px 7px; color: #D7BE7A; font-size: 10.5px; font-weight: 600;"
        )
        cmp_hdr.addWidget(self.compare_badge_lbl)
        cmp_hdr.addStretch(1)
        cmp_lay.addLayout(cmp_hdr)

        self.compare_title_lbl = QLabel("Rapture Fang — Holy Longsword")
        self.compare_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.compare_title_lbl.setStyleSheet("background: transparent; color: #FFFF77;")
        cmp_lay.addWidget(self.compare_title_lbl)

        self.compare_stats_lbl = QLabel("Physical Damage: 182–314  ·  DPS: 407.2")
        self.compare_stats_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.compare_stats_lbl.setStyleSheet("background: transparent; color: #D8E0F0;")
        cmp_lay.addWidget(self.compare_stats_lbl)

        self.compare_mods_lbl = QLabel("+142 to Maximum Life  ·  +38% to Lightning Resistance")
        self.compare_mods_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.compare_mods_lbl.setWordWrap(True)
        self.compare_mods_lbl.setStyleSheet("background: transparent; color: #8888FF;")
        cmp_lay.addWidget(self.compare_mods_lbl)

        self.compare_card.setVisible(False)
        lay.addWidget(self.compare_card)

        lay.addStretch(1)
        return card

    def _build_actions_and_guide_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # Action Bar
        self.actions_title_lbl = QLabel()
        self.actions_title_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 12.5px; font-weight: 700;"
        )
        lay.addWidget(self.actions_title_lbl)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)

        self.apply_uac_btn = QPushButton()
        self.apply_uac_btn.setObjectName("GoldButton")
        self.apply_uac_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_uac_btn.setMinimumHeight(32)
        self.apply_uac_btn.clicked.connect(self._on_apply_uac_clicked)
        btn_row.addWidget(self.apply_uac_btn)

        self.save_reg_btn = QPushButton()
        self.save_reg_btn.setObjectName("GoldOutlineBtn")
        self.save_reg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_reg_btn.setMinimumHeight(32)
        self.save_reg_btn.clicked.connect(self._on_save_reg_clicked)
        btn_row.addWidget(self.save_reg_btn)

        self.restore_btn = QPushButton()
        self.restore_btn.setObjectName("GoldOutlineBtn")
        self.restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_btn.setMinimumHeight(32)
        self.restore_btn.clicked.connect(self._on_restore_clicked)
        btn_row.addWidget(self.restore_btn)

        self.save_restore_reg_btn = QPushButton()
        self.save_restore_reg_btn.setObjectName("GoldOutlineBtn")
        self.save_restore_reg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_restore_reg_btn.setMinimumHeight(32)
        self.save_restore_reg_btn.clicked.connect(self._on_save_restore_reg_clicked)
        btn_row.addWidget(self.save_restore_reg_btn)

        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        # Action feedback status banner
        self.action_status_lbl = QLabel()
        self.action_status_lbl.setWordWrap(True)
        self.action_status_lbl.setVisible(False)
        lay.addWidget(self.action_status_lbl)

        # Divider
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #252E42;")
        lay.addWidget(divider)

        # 4-Step Interactive Manual Regedit Guide
        self.guide_title_lbl = QLabel()
        self.guide_title_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 12.5px; font-weight: 700;"
        )
        lay.addWidget(self.guide_title_lbl)

        # Step 1
        self.step1_lbl = QLabel()
        self.step1_lbl.setWordWrap(True)
        self.step1_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-size: 11.5px;")
        lay.addWidget(self.step1_lbl)

        step1_row = QHBoxLayout()
        step1_row.setContentsMargins(12, 0, 0, 0)
        step1_row.setSpacing(6)

        self.reg_path_edit = QLineEdit(FONT_SUBSTITUTES_REG_PATH)
        self.reg_path_edit.setReadOnly(True)
        self.reg_path_edit.setStyleSheet(_MONO_INPUT_QSS)
        step1_row.addWidget(self.reg_path_edit, 1)

        self.copy_path_btn = QPushButton()
        self.copy_path_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_path_btn.setMinimumWidth(72)
        self.copy_path_btn.clicked.connect(
            lambda: self._copy_to_clipboard(FONT_SUBSTITUTES_REG_PATH)
        )
        step1_row.addWidget(self.copy_path_btn, 0)
        lay.addLayout(step1_row)

        # Step 2
        self.step2_lbl = QLabel()
        self.step2_lbl.setWordWrap(True)
        self.step2_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-size: 11.5px;")
        lay.addWidget(self.step2_lbl)

        step2_row = QHBoxLayout()
        step2_row.setContentsMargins(12, 0, 0, 0)
        step2_row.setSpacing(10)

        self.fontin_key_edit = QLineEdit(POE2_FONT_KEYS[0])
        self.fontin_key_edit.setReadOnly(True)
        self.fontin_key_edit.setStyleSheet(_MONO_INPUT_QSS)
        step2_row.addWidget(self.fontin_key_edit, 1)

        self.copy_fontin_btn = QPushButton()
        self.copy_fontin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_fontin_btn.setMinimumWidth(72)
        self.copy_fontin_btn.clicked.connect(
            lambda: self._copy_to_clipboard(POE2_FONT_KEYS[0])
        )
        step2_row.addWidget(self.copy_fontin_btn, 0)

        self.smallcaps_key_edit = QLineEdit(POE2_FONT_KEYS[1])
        self.smallcaps_key_edit.setReadOnly(True)
        self.smallcaps_key_edit.setStyleSheet(_MONO_INPUT_QSS)
        step2_row.addWidget(self.smallcaps_key_edit, 1)

        self.copy_smallcaps_btn = QPushButton()
        self.copy_smallcaps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_smallcaps_btn.setMinimumWidth(72)
        self.copy_smallcaps_btn.clicked.connect(
            lambda: self._copy_to_clipboard(POE2_FONT_KEYS[1])
        )
        step2_row.addWidget(self.copy_smallcaps_btn, 0)
        lay.addLayout(step2_row)

        # Step 3
        self.step3_lbl = QLabel()
        self.step3_lbl.setWordWrap(True)
        self.step3_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-size: 11.5px;")
        lay.addWidget(self.step3_lbl)

        step3_row = QHBoxLayout()
        step3_row.setContentsMargins(12, 0, 0, 0)
        step3_row.setSpacing(6)

        self.selected_font_value_edit = QLineEdit()
        self.selected_font_value_edit.setReadOnly(True)
        self.selected_font_value_edit.setStyleSheet(_MONO_INPUT_QSS)
        step3_row.addWidget(self.selected_font_value_edit, 1)

        self.copy_font_btn = QPushButton()
        self.copy_font_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_font_btn.setMinimumWidth(72)
        self.copy_font_btn.clicked.connect(
            lambda: self._copy_to_clipboard(self._selected_font)
        )
        step3_row.addWidget(self.copy_font_btn, 0)
        lay.addLayout(step3_row)

        # Step 4
        self.step4_lbl = QLabel()
        self.step4_lbl.setWordWrap(True)
        self.step4_lbl.setStyleSheet("background: transparent; color: #CFD6E6; font-size: 11.5px;")
        lay.addWidget(self.step4_lbl)

        # Transparent live .reg preview
        self.reg_preview_lbl = QLabel()
        self.reg_preview_lbl.setObjectName("MutedLabel")
        self.reg_preview_lbl.setStyleSheet(
            "background: transparent; color: #9DA7BE; font-size: 11px; font-weight: 600;"
        )
        lay.addWidget(self.reg_preview_lbl)

        self.reg_preview_edit = QPlainTextEdit()
        self.reg_preview_edit.setReadOnly(True)
        self.reg_preview_edit.setFixedHeight(115)
        self.reg_preview_edit.setStyleSheet(_REG_PREVIEW_QSS)
        lay.addWidget(self.reg_preview_edit)

        return card

    # ------------------------------------------------------------------
    # Internal state updates & slots
    # ------------------------------------------------------------------
    def _on_combo_text_changed(self, text: str) -> None:
        self._selected_font = (text or "").strip()
        self._sync_preset_selection()
        self._update_installed_indicator()
        self._update_live_preview()
        self._update_guide_and_reg_preview()
        self.font_selected.emit(self._selected_font)

    def _on_size_changed(self, value: int) -> None:
        self._preview_size = int(value)
        self.size_value_lbl.setText(f"{self._preview_size} pt")
        self._update_live_preview()

    def _on_compare_toggled(self, checked: bool) -> None:
        self.compare_card.setVisible(bool(checked))
        if checked:
            self._update_compare_fonts()

    def _sync_preset_selection(self) -> None:
        target = self._selected_font.casefold()
        for name, card in self._preset_cards.items():
            card.blockSignals(True)
            card.setChecked(name.casefold() == target)
            card.blockSignals(False)

    def _update_installed_indicator(self) -> None:
        is_installed = bool(self._selected_font) and (
            self._selected_font.casefold() in self._installed_lower
        )
        if is_installed:
            self.installed_lbl.setText(t("font.installed_ok"))
            self.installed_lbl.setStyleSheet(
                "background: transparent; color: #6EE7A8; font-size: 11px; font-weight: 600;"
            )
        else:
            self.installed_lbl.setText(t("font.installed_missing"))
            self.installed_lbl.setStyleSheet(
                "background: transparent; color: #F3CA63; font-size: 11px; font-weight: 600;"
            )

    @staticmethod
    def _css_font_family(family: str) -> str:
        safe = family.replace("\\", "").replace('"', "").replace("'", "").replace(";", "").strip()
        return safe or "Sans Serif"

    def _update_live_preview(self) -> None:
        family = self._selected_font or "Sans Serif"
        css_family = self._css_font_family(family)
        size = self._preview_size

        title_font = QFont(family, size + 2)
        title_font.setBold(True)
        self.preview_item_name_lbl.setFont(title_font)
        self.preview_item_name_lbl.setStyleSheet(
            f'background: transparent; color: #FFFF77; font-family: "{css_family}"; '
            f"font-size: {size + 2}pt; font-weight: 700;"
        )

        base_font = QFont(family, size)
        base_font.setBold(True)
        self.preview_item_base_lbl.setFont(base_font)
        self.preview_item_base_lbl.setStyleSheet(
            f'background: transparent; color: #F5E599; font-family: "{css_family}"; '
            f"font-size: {size}pt; font-weight: 700;"
        )

        body_font = QFont(family, size)
        self.preview_stat_phys_lbl.setFont(body_font)
        self.preview_stat_phys_lbl.setStyleSheet(
            f'background: transparent; color: #D8E0F0; font-family: "{css_family}"; '
            f"font-size: {size}pt; font-weight: 400;"
        )
        self.preview_stat_crit_lbl.setFont(body_font)
        self.preview_stat_crit_lbl.setStyleSheet(
            f'background: transparent; color: #A8B3C9; font-family: "{css_family}"; '
            f"font-size: {size}pt; font-weight: 400;"
        )

        dps_font = QFont(family, size)
        dps_font.setBold(True)
        self.preview_stat_dps_lbl.setFont(dps_font)
        self.preview_stat_dps_lbl.setStyleSheet(
            f'background: transparent; color: #F3CA63; font-family: "{css_family}"; '
            f"font-size: {size}pt; font-weight: 700;"
        )

        for mod_lbl in self.preview_mod_lines:
            mod_lbl.setFont(body_font)
            mod_lbl.setStyleSheet(
                f'background: transparent; color: #8888FF; font-family: "{css_family}"; '
                f"font-size: {size}pt; font-weight: 400;"
            )

        tr_size = max(10, size - 1)
        tr_font = QFont(family, tr_size)
        self.preview_tr_lbl.setFont(tr_font)
        self.preview_tr_lbl.setStyleSheet(
            f'background: transparent; color: #CFD6E6; padding: 2px 12px; '
            f'font-family: "{css_family}"; font-size: {tr_size}pt; font-weight: 400;'
        )

        loot_font = QFont(family, size + 1)
        loot_font.setBold(True)
        self.loot_divine_lbl.setFont(loot_font)
        self.loot_divine_lbl.setStyleSheet(
            f"background-color: #F4EFE6; border: 2px solid #D93838; "
            f"border-radius: 3px; padding: 5px 14px; color: #B81414; "
            f'font-family: "{css_family}"; font-size: {size + 1}pt; font-weight: 700;'
        )
        self.loot_exalted_lbl.setFont(loot_font)
        self.loot_exalted_lbl.setStyleSheet(
            f"background-color: #281D0A; border: 2px solid #E6B84C; "
            f"border-radius: 3px; padding: 5px 14px; color: #F5CF76; "
            f'font-family: "{css_family}"; font-size: {size + 1}pt; font-weight: 700;'
        )

        if self.compare_card.isVisible():
            self._update_compare_fonts()

    def _update_compare_fonts(self) -> None:
        serif_family = (
            "Georgia"
            if "georgia" in self._installed_lower
            else (
                "Times New Roman"
                if "times new roman" in self._installed_lower
                else "Serif"
            )
        )
        css_serif = self._css_font_family(serif_family)
        size = self._preview_size
        cmp_title = QFont(serif_family, size + 1)
        cmp_title.setBold(True)
        self.compare_title_lbl.setFont(cmp_title)
        self.compare_title_lbl.setStyleSheet(
            f'background: transparent; color: #FFFF77; font-family: "{css_serif}"; '
            f"font-size: {size + 1}pt; font-weight: 700;"
        )

        cmp_body = QFont(serif_family, size)
        self.compare_stats_lbl.setFont(cmp_body)
        self.compare_stats_lbl.setStyleSheet(
            f'background: transparent; color: #D8E0F0; font-family: "{css_serif}"; '
            f"font-size: {size}pt; font-weight: 400;"
        )
        self.compare_mods_lbl.setFont(cmp_body)
        self.compare_mods_lbl.setStyleSheet(
            f'background: transparent; color: #8888FF; font-family: "{css_serif}"; '
            f"font-size: {size}pt; font-weight: 400;"
        )

    def _update_guide_and_reg_preview(self) -> None:
        display_font = self._selected_font or RECOMMENDED_POE2_FONTS[0].name
        self.step3_lbl.setText(t("font.step3", font=display_font))
        self.selected_font_value_edit.setText(self._selected_font)

        try:
            content = build_apply_reg_content(self._selected_font)
            self.reg_preview_edit.setPlainText(content.replace("\r\n", "\n").rstrip("\n"))
        except ValueError:
            self.reg_preview_edit.setPlainText(f"; {t('font.msg.invalid_name')}")

    def _show_action_status(self, text: str, tone: str = "info") -> None:
        self._last_status_kind = tone
        self._last_status_text = text
        if tone == "success":
            style = (
                "background-color: #12281D; border: 1px solid #2E8B57; border-radius: 5px; "
                "padding: 6px 10px; color: #6EE7A8; font-size: 11.5px; font-weight: 600;"
            )
        elif tone == "error":
            style = (
                "background-color: #2A1518; border: 1px solid #8A353D; border-radius: 5px; "
                "padding: 6px 10px; color: #F48B8B; font-size: 11.5px; font-weight: 600;"
            )
        else:
            style = (
                "background-color: #2A2013; border: 1px solid #916A28; border-radius: 5px; "
                "padding: 6px 10px; color: #F3CA63; font-size: 11.5px; font-weight: 600;"
            )
        self.action_status_lbl.setStyleSheet(style)
        self.action_status_lbl.setText(text)
        self.action_status_lbl.setVisible(True)

    def _copy_to_clipboard(self, text: str) -> None:
        if not text:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self._show_action_status(t("font.copied_msg", text=text), tone="success")

    # ------------------------------------------------------------------
    # Action button handlers
    # ------------------------------------------------------------------
    def _on_apply_uac_clicked(self) -> None:
        try:
            safe_name = sanitize_font_name(self._selected_font)
        except ValueError:
            self._show_action_status(t("font.msg.invalid_name"), tone="error")
            return

        reg_path = (
            Path(tempfile.gettempdir())
            / f"PoE2-Font-{_safe_filename_slug(safe_name)}.reg"
        )
        write_reg_file(reg_path, build_apply_reg_content(safe_name))
        ok, reason = apply_reg_file_via_uac(reg_path)
        if ok:
            self._show_action_status(
                t("font.msg.uac_launched", font=safe_name), tone="success"
            )
            self.refresh_registry_status()
        elif reason == "not_windows":
            self._show_action_status(t("font.msg.non_win_uac"), tone="info")
        else:
            self._show_action_status(f"⚠ {reason}", tone="error")

    def _on_save_reg_clicked(self) -> None:
        try:
            safe_name = sanitize_font_name(self._selected_font)
        except ValueError:
            self._show_action_status(t("font.msg.invalid_name"), tone="error")
            return

        default_name = f"PoE2-Font-{_safe_filename_slug(safe_name)}.reg"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            t("font.save_reg_btn"),
            default_name,
            "Windows Registry (*.reg);;All Files (*)",
        )
        if not selected:
            return
        saved = write_reg_file(selected, build_apply_reg_content(safe_name))
        self._show_action_status(t("font.msg.saved", path=str(saved)), tone="success")

    def _on_restore_clicked(self) -> None:
        reg_path = Path(tempfile.gettempdir()) / "PoE2-Font-Restore-Default.reg"
        write_reg_file(reg_path, build_restore_reg_content())
        ok, reason = apply_reg_file_via_uac(reg_path)
        if ok:
            self._show_action_status(t("font.msg.uac_restored"), tone="success")
            self.refresh_registry_status()
        elif reason == "not_windows":
            self._show_action_status(t("font.msg.non_win_uac"), tone="info")
        else:
            self._show_action_status(f"⚠ {reason}", tone="error")

    def _on_save_restore_reg_clicked(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            t("font.save_restore_reg_btn"),
            "PoE2-Font-Restore-Default.reg",
            "Windows Registry (*.reg);;All Files (*)",
        )
        if not selected:
            return
        saved = write_reg_file(selected, build_restore_reg_content())
        self._show_action_status(t("font.msg.saved", path=str(saved)), tone="success")
