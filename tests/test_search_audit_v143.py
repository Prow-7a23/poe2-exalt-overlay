from __future__ import annotations

import os
from unittest.mock import MagicMock

import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from poe2_exalt_overlay import stat_matcher as sm
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.exchange_calc import best_conversion_route
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.live_watcher import LiveSearchWatcher, WatchRule
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ParsedItem,
    TradeListing,
    TradeSearchResult,
)
from poe2_exalt_overlay.pricer import PriceChecker
from poe2_exalt_overlay.shop_tracker import ShopItemAudit, ShopTracker
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.ui.live_search_window import (
    LiveSearchFilterSpec,
    LiveSearchWindow,
    _LIVE_CATEGORY_ITEMS,
    _LIVE_PRICE_CURRENCIES,
    _TRADE_CATEGORY_TO_CLASS,
    _LiveStatFilterRow,
    build_live_search_payload,
)
from poe2_exalt_overlay.ui.sparkline import reconstruct_price_history
from poe2_exalt_overlay.ui.tabs.watcher_tab import _make_sample_rule
from poe2_exalt_overlay.upgrade_finder import SLOT_ITEM_CLASSES


def test_economy_search_market_auto_loads_non_core_categories(tmp_path) -> None:
    eco = EconomyClient(cache_dir=tmp_path)
    calls: list[tuple[str, bool]] = []

    def fake_ensure_loaded(league: str, *, include_all_categories: bool = False, force: bool = False):
        calls.append((league, include_all_categories))
        if include_all_categories:
            eco._league_quotes[league] = [
                EconomyQuote("Exalted Orb", "Exalted Orb", "Currency", 1.0, 0.0033, 0.093),
                EconomyQuote("Ahn's Citadel", "Ahn's Citadel", "LineageSupportGems", 50.0, 0.16, 4.65),
                EconomyQuote("Overseer Tablet", "Overseer Tablet", "PrecursorTablets", 10.0, 0.03, 0.93, variant="Magic"),
            ]
        else:
            eco._league_quotes[league] = [
                EconomyQuote("Exalted Orb", "Exalted Orb", "Currency", 1.0, 0.0033, 0.093),
            ]

    eco.resolve_league = lambda league: league  # type: ignore[method-assign]
    eco.ensure_loaded = fake_ensure_loaded  # type: ignore[method-assign]

    lineage = eco.search_market("Standard", category="LineageSupportGems", include_all=False)
    tablets = eco.search_market("Standard", category="PrecursorTablets", include_all=False)
    assert [q.name for q in lineage] == ["Ahn's Citadel"]
    assert [q.variant for q in tablets] == ["Magic"]
    assert calls == [("Standard", True), ("Standard", True)]


def test_sparkline_reconstruct_all_positive_percent_series() -> None:
    # poe.ninja exchange endpoints can emit all-positive relative-% series with abs(first) >= 2.0
    raw = [3.3, 10.0, 22.5, 18.0, 12.28]
    pts = reconstruct_price_history(raw, current_exalted=10.74, change_7d=12.28)
    assert len(pts) == 5
    assert abs(pts[-1] - 10.74) < 0.01
    # Day 0 should scale ~ 10.74 * (103.3 / 112.28) = 9.88 Ex, NOT 2.89 Ex
    assert 9.5 < pts[0] < 10.2


def test_exchange_calc_no_phantom_arbitrage_on_core_rounding() -> None:
    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=305.7,
        exalted_per_chaos=10.7414,
        currency_to_exalted={"exalted": 1.0, "divine": 305.7, "chaos": 10.7414},
    )
    quotes = [
        EconomyQuote("Exalted Orb", "Exalted Orb", "Currency", 1.0003, 0.0033, 0.0931),
        EconomyQuote("Chaos Orb", "Chaos Orb", "Currency", 10.7414, 0.0351, 1.0),
        EconomyQuote("Divine Orb", "Divine Orb", "Currency", 305.7, 1.0, 28.46),
    ]
    routes = best_conversion_route(305.7, "exalted", "divine", rates, quotes)
    assert routes
    assert all(abs(r.output_amount - 1.0) < 0.001 for r in routes)


