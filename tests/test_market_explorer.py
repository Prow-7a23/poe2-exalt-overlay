"""Unit and UI tests for Market Explorer smart search, 7-day price chart, and live Trade2 listings."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient, _query_tokens, _score_quote_match, _norm_key
from poe2_exalt_overlay.i18n import get_language, set_language
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ParsedItem,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.ui.sparkline import PriceHistoryChartWidget, reconstruct_price_history


def test_smart_market_matching_handles_full_prefixed_item_names() -> None:
    painters = EconomyQuote(
        name="Painter's Servant",
        base_type="Torn Gloves",
        category="UniqueArmours",
        exalted_value=145.0,
        divine_value=0.49,
        chaos_value=13.4,
        change_7d=18.5,
        sparkline=[0.0, -5.0, 2.0, 7.5, 11.0, 15.2, 18.5],
        listing_count=42,
    )
    divine = EconomyQuote(
        name="Divine Orb",
        base_type="Divine Orb",
        category="Currency",
        exalted_value=298.6,
        divine_value=1.0,
        chaos_value=27.6,
    )
    torn_other = EconomyQuote(
        name="Plaguefinger",
        base_type="Torn Gloves",
        category="UniqueArmours",
        exalted_value=22.0,
        divine_value=0.07,
        chaos_value=2.0,
    )

    # Full game name with league/runemastered prefix still matches Painter's Servant!
    q = _norm_key("Painter's Servant Runemastered Torn Gloves")
    toks = _query_tokens(q)
    assert _score_quote_match(q, toks, painters) is not None
    assert _score_quote_match(q, toks, divine) is None
    assert _score_quote_match(q, toks, torn_other) is None

    # Exact match beats embedded match
    q_exact = _norm_key("Painter's Servant")
    s_exact = _score_quote_match(q_exact, _query_tokens(q_exact), painters)
    s_embed = _score_quote_match(q, toks, painters)
    assert s_exact is not None and s_embed is not None
    assert s_exact[0] < s_embed[0]

    # Reordered tokens match cleanly
    q_rev = _norm_key("Torn Gloves Painter's")
    assert _score_quote_match(q_rev, _query_tokens(q_rev), painters) is not None

    # EconomyClient.search_market uses smart scoring
    econ = EconomyClient()
    try:
        resolved = econ.resolve_league("Standard")
        econ._loaded_categories[resolved] = {"Currency", "UniqueArmours"}
        econ._league_quotes[resolved] = [divine, torn_other, painters]
        hits = econ.search_market(resolved, "Painter's Servant Runemastered Torn Gloves", "ALL")
        assert len(hits) == 1
        assert hits[0].name == "Painter's Servant"
    finally:
        econ.close()


def test_build_market_trade_query_for_unique_base_currency_and_raw_term(tmp_path: Path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)

    # Embedded unique + base extracted from noisy full name
    assert matcher.find_unique_in_text("Painter's Servant Runemastered Torn Gloves") == "Painter's Servant"
    assert matcher.extract_unique_and_base("Painter's Servant Runemastered Torn Gloves") == (
        "Painter's Servant",
        "Runemastered Torn Gloves",
    )

    q_raw_unique = matcher.build_market_trade_query("Painter's Servant Runemastered Torn Gloves")
    assert q_raw_unique["query"]["name"] == "Painter's Servant"
    assert q_raw_unique["query"]["type"] == "Runemastered Torn Gloves"
    assert q_raw_unique["query"]["filters"]["type_filters"]["filters"]["rarity"] == {"option": "unique"}
    assert q_raw_unique["query"]["status"] == {"option": "available"}
    assert q_raw_unique["sort"] == {"price": "asc"}

    # With EconomyQuote (Unique variant + instant_only) preserves exact base_type
    uq_rm = EconomyQuote(
        name="Painter's Servant",
        base_type="Runemastered Torn Gloves",
        category="UniqueArmours",
        exalted_value=54.1,
        divine_value=0.18,
        chaos_value=5.0,
    )
    q_quote = matcher.build_market_trade_query("", uq_rm, instant_only=True)
    assert q_quote["query"]["name"] == "Painter's Servant"
    assert q_quote["query"]["type"] == "Runemastered Torn Gloves"
    assert q_quote["query"]["status"] == {"option": "securable"}

    # Plain base variant stays isolated from Runemastered
    uq_plain = EconomyQuote(
        name="Painter's Servant",
        base_type="Torn Gloves",
        category="UniqueArmours",
        exalted_value=2.0,
        divine_value=0.007,
        chaos_value=0.2,
    )
    q_plain = matcher.build_market_trade_query("", uq_plain)
    assert q_plain["query"]["name"] == "Painter's Servant"
    assert q_plain["query"]["type"] == "Torn Gloves"

    # Non-unique currency quote
    cq = EconomyQuote(name="Divine Orb", base_type="Divine Orb", category="Currency", exalted_value=298.6, divine_value=1.0, chaos_value=27.6)
    q_curr = matcher.build_market_trade_query("Divine Orb", cq)
    assert q_curr["query"]["type"] == "Divine Orb"
    assert "name" not in q_curr["query"]

    # Arbitrary rare/custom term
    q_term = matcher.build_market_trade_query("Some Unknown Custom Gear")
    assert q_term["query"]["term"] == "Some Unknown Custom Gear"


def test_reconstruct_price_history_pct_and_direct_series() -> None:
    # poe.ninja % change curve: day 0 = 0%, day 6 = +25%, current = 50 Ex -> day 0 = 40 Ex
    up = reconstruct_price_history([0.0, -10.0, 5.0, 25.0], current_exalted=50.0, change_7d=25.0)
    assert len(up) == 4
    assert abs(up[0] - 40.0) < 0.01
    assert abs(up[-1] - 50.0) < 0.01

    # Negative curve: day 0 = 0%, day 6 = -40%, current = 30 Ex -> day 0 = 50 Ex
    down = reconstruct_price_history([0.0, -20.0, -40.0], current_exalted=30.0, change_7d=-40.0)
    assert abs(down[0] - 50.0) < 0.01
    assert abs(down[-1] - 30.0) < 0.01

    # Too short -> empty
    assert reconstruct_price_history([1.0], current_exalted=10.0) == []


def test_market_explorer_chart_and_live_listings_ui_preview() -> None:
    from PySide6.QtWidgets import QApplication
    from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    app = QApplication.instance() or QApplication([])
    prev_lang = get_language()
    try:
        set_language("tr")
        cfg = AppConfig()
        win = DashboardWindow(cfg)
        win.setStyleSheet(DARK_QSS)
        win.resize(1160, 740)

        rates = CurrencyRates(
            league="Conquerors of Wraeclast",
            exalted_per_divine=298.6,
            exalted_per_chaos=10.8,
            currency_to_exalted={"exalted": 1.0, "divine": 298.6, "chaos": 10.8},
        )
        win.set_rates_header(rates)

        painters = EconomyQuote(
            name="Painter's Servant",
            base_type="Torn Gloves",
            category="UniqueArmours",
            exalted_value=145.0,
            divine_value=0.49,
            chaos_value=13.4,
            change_7d=18.5,
            sparkline=[0.0, -6.2, 1.5, 5.8, 12.4, 15.1, 18.5],
            listing_count=42,
        )
        widowhail = EconomyQuote(
            name="Widowhail",
            base_type="Crude Bow",
            category="UniqueWeapons",
            exalted_value=84.0,
            divine_value=0.28,
            chaos_value=7.8,
            change_7d=-12.4,
            sparkline=[0.0, -2.5, -5.0, -4.1, -8.3, -10.5, -12.4],
            listing_count=118,
        )
        win.market_search.setText("Painter's Servant")
        win.set_market_rows([painters, widowhail])

        assert win.market_detail_title.text() == "Painter's Servant (Torn Gloves)"
        assert win.market_detail_chg_pill.text() == "+18.5%"
        assert len(win.market_history_chart._values) == 7

        listings = [
            TradeListing(
                listing_id="m1",
                seller="ExileTrader",
                indexed="2026-12-22T19:20:00Z",
                age_text="3dk",
                original_amount=120,
                original_currency="exalted",
                exalted_value=120.0,
                divine_value=0.40,
                sale_type="securable",
                item_name="Painter's Servant Torn Gloves",
                item_level=65,
                hideout_token="ht_m1",
                seller_url="https://pathofexile2.com/trade/search/poe2/Standard/abc",
                parsed_item=ParsedItem(
                    raw_text="",
                    item_class="Gloves",
                    rarity="Unique",
                    name="Painter's Servant",
                    base_type="Torn Gloves",
                    item_level=65,
                    rune_sockets=2,
                ),
            ),
            TradeListing(
                listing_id="m2",
                seller="VaalMaster",
                indexed="2026-12-22T19:10:00Z",
                age_text="13dk",
                original_amount=0.5,
                original_currency="divine",
                exalted_value=149.3,
                divine_value=0.5,
                sale_type="whisper",
                item_name="Painter's Servant Torn Gloves",
                item_level=72,
                corrupted=True,
                seller_url="https://pathofexile2.com/trade/search/poe2/Standard/abc",
                parsed_item=ParsedItem(
                    raw_text="",
                    item_class="Gloves",
                    rarity="Unique",
                    name="Painter's Servant",
                    base_type="Torn Gloves",
                    item_level=72,
                    corrupted=True,
                ),
            ),
        ]
        res = TradeSearchResult(
            query_id="Q_PAINTER",
            total=42,
            trade_url="https://pathofexile2.com/trade/search/poe2/Standard/Q_PAINTER",
            listings=listings,
            min_exalted=120.0,
            median_exalted=145.0,
            max_exalted=220.0,
        )
        win.set_market_live_result(res, matched_quote=painters, query_text="Painter's Servant")
        assert win.market_live_table.rowCount() == 2
        assert win.market_live_open_btn.isEnabled()

        # Signal wiring check
        ho_hits: list[TradeListing] = []
        watch_hits: list[tuple] = []
        win.market_hideout_requested.connect(ho_hits.append)
        win.market_live_watch_requested.connect(lambda q, obj, inst: watch_hits.append((q, obj, inst)))
        win._on_market_hideout_clicked(listings[0])
        win._on_market_live_watch_clicked()
        assert len(ho_hits) == 1 and ho_hits[0].listing_id == "m1"
        assert len(watch_hits) == 1

        # Re-render live table with fewer rows cleans up cellWidgets cleanly
        res2 = TradeSearchResult(
            query_id="Q_PAINTER2",
            total=1,
            trade_url="https://pathofexile2.com/trade/search/poe2/Standard/Q_PAINTER2",
            listings=listings[:1],
            min_exalted=120.0,
            median_exalted=120.0,
            max_exalted=120.0,
        )
        win.set_market_live_result(res2, matched_quote=painters, query_text="Painter's Servant")
        assert win.market_live_table.rowCount() == 1
        assert win.minimumSizeHint().height() <= 660

        # Render full 2-row preview for visual inspection
        win.set_market_live_result(res, matched_quote=painters, query_text="Painter's Servant")
        win.tabs.setCurrentIndex(0)
        win.show()
        app.processEvents()
        # Simulate hovering over day 4 on the chart so preview shows crosshair tooltip!
        if win.market_history_chart._plot_pts:
            win.market_history_chart._hover_idx = 4
            win.market_history_chart.update()
            app.processEvents()

        out = Path(
            "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
            "ca523889-718d-48fe-929e-f06a9b1f1e25/market_explorer_preview.png"
        )
        win.grab().save(str(out))
        assert out.is_file()

        win.close()
        win.deleteLater()
    finally:
        set_language(prev_lang)
