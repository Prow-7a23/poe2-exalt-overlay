"""Unit and offscreen Qt tests for in-app WebSocket Live Search (v1.32.0)."""

from __future__ import annotations

import json

import httpx
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.models import CurrencyRates, TradeListing
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow, build_live_ws_url


def test_build_live_ws_url_encodes_league_and_query_id() -> None:
    url = build_live_ws_url("Conquerors of Wraeclast", "abc/123")
    assert url == "wss://pathofexile2.com/api/trade/live/poe2/Conquerors%20of%20Wraeclast/abc%2F123"


def test_trade_client_create_search_and_fetch_listings_by_ids() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path.startswith("/api/trade/search/poe2/"):
            return httpx.Response(200, json={"id": "LIVE_QID", "total": 5, "result": ["x1"]})
        if req.method == "GET" and req.url.path == "/api/trade/fetch/x1,x2":
            assert req.url.params.get("query") == "LIVE_QID"
            assert req.url.params.get("realm") == "poe2"
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "id": "x1",
                            "listing": {
                                "account": {"name": "Speedy#100"},
                                "indexed": "2026-12-20T12:00:00Z",
                                "price": {"amount": 4, "currency": "divine"},
                                "fee": 500,
                                "method": "securable",
                                "hideout_token": "ht_live_1",
                            },
                            "item": {
                                "rarity": "Unique",
                                "name": "Sable Edge",
                                "typeLine": "Covetous Blade",
                                "ilvl": 75,
                                "explicitMods": ["300% increased Physical Damage"],
                            },
                        },
                        {
                            "id": "x2",
                            "listing": {
                                "account": {"name": "Fast#200"},
                                "indexed": "2026-12-20T12:00:02Z",
                                "price": {"amount": 15, "currency": "exalted"},
                                "fee": 80,
                                "method": "securable",
                                "hideout_token": "ht_live_2",
                            },
                            "item": {
                                "rarity": "Rare",
                                "name": "Doom Edge",
                                "typeLine": "Flourished Longsword",
                                "ilvl": 62,
                            },
                        },
                    ]
                },
            )
        return httpx.Response(404)

    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        currency_to_exalted={"exalted": 1.0, "divine": 120.0},
        exalted_per_divine=120.0,
    )
    client = Trade2Client(poesessid="sess_tok", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    qid, live_url, err = client.create_trade_search("Conquerors of Wraeclast", {"query": {}}, live=True)
    assert err == ""
    assert qid == "LIVE_QID"
    assert live_url == "https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/LIVE_QID/live"

    items = client.fetch_listings_by_ids("Conquerors of Wraeclast", qid, ["x1", "x2"], rates)
    assert len(items) == 2
    assert items[0].item_name == "Sable Edge (Covetous Blade)"
    assert items[0].hideout_token == "ht_live_1"
    assert items[0].exalted_value == 480.0
    assert items[1].seller == "Fast#200"


def test_live_search_window_feed_gone_no_sess_and_i18n() -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")
    win = LiveSearchWindow()

    # Empty POESESSID shows warning banner + Settings button without opening socket
    win.start_session("Conquerors of Wraeclast", "Q1", "https://pathofexile2.com/trade/search/poe2/Standard/Q1/live", "")
    assert win.banner_frame.isHidden() is False
    assert win.settings_btn.isHidden() is False
    assert "POESESSID" in win.status_pill.text()

    # Receive auth/new/gone WebSocket messages directly
    received: list[tuple[str, str, list[str]]] = []
    win.new_ids_received.connect(lambda lg, qid, ids: received.append((lg, qid, ids)))
    win._league = "Standard"
    win._query_id = "Q2"
    win._on_ws_message(json.dumps({"auth": True}))
    assert "CANLI" in win.status_pill.text()

    win._on_ws_message(json.dumps({"new": ["id_a", "id_b"]}))
    assert received == [("Standard", "Q2", ["id_a", "id_b"])]

    lst = TradeListing(
        listing_id="id_a",
        seller="Seller#1",
        indexed="2026-12-20T12:00:00Z",
        age_text="2s ago",
        original_amount=4.0,
        original_currency="divine",
        exalted_value=480.0,
        divine_value=4.0,
        item_name="Sable Edge (Covetous Blade)",
        hideout_token="ht_1",
    )
    win.add_listings([lst])
    assert win.feed_table.rowCount() == 1
    assert "Sable Edge" in win.feed_table.item(0, 1).text()

    # Dedup same listing_id
    win.add_listings([lst])
    assert win.feed_table.rowCount() == 1

    # Mark gone dims row with [SATILDI]
    win._on_ws_message(json.dumps({"gone": ["id_a"]}))
    assert "SATILDI" in win.feed_table.item(0, 1).text()

    # Language switching
    set_language("en")
    win.retranslate_ui()
    assert "Live Search" in win.windowTitle()
    set_language("zh")
    win.retranslate_ui()
    assert "实时搜索" in win.windowTitle()
    set_language("tr")
    win.close()


def test_live_search_filter_studio_payload_prefill_deals_and_preview() -> None:
    from pathlib import Path
    from poe2_exalt_overlay.stat_matcher import StatMatcher
    from poe2_exalt_overlay.ui.live_search_window import (
        LiveSearchFilterSpec,
        LiveStatFilterSpec,
        build_live_search_payload,
    )

    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")

    matcher = StatMatcher()
    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=304.7,
        exalted_per_chaos=10.7,
        currency_to_exalted={"exalted": 1.0, "chaos": 10.7, "divine": 304.7},
    )

    spec = LiveSearchFilterSpec(
        query_text="Painter's Servant Runemastered Torn Gloves",
        item_class="Gloves",
        rarity="unique",
        max_price=5.0,
        price_currency="chaos",
        instant_only=True,
        hide_above_cap=True,
        min_ilvl=60,
        max_req_level=70,
        stats=[
            LiveStatFilterSpec(stat_id="explicit.stat_3372524247", min_val=30.0, max_val=45.0),
        ],
    )
    payload = build_live_search_payload(spec, matcher)
    q = payload["query"]
    assert q["name"] == "Painter's Servant"
    assert q["type"] == "Runemastered Torn Gloves"
    assert q["status"] == {"option": "securable"}
    assert q["filters"]["type_filters"]["filters"]["category"] == {"option": "armour.gloves"}
    assert q["filters"]["type_filters"]["filters"]["rarity"] == {"option": "unique"}
    assert q["filters"]["trade_filters"]["filters"]["price"] == {"max": 5.0, "option": "chaos"}
    assert q["filters"]["misc_filters"]["filters"]["ilvl"] == {"min": 60}
    assert q["filters"]["req_filters"]["filters"]["lvl"] == {"max": 70}
    assert q["stats"] == [{"type": "and", "filters": [{"id": "explicit.stat_3372524247", "value": {"min": 30.0, "max": 45.0}}]}]

    # Window prefill + deal highlighting + hide_above_cap check
    win = LiveSearchWindow()
    win.set_catalog_provider(matcher)
    win.set_rates(rates)
    win.prefill_from_payload(payload, label="Painter's Servant")
    win.flt_hide_over_chk.setChecked(True)
    rebuilt = win.build_current_payload()
    assert rebuilt["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 5.0, "option": "chaos"}
    assert rebuilt["query"]["filters"]["type_filters"]["filters"]["category"] == {"option": "armour.gloves"}
    assert len(win._stat_rows) == 1

    emitted: list[dict] = []
    win.search_requested.connect(emitted.append)
    win._on_apply_filters_clicked()
    assert len(emitted) == 1

    # 5 Chaos * 10.7 = 53.5 Ex cap -> 32.1 Ex is a DEAL, 90 Ex is hidden!
    deal_lst = TradeListing(
        listing_id="d1",
        seller="FastSeller#11",
        indexed="2026-12-22T20:00:00Z",
        age_text="4sn",
        original_amount=3.0,
        original_currency="chaos",
        exalted_value=32.1,
        divine_value=0.11,
        item_name="Painter's Servant (Runemastered Torn Gloves)",
        item_level=68,
        hideout_token="ht_d1",
    )
    over_lst = TradeListing(
        listing_id="d2",
        seller="Expensive#22",
        indexed="2026-12-22T20:00:01Z",
        age_text="6sn",
        original_amount=90.0,
        original_currency="exalted",
        exalted_value=90.0,
        divine_value=0.30,
        item_name="Painter's Servant (Runemastered Torn Gloves)",
        item_level=70,
        hideout_token="ht_d2",
    )
    win.add_listings([deal_lst, over_lst])
    assert win.feed_table.rowCount() == 1
    assert "FIRSAT" in win.feed_table.item(0, 1).text()

    # Render visual preview
    win._league = "Conquerors of Wraeclast"
    win._query_id = "LIVE_DEMO"
    win._on_ws_message(json.dumps({"auth": True}))
    win.resize(960, 560)
    win.show()
    app.processEvents()
    out = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25/live_search_studio_preview.png"
    )
    win.grab().save(str(out))
    assert out.is_file()
    win.close()

