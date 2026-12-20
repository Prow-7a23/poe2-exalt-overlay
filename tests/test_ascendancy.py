"""Ascendancy backend, parser, Trade2 query safety, and assessment unit tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from poe2_exalt_overlay.ascendancy import (
    ASCENDANCY_PRESETS,
    ASCENDANCY_STAGES,
    RELIC_TARGETS,
    AscendancyFinder,
    AscendancyPreset,
    AscendancySearchOptions,
    AscendancySearchResult,
    TrialAssessment,
    assess_trial_item,
    build_ascendancy_trade_query,
)
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ParsedItem,
    TradeFilterRow,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.stat_matcher import StatMatcher


@dataclass
class _FakeEconomy:
    rates: CurrencyRates
    quotes: list[EconomyQuote]

    def get_rates(self, league: str) -> CurrencyRates:
        return self.rates

    def get_all_quotes(self, league: str, include_all: bool = False) -> list[EconomyQuote]:
        return self.quotes


class _FakeTradeClient:
    def __init__(self, result: TradeSearchResult) -> None:
        self.result = result
        self.last_payload: dict[str, Any] | None = None
        self.last_league: str = ""
        self.poesessid: str = ""

    def set_poesessid(self, poesessid: str) -> None:
        self.poesessid = poesessid

    def search_and_fetch(
        self,
        league: str,
        query_payload: dict[str, Any],
        rates: CurrencyRates,
        max_listings: int = 10,
        exclude_account: str = "",
        sort_by_price: bool = True,
    ) -> TradeSearchResult:
        self.last_league = league
        self.last_payload = query_payload
        return self.result


_FORBIDDEN_TRADE2_FILTER_GROUPS = frozenset({
    "ultimatum_filters",
    "sanctum_filters",
    "trial_filters",
    "area_filters",
})
_FORBIDDEN_TYPE_FILTER_KEYS = frozenset({
    "area_level",
    "num_trials",
    "trials",
    "reward",
    "sacrifice",
})


def _assert_safe_trade2_payload(payload: dict[str, Any]) -> None:
    assert "query" in payload
    assert "sort" in payload
    q = payload["query"]
    filters = q.get("filters") or {}
    assert not (set(filters.keys()) & _FORBIDDEN_TRADE2_FILTER_GROUPS)
    tf = (filters.get("type_filters") or {}).get("filters") or {}
    assert not (set(tf.keys()) & _FORBIDDEN_TYPE_FILTER_KEYS)
    for k in payload["sort"]:
        assert k in {"price", "indexed"}


def test_public_constants_and_presets_contract() -> None:
    assert len(ASCENDANCY_STAGES) == 4
    assert [s["points_label"] for s in ASCENDANCY_STAGES] == ["1–2", "3–4", "5–6", "7–8"]

    relic_keys = {r["key"] for r in RELIC_TARGETS}
    assert {
        "honour_res",
        "max_honour",
        "boss_damage",
        "movement_speed",
        "merchant_choices",
        "sacred_water",
        "relic_quantity",
    }.issubset(relic_keys)
    honour_res = next(r for r in RELIC_TARGETS if r["key"] == "honour_res")
    assert honour_res["cap"] == 75

    by_key = {p.key: p for p in ASCENDANCY_PRESETS}
    assert all(isinstance(p, AscendancyPreset) for p in ASCENDANCY_PRESETS)
    expected = {
        "barya_asc2": ("barya", 4, 45, 2),
        "barya_asc3": ("barya", 6, 60, 3),
        "barya_asc4": ("barya", 8, 75, 4),
        "ult_asc2": ("ultimatum", 4, 38, 4),
        "ult_asc3": ("ultimatum", 6, 60, 7),
        "ult_asc4": ("ultimatum", 8, 75, 10),
        "ult_profit": ("ultimatum", 0, 75, 10),
        "relic_honour_res": ("relic", 0, None, None),
        "relic_max_honour": ("relic", 0, None, None),
        "relic_farmer": ("relic", 0, None, None),
    }
    for key, (kind, pts, min_lvl, min_t) in expected.items():
        assert key in by_key
        p = by_key[key]
        assert p.kind == kind
        assert p.asc_points == pts
        assert p.min_area_level == min_lvl
        assert p.min_trials == min_t


def test_parsed_item_backwards_compatibility_defaults() -> None:
    item = ParsedItem(raw_text="dummy")
    assert item.area_level is None
    assert item.num_trials is None
    assert item.ultimatum_reward == ""
    assert item.ultimatum_sacrifice == ""


def test_parse_djinn_barya_english_and_turkish() -> None:
    en_text = """Item Class: Trial Coins
