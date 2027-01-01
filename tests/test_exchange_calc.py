"""Tests for exchange_calc pure math and ExchangeTabWidget UI."""

from __future__ import annotations

import ast
import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
import pytest

from poe2_exalt_overlay.exchange_calc import (
    ConversionRoute,
    FlipOpportunity,
    ManualFlipResult,
    best_conversion_route,
    compute_flip_radar,
    compute_manual_ange_flip,
)
from poe2_exalt_overlay.i18n import get_language, set_language
from poe2_exalt_overlay.models import CurrencyRates, EconomyQuote
from poe2_exalt_overlay.ui.tabs.exchange_tab import ExchangeTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25/exchange_tab_preview.png"
)


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


def test_exchange_calc_has_no_qt_imports() -> None:
    src = Path("poe2_exalt_overlay/exchange_calc.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "qt" not in alias.name.lower()
                assert "pyside" not in alias.name.lower()
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").lower()
            assert "qt" not in mod
            assert "pyside" not in mod


def test_conversion_route_direct_tiebreak() -> None:
    rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=300.0,
        exalted_per_chaos=15.0,
        currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 15.0},
    )
    routes = best_conversion_route(2.0, "divine", "chaos", rates)
    assert len(routes) >= 2
    assert isinstance(routes[0], ConversionRoute)
    assert routes[0].hops == 1
    assert routes[0].output_amount == pytest.approx(40.0)
    assert routes[0].effective_rate == pytest.approx(20.0)
    assert routes[1].hops == 2
    assert routes[1].output_amount == pytest.approx(40.0)


def test_conversion_route_two_hop_beats_direct_with_quotes() -> None:
    rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=300.0,
        exalted_per_chaos=12.0,
        currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 12.0},
    )
    quotes = [
        EconomyQuote(
            name="Divine Orb",
            base_type="Divine Orb",
            category="Currency",
            exalted_value=300.0,
            divine_value=1.0,
            chaos_value=20.0,
        )
    ]
    routes = best_conversion_route(1.0, "Div", "Chaos Orb", rates, quotes=quotes)
    assert len(routes) == 2
    # 2-hop: Div -> Ex (300) -> Chaos (300 / 12 = 25) beats direct quote (20)
    best = routes[0]
    assert best.hops == 2
    assert best.output_amount == pytest.approx(25.0)
    assert "Ex" in best.path
    assert best.note.startswith("+")
    assert routes[1].hops == 1
    assert routes[1].output_amount == pytest.approx(20.0)


def test_conversion_route_direct_beats_two_hop_with_quotes() -> None:
    rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=300.0,
        exalted_per_chaos=16.0,
        currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 16.0},
    )
    quotes = [
        EconomyQuote(
            name="Divine Orb",
            base_type="Divine Orb",
            category="Currency",
            exalted_value=300.0,
            divine_value=1.0,
            chaos_value=22.0,
        )
    ]
    routes = best_conversion_route(1.0, "divine", "chaos", rates, quotes=quotes)
    assert routes[0].hops == 1
    assert routes[0].output_amount == pytest.approx(22.0)
    assert routes[1].output_amount == pytest.approx(300.0 / 16.0)


def test_conversion_route_skips_zero_and_missing_rates() -> None:
    empty_rates = CurrencyRates(league="Standard", exalted_per_divine=0.0, exalted_per_chaos=0.0)
    assert best_conversion_route(10.0, "divine", "chaos", empty_rates) == []
    assert best_conversion_route(10.0, "exalted", "divine", empty_rates) == []

    partial_rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=250.0,
        exalted_per_chaos=0.0,
        currency_to_exalted={"exalted": 1.0, "divine": 250.0, "chaos": 0.0},
    )
    routes = best_conversion_route(1.0, "divine", "exalted", partial_rates)
    assert len(routes) == 1
    assert routes[0].hops == 1
    assert routes[0].output_amount == pytest.approx(250.0)

    assert best_conversion_route(0.0, "divine", "exalted", partial_rates) == []
    assert best_conversion_route(-5.0, "divine", "exalted", partial_rates) == []

    same = best_conversion_route(3.0, "ex", "Exalted Orb", partial_rates)
    assert len(same) == 1
    assert same[0].hops == 0
    assert same[0].output_amount == pytest.approx(3.0)


