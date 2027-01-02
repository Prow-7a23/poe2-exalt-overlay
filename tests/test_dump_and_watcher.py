"""Tests for Faz 3 Quad dump-tab triage, LiveSearchWatcher, triage overlay, and WatcherTabWidget."""

from __future__ import annotations

import ast
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QPushButton

from poe2_exalt_overlay.dump_triage import (
    TriageResult,
    summarize_triage,
    triage_items,
    triage_map_by_id,
)
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.live_watcher import (
    MIN_POLL_INTERVAL_S,
    LiveSearchWatcher,
    WatchHit,
    WatchRule,
    clamp_poll_interval,
)
from poe2_exalt_overlay.models import (
    ItemMod,
    ModOrigin,
    ParsedItem,
    ShopItemAudit,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.ui.stash_highlight_overlay import (
    StashHighlightOverlay,
    triage_cell_style,
)
from poe2_exalt_overlay.ui.tabs.watcher_tab import WatcherTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

REPO_ROOT = Path(__file__).resolve().parent.parent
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
    tab_name: str = "DumpQuad",
    listed_exalted: float = 1.0,
    market_exalted: float | None = None,
    rarity: str = "Rare",
    item_level: int = 70,
    stash_x: int | None = 0,
    stash_y: int | None = 0,
    grid_w: int = 1,
    grid_h: int = 1,
    mods: list[ItemMod] | None = None,
    unrevealed_desecrated: bool = False,
    name: str = "Test Item",
) -> ShopItemAudit:
    item = ParsedItem(
        raw_text="",
        item_class="Rings",
        rarity=rarity,
        name=name,
        base_type="Gold Ring",
        item_level=item_level,
        mods=mods or [],
        unrevealed_desecrated=unrevealed_desecrated,
        grid_w=grid_w,
        grid_h=grid_h,
    )
    return ShopItemAudit(
        listing_id=listing_id,
        tab_name=tab_name,
        item=item,
        listed_amount=listed_exalted,
        listed_currency="exalted",
        listed_exalted=listed_exalted,
        market_exalted=market_exalted,
        stash_x=stash_x,
        stash_y=stash_y,
    )


def _make_listing(listing_id: str, *, name: str = "Solar Ring", ex: float = 12.0, seller: str = "Exile#1") -> TradeListing:
    return TradeListing(
        listing_id=listing_id,
        seller=seller,
        indexed="2026-12-19T12:00:00Z",
        age_text="1m",
        original_amount=ex,
        original_currency="exalted",
        exalted_value=ex,
        divine_value=ex / 300.0,
        item_name=name,
        seller_url=f"https://www.pathofexile.com/trade2/search/poe2/Standard/{listing_id}",
        hideout_token=f"tok-{listing_id}",
    )


def test_pure_modules_zero_qt_imports() -> None:
    for rel in ("poe2_exalt_overlay/dump_triage.py", "poe2_exalt_overlay/live_watcher.py"):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "PySide" not in alias.name and "Qt" not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "PySide" not in mod and "Qt" not in mod


def test_triage_items_gold_blue_dim_and_summary() -> None:
    audits = [
        # Gold: fractured
        _make_audit(
            "g_frac",
            listed_exalted=2.0,
            mods=[ItemMod("", "+120 to maximum Life", origin=ModOrigin.FRACTURED)],
        ),
        # Gold: unrevealed desecrated
        _make_audit("g_des", listed_exalted=2.0, unrevealed_desecrated=True),
        # Gold: high-roll Unique
        _make_audit(
            "g_uniq",
            rarity="Unique",
            listed_exalted=5.0,
            mods=[ItemMod("", "+39% to All Elemental Resistances", values=[39.0], roll_min=30.0, roll_max=40.0)],
        ),
        # Gold: market_exalted >= 50
        _make_audit("g_mkt", listed_exalted=5.0, market_exalted=80.0),
        # Gold: >= 2 T1 mods
        _make_audit(
            "g_t1",
            listed_exalted=3.0,
            mods=[
                ItemMod("", "+115 to maximum Life", origin=ModOrigin.EXPLICIT, tier=1),
                ItemMod("", "+44% to Fire Resistance", origin=ModOrigin.EXPLICIT, tier=1),
            ],
        ),
        # Gold: high ilvl >= 80 + key mod
        _make_audit(
            "g_ilvl",
            listed_exalted=1.0,
            item_level=82,
            mods=[ItemMod("", "30% increased Movement Speed", origin=ModOrigin.EXPLICIT, tier=2)],
        ),
        # Blue: market_exalted >= 10
        _make_audit("b_mkt", listed_exalted=2.0, market_exalted=22.0),
        # Blue: single T1 mod
        _make_audit(
            "b_t1",
            listed_exalted=1.0,
            item_level=72,
            mods=[ItemMod("", "+100 to maximum Life", origin=ModOrigin.EXPLICIT, tier=1)],
        ),
        # Dim: overpriced trash when market price is low
        _make_audit("d_over", listed_exalted=120.0, market_exalted=2.0, item_level=68),
        # Dim: low ilvl junk + low roll unique
        _make_audit(
            "d_uniq",
            rarity="Unique",
            listed_exalted=1.0,
            market_exalted=1.5,
            mods=[ItemMod("", "+31% to All Elemental Resistances", values=[31.0], roll_min=30.0, roll_max=40.0)],
        ),
    ]

    results = triage_items(audits, gold_min_ex=50.0, blue_min_ex=10.0)
    assert all(isinstance(r, TriageResult) for r in results)
    by_id = {r.listing_id: r for r in results}

    for gid in ("g_frac", "g_des", "g_uniq", "g_mkt", "g_t1", "g_ilvl"):
        assert by_id[gid].tier == "gold", f"{gid} expected gold, got {by_id[gid]}"
    for bid in ("b_mkt", "b_t1"):
        assert by_id[bid].tier == "blue", f"{bid} expected blue, got {by_id[bid]}"
    for did in ("d_over", "d_uniq"):
        assert by_id[did].tier == "dim", f"{did} expected dim, got {by_id[did]}"

    summary = summarize_triage(results)
    assert summary == {"gold": 6, "blue": 2, "dim": 2, "total": 10}
    tmap = triage_map_by_id(results)
    assert tmap["g_frac"] == "gold"
    assert tmap["b_mkt"] == "blue"
    assert tmap["d_over"] == "dim"