Rarity: Normal
Djinn Barya
--------
Area Level: 75
Number of Trials: 4
--------
Item Level: 75
--------
Completing this Ascension Trial will grant additional Ascendancy Skill Points
"""
    item = parse_item_text(en_text)
    assert item.item_class == "Trial Coins"
    assert item.base_type == "Djinn Barya"
    assert item.area_level == 75
    assert item.item_level == 75
    assert item.num_trials == 4
    assert item.mods == []

    tr_text = """Eşya Sınıfı: Sınav Sikkesi
Nadirlik: Normal
Djinn Baryası
--------
Bölge Seviyesi: 62
Sınav Sayısı: 3
--------
Eşya Seviyesi: 62
"""
    tr_item = parse_item_text(tr_text)
    assert tr_item.base_type == "Djinn Barya"
    assert tr_item.area_level == 62
    assert tr_item.num_trials == 3


def test_parse_inscribed_ultimatum_inline_and_multiline() -> None:
    inline = """Item Class: Inscribed Ultimatum
Rarity: Normal
Inscribed Ultimatum
--------
Area Level: 79
Number of Trials: 10
Requires Sacrifice: 1x Divine Orb
Reward: 2x Divine Orb
--------
Item Level: 79
--------
Corrupted
"""
    it1 = parse_item_text(inline)
    assert it1.item_class == "Inscribed Ultimatum"
    assert it1.area_level == 79
    assert it1.num_trials == 10
    assert it1.ultimatum_sacrifice == "1x Divine Orb"
    assert it1.ultimatum_reward == "2x Divine Orb"
    assert it1.corrupted is True

    multiline = """Item Class: MiscMapItem