def test_compute_flip_radar_scoring_and_estimated_flag() -> None:
    quotes = [
        EconomyQuote(
            name="Divine Orb",
            base_type="Divine Orb",
            category="Currency",
            exalted_value=300.0,
            divine_value=1.0,
            chaos_value=20.0,
            change_7d=10.0,
            volume_exalted=10000.0,
        ),
        EconomyQuote(
            name="Omen of Whittling",
            base_type="Omen of Whittling",
            category="Omens",
            exalted_value=1500.0,
            divine_value=5.0,
            chaos_value=100.0,
            change_7d=-25.0,
            volume_exalted=5000.0,
        ),
        EconomyQuote(
            name="Flat Orb",
            base_type="Flat Orb",
            category="Currency",
            exalted_value=5.0,
            divine_value=0.02,
            chaos_value=0.3,
            change_7d=0.0,
            volume_exalted=100000.0,
        ),
        EconomyQuote(
            name="Missing Vol",
            base_type="Missing Vol",
            category="Currency",
            exalted_value=50.0,
            divine_value=0.17,
            chaos_value=3.0,
            change_7d=40.0,
            volume_exalted=None,
        ),
        EconomyQuote(
            name="Missing Chg",
            base_type="Missing Chg",
            category="Currency",
            exalted_value=50.0,
            divine_value=0.17,
            chaos_value=3.0,
            change_7d=None,
            volume_exalted=5000.0,
        ),
        EconomyQuote(
            name="Derived Value",
            base_type="Derived Value",
            category="Runes",
            exalted_value=0.0,
            divine_value=0.5,
            chaos_value=10.0,
            change_7d=5.0,
            volume_exalted=100.0,
        ),
    ]
    rates = CurrencyRates(league="Standard", exalted_per_divine=300.0, exalted_per_chaos=15.0)
    radar = compute_flip_radar(quotes, rates=rates, top_n=2)
    assert len(radar) == 2
    assert all(isinstance(o, FlipOpportunity) and o.estimated is True for o in radar)
    assert radar[0].name == "Omen of Whittling"
    assert radar[0].score == pytest.approx(25.0 * math.log1p(5000.0))
    assert radar[1].name == "Divine Orb"
    assert radar[1].score == pytest.approx(10.0 * math.log1p(10000.0))

    radar_all = compute_flip_radar(quotes, rates=rates, top_n=10)
    assert len(radar_all) == 3
    derived = next(o for o in radar_all if o.name == "Derived Value")
    assert derived.exalted_value == pytest.approx(150.0)


def test_compute_manual_ange_flip_math() -> None:
    res = compute_manual_ange_flip(buy_price_ex=10.0, sell_price_ex=12.5, quantity=8.0, gold_fee_per_trade=5000)
    assert isinstance(res, ManualFlipResult)
    assert res.net_profit_ex == pytest.approx(20.0)
    assert res.roi_pct == pytest.approx(25.0)
    assert res.total_gold == 10000
    assert res.ex_per_10k_gold == pytest.approx(20.0)

    loss = compute_manual_ange_flip(buy_price_ex=10.0, sell_price_ex=8.0, quantity=5.0, gold_fee_per_trade=2500)
    assert loss.net_profit_ex == pytest.approx(-10.0)
    assert loss.roi_pct == pytest.approx(-20.0)
    assert loss.total_gold == 5000
    assert loss.ex_per_10k_gold == pytest.approx(-20.0)

    no_gold = compute_manual_ange_flip(buy_price_ex=4.0, sell_price_ex=5.0, quantity=2.0, gold_fee_per_trade=0)
    assert no_gold.net_profit_ex == pytest.approx(2.0)
    assert no_gold.roi_pct == pytest.approx(25.0)
    assert no_gold.total_gold == 0
    assert no_gold.ex_per_10k_gold == 0.0

    bad = compute_manual_ange_flip(buy_price_ex=10.0, sell_price_ex=15.0, quantity=0.0, gold_fee_per_trade=1000)
    assert bad == ManualFlipResult(net_profit_ex=0.0, roi_pct=0.0, total_gold=0, ex_per_10k_gold=0.0)