def test_stat_matcher_v143_fixes() -> None:
    matcher = sm.StatMatcher()

    # Quarterstaves -> Warstaff mapping
    qstaff_entries = matcher.catalog_entries_for_class("Quarterstaves")
    assert qstaff_entries
    assert matcher.resolve_item_name_query("Superior Torn Gloves") == ("base", "Torn Gloves")

    # build_trade_query splits "Painter's Servant Runemastered Torn Gloves" and pops conflicting rarity
    unique_item = ParsedItem(
        raw_text="",
        item_class="Gloves",
        rarity="Unique",
        name="Painter's Servant",
        base_type="Runemastered Torn Gloves",
    )
    q = matcher.build_trade_query(
        unique_item,
        [],
        name_query="Painter's Servant Runemastered Torn Gloves",
        rarity_filter="magic",
    )
    assert q["query"]["name"] == "Painter's Servant"
    assert q["query"]["type"] == "Runemastered Torn Gloves"
    rarity_opt = q["query"].get("filters", {}).get("type_filters", {}).get("filters", {}).get("rarity", {}).get("option")
    assert rarity_opt in (None, "unique")

    # Also verify "normal" rarity gets popped when a unique name is resolved
    q_norm = matcher.build_trade_query(
        unique_item,
        [],
        name_query="Painter's Servant Runemastered Torn Gloves",
        rarity_filter="normal",
    )
    assert q_norm["query"]["name"] == "Painter's Servant"
    rarity_norm = q_norm["query"].get("filters", {}).get("type_filters", {}).get("filters", {}).get("rarity", {}).get("option")
    assert rarity_norm in (None, "unique")

    # PrecursorTablets Magic variant -> rarity: magic
    tablet_q = EconomyQuote("Overseer Tablet", "Overseer Tablet", "PrecursorTablets", 10.0, 0.03, 0.93, variant="Magic")
    mkt_q = matcher.build_market_trade_query("Overseer Tablet", tablet_q)
    assert mkt_q["query"]["filters"]["type_filters"]["filters"]["rarity"] == {"option": "magic"}

    # Dual-element res counts as 2 toward ele_res_count auto-enabling pseudo res
    dual_res_item = parse_item_text("\n".join([
        "Item Class: Rings",
        "Rarity: Rare",
        "Test Band",
        "Iron Ring",
        "--------",
        "+20% to Fire and Cold Resistances",
    ]))
    rows = matcher.build_filter_rows(dual_res_item)
    pseudo_res = [r for r in rows if r.stat_id == "pseudo.pseudo_total_elemental_resistance"]
    assert pseudo_res and pseudo_res[0].enabled and pseudo_res[0].value == 40.0


def test_item_parser_trap_uncut_gem_and_magic_prefix() -> None:
    # TrapTool -> Traps via icon URL segment
    trap_item = ParsedItem(raw_text="", item_class="Traps")
    assert trap_item.item_class == "Traps"
    from poe2_exalt_overlay import item_parser as ip
    assert ip._CATALOG_CATEGORY_TO_ITEM_CLASS.get("TrapTool") == "Traps"
    assert ("/traps/", "Traps") in ip._ICON_SEGMENT_CLASS_MAP

    # Uncut Support Gem parses Level: into gem_level
    gem_text = "\n".join([
        "Item Class: Uncut Support Gems",
        "Rarity: Currency",
        "Uncut Support Gem",
        "--------",
        "Level: 3",
    ])
    gem = parse_item_text(gem_text)
    assert gem.gem_level == 3

    # Prefix-only Magic item strips prefix to base type
    magic_text = "\n".join([
        "Item Class: Gloves",
        "Rarity: Magic",
        "Healthy Torn Gloves",
        "--------",
        "+15 to maximum Life",
    ])
    magic = parse_item_text(magic_text)
    assert magic.base_type == "Torn Gloves"


def test_pricer_rolled_waystone_and_tablet_not_exchange() -> None:
    checker = PriceChecker(MagicMock(), MagicMock(), MagicMock(), MagicMock())
    assert checker._is_exchange_item("Waystones", "Normal", "Waystone (Tier 15)") is True
    assert checker._is_exchange_item("Precursor Tablets", "Normal", "Overseer Tablet") is True
    assert checker._is_exchange_item("Waystones", "Rare", "Waystone (Tier 15)") is False
    assert checker._is_exchange_item("Precursor Tablets", "Rare", "Overseer Tablet") is False