def test_live_watcher_clamp_dedup_pause_and_persistence(tmp_path: Path) -> None:
    assert MIN_POLL_INTERVAL_S == 45
    assert clamp_poll_interval(10) == 45
    assert clamp_poll_interval(999) == 300

    store_path = tmp_path / "watcher.json"
    watcher = LiveSearchWatcher(store_path)

    r1 = WatchRule(
        rule_id="r1",
        name="Cheap Ring",
        league="Standard",
        query_payload={"query": {}},
        max_price_ex=20.0,
        interval_s=10,  # must clamp to 45
    )
    assert r1.interval_s == 45
    watcher.add_rule(r1)
    assert len(watcher.due_rules(1000.0)) == 1

    # First poll: 1 hit within budget, 1 skipped over max_price_ex
    res1 = TradeSearchResult(
        query_id="q1",
        total=2,
        trade_url="",
        listings=[
            _make_listing("L1", name="Good Ring", ex=15.0),
            _make_listing("L2", name="Expensive Ring", ex=50.0),
        ],
    )
    hits1 = watcher.record_poll_result("r1", res1, now=1000.0)
    assert len(hits1) == 1
    assert isinstance(hits1[0], WatchHit)
    assert hits1[0].listing.listing_id == "L1"
    assert watcher.get_rule("r1").hit_count == 1  # type: ignore[union-attr]
    assert watcher.get_rule("r1").status == "ok"  # type: ignore[union-attr]

    # Not due before 45s
    assert watcher.due_rules(1040.0) == []
    assert len(watcher.due_rules(1045.0)) == 1

    # Duplicate poll returns 0 hits
    hits_dup = watcher.record_poll_result("r1", res1, now=1050.0)
    assert hits_dup == []
    assert watcher.get_rule("r1").hit_count == 1  # type: ignore[union-attr]

    # HTTP 429 pauses the rule
    hits_429 = watcher.record_poll_result(
        "r1",
        TradeSearchResult(query_id="", total=0, trade_url="", error="Trade2 HTTP 429: Too Many Requests"),
        now=1100.0,
    )
    assert hits_429 == []
    rule1 = watcher.get_rule("r1")
    assert rule1 is not None and rule1.enabled is False and rule1.status == "paused_429"
    assert watcher.due_rules(2000.0) == []

    # Re-enable and hit HTTP 403 -> pauses cleanly
    assert watcher.set_rule_enabled("r1", True) is True
    watcher.record_poll_result(
        "r1",
        TradeSearchResult(query_id="", total=0, trade_url="", error="HTTP 403 Forbidden (Cloudflare)"),
        now=1200.0,
    )
    assert rule1.enabled is False and rule1.status == "paused_403"

    # Atomic save/load roundtrip
    watcher.set_rule_enabled("r1", True)
    saved_path = watcher.save()
    assert saved_path == store_path and store_path.exists()

    reloaded = LiveSearchWatcher(store_path)
    reloaded.load()
    rr = reloaded.get_rule("r1")
    assert rr is not None
    assert rr.name == "Cheap Ring"
    assert rr.interval_s == 45
    assert "L1" in rr.last_seen_ids
    assert rr.hit_count == 1

    assert reloaded.remove_rule("r1") is True
    assert reloaded.get_rule("r1") is None

    # Corrupt file is safely ignored
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    safe = LiveSearchWatcher(corrupt)
    safe.load()
    assert safe.rules == []


