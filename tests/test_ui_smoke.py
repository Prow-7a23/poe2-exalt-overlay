"""PySide6 UI smoke ve görsel önizleme testleri (offscreen)."""

import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    PriceCheckContext,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.samples import SAMPLE_ADEPT_RUNE, SAMPLE_RARE_BOW
from poe2_exalt_overlay.stat_matcher import StatMatcher, build_trade_site_url
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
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
    app.setStyleSheet(DARK_QSS)
    return app


def test_ui_render_and_capture_previews(tmp_path: Path) -> None:
    app = _get_app()
    matcher = StatMatcher(cache_dir=tmp_path)
    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=195.8,
        exalted_per_chaos=6.35,
        currency_to_exalted={"exalted": 1.0, "divine": 195.8, "chaos": 6.35},
    )

    # 1. Rare Bow Overlay + mock canlı ilanlar
    bow = parse_item_text(SAMPLE_RARE_BOW)
    rows = matcher.build_filter_rows(bow, min_roll_ratio=0.85)
    payload = matcher.build_trade_query(bow, rows)
    ctx_rare = PriceCheckContext(
        item=bow,
        league="Conquerors of Wraeclast",
        rates=rates,
        filter_rows=rows,
        trade_url=build_trade_site_url("Conquerors of Wraeclast", payload),
        mode="trade_rare",
    )

    overlay = OverlayWindow()
    overlay.set_context(ctx_rare)
    overlay.set_trade_result(
        TradeSearchResult(
            query_id="TEST123",
            total=18,
            trade_url=ctx_rare.trade_url,
            listings=[
                TradeListing(
                    listing_id="1",
                    seller="ExileMerchantTR",
                    indexed="",
                    age_text="4dk",
                    original_amount=145,
                    original_currency="exalted",
                    exalted_value=145.0,
                    divine_value=0.74,
                    sale_type="securable",
                ),
                TradeListing(
                    listing_id="2",
                    seller="WraeclastBowCraft",
                    indexed="",
                    age_text="18dk",
                    original_amount=1,
                    original_currency="divine",
                    exalted_value=195.8,
                    divine_value=1.0,
                    sale_type="securable",
                ),
                TradeListing(
                    listing_id="3",
                    seller="AtlasRunner",
                    indexed="",
                    age_text="1sa",
                    original_amount=215,
                    original_currency="exalted",
                    exalted_value=215.0,
                    divine_value=1.1,
                    sale_type="whisper",
                ),
            ],
            unique_seller_count=3,
            min_exalted=145.0,
            median_exalted=195.8,
            max_exalted=215.0,
            suggested_exalted=196.0,
        )
    )
    overlay.show()
    app.processEvents()
    app.processEvents()
    assert overlay.title_lbl.text() == "Vortex Song"
    assert overlay.listings_table.rowCount() == 3

    out_dir = ARTIFACT_DIR if ARTIFACT_DIR.exists() else tmp_path
    overlay.grab().save(str(out_dir / "overlay_rare_preview.png"))

    # 2. Adept Rune x5 Overlay
    rune = parse_item_text(SAMPLE_ADEPT_RUNE)
    rune_quote = EconomyQuote(
        name="Adept Rune",
        base_type="Adept Rune",
        category="Runes",
        exalted_value=6.34,
        divine_value=0.0324,
        chaos_value=1.0,
        change_7d=48.2,
        sparkline=[3.9, 4.1, 4.4, 4.8, 5.2, 5.9, 6.34],
    )
    ctx_rune = PriceCheckContext(
        item=rune,
        league="Conquerors of Wraeclast",
        rates=rates,
        economy_quote=rune_quote,
        trade_url="https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast",
        mode="economy",
    )
    overlay.set_context(ctx_rune)
    overlay.show()
    app.processEvents()
    app.processEvents()
    assert "6.34 Exalted" in overlay.hero_value_lbl.text()
    assert "5x Toplam" in overlay.stack_pill.text()
    overlay.grab().save(str(out_dir / "overlay_rune_preview.png"))
    overlay.close()

    # 3. Dashboard Window (canlı poe.ninja veya fallback verilerle)
    cfg = AppConfig()
    dash = DashboardWindow(cfg)
    econ = EconomyClient(cache_dir=tmp_path)
    try:
        try:
            active = econ.resolve_league("auto")
            live_rates = econ.get_rates(active)
            quotes = econ.search_market(active, "", "ALL")[:40]
            leagues = econ.get_leagues()
        except Exception:
            active = "Conquerors of Wraeclast"
            live_rates = rates
            quotes = [rune_quote]
            leagues = [{"id": active, "name": active}]
        if not quotes:
            quotes = [rune_quote]
        dash.set_leagues(leagues, active)
        dash.set_rates_header(live_rates)
        dash.set_market_rows(quotes)
    finally:
        econ.close()

    dash.show()
    app.processEvents()
    assert dash.market_table.rowCount() > 0
    dash.grab().save(str(out_dir / "dashboard_preview.png"))
    dash.close()