def test_shop_tracker_unidentified_unique_queries_unique_rarity(tmp_path) -> None:
    matcher = sm.StatMatcher()
    captured: list[dict] = []

    class DummyTrade:
        def set_poesessid(self, poesessid: str) -> None:
            pass

        def search_and_fetch(self, league, query_payload, rates, **kwargs):
            captured.append(query_payload)
            return TradeSearchResult(query_id="q1", total=0, trade_url="https://example.com")

    tracker = ShopTracker(
        AppConfig(),
        MagicMock(),
        matcher,
        DummyTrade(),  # type: ignore[arg-type]
        snapshot_path=tmp_path / "snap.json",
    )
    unid = ParsedItem(
        raw_text="",
        item_class="Belts",
        rarity="Unique",
        base_type="Heavy Belt",
        unidentified=True,
    )
    audit = ShopItemAudit(
        listing_id="l1",
        tab_name="Shop",
        item=unid,
        listed_amount=10.0,
        listed_currency="exalted",
        listed_exalted=10.0,
        indexed="",
        age_text="1m",
        age_hours=0.01,
    )
    rates = CurrencyRates(league="Standard", exalted_per_divine=300.0, exalted_per_chaos=10.0)
    tracker.audit_item_live(audit, "Standard", rates)
    assert len(captured) == 1
    assert captured[0]["query"]["filters"]["type_filters"]["filters"]["rarity"] == {"option": "unique"}


def test_watcher_sample_rule_and_zero_price_rejection(tmp_path) -> None:
    rule = _make_sample_rule(60, "Standard")
    q = rule.query_payload["query"]
    assert "type" not in q
    assert q["filters"]["type_filters"]["filters"]["category"] == {"option": "accessory.ring"}

    watcher = LiveSearchWatcher(path=tmp_path / "watcher.json")
    wrule = WatchRule(rule_id="r1", name="Rings", league="Standard", query_payload=rule.query_payload, max_price_ex=10.0)
    watcher.add_rule(wrule)
    zero_lst = TradeListing(
        listing_id="z1",
        seller="Seller#1",
        indexed="",
        age_text="1s",
        original_amount=5.0,
        original_currency="fusing",
        exalted_value=0.0,
        divine_value=0.0,
    )
    hits = watcher.record_poll_result("r1", TradeSearchResult(query_id="q", total=1, trade_url="", listings=[zero_lst]), now=100.0)
    assert hits == []