def test_exchange_tab_widget_offscreen_and_preview(qapp: QApplication) -> None:
    prev_lang = get_language()
    try:
        set_language("tr")
        tab = ExchangeTabWidget()
        tab.resize(1040, 680)

        rates = CurrencyRates(
            league="Dawn of the Hunt",
            exalted_per_divine=300.0,
            exalted_per_chaos=15.0,
            currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 15.0},
        )
        quotes = [
            EconomyQuote(
                name="Divine Orb",
                base_type="Divine Orb",
                category="Currency",
                exalted_value=300.0,
                divine_value=1.0,
                chaos_value=19.2,
                change_7d=12.4,
                volume_exalted=245000.0,
            ),
            EconomyQuote(
                name="Chaos Orb",
                base_type="Chaos Orb",
                category="Currency",
                exalted_value=15.0,
                divine_value=0.05,
                chaos_value=1.0,
                change_7d=-8.1,
                volume_exalted=112000.0,
            ),
            EconomyQuote(
                name="Omen of Whittling",
                base_type="Omen of Whittling",
                category="Omens",
                exalted_value=1650.0,
                divine_value=5.5,
                chaos_value=110.0,
                change_7d=24.8,
                volume_exalted=34000.0,
            ),
            EconomyQuote(
                name="Greater Jeweller's Orb",
                base_type="Greater Jeweller's Orb",
                category="Currency",
                exalted_value=145.0,
                divine_value=0.48,
                chaos_value=9.7,
                change_7d=18.2,
                volume_exalted=68500.0,
            ),
            EconomyQuote(
                name="Soul Core of Azcapa",
                base_type="Soul Core of Azcapa",
                category="Soul Cores",
                exalted_value=98.0,
                divine_value=0.33,
                chaos_value=6.5,
                change_7d=-15.5,
                volume_exalted=29000.0,
            ),
        ]

        tab.update_market_data(rates, quotes)
        qapp.processEvents()

        assert tab.radar_table.rowCount() == 5
        assert tab.radar_table.isVisible() or not tab.radar_empty_lbl.isVisible()
        assert "dash.exchange." not in tab.header_lbl.text()
        assert "dash.exchange." not in tab.radar_est_badge.text()

        # Swap button works
        before_from = tab.from_combo.currentData()
        before_to = tab.to_combo.currentData()
        tab.swap_btn.click()
        assert tab.from_combo.currentData() == before_to
        assert tab.to_combo.currentData() == before_from
        tab.swap_btn.click()

        # Double-clicking first radar row prefills buy price
        tab._on_radar_row_double_clicked(0, 0)
        assert tab.buy_spin.value() == pytest.approx(1650.0)

        # Reset nice manual flip numbers for preview screenshot
        tab.buy_spin.setValue(14.5)
        tab.sell_spin.setValue(16.0)
        tab.qty_spin.setValue(20.0)
        tab.gold_fee_spin.setValue(4500)
        tab.amount_spin.setValue(2.0)

        # Check EN & ZH retranslation
        for lang in ("en", "zh", "tr"):
            set_language(lang)
            tab.retranslate_ui()
            assert "dash.exchange." not in tab.header_lbl.text()
            assert "dash.exchange." not in tab.radar_est_badge.text()
            assert "dash.exchange." not in tab.calc_btn.text()

        tab.show()
        qapp.processEvents()
        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        pixmap = tab.grab()
        assert not pixmap.isNull()
        assert pixmap.save(str(PREVIEW_PATH), "PNG")
        assert PREVIEW_PATH.exists() and PREVIEW_PATH.stat().st_size > 0
        tab.close()
    finally:
        set_language(prev_lang)
