"""Tests for Dükkanım -> In-Game Merchant/Stash Highlight Overlay (v1.15.0)."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.item_parser import parse_trade_api_item
from poe2_exalt_overlay.models import ParsedItem, ShopItemAudit, ShopScanResult
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.stash_highlight_overlay import StashHighlightOverlay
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


def test_parse_trade_api_item_grid_dimensions() -> None:
    belt = parse_trade_api_item({"name": "Rift Thread", "typeLine": "Mail Belt", "frameType": 2, "w": 2, "h": 1})
    assert (belt.grid_w, belt.grid_h) == (2, 1)

    armour = parse_trade_api_item({"name": "Colosseum Plate", "typeLine": "Colosseum Plate", "frameType": 2, "w": 2, "h": 3})
    assert (armour.grid_w, armour.grid_h) == (2, 3)

    fallback = parse_trade_api_item({"name": "Ring", "typeLine": "Gold Ring", "frameType": 2})
    assert (fallback.grid_w, fallback.grid_h) == (1, 1)

    clamped = parse_trade_api_item({"name": "Huge", "typeLine": "Item", "frameType": 2, "w": 9, "h": 0})
    assert (clamped.grid_w, clamped.grid_h) == (4, 1)


def test_config_stash_highlight_roundtrip_and_validation(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(
        stash_highlight_enabled=False,
        stash_highlight_grid=24,
        stash_highlight_rect=[12, 140, 620, 620],
    )
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.stash_highlight_enabled is False
    assert loaded.stash_highlight_grid == 24
    assert loaded.stash_highlight_rect == [12, 140, 620, 620]

    # Invalid rect & grid coerced safely
    cfg_path.write_text(
        '{"stash_highlight_enabled":"false","stash_highlight_grid":17,"stash_highlight_rect":[0,0,50,50]}',
        encoding="utf-8",
    )
    bad = AppConfig.load(cfg_path)
    assert bad.stash_highlight_enabled is False
    assert bad.stash_highlight_grid == 12
    assert bad.stash_highlight_rect is None


def test_stash_highlight_overlay_math_calibration_and_previews() -> None:
    app = _get_app()
    set_language("tr")

    ovl = StashHighlightOverlay()
    ovl.set_grid_config([100, 100, 480, 480], grid_size=12)
    ovl.set_enabled(True)
    ovl.set_context_allowed(True)

    belt = ShopItemAudit(
        listing_id="belt-1",
        tab_name="thx",
        item=ParsedItem(raw_text="", item_class="Belts", rarity="Rare", name="Rift Thread", base_type="Mail Belt", grid_w=2, grid_h=1),
        listed_amount=1.0,
        listed_currency="exalted",
        listed_exalted=1.0,
        stash_x=0,
        stash_y=6,
    )
    ovl.set_target_audit(belt)
    app.processEvents()
    assert ovl.isVisible()

    # Exact screen coordinates on 480x480 12x12 grid -> cell is 40x40
    screen_rect = ovl.compute_item_cell_rect(local=False)
    assert screen_rect is not None
    assert (round(screen_rect.x()), round(screen_rect.y()), round(screen_rect.width()), round(screen_rect.height())) == (100, 340, 80, 40)

    if ARTIFACT_DIR.exists():
        ovl.grab().save(str(ARTIFACT_DIR / "stash_highlight_preview.png"))

    # Quad-tab coordinate auto-switches effective grid to 24
    quad_item = ShopItemAudit(
        listing_id="quad-1",
        tab_name="Q1",
        item=ParsedItem(raw_text="", item_class="Rings", rarity="Rare", name="Doom Loop", base_type="Iron Ring", grid_w=1, grid_h=1),
        listed_amount=2.0,
        listed_currency="exalted",
        listed_exalted=2.0,
        stash_x=15,
        stash_y=12,
    )
    ovl.set_target_audit(quad_item)
    assert ovl.effective_grid_size() == 24
    qr = ovl.compute_item_cell_rect(local=False)
    assert qr is not None
    assert (round(qr.x()), round(qr.y()), round(qr.width()), round(qr.height())) == (400, 340, 20, 20)

    # Missing coordinates hide overlay
    no_coord = ShopItemAudit(
        listing_id="nc-1",
        tab_name="thx",
        item=ParsedItem(raw_text="", item_class="Rings", rarity="Rare", name="Lost", base_type="Gold Ring"),
        listed_amount=1.0,
        listed_currency="exalted",
        listed_exalted=1.0,
        stash_x=None,
        stash_y=None,
    )
    ovl.set_target_audit(no_coord)
    app.processEvents()
    assert not ovl.isVisible()

    # Calibration mode saves rect and grid size
    saved_events: list[tuple[list[int], int]] = []
    ovl.calibration_saved.connect(lambda r, g: saved_events.append((r, g)))
    ovl.start_calibration()
    app.processEvents()
    assert ovl.is_calibrating and ovl.isVisible()
    ovl.setGeometry(QRect(40, 60, 420, 420))
    ovl._set_cal_grid_size(24)
    app.processEvents()
    if ARTIFACT_DIR.exists():
        ovl.grab().save(str(ARTIFACT_DIR / "stash_calibration_preview.png"))
    ovl._save_calibration()
    assert not ovl.is_calibrating
    assert saved_events == [([40, 60, 420, 420], 24)]
    assert ovl.grid_size == 24

    ovl.close()


def test_dashboard_shop_selection_emits_highlight_and_retranslates() -> None:
    app = _get_app()
    set_language("tr")
    cfg = AppConfig(stash_highlight_enabled=True)
    dash = DashboardWindow(cfg)

    emitted_audits: list[ShopItemAudit | None] = []
    emitted_ctx: list[bool] = []
    dash.shop_highlight_audit_changed.connect(emitted_audits.append)
    dash.shop_highlight_context_changed.connect(emitted_ctx.append)

    belt = ShopItemAudit(
        listing_id="belt-1",
        tab_name="thx",
        item=ParsedItem(raw_text="", item_class="Belts", rarity="Rare", name="Rift Thread", base_type="Mail Belt", grid_w=2, grid_h=1),
        listed_amount=1.0,
        listed_currency="exalted",
        listed_exalted=1.0,
        stash_x=2,
        stash_y=0,
    )
    scan = ShopScanResult(account_name="akinba#0985", league="Conquerors of Wraeclast", items=[belt], tabs=["thx"])
    dash.open_shop_tab()
    dash.show()
    dash.set_shop_result(scan)
    app.processEvents()
    assert emitted_ctx[-1] is True

    dash.shop_table.selectRow(0)
    dash.shop_table.setCurrentCell(0, 0)
    app.processEvents()
    assert emitted_audits and emitted_audits[-1] is not None
    assert emitted_audits[-1].listing_id == "belt-1"

    # Switching away from Shop sub-view disables highlight context
    dash.open_market_tab()
    app.processEvents()
    assert emitted_ctx[-1] is False

    # Language switch updates button texts
    for lang, expected in (("en", "Highlight"), ("zh", "游戏内高亮"), ("tr", "Oyunda Göster")):
        set_language(lang)
        dash.retranslate_ui()
        assert dash.shop_highlight_btn.text() == expected

    set_language("tr")
    dash.close()
