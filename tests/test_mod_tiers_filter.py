"""PoE 2 1.0 mod Tier (T1..Tn) ve Eşya Seviyesi (iLvl) arama filtresi testleri."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.mod_tiers import (
    TierPresetOption,
    best_tier_for_ilvl,
    build_tier_preset_options,
    detect_tier_for_value,
    get_stat_tiers,
)
from poe2_exalt_overlay.models import CurrencyRates, PriceCheckContext, TradeFilterRow
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow
from poe2_exalt_overlay.ui.overlay_window import OverlayWindow
from poe2_exalt_overlay.ui.theme import DARK_QSS
from poe2_exalt_overlay.upgrade_finder import UpgradeFinder

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25"
)

ARMAGEDDON_TURN_RING_TEXT = """Item Class: Rings
Rarity: Rare
Armageddon Turn
Sapphire Ring
--------
Requirements:
Level: 17
--------
Item Level: 23
--------
+22% to Cold Resistance (implicit)
--------
Adds 1 to 4 Lightning Damage to Attacks
+14 to maximum Mana
+12% to Fire Resistance
+15 to Dexterity
+15% to Cold Resistance
"""


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


def test_poe2_10_ring_tiers_and_ilvl23_ceiling_match_ingame_screenshot() -> None:
    """Kullanıcının oyun içi Sapphire Ring (iLvl 23) ekran görüntüsüyle birebir Tier ve iLvl doğrulaması."""
    # 1. Fire Resistance on Rings -> 8 tiers, T7 = 11-15 @ iLv 12, T6 = 16-20 @ iLv 24
    fire_tiers = get_stat_tiers("explicit.stat_3372524247", "Rings")
    assert len(fire_tiers) == 8
    assert fire_tiers[0].tier == 1 and fire_tiers[0].req_ilvl == 82 and fire_tiers[0].raw_range == "41–45"
    t7_fire = detect_tier_for_value(fire_tiers, 12)
    assert t7_fire is not None
    assert t7_fire.tier == 7 and t7_fire.req_ilvl == 12 and t7_fire.raw_range == "11–15"
    ceil_fire_23 = best_tier_for_ilvl(fire_tiers, 23)
    assert ceil_fire_23 is not None and ceil_fire_23.tier == 7

    # 2. Maximum Mana on Rings -> 12 tiers, T12 = 10-14 @ iLv 1
    mana_tiers = get_stat_tiers("explicit.stat_1050105434", "Rings")
    assert len(mana_tiers) == 12
    t12_mana = detect_tier_for_value(mana_tiers, 14)
    assert t12_mana is not None and t12_mana.tier == 12 and t12_mana.req_ilvl == 1

    # 3. Dexterity on Rings -> 8 tiers, T6 = 13-16 @ iLv 22 (rollable at iLv 23!)
    dex_tiers = get_stat_tiers("explicit.stat_3261801346", "Rings")
    assert len(dex_tiers) == 8
    t6_dex = detect_tier_for_value(dex_tiers, 15)
    assert t6_dex is not None and t6_dex.tier == 6 and t6_dex.req_ilvl == 22
    ceil_dex_23 = best_tier_for_ilvl(dex_tiers, 23)
    assert ceil_dex_23 is not None and ceil_dex_23.tier == 6

    # 4. Cold Resistance on Rings -> 8 tiers, T7 = 11-15 @ iLv 14
    cold_tiers = get_stat_tiers("explicit.stat_4220027924", "Rings")
    assert len(cold_tiers) == 8
    t7_cold = detect_tier_for_value(cold_tiers, 15)
    assert t7_cold is not None and t7_cold.tier == 7 and t7_cold.req_ilvl == 14

    # 5. Lightning Damage to Attacks on Rings -> 9 tiers, T9 = 1 to 4-6 (avg 2.5-3.5) @ iLv 1
    ldmg_tiers = get_stat_tiers("explicit.stat_1754445556", "Rings")
    assert len(ldmg_tiers) == 9
    t9_ldmg = detect_tier_for_value(ldmg_tiers, 2.5)
    assert t9_ldmg is not None and t9_ldmg.tier == 9 and t9_ldmg.is_averaged is True
    assert (t9_ldmg.trade_min, t9_ldmg.trade_max) == (2.5, 3.5)

    # 6. Plain Ctrl+C parse auto-populates S T7 / P T12 / P T9 / S T6 tier_tag badges!
    sm = StatMatcher()
    parsed = parse_item_text(ARMAGEDDON_TURN_RING_TEXT)
    rows = sm.build_filter_rows(parsed)
    by_lbl = {r.label: r for r in rows}
    assert by_lbl["Adds 1 to 4 Lightning Damage to Attacks"].tier_tag == "P T9"
    assert by_lbl["+14 to maximum Mana"].tier_tag == "P T12"
    assert by_lbl["+12% to Fire Resistance"].tier_tag == "S T7"
    assert by_lbl["+15 to Dexterity"].tier_tag == "S T6"
    assert by_lbl["+15% to Cold Resistance"].tier_tag == "S T7"


def test_two_hand_vs_one_hand_sword_flat_damage_and_pseudo_mapping() -> None:
    """Çift El Kılıçlar vs Tek El Kılıçlar hasar aralıkları, iLvl 52 tavanı ve Pseudo/Trade kategori eşlemesi."""
    set_language("tr")
    tiers_2h = get_stat_tiers("explicit.stat_1037193709", "Two Hand Swords")
    tiers_1h = get_stat_tiers("explicit.stat_1037193709", "One Hand Swords")
    assert len(tiers_2h) == 10
    assert len(tiers_1h) == 10
    assert tiers_2h[0].trade_min > tiers_1h[0].trade_min  # 2H (128.0) > 1H (91.0)
    assert (tiers_2h[0].trade_min, tiers_2h[0].trade_max) == (128.0, 143.5)

    # At iLvl <= 52 (user's image_2.png), T6 (iLv 46, 23-28 to 35-43 -> avg 29-35.5) is the ceiling
    ceil_52 = best_tier_for_ilvl(tiers_2h, 52)
    assert ceil_52 is not None
    assert ceil_52.tier == 6 and ceil_52.req_ilvl == 46
    assert (ceil_52.trade_min, ceil_52.trade_max) == (29.0, 35.5)

    presets = build_tier_preset_options(tiers_2h, max_ilvl=52)
    assert presets[0].mode == "manual"
    assert presets[1].mode == "ceil_plus" and presets[1].tier == 6 and presets[1].min_val == 29.0
    t1_plus = next(p for p in presets if p.mode == "min_plus" and p.tier == 1)
    t6_plus = next(p for p in presets if p.mode == "min_plus" and p.tier == 6)
    assert t1_plus.locked_by_ilvl is True and t1_plus.label.startswith("🔒 ")
    assert t6_plus.locked_by_ilvl is False and not t6_plus.label.startswith("🔒 ")

    # Pseudo & Trade2 category slug lookups
    pseudo_fire = get_stat_tiers("pseudo.pseudo_total_fire_resistance", "accessory.ring")
    assert len(pseudo_fire) == 8 and pseudo_fire[0].trade_min == 41.0
    spirit_chest = get_stat_tiers("weighted:spirit_total", "armour.chest")
    assert len(spirit_chest) >= 3


def test_dashboard_upgrade_live_search_and_overlay_tier_ilvl_ui_flow() -> None:
    """Karakter·Yükseltme, Canlı Eşya Arama ve Ctrl+D Overlay üzerinde Tier & iLvl uçtan uca UI testi."""
    app = _get_app()
    set_language("tr")

    cfg = AppConfig(language="tr")
    sm = StatMatcher()
    econ = EconomyClient()
    trade = Trade2Client()
    uf = UpgradeFinder(cfg, econ, sm, trade)

    # --- 1. Dashboard Karakter · Yükseltme (Özel Affix / Mod Ara: Çift El Kılıçlar, iLvl ≤ 52) ---
    dash = DashboardWindow(cfg)
    dash.set_stat_catalog_provider(sm)
    try:
        dash.resize(1340, 820)
        dash.show()
        dash.open_upgrade_tab()
        dash.set_upgrade_mode("custom")
        app.processEvents()

        # Select Two Hand Swords & iLvl 20 - 52
        idx_2h = dash.upg_class_combo.findData("Two Hand Swords")
        if idx_2h < 0:
            dash._on_paperdoll_slot_selected("Silah (Ana El)")
            idx_2h = dash.upg_class_combo.findData("Two Hand Swords")
        assert idx_2h >= 0
        dash.upg_class_combo.setCurrentIndex(idx_2h)
        dash.upg_max_lvl_spin.setValue(52)
        dash.upg_ilvl_min_spin.setValue(20)
        dash.upg_ilvl_max_spin.setValue(52)
        app.processEvents()

        # Pick '[LCL] Adds # to # Cold Damage' in mod picker -> tier combo enables with ★ iLv≤52: T6+
        dash.upg_mod_picker_combo.setEditText("[LCL] Adds # to # Cold Damage")
        dash._refresh_mod_picker_tier_combo()
        assert dash.upg_mod_tier_combo.isEnabled() is True
        assert dash.upg_mod_tier_combo.count() > 10

        opt_ceil = dash.upg_mod_tier_combo.itemData(1)
        assert isinstance(opt_ceil, TierPresetOption)
        assert opt_ceil.mode == "ceil_plus" and opt_ceil.tier == 6
        dash.upg_mod_tier_combo.setCurrentIndex(1)
        assert dash.upg_mod_min_edit.value() == 29.0
        assert dash.upg_mod_max_edit.value() is None

        # Click '+ Ekle' -> row added with its own tier_combo synced to T6+
        dash.upg_add_mod_btn.click()
        app.processEvents()
        assert len(dash._custom_filter_widgets) == 1
        fw_cold = dash._custom_filter_widgets[0]
        assert fw_cold.tier_combo is not None and not fw_cold.tier_combo.isHidden()
        assert fw_cold.row.min_val == 29.0 and fw_cold.row.max_val is None

        # Also add Strength (valid weapon suffix!) at exact =T4 (21-24 @ iLv 44) to verify exact bracket mode
        dash.upg_mod_picker_combo.setEditText("[MOD] # to Strength")
        dash._refresh_mod_picker_tier_combo()
        exact_t4_idx = next(
            i
            for i in range(dash.upg_mod_tier_combo.count())
            if isinstance(dash.upg_mod_tier_combo.itemData(i), TierPresetOption)
            and dash.upg_mod_tier_combo.itemData(i).mode == "exact"
            and dash.upg_mod_tier_combo.itemData(i).tier == 4
        )
        dash.upg_mod_tier_combo.setCurrentIndex(exact_t4_idx)
        assert (dash.upg_mod_min_edit.value(), dash.upg_mod_max_edit.value()) == (21.0, 24.0)
        dash.upg_add_mod_btn.click()
        app.processEvents()
        assert len(dash._custom_filter_widgets) == 2

        # Verify generated Trade2 query carries both ilvl 20..52 and tier bounds!
        opts = dash.current_upgrade_options()
        assert (opts.min_ilvl, opts.max_ilvl) == (20, 52)
        q_payload = uf.build_custom_query("Two Hand Swords", dash.custom_filter_rows(), opts)
        assert q_payload["query"]["filters"]["type_filters"]["filters"]["ilvl"] == {"min": 20, "max": 52}
        stat_flts = {f["id"]: f.get("value") for f in q_payload["query"]["stats"][0]["filters"]}
        assert stat_flts["explicit.stat_1037193709"] == {"min": 29.0}
        assert stat_flts["explicit.stat_4080418644"] == {"min": 21.0, "max": 24.0}

        if ARTIFACT_DIR.is_dir():
            out_upg = ARTIFACT_DIR / "upgrade_tier_ilvl_filter_preview.png"
            assert dash.grab().save(str(out_upg))

        # Responsive check at narrow 760px width
        dash.resize(760, 660)
        app.processEvents()
        assert dash.upg_ilvl_max_spin.width() > 0 and not dash.upg_ilvl_max_spin.isHidden()
    finally:
        dash.close()

    # --- 2. LiveSearchWindow (Canlı Eşya Arama: Yüzük, iLvl ≤ 23, Fire Resistance T7+) ---
    live_win = LiveSearchWindow()
    live_win.set_catalog_provider(sm)
    try:
        live_win.resize(1040, 580)
        live_win.show()
        ring_idx = live_win.flt_cat_combo.findData("Rings")
        assert ring_idx >= 0
        live_win.flt_cat_combo.setCurrentIndex(ring_idx)
        live_win.flt_ilvl_max_spin.setValue(23)
        row_live = live_win._add_stat_row(stat_id="explicit.stat_3372524247")
        app.processEvents()

        assert not row_live.tier_combo.isHidden()
        opt_live_ceil = row_live.tier_combo.itemData(1)
        assert isinstance(opt_live_ceil, TierPresetOption)
        assert opt_live_ceil.mode == "ceil_plus" and opt_live_ceil.tier == 7
        row_live.tier_combo.setCurrentIndex(1)
        app.processEvents()

        assert row_live.min_value() == 11.0 and row_live.max_value() is None
        live_payload = live_win.build_current_payload()
        assert live_payload["query"]["filters"]["type_filters"]["filters"]["ilvl"] == {"max": 23}
        assert live_payload["query"]["stats"][0]["filters"][0] == {
            "id": "explicit.stat_3372524247",
            "value": {"min": 11.0},
        }

        if ARTIFACT_DIR.is_dir():
            out_live = ARTIFACT_DIR / "live_search_tier_ilvl_preview.png"
            assert live_win.grab().save(str(out_live))
    finally:
        live_win.close()

    # --- 3. OverlayWindow (Ctrl+D Fiyat Kontrolü: Armageddon Turn Ring iLvl 23) ---
    overlay = OverlayWindow()
    try:
        parsed_ring = parse_item_text(ARMAGEDDON_TURN_RING_TEXT)
        rows_ring = sm.build_filter_rows(parsed_ring)
        ctx = PriceCheckContext(
            item=parsed_ring,
            league="Standard",
            rates=CurrencyRates(league="Standard", exalted_per_divine=320.0, exalted_per_chaos=4.0),
            filter_rows=rows_ring,
            mode="trade_rare",
        )
        overlay.set_context(ctx)
        overlay.resize(620, 560)
        overlay.show()
        app.processEvents()

        fire_fw = next(fw for fw in overlay._filter_widgets if fw.row.stat_id == "explicit.stat_3372524247")
        assert fire_fw.tier_combo is not None and not fire_fw.tier_combo.isHidden()
        assert fire_fw.tag_lbl.text() == "S T7"

        # Switch to exact =T7 (11-15)
        exact_t7 = next(
            i
            for i in range(fire_fw.tier_combo.count())
            if isinstance(fire_fw.tier_combo.itemData(i), TierPresetOption)
            and fire_fw.tier_combo.itemData(i).mode == "exact"
            and fire_fw.tier_combo.itemData(i).tier == 7
        )
        fire_fw.tier_combo.setCurrentIndex(exact_t7)
        assert (fire_fw.row.min_val, fire_fw.row.max_val) == (11.0, 15.0)
        assert fire_fw.row.enabled is True

        if ARTIFACT_DIR.is_dir():
            out_ovl = ARTIFACT_DIR / "overlay_tier_filter_preview.png"
            assert overlay.grab().save(str(out_ovl))
    finally:
        overlay.close()