def test_live_search_window_v143_roundtrip_and_categories() -> None:
    matcher = sm.StatMatcher()
    # Every Trade2 category value in stat_matcher.CATEGORIES round-trips cleanly to a key in _LIVE_CATEGORY_ITEMS
    live_keys = {k for k, _ in _LIVE_CATEGORY_ITEMS if k}
    for trade_val in set(sm.CATEGORIES.values()):
        cls = _TRADE_CATEGORY_TO_CLASS.get(trade_val)
        assert cls in live_keys, f"{trade_val} -> {cls!r} missing from _LIVE_CATEGORY_ITEMS"

    # Unique rarity protection: "rare" must NOT overwrite resolved unique "name"
    unique_payload = build_live_search_payload(
        LiveSearchFilterSpec(query_text="Headhunter", rarity="rare"),
        matcher,
    )
    assert unique_payload["query"]["name"] == "Headhunter"
    u_rarity = unique_payload["query"].get("filters", {}).get("type_filters", {}).get("filters", {}).get("rarity", {}).get("option")
    assert u_rarity in (None, "unique")

    # chance currency preserved
    assert any(code == "chance" for _, code in _LIVE_PRICE_CURRENCIES)
    chance_payload = build_live_search_payload(
        LiveSearchFilterSpec(max_price=5.0, price_currency="chance"),
        matcher,
    )
    assert chance_payload["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 5.0, "option": "chance"}

    # Round-trip preserves type_filters.ilvl, equipment_filters.pdps, misc_filters.corrupted, and count group
    complex_payload = {
        "query": {
            "status": {"option": "securable"},
            "filters": {
                "type_filters": {"filters": {"category": {"option": "weapon.twosword"}, "ilvl": {"min": 75}}},
                "equipment_filters": {"filters": {"pdps": {"min": 400}}},
                "misc_filters": {"filters": {"corrupted": {"option": "false"}}},
                "trade_filters": {"filters": {"price": {"min": 1, "max": 5, "option": "chance"}}},
            },
            "stats": [
                {
                    "type": "count",
                    "value": {"min": 2},
                    "filters": [
                        {"id": "explicit.stat_3372524247", "value": {"min": 20}},
                        {"id": "explicit.stat_1671376347", "value": {"min": 20}},
                    ],
                }
            ],
        },
        "sort": {"price": "asc"},
    }
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    win = LiveSearchWindow()
    win.set_catalog_provider(matcher)
    win.prefill_from_payload(complex_payload, label="My Sword")
    rebuilt = win.build_current_payload()["query"]
    assert rebuilt["filters"]["type_filters"]["filters"]["ilvl"] == {"min": 75}
    assert rebuilt["filters"]["equipment_filters"]["filters"]["pdps"] == {"min": 400}
    assert rebuilt["filters"]["misc_filters"]["filters"]["corrupted"] == {"option": "false"}
    assert rebuilt["filters"]["trade_filters"]["filters"]["price"] == {"min": 1, "max": 5.0, "option": "chance"}
    assert rebuilt["stats"][0]["type"] == "count"
    assert rebuilt["stats"][0]["value"] == {"min": 2}

    # Manual stat ID prefixes rune.* and sanctum.*
    for sid in ("rune.stat_123456789", "sanctum.stat_987654321"):
        row = _LiveStatFilterRow([])
        row.stat_edit.setText(sid)
        spec = row.to_spec()
        assert spec is not None and spec.stat_id == sid


def test_upgrade_finder_slot_item_classes() -> None:
    for slot in ("Silah (Ana El)", "Silah II (Ana El)", "Silah III (Ana El)"):
        assert "One Hand Melee" in SLOT_ITEM_CLASSES[slot]
        assert "Traps" in SLOT_ITEM_CLASSES[slot]
    for slot in ("İkinci El", "İkinci El II", "İkinci El III"):
        assert "Tower Shields" in SLOT_ITEM_CLASSES[slot]
        assert "Crest Shields" in SLOT_ITEM_CLASSES[slot]


def test_trade_client_league_encoding_http_400_and_unmapped_currency() -> None:
    seen_urls: list[str] = []

    def handler_create(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, json={"id": "abc123"})

    client = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler_create)))
    qid, _, _ = client.create_trade_search("A/B League", {"query": {}})
    assert qid == "abc123"
    assert "A%2FB%20League" in seen_urls[0]

    # HTTP 400 preserves error.message
    def handler_400(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 2, "message": "Invalid query filter"}})

    c400 = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler_400)))
    res_400 = c400.search_and_fetch(
        "Standard",
        {"query": {}},
        CurrencyRates(league="Standard", exalted_per_divine=300.0, exalted_per_chaos=10.0),
    )
    assert res_400.error and "Invalid query filter" in res_400.error

    # Unmapped currency emits warning instead of silent drop
    def handler_unmapped(request: httpx.Request) -> httpx.Response:
        if "/search/" in str(request.url):
            return httpx.Response(200, json={"id": "q1", "total": 1, "result": ["id1"]})
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "id": "id1",
                        "listing": {
                            "indexed": "2026-12-22T20:00:00Z",
                            "account": {"name": "Acc1"},
                            "price": {"type": "~b/o", "amount": 5, "currency": "fusing"},
                        },
                        "item": {"name": "", "typeLine": "Torn Gloves", "frameType": 2},
                    }
                ]
            },
        )

    c_unmap = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler_unmapped)))
    res_unmap = c_unmap.search_and_fetch(
        "Standard",
        {"query": {}},
        CurrencyRates(league="Standard", exalted_per_divine=300.0, exalted_per_chaos=10.0),
    )
    assert res_unmap.listings == []
    assert res_unmap.warning
