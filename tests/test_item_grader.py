"""Tests for Faz 1 item grading, spotlight, Divine ROI, D4 compare strip, and overlay preview."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect

from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.item_grader import grade_item
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import (
    CurrencyRates,
    ItemMod,
    ModOrigin,
    ParsedItem,
    PriceCheckContext,
    TradeFilterRow,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.samples import (
    SAMPLE_ADEPT_RUNE,
    SAMPLE_RARE_BODY_ARMOUR,
    SAMPLE_RARE_BOW,
)
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.ui.item_preview_popup import ItemPreviewPopup
from poe2_exalt_overlay.ui.overlay_window import OverlayWindow
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def _get_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


def _make_rates(div_ex: float = 200.0) -> CurrencyRates:
    return CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=div_ex,
        exalted_per_chaos=6.0,
        currency_to_exalted={"exalted": 1.0, "divine": div_ex, "chaos": 6.0},
    )


def test_grade_buckets_and_verdicts(tmp_path: Path) -> None:
    set_language("en")
    matcher = StatMatcher(cache_dir=tmp_path)
    rates = _make_rates(200.0)

    # S-tier from high-tier rare bow + hero mods
    bow = parse_item_text(SAMPLE_RARE_BOW)
    bow_rows = matcher.build_filter_rows(bow)
    res_s = grade_item(bow, bow_rows, rates, median_exalted=210.0)
    assert res_s.grade == "S"
    assert res_s.score >= 85
    assert res_s.verdict == "sell"
    assert len(res_s.hero_mods) >= 1
    assert any("Projectile Skills" in m or "Lightning" in m for m in res_s.hero_mods)

    # Trash rare item -> TRASH & disenchant
    junk_item = ParsedItem(
        raw_text="Rarity: Rare\nBad Stick\nTwig\n",
        item_class="Wands",
        rarity="Rare",
        name="Bad Stick",
        base_type="Twig",
        mods=[
            ItemMod(
                raw_text="12% increased Light Radius",
                clean_text="12% increased Light Radius",
                values=[12.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="suffix",
                tier=6,
            ),
            ItemMod(
                raw_text="+8 to maximum Mana",
                clean_text="+8 to maximum Mana",
                values=[8.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="prefix",
                tier=7,
            ),
        ],
    )
    junk_rows = [
        TradeFilterRow(label="12% increased Light Radius", is_low_value=True, tier_tag="S T6"),
        TradeFilterRow(label="+8 to maximum Mana", is_low_value=False, tier_tag="P T7"),
    ]
    res_trash = grade_item(junk_item, junk_rows, rates, median_exalted=0.5)
    assert res_trash.grade == "TRASH"
    assert res_trash.score < 30
    assert res_trash.verdict == "disenchant"
    assert res_trash.hero_mods == []

    # Price bucket boundaries: A (>=25 Ex), B (>=5 Ex), C (>=1 Ex), S (>=1 Div)
    assert grade_item(junk_item, junk_rows, rates, median_exalted=1.5).grade == "C"
    assert grade_item(junk_item, junk_rows, rates, median_exalted=8.0).grade == "B"
    assert grade_item(junk_item, junk_rows, rates, median_exalted=30.0).grade == "A"
    assert grade_item(junk_item, junk_rows, rates, median_exalted=200.0).grade == "S"

    # Good rolls + open affixes + no high median -> CRAFT
    craft_item = ParsedItem(
        raw_text="Rarity: Rare\nCraft Base\nHeavy Belt\n",
        item_class="Belts",
        rarity="Rare",
        name="Craft Base",
        base_type="Heavy Belt",
        mods=[
            ItemMod(
                raw_text="+125 to maximum Life",
                clean_text="+125 to maximum Life",
                values=[125.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="prefix",
                tier=1,
                roll_min=115.0,
                roll_max=129.0,
            ),
            ItemMod(
                raw_text="+44% to Fire Resistance",
                clean_text="+44% to Fire Resistance",
                values=[44.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="suffix",
                tier=1,
                roll_min=36.0,
                roll_max=45.0,
            ),
            ItemMod(
                raw_text="+42% to Cold Resistance",
                clean_text="+42% to Cold Resistance",
                values=[42.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="suffix",
                tier=1,
                roll_min=36.0,
                roll_max=45.0,
            ),
        ],
    )
    craft_rows = [
        TradeFilterRow(label="+125 to maximum Life", is_key_mod=True, tier_tag="P T1"),
        TradeFilterRow(label="+44% to Fire Resistance", is_key_mod=True, tier_tag="S T1"),
        TradeFilterRow(label="+42% to Cold Resistance", is_key_mod=True, tier_tag="S T1"),
    ]
    res_craft = grade_item(craft_item, craft_rows, rates, median_exalted=None)
    assert res_craft.grade in ("S", "A")
    assert res_craft.verdict == "craft"


def test_divine_roi_suppression_and_catalyst_note() -> None:
    set_language("en")
    low_roll_ring = ParsedItem(
        raw_text="Rarity: Rare\nTest Ring\nRuby Ring\n",
        item_class="Rings",
        rarity="Rare",
        name="Test Ring",
        base_type="Ruby Ring",
        quality=20,
        mods=[
            ItemMod(
                raw_text="+71 to maximum Life",
                clean_text="+71 to maximum Life",
                values=[71.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="prefix",
                tier=2,
                roll_min=70.0,
                roll_max=90.0,
            ),
            ItemMod(
                raw_text="+37% to Fire Resistance",
                clean_text="+37% to Fire Resistance",
                values=[37.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="suffix",
                tier=2,
                roll_min=36.0,
                roll_max=45.0,
            ),
        ],
    )
    res_ok = grade_item(low_roll_ring, [], _make_rates())
    assert res_ok.divine_percentile is not None
    assert res_ok.divine_percentile < 40.0
    assert "Divine ROI" in res_ok.divine_roi_note
    assert "catalyzed" in res_ok.divine_roi_note.lower()

    # High roll note
    high_roll = ParsedItem(
        raw_text="Rarity: Rare\nHigh Armour\nVaal Regalia\n",
        item_class="Body Armours",
        rarity="Rare",
        name="High Armour",
        base_type="Vaal Regalia",
        mods=[
            ItemMod(
                raw_text="+128 to maximum Life",
                clean_text="+128 to maximum Life",
                values=[128.0],
                origin=ModOrigin.EXPLICIT,
                affix_type="prefix",
                tier=1,
                roll_min=110.0,
                roll_max=129.0,
            ),
        ],
    )
    res_hi = grade_item(high_roll, [], _make_rates())
    assert res_hi.divine_percentile is not None and res_hi.divine_percentile >= 80.0
    assert "well rolled" in res_hi.divine_roi_note.lower()

    # Corrupted suppresses Divine ROI
    low_roll_ring.corrupted = True
    res_corr = grade_item(low_roll_ring, [], _make_rates())
    assert res_corr.divine_percentile is None
    assert res_corr.divine_roi_note == ""

    # Sanctified suppresses Divine ROI
    low_roll_ring.corrupted = False
    low_roll_ring.sanctified = True
    res_sanc = grade_item(low_roll_ring, [], _make_rates())
    assert res_sanc.divine_percentile is None
    assert res_sanc.divine_roi_note == ""


def test_equipped_deltas_and_strict_upgrade_keep() -> None:
    set_language("en")
    old_armour = parse_item_text(
        "Item Class: Body Armours\nRarity: Rare\nOld Coat\nVaal Regalia\n--------\n"
        "Energy Shield: 200\n--------\nItem Level: 70\n--------\n"
        "+60 to maximum Life\n+25% to Fire Resistance\n"
    )
    new_armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    res = grade_item(
        new_armour,
        [],
        _make_rates(),
        equipped_item=old_armour,
        equipped_slot="Body Armour",
    )
    assert res.equipped_slot == "Body Armour"
    assert res.verdict == "keep"
    assert any(sym == "▲" and "ES" in lbl and col == "#3DDC84" for sym, lbl, col in res.equipped_deltas)
    assert any(sym == "▲" and "Life" in lbl for sym, lbl, _ in res.equipped_deltas)
    assert any(sym == "▲" and "Res" in lbl for sym, lbl, _ in res.equipped_deltas)

    # Downgrade shows ▼ red arrows and does NOT force keep
    res_down = grade_item(
        old_armour,
        [],
        _make_rates(),
        equipped_item=new_armour,
        equipped_slot="Body Armour",
    )
    assert any(sym == "▼" and col == "#F46060" for sym, _, col in res_down.equipped_deltas)
    assert res_down.verdict != "keep"


def test_overlay_faz1_grade_spotlight_preview_and_retranslate(tmp_path: Path) -> None:
    app = _get_app()
    set_language("tr")
    matcher = StatMatcher(cache_dir=tmp_path)
    rates = _make_rates(195.8)

    # Hero mod spotlight + low-value row dimming + equipped delta strip
    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    eq_armour = parse_item_text(
        "Item Class: Body Armours\nRarity: Rare\nEski Zırh\nVaal Regalia\n--------\n"
        "Energy Shield: 240\n--------\nItem Level: 74\n--------\n"
        "+75 to maximum Life\n+30% to Fire Resistance\n+22% to Cold Resistance\n"
    )
    rows = matcher.build_filter_rows(armour)
    ctx = PriceCheckContext(
        item=armour,
        league="Conquerors of Wraeclast",
        rates=rates,
        filter_rows=rows,
        trade_url="https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast",
        mode="trade_rare",
    )
    ov = OverlayWindow()
    ov.set_equipped_provider(lambda it: ("Zırh", eq_armour) if it.item_class == "Body Armours" else None)
    ov.set_alert_settings(enabled=True, mid_ex=15.0, high_div=1.0)
    ov.set_context(ctx)

    trade_res = TradeSearchResult(
        query_id="FAZ1",
        total=14,
        trade_url=ctx.trade_url,
        listings=[
            TradeListing(
                listing_id="1",
                seller="ExileTR",
                indexed="",
                age_text="3dk",
                original_amount=1,
                original_currency="divine",
                exalted_value=195.8,
                divine_value=1.0,
                sale_type="securable",
            ),
            TradeListing(
                listing_id="2",
                seller="AtlasCrafter",
                indexed="",
                age_text="11dk",
                original_amount=220,
                original_currency="exalted",
                exalted_value=220.0,
                divine_value=1.12,
                sale_type="securable",
            ),
        ],
        unique_seller_count=2,
        min_exalted=195.8,
        median_exalted=207.9,
        max_exalted=220.0,
        suggested_exalted=208.0,
    )

    with patch("poe2_exalt_overlay.alerts.play_value_chime") as mock_chime:
        ov.set_trade_result(trade_res)
        mock_chime.assert_called_once()
        assert mock_chime.call_args.args[0] == 2

    ov.show()
    app.processEvents()
    app.processEvents()

    assert ov.grade_badge_lbl.isVisible()
    assert "S-TIER" in ov.grade_badge_lbl.text()
    assert ov.verdict_badge_lbl.isVisible()
    assert ov.spotlight_lbl.isVisible()
    assert ov.delta_strip_lbl.isVisible()
    assert "▲" in ov.delta_strip_lbl.text()

    # Check _FilterRowWidget star accent & 55% opacity dimming
    has_star = any(fw.text_lbl.text().startswith("★ ") for fw in ov._filter_widgets)
    assert has_star
    dimmed = [
        fw for fw in ov._filter_widgets
        if fw.row.is_low_value and isinstance(fw.graphicsEffect(), QGraphicsOpacityEffect)
    ]
    assert dimmed
    assert dimmed[0].graphicsEffect().opacity() == pytest.approx(0.55)

    out_dir = ARTIFACT_DIR if ARTIFACT_DIR.exists() else tmp_path
    out_dir.mkdir(parents=True, exist_ok=True)
    ov.grab().save(str(out_dir / "overlay_faz1_grade_preview.png"))

    # Retranslate updates labels without re-playing audio chime
    with patch("poe2_exalt_overlay.alerts.play_value_chime") as mock_chime_re:
        set_language("en")
        ov.retranslate_ui()
        app.processEvents()
        mock_chime_re.assert_not_called()
    assert ov.verdict_badge_lbl.text() == "KEEP"
    assert "vs Zırh" in ov.delta_strip_lbl.text()

    # Waystone danger badges
    ws_item = parse_item_text(
        "Item Class: Waystones\nRarity: Rare\nDeadly Map\nWaystone (Tier 15)\n--------\n"
        "Monster Level: 79\nRevives Available: 2\n--------\n"
        "Item Level: 79\n--------\n"
        "-12% maximum Player Resistances\n"
        "Monsters Penetrate 15% Elemental Resistances\n"
        "45% increased Monster Critical Hit Chance\n"
        "18% increased Pack Size\n"
    )
    ws_ctx = PriceCheckContext(
        item=ws_item,
        league="Conquerors of Wraeclast",
        rates=rates,
        filter_rows=[],
        mode="trade_rare",
    )
    ov.set_context(ws_ctx)
    app.processEvents()
    assert not ov.grade_badge_lbl.isVisible()
    assert ov.waystone_badges_lbl.isVisible()
    ws_txt = ov.waystone_badges_lbl.text()
    assert "CRITICAL" in ws_txt or "KRİTİK" in ws_txt
    assert "Nexus" in ws_txt

    # Economy rune hides gear grade widgets cleanly
    rune = parse_item_text(SAMPLE_ADEPT_RUNE)
    ov.set_context(PriceCheckContext(item=rune, league="Test", rates=rates, mode="economy"))
    app.processEvents()
    assert not ov.grade_badge_lbl.isVisible()
    assert not ov.spotlight_lbl.isVisible()
    assert not ov.delta_strip_lbl.isVisible()
    assert not ov.waystone_badges_lbl.isVisible()
    ov.close()

    # ItemPreviewPopup gold star prefix for T1 explicit mod only
    popup = ItemPreviewPopup()
    bow = parse_item_text(SAMPLE_RARE_BOW)
    popup.set_listing(
        TradeListing(
            listing_id="p1",
            seller="Seller",
            indexed="",
            age_text="2m",
            original_amount=1,
            original_currency="divine",
            exalted_value=195.8,
            divine_value=1.0,
            parsed_item=bow,
        )
    )
    starred = []
    for r in range(popup.mods_grid.rowCount()):
        item_w = popup.mods_grid.itemAtPosition(r, 0)
        w = item_w.widget() if item_w else None
        if w is not None and "★" in w.text():
            starred.append(w.text())
    assert len(starred) == 2  # T1 Lightning + T1 +4 Projectile Skills
    assert any("Lightning Damage" in s for s in starred)
    assert any("Projectile Skills" in s for s in starred)
    popup.close()
    set_language("tr")