def test_stash_highlight_overlay_triage_mode() -> None:
    app = _get_app()
    set_language("en")

    _, b_gold, m_gold = triage_cell_style("gold")
    assert b_gold.name().upper() == QColor("#F3CA63").name().upper()
    assert m_gold == "★"

    _, b_blue, m_blue = triage_cell_style("blue")
    assert b_blue.name().upper() == QColor("#60A5FA").name().upper()
    assert m_blue == "●"

    _, b_dim, m_dim = triage_cell_style("dim")
    assert b_dim.name().upper() == QColor("#475569").name().upper()
    assert m_dim == "·"

    ovl = StashHighlightOverlay()
    ovl.set_grid_config([100, 100, 480, 480], grid_size=12)
    assert ovl.triage_enabled is False

    audits = [
        _make_audit("t1", tab_name="Dump", stash_x=2, stash_y=3, grid_w=2, grid_h=2),
        _make_audit("t2", tab_name="Dump", stash_x=15, stash_y=12, grid_w=1, grid_h=2),
        _make_audit("t3", tab_name="Dump", stash_x=20, stash_y=18, grid_w=1, grid_h=1),
    ]
    ovl.set_tab_audits(audits)
    ovl.set_active_tab_name("Dump")
    ovl.set_triage_map({"t1": "gold", "t2": "blue", "t3": "dim"})
    ovl.set_context_allowed(True)
    app.processEvents()
    assert not ovl.isVisible()

    # Triage visible without selected _audit and auto-switches to 24x24 for Quad coords
    ovl.set_triage_enabled(True)
    app.processEvents()
    assert ovl.triage_enabled is True
    assert ovl.effective_grid_size() == 24
    assert ovl.isVisible()

    # Force a paint pass offscreen
    pm = ovl.grab()
    assert not pm.isNull()

    # Disabling triage hides when no single highlight / heatmap
    ovl.set_triage_enabled(False)
    app.processEvents()
    assert not ovl.isVisible()
    ovl.close()


def test_watcher_tab_widget_signals_retranslate_and_preview() -> None:
    app = _get_app()
    set_language("tr")

    tab = WatcherTabWidget()
    tab.resize(960, 560)
    tab.set_league("Rise of the Abyssal")

    rules = [
        WatchRule(
            rule_id="r1",
            name="Spirit Amulet (<25 Ex)",
            league="Rise of the Abyssal",
            max_price_ex=25.0,
            interval_s=60,
            enabled=True,
            hit_count=2,
            status="ok",
        ),
        WatchRule(
            rule_id="r2",
            name="Dual-Res Boots (Paused)",
            league="Rise of the Abyssal",
            max_price_ex=15.0,
            interval_s=90,
            enabled=False,
            hit_count=0,
            status="paused_429",
        ),
    ]
    hits = [
        WatchHit(
            rule_id="r1",
            rule_name="Spirit Amulet (<25 Ex)",
            listing=_make_listing("H1", name="Astral Spirit Amulet", ex=18.5, seller="TraderOne#1234"),
            found_at=1000.0,
        ),
        WatchHit(
            rule_id="r1",
            rule_name="Spirit Amulet (<25 Ex)",
            listing=_make_listing("H2", name="Luminous Gold Amulet", ex=24.0, seller="ExileShop#999"),
            found_at=1060.0,
        ),
    ]

    tab.set_rules(rules)
    tab.set_hits(hits)
    tab.set_running(True)
    app.processEvents()

    assert tab.rules_table.rowCount() == 2
    assert tab.hits_table.rowCount() == 2

    # Save offscreen preview in Turkish
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    tab.show()
    app.processEvents()
    preview_path = ARTIFACT_DIR / "watcher_tab_preview.png"
    assert tab.grab().save(str(preview_path))
    assert preview_path.exists() and preview_path.stat().st_size > 1000

    # Retranslate across all 3 languages
    for lang in ("en", "zh", "tr"):
        set_language(lang)
        tab.retranslate_ui()
        app.processEvents()
        assert tab.hdr_lbl.text() != ""

    # Signal checks
    running_events: list[bool] = []
    interval_events: list[int] = []
    rule_events: list[str] = []
    url_events: list[str] = []
    ho_events: list[object] = []

    tab.toggle_running_requested.connect(running_events.append)
    tab.interval_changed.connect(interval_events.append)
    tab.rules_changed.connect(lambda: rule_events.append("changed"))
    tab.open_trade_url_requested.connect(url_events.append)
    tab.hideout_requested.connect(ho_events.append)

    tab.toggle_btn.click()
    assert running_events == [False]

    tab.interval_spin.setValue(75)
    assert interval_events == [75]

    tab.add_sample_btn.click()
    assert len(rule_events) == 1
    assert tab.rules_table.rowCount() == 3

    # Explicit click on hit Trade ↗, ⚡ Live Search, and Hideout buttons
    act_cell = tab.hits_table.cellWidget(0, 4)
    assert act_cell is not None
    buttons = act_cell.findChildren(QPushButton)
    assert len(buttons) == 3
    buttons[0].click()
    buttons[1].click()
    buttons[2].click()
    assert len(url_events) == 2 and "H1" in url_events[0]
    assert "pathofexile2.com" in url_events[1]
    assert len(ho_events) == 1

    # Clear hits
    tab.clear_hits_btn.click()
    assert tab.hits_table.rowCount() == 0

    tab.close()
