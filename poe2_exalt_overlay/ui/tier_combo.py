"""Arama panelleri (Yükseltme, Canlı Arama ve Ctrl+D Overlay) için ortak Tier QComboBox yardımcısı."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QWidget

from ..mod_tiers import (
    ModTierBracket,
    TierPresetOption,
    build_tier_preset_options,
    get_stat_tiers,
)

_TIER_COMBO_QSS = (
    "QComboBox {"
    "  background: #171D2B;"
    "  border: 1px solid #4A3E24;"
    "  border-radius: 4px;"
    "  color: #F3CA63;"
    "  font-size: 11px;"
    "  font-weight: 700;"
    "  padding: 1px 18px 1px 6px;"
    "}"
    "QComboBox:hover { border-color: #C89B3C; color: #FFE394; }"
    "QComboBox:focus { border-color: #F3CA63; }"
    "QComboBox:disabled { color: #5C657A; border-color: #262E3F; background: #121620; }"
)


def create_tier_combo(
    parent: QWidget | None = None,
    *,
    width: int = 108,
    height: int = 26,
    popup_min_width: int = 250,
) -> QComboBox:
    """PoE 2 altın vurgulu kompakt Tier seçici QComboBox oluşturur."""
    combo = QComboBox(parent)
    combo.setFixedSize(width, height)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(5)
    combo.setMaxVisibleItems(16)
    combo.setStyleSheet(_TIER_COMBO_QSS)
    view = combo.view()
    if view is not None:
        view.setMinimumWidth(popup_min_width)
    return combo


def _approx_eq(a: float | None, b: float | None) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= 1e-4


def sync_tier_combo_to_bounds(
    combo: QComboBox,
    current_min: float | None,
    current_max: float | None,
) -> None:
    """Mevcut Min/Maks kutu değerlerine uyan Tier seçeneğini sinyal tetiklemeden işaretler."""
    if combo.count() <= 0:
        return
    matched_idx = 0
    if current_min is not None or current_max is not None:
        # Önce tam eşleşen min_plus / exact seçeneklerini ara (ceil_plus yerine gerçek T etiketini tercih et)
        for idx in range(1, combo.count()):
            opt = combo.itemData(idx)
            if not isinstance(opt, TierPresetOption):
                continue
            if opt.mode == "ceil_plus":
                continue
            if _approx_eq(current_min, opt.min_val) and _approx_eq(current_max, opt.max_val):
                matched_idx = idx
                break
    combo.blockSignals(True)
    combo.setCurrentIndex(matched_idx)
    tip = combo.itemData(matched_idx, Qt.ItemDataRole.ToolTipRole)
    if isinstance(tip, str) and tip:
        combo.setToolTip(tip)
    combo.blockSignals(False)


def populate_tier_combo_for_stat(
    combo: QComboBox,
    *,
    stat_id: str,
    item_class: str = "",
    max_ilvl: int = 0,
    row_invert: bool = False,
    current_min: float | None = None,
    current_max: float | None = None,
    compact: bool = False,
    hide_when_empty: bool = False,
) -> list[ModTierBracket]:
    """Verilen stat ve eşya sınıfı için Tier kutusunu doldurur; bulunan kademeleri döndürür."""
    tiers = get_stat_tiers(stat_id, item_class)
    combo.blockSignals(True)
    combo.clear()

    if not tiers:
        combo.setEnabled(False)
        if hide_when_empty:
            combo.hide()
        combo.blockSignals(False)
        return []

    presets = build_tier_preset_options(
        tiers,
        max_ilvl=max_ilvl,
        row_invert=row_invert,
        compact=compact,
    )
    model = combo.model()
    for idx, opt in enumerate(presets):
        combo.addItem(opt.label, opt)
        combo.setItemData(idx, opt.tooltip, Qt.ItemDataRole.ToolTipRole)
        if model is not None:
            if opt.mode == "ceil_plus":
                combo.setItemData(idx, QColor("#6EE7A8"), Qt.ItemDataRole.ForegroundRole)
            elif opt.locked_by_ilvl:
                combo.setItemData(idx, QColor("#7C859B"), Qt.ItemDataRole.ForegroundRole)
            elif opt.mode == "exact":
                combo.setItemData(idx, QColor("#BFD6FF"), Qt.ItemDataRole.ForegroundRole)

    combo.setEnabled(True)
    if hide_when_empty:
        combo.show()
    if presets:
        combo.setToolTip(presets[0].tooltip)
    combo.blockSignals(False)
    sync_tier_combo_to_bounds(combo, current_min, current_max)
    return tiers
