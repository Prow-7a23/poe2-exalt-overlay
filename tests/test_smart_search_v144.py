"""v1.44.0 tests for Smart Search Studio, fuzzy typo correction, Vaal/Unique/Magic/Rare presets, and DarkSpinBox."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.models import CurrencyRates
from poe2_exalt_overlay.smart_search_presets import (
    _VERIFIED_CHIPS,
    get_smart_presets,
    load_item_catalog_suggester,
)
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow
from poe2_exalt_overlay.ui.search_studio import SharedCorruptToggle, SharedStatFilterRow
from poe2_exalt_overlay.ui.tabs.watcher_tab import WatcherTabWidget
from poe2_exalt_overlay.ui.theme import DarkDoubleSpinBox, DarkSpinBox


def test_all_preset_stat_ids_exist_in_core_stats() -> None:
    core_path = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "data" / "core_stats.json"
    core = json.loads(core_path.read_text(encoding="utf-8"))
    all_ids: set[str] = set()
    for entry in core:
        ids = entry.get("ids") or {}
        if isinstance(ids, dict):
            for val in ids.values():
                if val:
                    all_ids.add(str(val))
    for key, chip in _VERIFIED_CHIPS.items():
        if chip.stat_id:
            assert chip.stat_id in all_ids, f"Chip {key} has unverified stat_id: {chip.stat_id}"


def test_fuzzy_item_catalog_catches_agnor_typo() -> None:
    sug = load_item_catalog_suggester()
    assert sug.is_known_name("Agnar") is True
    assert sug.is_known_name("Agnar Runemastered Vampiric Longsword") is True
    assert sug.is_known_name("agnor") is False

    best = sug.best_typo_match("agnor", rarity="unique")
    assert best is not None
    assert best.name == "Agnar"
    assert best.base_type == "Vampiric Longsword"
    assert best.item_class == "Two Hand Swords"
    assert best.kind == "unique"


def test_smart_presets_by_rarity_and_class() -> None:
    u_chips = get_smart_presets("Two Hand Swords", "unique", "Agnar")
    u_keys = {c.key for c in u_chips}
    assert "corrupt_yes" in u_keys
    assert "sockets_2" in u_keys

    m_chips = get_smart_presets("Boots", "magic")
    m_keys = {c.key for c in m_chips}
    assert "ilvl_81" in m_keys
    assert "open_prefix" in m_keys
    assert "move_speed" in m_keys

    r_chips = get_smart_presets("Two Hand Swords", "rare")
    r_keys = {c.key for c in r_chips}
    assert "pdps" in r_keys
    assert "aps" in r_keys
    assert "corrupt_yes" in r_keys


def test_shared_studio_widgets_dark_spinboxes_and_typo_banner_previews(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")

    matcher = StatMatcher()
    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=305.7,
        exalted_per_chaos=10.74,
        currency_to_exalted={"exalted": 1.0, "chaos": 10.74, "divine": 305.7},
    )

    # Watcher tab uses DarkSpinBox (no raw invisible-arrow QSpinBox)
    wt = WatcherTabWidget()
    assert isinstance(wt.interval_spin, DarkSpinBox)
    wt.close()

    # Optional spinbox snaps from empty sentinel straight to 0 on stepBy(+1)
    row = SharedStatFilterRow(matcher.catalog_entries_for_class("Two Hand Swords"))
    assert row.min_value() is None
    row.min_spin.stepBy(1)
    assert row.min_value() == 0.0
    row.close()

    # Corrupt toggle cycles "" -> "true" -> "false" -> ""
    ct = SharedCorruptToggle()
    assert ct.corrupt_state() == ""
    ct.click()
    assert ct.corrupt_state() == "true"
    ct.click()
    assert ct.corrupt_state() == "false"
    ct.click()
    assert ct.corrupt_state() == ""
    ct.close()

    # LiveSearchWindow uses DarkSpinBox / DarkDoubleSpinBox everywhere
    win = LiveSearchWindow()
    win.set_catalog_provider(matcher)
    win.set_rates(rates)
    assert isinstance(win.flt_max_price_spin, DarkDoubleSpinBox)
    assert isinstance(win.flt_ilvl_spin, DarkSpinBox)
    assert isinstance(win.flt_req_lvl_spin, DarkSpinBox)
    assert isinstance(win.flt_dps_spin, DarkDoubleSpinBox)

    out_dir = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25"
    )
    if not out_dir.is_dir():
        out_dir = tmp_path

    # 1. Typo protection on "agnor" -> blocks silent search & offers 1-click Agnar fix!
    emitted: list[dict] = []
    win.search_requested.connect(emitted.append)
    win.flt_name_edit.setText("agnor")
    u_idx = win.flt_rarity_combo.findData("unique")
    win.flt_rarity_combo.setCurrentIndex(u_idx)
    win.flt_max_price_spin.setValue(2.0)
    win.flt_currency_combo.setCurrentIndex(win.flt_currency_combo.findData("chaos"))
    win._on_apply_filters_clicked()
    assert emitted == []
    assert win.banner_frame.isHidden() is False
    assert win.typo_fix_btn.isHidden() is False
    assert "Agnar" in win.typo_fix_btn.text()
    assert "Agnar" in win.query_preview_pill.text()

    win.resize(1040, 560)
    win.show()
    app.processEvents()
    typo_png = out_dir / "live_search_typo_preview.png"
    win.grab().save(str(typo_png))
    assert typo_png.is_file()

    # 2. Clicking typo_fix_btn auto-fills Agnar + Two Hand Swords + Unique & emits valid query!
    win.typo_fix_btn.click()
    assert len(emitted) == 1
    q = emitted[0]["query"]
    assert q["name"] == "Agnar"
    assert q["filters"]["type_filters"]["filters"]["category"] == {"option": "weapon.twosword"}
    assert q["filters"]["type_filters"]["filters"]["rarity"] == {"option": "unique"}

    # Toggle Vaal/Corrupted chip & add smart stat row for rich visual preview
    win.corrupt_toggle.set_corrupt_state("true")
    win._add_stat_row(stat_id="explicit.stat_1509134228", min_val=100.0)
    app.processEvents()
    payload = win.build_current_payload()
    assert payload["query"]["filters"]["misc_filters"]["filters"]["corrupted"] == {"option": "true"}

    studio_png = out_dir / "live_search_studio_preview.png"
    win.grab().save(str(studio_png))
    assert studio_png.is_file()
    win.close()


def test_live_search_min_max_price_and_autocomplete_suffix(tmp_path: Path) -> None:
    """Min-Maks fiyat aralığı, '[Base · ...]' suffix temizliği ve 920px çakışmasız düzen."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.i18n import set_language
    from poe2_exalt_overlay.smart_search_presets import strip_suggestion_suffix
    from poe2_exalt_overlay.stat_matcher import StatMatcher
    from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow, format_payload_conditions
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    app = QApplication.instance() or QApplication([])
    set_language("tr")

    # 1. '[Base · ...]' ve '[Unique · ...]' etiket temizliği
    assert strip_suggestion_suffix("Runemastered Vampiric Longsword [Base · Two Hand Swords]") == "Runemastered Vampiric Longsword"
    assert strip_suggestion_suffix("Agnar (Vampiric Longsword) [Unique · Two Hand Swords]") == "Agnar (Vampiric Longsword)"

    win = LiveSearchWindow()
    win._matcher = StatMatcher()
    win.setStyleSheet(DARK_QSS)
    win.resize(920, 560)
    win.show()
    app.processEvents()

    # 2. QCompleter pathFromIndex temiz sorgu döndürmeli & sahte yazım hatası çıkmamalı
    win.flt_name_edit._on_text_edited("Runemastered Vampiric")
    assert win.flt_name_edit._model.rowCount() >= 1
    first_idx = win.flt_name_edit._model.index(0, 0)
    picked_path = win.flt_name_edit._completer.pathFromIndex(first_idx)
    assert "[Base" not in picked_path and "[Unique" not in picked_path
    assert "Runemastered Vampiric Longsword" in picked_path

    # Suffix yanlışlıkla metin kutusunda kalsa bile payload temiz gider ve yazım uyarısı çıkmaz
    win.flt_name_edit.setText("Runemastered Vampiric Longsword [Base · Two Hand Swords]")
    assert win.flt_name_edit.is_known_name() is True

    # 3. Min & Max Fiyat (Chaos) payload & prefill & condition chips
    win.flt_min_price_spin.setValue(2.0)
    win.flt_max_price_spin.setValue(5.0)
    idx_c = win.flt_currency_combo.findData("chaos")
    assert idx_c >= 0
    win.flt_currency_combo.setCurrentIndex(idx_c)
    app.processEvents()

    payload = win.build_current_payload()
    assert payload["query"]["type"] == "Runemastered Vampiric Longsword"
    assert payload["query"]["filters"]["trade_filters"]["filters"]["price"] == {
        "min": 2.0,
        "max": 5.0,
        "option": "chaos",
    }
    chips = format_payload_conditions(payload)
    assert "2–5 chaos" in chips

    # Prefill round-trip
    win.prefill_from_payload(payload)
    assert win.flt_min_price_spin.value() == 2.0
    assert win.flt_max_price_spin.value() == 5.0
    assert win.flt_currency_combo.currentData() == "chaos"

    # 4. 920px genişlikte Unique combo ile Fiyat etiketi/spinbox çakışmamalı
    rarity_geo = win.flt_rarity_combo.geometry()
    price_geo = win.flt_max_price_lbl.geometry()
    min_spin_geo = win.flt_min_price_spin.geometry()
    assert not rarity_geo.intersects(price_geo)
    assert not rarity_geo.intersects(min_spin_geo)

    # Preview PNG
    out_dir = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25"
    )
    if not out_dir.is_dir():
        out_dir = tmp_path
    out_png = out_dir / "live_search_920_minmax_preview.png"
    win.grab().save(str(out_png))
    assert out_png.is_file()
    win.close()

