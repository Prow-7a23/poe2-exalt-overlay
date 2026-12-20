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
