"""Tests for Faz 1 Smart Repricing Ladder & Full-Tab Stash Heatmap Overlay."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.models import ItemMod, ModOrigin, ParsedItem, ShopItemAudit
from poe2_exalt_overlay.shop_tracker import (
    RepriceRecommendation,
    _sell_speed_hint,
    build_reprice_ladder,
    compute_reprice_suggestion,
)
from poe2_exalt_overlay.ui.stash_highlight_overlay import (
    StashHighlightOverlay,
    heatmap_cell_style,
)
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        if app.styleSheet() != DARK_QSS:
            app.setStyleSheet(DARK_QSS)
    return app


def _make_audit(
    listing_id: str,
    *,
    tab_name: str = "Sell",
    listed_exalted: float = 100.0,
    market_exalted: float | None = None,
    verdict: str = "pending",
    age_hours: float | None = 2.0,
    stale: bool = False,
    stash_x: int | None = 0,
    stash_y: int | None = 0,
    grid_w: int = 1,
    grid_h: int = 1,
    rarity: str = "Rare",
    name: str = "Test Item",
    base_type: str = "Gold Ring",
    mods: list[ItemMod] | None = None,
    unrevealed_desecrated: bool = False,
) -> ShopItemAudit:
    item = ParsedItem(
        raw_text="",
        item_class="Rings",
        rarity=rarity,
        name=name,
        base_type=base_type,
        mods=mods or [],
        grid_w=grid_w,
        grid_h=grid_h,
        unrevealed_desecrated=unrevealed_desecrated,
    )
    return ShopItemAudit(
        listing_id=listing_id,
        tab_name=tab_name,
        item=item,
        listed_amount=listed_exalted,
        listed_currency="exalted",
        listed_exalted=listed_exalted,
        market_exalted=market_exalted,
        verdict=verdict,  # type: ignore[arg-type]
        age_hours=age_hours,
        stale=stale,
        stash_x=stash_x,
        stash_y=stash_y,
    )


def test_reprice_suggestion_raise_underpriced() -> None:
    low = _make_audit("r1", listed_exalted=40.0, market_exalted=80.0, verdict="very_low", age_hours=1.0)
    rec = compute_reprice_suggestion(low)
    assert isinstance(rec, RepriceRecommendation)
    assert rec.action == "raise"
    assert rec.recommended_exalted == pytest.approx(80.0)
    assert rec.cut_pct == 100
    assert rec.reason_key == "dash.shop.reprice.raise"

    # Override median_exalted re-evaluates verdict even if stale/pending before
    override = _make_audit("r2", listed_exalted=50.0, market_exalted=None, verdict="pending", age_hours=30.0)
    rec2 = compute_reprice_suggestion(override, median_exalted=75.0)
    assert rec2.action == "raise"
    assert rec2.recommended_exalted == pytest.approx(75.0)
    assert rec2.cut_pct == 50


def test_reprice_suggestion_stale_ladder_and_disenchant() -> None:
    # 24h-48h: -10%
    a24 = _make_audit("s24", listed_exalted=100.0, verdict="fair", age_hours=24.0)
    r24 = compute_reprice_suggestion(a24)
    assert r24.action == "lower"
    assert r24.cut_pct == -10
    assert r24.recommended_exalted == pytest.approx(90.0)
    assert r24.protected is False

    # 48h-72h: -20%
    a48 = _make_audit("s48", listed_exalted=50.0, verdict="high", age_hours=50.0, stale=True)
    r48 = compute_reprice_suggestion(a48)
    assert r48.action == "lower"
    assert r48.cut_pct == -20
    assert r48.recommended_exalted == pytest.approx(40.0)

    # >=72h: -35%
    a72 = _make_audit("s72", listed_exalted=100.0, verdict="stale", age_hours=80.0, stale=True)
    r72 = compute_reprice_suggestion(a72)
    assert r72.action == "lower"
    assert r72.cut_pct == -35
    assert r72.recommended_exalted == pytest.approx(65.0)

    # Drops below 0.5 Ex -> disenchant
    cheap = _make_audit("d1", listed_exalted=0.6, verdict="stale", age_hours=48.0, stale=True)
    rd = compute_reprice_suggestion(cheap)
    assert rd.action == "disenchant"
    assert rd.recommended_exalted is None
    assert rd.cut_pct == -20
    assert rd.reason_key == "dash.shop.reprice.disenchant"

    tiny = _make_audit("d2", listed_exalted=0.5, verdict="fair", age_hours=26.0)
    assert compute_reprice_suggestion(tiny).action == "disenchant"


def test_reprice_suggestion_chase_protection() -> None:
    # 1. Fractured mod
    frac = _make_audit(
        "c1",
        listed_exalted=300.0,
        age_hours=72.0,
        stale=True,
        verdict="stale",
        mods=[ItemMod(raw_text="", clean_text="140% increased Physical Damage", origin=ModOrigin.FRACTURED)],
    )
    rf = compute_reprice_suggestion(frac)
    assert rf.protected is True
    assert rf.action == "recheck"
    assert rf.recommended_exalted is None

    # 2. Desecrated mod & unrevealed desecrated
    des = _make_audit(
        "c2",
        listed_exalted=200.0,
        age_hours=50.0,
        stale=True,
        mods=[ItemMod(raw_text="", clean_text="Life", origin=ModOrigin.DESECRATED)],
    )
    assert compute_reprice_suggestion(des).action == "recheck"
    assert compute_reprice_suggestion(des).protected is True

    unrev = _make_audit("c3", listed_exalted=150.0, age_hours=30.0, unrevealed_desecrated=True)
    assert compute_reprice_suggestion(unrev).action == "recheck"
    assert compute_reprice_suggestion(unrev).protected is True

    # 3. >=2 Tier 1 explicit mods
    two_t1 = _make_audit(
        "c4",
        listed_exalted=400.0,
        age_hours=96.0,
        stale=True,
        mods=[
            ItemMod(raw_text="", clean_text="+120 to maximum Life", origin=ModOrigin.EXPLICIT, tier=1),
            ItemMod(raw_text="", clean_text="+45% to Fire Resistance", origin=ModOrigin.EXPLICIT, tier=1),
        ],
    )
    assert compute_reprice_suggestion(two_t1).action == "recheck"
    assert compute_reprice_suggestion(two_t1).protected is True

    # Only 1 Tier 1 mod is NOT protected
    one_t1 = _make_audit(
        "n1",
        listed_exalted=100.0,
        age_hours=48.0,
        stale=True,
        mods=[ItemMod(raw_text="", clean_text="+120 to maximum Life", origin=ModOrigin.EXPLICIT, tier=1)],
    )
    r_one = compute_reprice_suggestion(one_t1)
    assert r_one.protected is False
    assert r_one.action == "lower"

    # 4. High-roll Unique IS protected; low-roll Unique is NOT
    hi_uniq = _make_audit(
        "c5",
        rarity="Unique",
        listed_exalted=500.0,
        age_hours=60.0,
        stale=True,
        mods=[
            ItemMod(raw_text="", clean_text="+38% to All Elemental Resistances", values=[38.0], roll_min=30.0, roll_max=40.0),
        ],
    )
    assert compute_reprice_suggestion(hi_uniq).action == "recheck"
    assert compute_reprice_suggestion(hi_uniq).protected is True

    lo_uniq = _make_audit(
        "n2",
        rarity="Unique",
        listed_exalted=20.0,
        age_hours=60.0,
        stale=True,
        mods=[
            ItemMod(raw_text="", clean_text="+31% to All Elemental Resistances", values=[31.0], roll_min=30.0, roll_max=40.0),
        ],
    )
    r_lo = compute_reprice_suggestion(lo_uniq)
    assert r_lo.protected is False
    assert r_lo.action == "lower"


def test_reprice_hold_ladder_and_fast_sale_hint() -> None:
    fresh_fair = _make_audit("h1", listed_exalted=100.0, market_exalted=102.0, verdict="fair", age_hours=3.0)
    rh = compute_reprice_suggestion(fresh_fair)
    assert rh.action == "hold"
    assert rh.cut_pct == 0
    assert rh.recommended_exalted is None

    fresh_high = _make_audit("h2", listed_exalted=140.0, market_exalted=100.0, verdict="high", age_hours=4.0)
    assert compute_reprice_suggestion(fresh_high).action == "hold"

    no_id = _make_audit("", listed_exalted=10.0, age_hours=30.0)
    ladder = build_reprice_ladder([fresh_fair, no_id])
    assert list(ladder.keys()) == ["h1"]
    assert ladder["h1"].action == "hold"

    # SoldShopEvent fast-sale (<0.25h) hint remains intact
    set_language("en")
    assert _sell_speed_hint(0.1) != _sell_speed_hint(10.0)
    set_language("tr")
    assert "ucuza" in _sell_speed_hint(0.1).lower()


def test_heatmap_color_semantics() -> None:
    f_low, b_low, m_low = heatmap_cell_style(_make_audit("1", verdict="very_low"))
    assert b_low.name().upper() == QColor("#F46060").name().upper()
    assert m_low == "↑"

    _, b_fair, m_fair = heatmap_cell_style(_make_audit("2", verdict="fair", age_hours=6.0))
    assert b_fair.name().upper() == QColor("#3DDC84").name().upper()
    assert m_fair == "✓"

    _, b_high, m_high = heatmap_cell_style(_make_audit("3", verdict="high", age_hours=12.0))
    assert b_high.name().upper() == QColor("#C084FC").name().upper()
    assert m_high == "↓"

    _, b_stale, m_stale = heatmap_cell_style(_make_audit("4", verdict="fair", age_hours=75.0, stale=True))
    assert b_stale.name().upper() == QColor("#C084FC").name().upper()
    assert m_stale == "3d"

    _, b_pend, m_pend = heatmap_cell_style(_make_audit("5", verdict="pending", age_hours=4.0))
    assert b_pend.name().upper() == QColor("#64748B").name().upper()
    assert m_pend == ""


def test_stash_heatmap_overlay_filtering_quad_visibility_and_preview() -> None:
    app = _get_app()
    set_language("tr")

    ovl = StashHighlightOverlay()
    ovl.set_grid_config([100, 100, 480, 480], grid_size=12)
    assert ovl.heatmap_enabled is False

    # Build a rich sample tab + a separate quad tab
    audits = [
        _make_audit("a1", tab_name="Shop1", verdict="very_low", age_hours=2.0, stash_x=0, stash_y=0, grid_w=2, grid_h=2, name="Goldrim"),
        _make_audit("a2", tab_name="Shop1", verdict="low", age_hours=5.0, stash_x=3, stash_y=1, grid_w=1, grid_h=1, name="Doom Loop"),
        _make_audit("a3", tab_name="Shop1", verdict="fair", age_hours=8.0, stash_x=5, stash_y=2, grid_w=2, grid_h=3, name="Vaal Plate"),
        _make_audit("a4", tab_name="Shop1", verdict="fair", age_hours=10.0, stash_x=8, stash_y=0, grid_w=1, grid_h=2, name="Iron Flask"),
        _make_audit("a5", tab_name="Shop1", verdict="high", age_hours=18.0, stash_x=1, stash_y=5, grid_w=2, grid_h=1, name="Rift Belt"),
        _make_audit("a6", tab_name="Shop1", verdict="stale", age_hours=50.0, stale=True, stash_x=4, stash_y=6, grid_w=2, grid_h=2, name="Old Helm"),
        _make_audit("a7", tab_name="Shop1", verdict="stale", age_hours=84.0, stale=True, stash_x=7, stash_y=7, grid_w=2, grid_h=3, name="Dead Bow"),
        _make_audit("a8", tab_name="Shop1", verdict="pending", age_hours=3.0, stash_x=10, stash_y=10, grid_w=1, grid_h=1, name="New Ring"),
        _make_audit("q1", tab_name="QuadTab", verdict="fair", age_hours=4.0, stash_x=16, stash_y=14, grid_w=2, grid_h=2, name="Quad Chest"),
    ]

    ovl.set_tab_audits(audits)
    ovl.set_context_allowed(True)
    ovl.set_heatmap_enabled(False)
    app.processEvents()
    assert not ovl.isVisible()

    # Heatmap visible even WITHOUT selected row (_audit is None)
    ovl.set_heatmap_enabled(True)
    ovl.set_active_tab_name("ALL")
    app.processEvents()
    assert ovl.heatmap_enabled is True
    assert ovl.resolved_active_tab_name() == "Shop1"
    assert len(ovl.active_tab_audits()) == 8
    assert ovl.effective_grid_size() == 12
    assert ovl.isVisible()

    # Context disallowed hides heatmap
    ovl.set_context_allowed(False)
    app.processEvents()
    assert not ovl.isVisible()
    ovl.set_context_allowed(True)
    app.processEvents()
    assert ovl.isVisible()

    # ALL uses selected item's tab name if present
    ovl.set_target_audit(audits[-1])  # QuadTab item
    app.processEvents()
    assert ovl.resolved_active_tab_name() == "QuadTab"
    assert len(ovl.active_tab_audits()) == 1
    assert ovl.effective_grid_size() == 24

    # Quad auto-switch works WITHOUT _audit selected when explicit tab has coords > 12
    ovl.set_target_audit(None)
    ovl.set_active_tab_name("QuadTab")
    app.processEvents()
    assert ovl.effective_grid_size() == 24
    assert ovl.isVisible()

    # Empty tab hides overlay
    ovl.set_active_tab_name("EmptyTab")
    app.processEvents()
    assert not ovl.isVisible()

    # Switch back to Shop1 + highlight a3 on TOP and save visual preview
    ovl.set_active_tab_name("Shop1")
    ovl.set_target_audit(audits[0])  # Goldrim (underpriced) selected in pulsing gold on top
    app.processEvents()
    assert ovl.isVisible()
    assert ovl.effective_grid_size() == 12

    if ARTIFACT_DIR.exists():
        ovl.grab().save(str(ARTIFACT_DIR / "stash_heatmap_preview.png"))

    # Disable heatmap: single-cell highlight remains visible (v1.15.0 compatibility)
    ovl.set_heatmap_enabled(False)
    app.processEvents()
    assert ovl.isVisible()

    ovl.set_target_audit(None)
    app.processEvents()
    assert not ovl.isVisible()

    ovl.close()