Rarity: Normal
Inscribed Ultimatum
--------
Area Level: 80
Number of Trials: 10
--------
Requires Sacrifice:
20 Exalted Orbs
Reward:
40 Exalted Orbs
--------
Item Level: 80
"""
    it2 = parse_item_text(multiline)
    assert it2.item_class == "Inscribed Ultimatum"
    assert it2.area_level == 80
    assert it2.num_trials == 10
    assert it2.ultimatum_sacrifice == "20 Exalted Orbs"
    assert it2.ultimatum_reward == "40 Exalted Orbs"


def test_parse_trade_api_barya_ultimatum_and_relic() -> None:
    barya = parse_trade_api_item(
        {
            "typeLine": "Djinn Barya",
            "baseType": "Djinn Barya",
            "rarity": "Normal",
            "ilvl": 76,
            "properties": [
                {"name": "Area Level", "values": [["76", 0]]},
                {"name": "Number of Trials", "values": [["4", 0]]},
            ],
        }
    )
    assert barya.item_class == "Trial Coins"
    assert barya.area_level == 76
    assert barya.num_trials == 4

    ult = parse_trade_api_item(
        {
            "typeLine": "Inscribed Ultimatum",
            "baseType": "Inscribed Ultimatum",
            "rarity": "Normal",
            "ilvl": 78,
            "corrupted": True,
            "properties": [
                {"name": "Area Level: {0}", "values": [["78", 0]]},
                {"name": "Number of Trials: {0}", "values": [["10", 0]]},
                {"name": "Requires Sacrifice: {0}", "values": [["1x Divine Orb", 0]]},
                {"name": "Reward: {0}", "values": [["2x Divine Orb", 0]]},
            ],
        }
    )
    assert ult.item_class == "Inscribed Ultimatum"
    assert ult.area_level == 78
    assert ult.num_trials == 10
    assert ult.ultimatum_sacrifice == "1x Divine Orb"
    assert ult.ultimatum_reward == "2x Divine Orb"
    assert ult.corrupted is True

    relic = parse_trade_api_item(
        {
            "name": "Keeper's Signet",
            "baseType": "Urn Relic",
            "typeLine": "Urn Relic",
            "rarity": "Magic",
            "ilvl": 75,
            "explicitMods": ["+24% to Honour Resistance", "18% increased Maximum Honour"],
        }
    )
    assert relic.item_class == "Relics"
    assert len(relic.mods) == 2


def test_build_ascendancy_trade_query_safety_and_modes() -> None:
    matcher = StatMatcher()

    q_barya = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(
            kind="barya",
            min_area_level=75,
            max_area_level=82,
            min_trials=4,
            max_budget=50,
            budget_currency="exalted_eq",
            instant_only=True,
            sort_mode="ilvl_desc",
        ),
    )
    _assert_safe_trade2_payload(q_barya)
    assert q_barya["query"]["type"] == "Djinn Barya"
    assert q_barya["query"]["filters"]["type_filters"]["filters"]["ilvl"] == {"min": 75, "max": 82}
    assert q_barya["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 50.0}
    assert q_barya["sort"] == {"price": "asc"}

    q_ult = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(
            kind="ultimatum",
            min_area_level=75,
            max_budget=2,
            budget_currency="divine",
            instant_only=False,
            sort_mode="profit_desc",
        ),
    )
    _assert_safe_trade2_payload(q_ult)
    assert q_ult["query"]["type"] == "Inscribed Ultimatum"
    assert q_ult["query"]["status"] == {"option": "available"}
    assert q_ult["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 2.0, "option": "divine"}

    q_relic = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(
            kind="relic",
            sort_mode="newest",
            relic_filters=[
                TradeFilterRow(label="Honour Res", stat_id="sanctum.stat_999", min_val=20.0, enabled=True),
                TradeFilterRow(label="Disabled", stat_id="sanctum.stat_888", min_val=10.0, enabled=False),
                TradeFilterRow(label="No ID", stat_id=None, min_val=5.0, enabled=True),
            ],
        ),
    )
    _assert_safe_trade2_payload(q_relic)
    assert q_relic["query"]["filters"]["type_filters"]["filters"]["category"] == {"option": "sanctum.relic"}
    assert q_relic["query"]["stats"] == [
        {"type": "and", "filters": [{"id": "sanctum.stat_999", "value": {"min": 20.0}}]}
    ]
    assert q_relic["sort"] == {"indexed": "desc"}

    q_unique_relic = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(kind="relic", name_query="The Desperate Alliance"),
    )
    _assert_safe_trade2_payload(q_unique_relic)
    assert q_unique_relic["query"]["name"] == "The Desperate Alliance"

    q_base_relic = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(kind="relic", name_query="Urn Relic"),
    )
    _assert_safe_trade2_payload(q_base_relic)
    assert q_base_relic["query"]["type"] == "Urn Relic"


def test_find_sanctum_stat_id_prefers_sanctum_group() -> None:
    matcher = StatMatcher()
    matcher._catalog_entries.extend(
        [
            {"id": "e1", "ref": "+#% to Honour Resistance", "ids": {"explicit": "explicit.stat_1"}},
            {"id": "s1", "ref": "+#% to Honour Resistance", "ids": {"sanctum": "sanctum.stat_42"}},
        ]
    )
    assert matcher.find_sanctum_stat_id("honour resistance") == "sanctum.stat_42"
    assert matcher.find_sanctum_stat_id("nonexistent_stat_xyz") is None


def test_assess_trial_item_points_verdict_and_profit() -> None:
    rates = CurrencyRates(league="Standard", exalted_per_divine=100.0, exalted_per_chaos=5.0)
    econ = _FakeEconomy(
        rates=rates,
        quotes=[
            EconomyQuote(
                name="Cowardly Fate",
                base_type="Cowardly Fate",
                category="Fragments",
                exalted_value=35.0,
                divine_value=0.35,
                chaos_value=7.0,
            )
        ],
    )

    barya_asc3 = ParsedItem(raw_text="", item_class="Trial Coins", base_type="Djinn Barya", area_level=65, num_trials=3)
    a_b3 = assess_trial_item(barya_asc3, econ, "Standard")
    assert a_b3.kind == "barya"
    assert a_b3.asc_points_eligible == 6
    assert a_b3.verdict == "SAFE"

    # Mismatched high area level but only 3 trials caps eligibility at 6 points
    barya_3t_80 = ParsedItem(raw_text="", item_class="Trial Coins", base_type="Djinn Barya", area_level=80, num_trials=3)
    assert assess_trial_item(barya_3t_80, econ, "Standard").asc_points_eligible == 6

    barya_asc4 = ParsedItem(raw_text="", item_class="Trial Coins", base_type="Djinn Barya", area_level=78, num_trials=4)
    a_b4 = assess_trial_item(barya_asc4, econ, "Standard")
    assert a_b4.asc_points_eligible == 8
    assert a_b4.verdict == "CAUTION"

    ult_profit = ParsedItem(
        raw_text="",
        item_class="Inscribed Ultimatum",
        base_type="Inscribed Ultimatum",
        area_level=79,
        num_trials=10,
        ultimatum_sacrifice="1x Divine Orb",
        ultimatum_reward="2x Divine Orb",
        corrupted=True,
    )
    a_up = assess_trial_item(ult_profit, econ, "Standard")
    assert a_up.estimated_profit_ex == pytest.approx(100.0)
    assert a_up.asc_points_eligible == 8
    assert "corrupted" in a_up.danger_tags
    assert a_up.verdict == "CAUTION"

    ult_danger = ParsedItem(
        raw_text="",
        item_class="Inscribed Ultimatum",
        base_type="Inscribed Ultimatum",
        area_level=79,
        num_trials=10,
        ultimatum_sacrifice="10x Exalted Orb",
        ultimatum_reward="5x Exalted Orb",
        mods=[ItemMod(raw_text="No Flasks", clean_text="Players have No Flask Charges")],
    )
    a_ud = assess_trial_item(ult_danger, None, "Standard")
    assert a_ud.estimated_profit_ex == pytest.approx(-5.0)
    assert "negative_ev" in a_ud.danger_tags
    assert a_ud.verdict == "DANGER"

    ult_fate = ParsedItem(
        raw_text="",
        item_class="Inscribed Ultimatum",
        base_type="Inscribed Ultimatum",
        area_level=79,
        num_trials=10,
        ultimatum_reward="1x Cowardly Fate",
    )
    assert assess_trial_item(ult_fate, econ, "Standard").estimated_profit_ex == pytest.approx(35.0)


def test_ascendancy_finder_filters_sorts_and_reports_warnings() -> None:
    rates = CurrencyRates(league="Standard", exalted_per_divine=100.0, exalted_per_chaos=5.0)
    econ = _FakeEconomy(rates=rates, quotes=[])
    matcher = StatMatcher()

    l_match_low = TradeListing(
        listing_id="l1",
        seller="alice",
        indexed="2026-12-20T08:00:00Z",
        age_text="1h",
        original_amount=10,
        original_currency="exalted",
        exalted_value=10.0,
        divine_value=0.1,
        item_name="Inscribed Ultimatum",
        item_level=79,
        parsed_item=ParsedItem(
            raw_text="",
            item_class="Inscribed Ultimatum",
            base_type="Inscribed Ultimatum",
            area_level=79,
            num_trials=10,
            ultimatum_sacrifice="1x Divine Orb",
            ultimatum_reward="2x Divine Orb",
        ),
    )
    l_match_high_profit = TradeListing(
        listing_id="",  # test empty listing_id handling
        seller="bob",
        indexed="2026-12-20T09:00:00Z",
        age_text="10m",
        original_amount=20,
        original_currency="exalted",
        exalted_value=20.0,
        divine_value=0.2,
        item_name="Inscribed Ultimatum",
        item_level=80,
        parsed_item=ParsedItem(
            raw_text="",
            item_class="Inscribed Ultimatum",
            base_type="Inscribed Ultimatum",
            area_level=80,
            num_trials=10,
            ultimatum_sacrifice="1x Divine Orb",
            ultimatum_reward="4x Divine Orb",
        ),
    )
    l_wrong_trials = TradeListing(
        listing_id="l3",
        seller="carol",
        indexed="2026-12-20T07:00:00Z",
        age_text="2h",
        original_amount=5,
        original_currency="exalted",
        exalted_value=5.0,
        divine_value=0.05,
        item_name="Inscribed Ultimatum",
        item_level=75,
        parsed_item=ParsedItem(
            raw_text="",
            item_class="Inscribed Ultimatum",
            base_type="Inscribed Ultimatum",
            area_level=75,
            num_trials=7,
            ultimatum_reward="2x Divine Orb",
        ),
    )
    l_unparsed_trials = TradeListing(
        listing_id="l4",
        seller="dave",
        indexed="2026-12-20T06:00:00Z",
        age_text="3h",
        original_amount=15,
        original_currency="exalted",
        exalted_value=15.0,
        divine_value=0.15,
        item_name="Inscribed Ultimatum",
        item_level=79,
        parsed_item=None,
    )

    fake_trade = _FakeTradeClient(
        TradeSearchResult(
            query_id="qid123",
            total=4,
            trade_url="https://www.pathofexile.com/trade2/search/poe2/Standard/qid123",
            listings=[l_match_low, l_match_high_profit, l_wrong_trials, l_unparsed_trials],
        )
    )
    finder = AscendancyFinder(AppConfig(), fake_trade, econ, matcher)

    opts = AscendancySearchOptions(
        kind="ultimatum",
        min_area_level=75,
        min_trials=10,
        max_trials=10,
        reward_query="divine",
        sort_mode="profit_desc",
    )
    res = finder.search(opts, "Standard", rates)
    assert isinstance(res, AscendancySearchResult)
    assert res.error is None
    assert [x.seller for x in res.listings] == ["bob", "alice"]
    assert res.warning is not None
    assert "Matched 2/4" in res.warning
    assert isinstance(res.assessments["row_0"], TrialAssessment)
    assert res.assessments["row_0"].estimated_profit_ex == pytest.approx(300.0)
    assert res.assessments["l1"].estimated_profit_ex == pytest.approx(100.0)

    # Without reward_query, unparsed trial listing is kept and reported
    res_all = finder.search(
        AscendancySearchOptions(kind="ultimatum", min_area_level=75, min_trials=10, sort_mode="ilvl_desc"),
        "Standard",
        rates,
    )
    assert [x.seller for x in res_all.listings] == ["bob", "alice", "dave"]
    assert res_all.warning is not None
    assert "trials_unparsed:1" in res_all.warning

    # Trade error pass-through
    err_trade = _FakeTradeClient(
        TradeSearchResult(query_id="", total=0, trade_url="https://example.com", error="HTTP 429")
    )
    err_res = AscendancyFinder(AppConfig(), err_trade, econ, matcher).search(opts, "Standard", rates)
    assert err_res.error == "HTTP 429"
    assert err_res.listings == []


def test_to_live_trade_url_and_create_search_url() -> None:
    import httpx

    from poe2_exalt_overlay.stat_matcher import to_live_trade_url
    from poe2_exalt_overlay.trade_client import Trade2Client

    assert (
        to_live_trade_url("https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast/abc123")
        == "https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/abc123/live"
    )
    assert (
        to_live_trade_url("https://pathofexile2.com/trade/search/poe2/Standard/xyz789/live")
        == "https://pathofexile2.com/trade/search/poe2/Standard/xyz789/live"
    )
    assert (
        to_live_trade_url("https://www.pathofexile.com/trade2/search/poe2/Standard?q=%7B%7D")
        == "https://pathofexile2.com/trade/search/poe2/Standard?q=%7B%7D"
    )
    assert to_live_trade_url("") == ""

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        return httpx.Response(200, json={"id": "LIVE42", "result": []})

    client = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(_handler)))
    try:
        live_url = client.create_trade_search_url(
            "Conquerors of Wraeclast",
            {"query": {}, "sort": {"price": "asc"}},
            live=True,
        )
        assert live_url == "https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/LIVE42/live"
    finally:
        client.close()


def test_ascendancy_min_budget_and_alt_currency_filters() -> None:
    matcher = StatMatcher()
    q_range = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(
            kind="ultimatum",
            min_area_level=60,
            min_trials=7,
            min_budget=2.0,
            max_budget=10.0,
            budget_currency="chance",
        ),
    )
    price = q_range["query"]["filters"]["trade_filters"]["filters"]["price"]
    assert price == {"min": 2.0, "max": 10.0, "option": "chance"}

    q_cur_only = build_ascendancy_trade_query(
        matcher,
        AscendancySearchOptions(kind="barya", budget_currency="chance"),
    )
    assert q_cur_only["query"]["filters"]["trade_filters"]["filters"]["price"] == {"option": "chance"}


def test_travel_to_hideout_routes_ascendancy_feedback_to_ascendancy_tab() -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from poe2_exalt_overlay.models import TradeActionResult
    from poe2_exalt_overlay.ui.app import PoE2OverlayController

    called: dict[str, object] = {}
    fake_self = SimpleNamespace(
        dashboard=SimpleNamespace(
            set_ascendancy_status=lambda msg, kind="muted": called.update({"tab": "ascendancy", "msg": msg, "kind": kind}),
            set_upgrade_action_feedback=lambda msg, kind="muted", listing=None: called.update({"tab": "upgrade", "msg": msg, "kind": kind}),
        ),
        overlay=SimpleNamespace(show_action_feedback=MagicMock()),
        trade=SimpleNamespace(
            travel_to_hideout=lambda _lst: TradeActionResult(
                status="auth_required",
                message="POESESSID required",
                seller_url="https://www.pathofexile.com/trade2/search/poe2/Standard/abc",
            )
        ),
        app=SimpleNamespace(clipboard=MagicMock()),
        _open_url=lambda url: called.update({"opened_url": url}),
    )

    def _sync_spawn(fn, on_done, on_err=None):
        try:
            on_done(fn())
        except Exception as exc:
            if on_err:
                on_err(str(exc))

    fake_self._spawn = _sync_spawn
    lst = TradeListing(
        listing_id="1",
        seller="TestSeller#1",
        indexed="",
        age_text="1m",
        original_amount=1.0,
        original_currency="chance",
        exalted_value=3.5,
        divine_value=0.01,
        sale_type="securable",
        seller_url="https://www.pathofexile.com/trade2/search/poe2/Standard/abc",
    )
    PoE2OverlayController._travel_to_hideout(fake_self, lst, source="ascendancy")
    assert called.get("tab") == "ascendancy"
    assert called.get("kind") == "warning"
    assert "POESESSID" in str(called.get("msg"))
