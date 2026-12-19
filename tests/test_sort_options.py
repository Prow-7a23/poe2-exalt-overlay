"""Tests for expanded slot-aware PoE 2 sort options and instant local re-sorting."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.models import (
    ArmourStats,
    CurrencyRates,
    ItemMod,
    ParsedItem,
    TradeListing,
    UpgradeCandidate,
    UpgradeSearchOptions,
    UpgradeSearchResult,
    WeaponStats,
)
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.upgrade_finder import UpgradeFinder


def _get_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_resolve_sort_order_only_sends_valid_trade2_keys() -> None:
    # Attack weapons allow direct dps/pdps/edps server sorting
    assert UpgradeFinder._resolve_sort_order("dps_desc", "Two Hand Swords") == {"dps": "desc"}
    assert UpgradeFinder._resolve_sort_order("pdps_desc", "Two Hand Swords") == {"pdps": "desc"}
    assert UpgradeFinder._resolve_sort_order("edps_desc", "Bows") == {"edps": "desc"}

    # Non-weapons never send dps/pdps/edps
    assert UpgradeFinder._resolve_sort_order("dps_desc", "Gloves") == {"price": "asc"}
    assert UpgradeFinder._resolve_sort_order("pdps_desc", "Body Armours") == {"price": "asc"}
    assert UpgradeFinder._resolve_sort_order("edps_desc", "Rings") == {"price": "asc"}

    # Safe server keys for metric and meta sorts
    assert UpgradeFinder._resolve_sort_order("price_asc", "Gloves") == {"price": "asc"}
    assert UpgradeFinder._resolve_sort_order("price_desc", "Gloves") == {"price": "desc"}
    assert UpgradeFinder._resolve_sort_order("power_desc", "Gloves") == {"price": "desc"}
    assert UpgradeFinder._resolve_sort_order("value_ratio", "Gloves") == {"price": "asc"}
    assert UpgradeFinder._resolve_sort_order("newest", "Gloves") == {"indexed": "desc"}
    assert UpgradeFinder._resolve_sort_order("ilvl_desc", "Gloves") == {"price": "asc"}
    assert UpgradeFinder._resolve_sort_order("req_lvl_asc", "Gloves") == {"price": "asc"}

    for m_sort in (
        "def_desc", "ar_desc", "ev_desc", "es_desc", "life_desc", "res_desc",
        "chaos_res_desc", "spirit_desc", "move_desc", "block_desc", "attr_desc",
        "aps_desc", "crit_desc", "spell_desc", "cast_desc", "skill_desc", "sockets_desc",
    ):
        assert UpgradeFinder._resolve_sort_order(m_sort, "Gloves") == {"price": "desc"}


def test_sort_candidates_all_modes() -> None:
    def _cand(
        lid: str,
        price: float,
        indexed: str,
        *,
        ilvl: int = 50,
        req_lv: int = 40,
        armour: float = 0,
        ev: float = 0,
        es: float = 0,
        life: float = 0,
        ele_res: float = 0,
        chaos_res: float = 0,
        move: float = 0,
        dps: float = 0,
        edps: float = 0,
        score: float = 100.0,
    ) -> UpgradeCandidate:
        mods = []
        if move > 0:
            mods.append(ItemMod(raw_text=f"{int(move)}% increased Movement Speed", clean_text=f"{int(move)}% increased Movement Speed"))
        item = ParsedItem(
            raw_text="",
            item_class="Gloves",
            rarity="Rare",
            name=lid,
            item_level=ilvl,
            req_level=req_lv,
            armour=ArmourStats(armour=armour, evasion=ev, energy_shield=es),
            weapon=WeaponStats(total_dps=dps, ele_dps=edps) if dps or edps else None,
            pseudo_totals={"total_life": life, "total_ele_res": ele_res, "total_chaos_res": chaos_res},
            mods=mods,
        )
        lst = TradeListing(
            listing_id=lid,
            seller="s",
            indexed=indexed,
            age_text="",
            original_amount=price,
            original_currency="exalted",
            exalted_value=price,
            divine_value=0.01,
            sale_type="securable",
            gold_fee=0,
            item_name=lid,
            item_level=ilvl,
            corrupted=False,
            seller_url="",
            parsed_item=item,
        )
        return UpgradeCandidate(
            listing=lst,
            item=item,
            primary_label="Defence",
            current_primary=0.0,
            candidate_primary=score,
            primary_gain_pct=None,
            score=score,
            verdict="upgrade",
            verdict_label="Rare",
        )

    cands = [
        _cand("A", price=5.0, indexed="2026-12-19T10:00:00Z", ilvl=75, req_lv=65, armour=250, life=90, ele_res=40, chaos_res=10, move=10, score=300),
        _cand("B", price=1.0, indexed="2026-12-19T12:00:00Z", ilvl=55, req_lv=42, armour=80, life=30, ele_res=95, chaos_res=32, move=30, score=220),
        _cand("C", price=3.0, indexed="2026-12-19T11:00:00Z", ilvl=82, req_lv=0, armour=140, life=120, ele_res=60, chaos_res=20, move=20, score=260),
    ]

    UpgradeFinder._sort_candidates(cands, "price_asc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "C", "A"]

    UpgradeFinder._sort_candidates(cands, "price_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["A", "C", "B"]

    UpgradeFinder._sort_candidates(cands, "newest", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "C", "A"]

    UpgradeFinder._sort_candidates(cands, "life_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["C", "A", "B"]

    UpgradeFinder._sort_candidates(cands, "res_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "C", "A"]

    UpgradeFinder._sort_candidates(cands, "chaos_res_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "C", "A"]

    UpgradeFinder._sort_candidates(cands, "ar_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["A", "C", "B"]

    UpgradeFinder._sort_candidates(cands, "move_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "C", "A"]

    UpgradeFinder._sort_candidates(cands, "ilvl_desc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["C", "A", "B"]

    # Missing req_level (0) sorts after valid levels
    UpgradeFinder._sort_candidates(cands, "req_lvl_asc", is_custom=True)
    assert [c.listing.listing_id for c in cands] == ["B", "A", "C"]

    UpgradeFinder._sort_candidates(cands, "value_ratio", is_custom=True)
    assert cands[0].listing.listing_id == "B"  # 220 / 1.0 = 220


def test_dashboard_slot_aware_sort_options_and_instant_resort() -> None:
    app = _get_app()
    set_language("tr")
    dash = DashboardWindow(AppConfig(language="tr"))
    dash.show()
    dash.open_upgrade_tab()
    dash.set_upgrade_mode("custom")

    # Gloves: rich defence/life/res/chaos/attr/sockets/ilvl/value options
    dash._on_paperdoll_slot_selected("Eldiven")
    app.processEvents()
    glove_codes = [dash.upg_sort_combo.itemData(i) for i in range(dash.upg_sort_combo.count())]
    for must in ("price_asc", "price_desc", "power_desc", "value_ratio", "newest", "def_desc", "ar_desc", "ev_desc", "es_desc", "life_desc", "res_desc", "chaos_res_desc", "attr_desc", "sockets_desc", "ilvl_desc", "req_lvl_asc"):
        assert must in glove_codes, f"missing {must} in gloves sort"
    assert "dps_desc" not in glove_codes and "move_desc" not in glove_codes

    # Boots: includes move_desc
    dash._on_paperdoll_slot_selected("Çizme")
    app.processEvents()
    boot_codes = [dash.upg_sort_combo.itemData(i) for i in range(dash.upg_sort_combo.count())]
    assert "move_desc" in boot_codes

    # Attack weapon: includes dps/pdps/edps/aps/crit/skill/sockets
    dash._on_paperdoll_slot_selected("Silah (Ana El)")
    app.processEvents()
    wpn_codes = [dash.upg_sort_combo.itemData(i) for i in range(dash.upg_sort_combo.count())]
    for must in ("dps_desc", "pdps_desc", "edps_desc", "aps_desc", "crit_desc", "skill_desc", "sockets_desc"):
        assert must in wpn_codes

    # Caster weapon (Wands): spell/cast/skill/spirit instead of pdps
    dash.upg_class_combo.setCurrentIndex(dash.upg_class_combo.findData("Wands"))
    app.processEvents()
    wand_codes = [dash.upg_sort_combo.itemData(i) for i in range(dash.upg_sort_combo.count())]
    for must in ("spell_desc", "cast_desc", "skill_desc", "spirit_desc"):
        assert must in wand_codes
    assert "pdps_desc" not in wand_codes

    # Instant local re-sort when changing combo on existing custom result
    dash._on_paperdoll_slot_selected("Eldiven")
    app.processEvents()
    it1 = ParsedItem(raw_text="", item_class="Gloves", rarity="Rare", name="LowLife", item_level=50, pseudo_totals={"total_life": 30.0, "total_ele_res": 90.0})
    it2 = ParsedItem(raw_text="", item_class="Gloves", rarity="Rare", name="HighLife", item_level=65, pseudo_totals={"total_life": 110.0, "total_ele_res": 40.0})
    l1 = TradeListing(listing_id="1", seller="a", indexed="2026-12-19T10:00:00Z", age_text="10dk", original_amount=1, original_currency="exalted", exalted_value=1, divine_value=0.01, sale_type="securable", gold_fee=0, item_name="LowLife", item_level=50, corrupted=False, seller_url="", parsed_item=it1)
    l2 = TradeListing(listing_id="2", seller="b", indexed="2026-12-19T11:00:00Z", age_text="5dk", original_amount=3, original_currency="exalted", exalted_value=3, divine_value=0.01, sale_type="securable", gold_fee=0, item_name="HighLife", item_level=65, corrupted=False, seller_url="", parsed_item=it2)
    res = UpgradeSearchResult(
        current_item=ParsedItem(raw_text="", item_class="Gloves", rarity="Rare"),
        league="Test",
        query_id="q",
        total=2,
        trade_url="",
        candidates=[
            UpgradeCandidate(listing=l1, item=it1, primary_label="Savunma Skoru", current_primary=0, candidate_primary=100, primary_gain_pct=None, score=100, verdict="upgrade", verdict_label="Rare"),
            UpgradeCandidate(listing=l2, item=it2, primary_label="Savunma Skoru", current_primary=0, candidate_primary=150, primary_gain_pct=None, score=150, verdict="upgrade", verdict_label="Rare"),
        ],
    )
    dash._upg_last_result_was_custom = True
    dash.set_upgrade_result(res)

    dash.upg_sort_combo.setCurrentIndex(dash.upg_sort_combo.findData("life_desc"))
    app.processEvents()
    assert dash._last_upgrade_result.candidates[0].listing.listing_id == "2"
    assert dash._last_upgrade_result.candidates[0].candidate_primary == 110.0

    dash.upg_sort_combo.setCurrentIndex(dash.upg_sort_combo.findData("res_desc"))
    app.processEvents()
    assert dash._last_upgrade_result.candidates[0].listing.listing_id == "1"
    assert dash._last_upgrade_result.candidates[0].candidate_primary == 90.0

    dash.close()
