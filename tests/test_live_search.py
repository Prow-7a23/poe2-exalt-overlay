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


def test_v141_toggle_styles_and_format_payload_conditions() -> None:
    from poe2_exalt_overlay.ui.live_search_window import format_payload_conditions

    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")

    win = LiveSearchWindow()

    # Verify ON vs OFF visual distinction for all 3 toggle buttons
    for btn, expected_on_hex in (
        (win.pin_btn, "#3D3014"),
        (win.sound_btn, "#123326"),
        (win.filter_toggle_btn, "#1C2A42"),
    ):
        btn.setChecked(True)
        app.processEvents()
        on_ss = btn.styleSheet()
        on_txt = btn.text()
        on_tip = btn.toolTip()

        btn.setChecked(False)
        app.processEvents()
        off_ss = btn.styleSheet()
        off_txt = btn.text()
        off_tip = btn.toolTip()

        assert on_ss != off_ss
        assert expected_on_hex in on_ss
        assert "#141821" in off_ss
        assert "●" in on_txt
        assert "○" in off_txt
        assert "AÇIK" in on_tip
        assert "KAPALI" in off_tip

    # format_payload_conditions produces concise readable chips
    payload = {
        "query": {
            "name": "Painter's Servant",
            "status": {"option": "securable"},
            "filters": {
                "type_filters": {
                    "filters": {
                        "rarity": {"option": "unique"},
                        "category": {"option": "armour.gloves"},
                    }
                },
                "trade_filters": {"filters": {"price": {"max": 5.0, "option": "chaos"}}},
                "misc_filters": {"filters": {"ilvl": {"min": 60}}},
                "req_filters": {"filters": {"lvl": {"max": 70}}},
                "equipment_filters": {"filters": {"dps": {"min": 150}}},
            },
            "stats": [
                {
                    "type": "and",
                    "filters": [
                        {"id": "explicit.stat_1", "value": {"min": 30, "max": 45}},
                        {"id": "explicit.stat_2", "value": {"min": 20}},
                        {"id": "explicit.stat_3", "value": {"max": 10}},
                        {"id": "explicit.stat_4"},
                    ],
                }
            ],
        }
    }
    chips = format_payload_conditions(
        payload,
        stat_labels={
            "explicit.stat_1": "Fire Resistance",
            "explicit.stat_2": "Cold Resistance",
            "explicit.stat_3": "Req Str",
            "explicit.stat_4": "Life",
        },
        max_stat_chips=3,
    )
    assert "Unique" in chips
    assert "Gloves" in chips
    assert "≤ 5 chaos" in chips
    assert "iLvl ≥ 60" in chips
    assert "Lvl ≤ 70" in chips
    assert "DPS ≥ 150" in chips
    assert "Instant" in chips
    assert "Fire Resistance 30–45" in chips
    assert "Cold Resistance ≥ 20" in chips
    assert "Req Str ≤ 10" in chips
    assert "+1 stat" in chips
    win.close()


def test_v141_multi_watch_concurrent_routing_summary_and_dock_preview() -> None:
    from pathlib import Path
    from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget

    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")

    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=304.7,
        exalted_per_chaos=10.7,
        currency_to_exalted={"exalted": 1.0, "chaos": 10.7, "divine": 304.7},
    )
    win = LiveSearchWindow()
    win.set_rates(rates)
    win.pin_btn.setChecked(True)
    win.sound_btn.setChecked(True)
    win.filter_toggle_btn.setChecked(False)
    win.set_filters_visible(False)

    summaries: list[tuple[int, int, object]] = []
    win.watch_summary_changed.connect(lambda a, u, l: summaries.append((a, u, l)))
    received_ids: list[tuple[str, str, list[str]]] = []
    win.new_ids_received.connect(lambda lg, qid, ids: received_ids.append((lg, qid, ids)))

    p1 = {
        "query": {
            "name": "Painter's Servant",
            "status": {"option": "securable"},
            "filters": {
                "type_filters": {
                    "filters": {
                        "rarity": {"option": "unique"},
                        "category": {"option": "armour.gloves"},
                    }
                },
                "trade_filters": {"filters": {"price": {"max": 5.0, "option": "chaos"}}},
                "misc_filters": {"filters": {"ilvl": {"min": 60}}},
            },
            "stats": [
                {"type": "and", "filters": [{"id": "explicit.stat_fire", "value": {"min": 30, "max": 45}}]}
            ],
        }
    }
    p2 = {
        "query": {
            "name": "Astramentis",
            "status": {"option": "securable"},
            "filters": {
                "type_filters": {
                    "filters": {
                        "rarity": {"option": "unique"},
                        "category": {"option": "accessory.amulet"},
                    }
                },
                "trade_filters": {"filters": {"price": {"max": 2.0, "option": "divine"}}},
            },
        }
    }
    win._stat_label_map["explicit.stat_fire"] = "Fire Resistance"

    wid1 = win.add_or_update_watch(
        "Conquerors of Wraeclast",
        "Q_GLOVES",
        "https://pathofexile2.com/trade/search/poe2/Conquerors/Q_GLOVES/live",
        "sess_tok",
        label="Painter's Servant",
        query_payload=p1,
        hide_above_cap=False,
        auto_open=False,
    )
    wid2 = win.add_or_update_watch(
        "Conquerors of Wraeclast",
        "Q_AMULET",
        "https://pathofexile2.com/trade/search/poe2/Conquerors/Q_AMULET/live",
        "sess_tok",
        label="Astramentis",
        query_payload=p2,
        hide_above_cap=False,
        auto_open=False,
    )
    assert wid1 != wid2
    assert len(win._watches) == 2

    # Concurrent auth & independent new messages
    win._on_ws_message(json.dumps({"auth": True}), watch_id=wid1)
    win._on_ws_message(json.dumps({"auth": True}), watch_id=wid2)
    assert win.active_watch_count() == 2

    win._on_ws_message(json.dumps({"new": ["g1", "g2"]}), watch_id=wid1)
    win._on_ws_message(json.dumps({"new": ["a1"]}), watch_id=wid2)
    assert ("Conquerors of Wraeclast", "Q_GLOVES", ["g1", "g2"]) in received_ids
    assert ("Conquerors of Wraeclast", "Q_AMULET", ["a1"]) in received_ids

    g1 = TradeListing(
        listing_id="g1",
        seller="FastHands#10",
        indexed="2026-12-22T20:40:00Z",
        age_text="3sn",
        original_amount=3.0,
        original_currency="chaos",
        exalted_value=32.1,
        divine_value=0.11,
        item_name="Painter's Servant (Torn Gloves)",
        item_level=68,
        hideout_token="ht_g1",
    )
    g2 = TradeListing(
        listing_id="g2",
        seller="OldSeller#99",
        indexed="2026-12-22T20:39:40Z",
        age_text="22sn",
        original_amount=5.0,
        original_currency="chaos",
        exalted_value=53.5,
        divine_value=0.18,
        item_name="Painter's Servant (Torn Gloves)",
        item_level=62,
        hideout_token="ht_g2",
    )
    a1 = TradeListing(
        listing_id="a1",
        seller="GemSnipe#7",
        indexed="2026-12-22T20:40:05Z",
        age_text="1sn",
        original_amount=1.5,
        original_currency="divine",
        exalted_value=457.0,
        divine_value=1.5,
        item_name="Astramentis (Stellar Amulet)",
        item_level=78,
        hideout_token="ht_a1",
    )

    win.add_listings_for_query("Q_GLOVES", [g1, g2])
    win.add_listings_for_query("Q_AMULET", [a1])

    s1 = win._watches[wid1]
    s2 = win._watches[wid2]
    assert s1.table is not None and s1.table.rowCount() == 2
    assert s2.table is not None and s2.table.rowCount() == 1
    assert win.total_unread_count() == 3
    assert win.quick_snipe_bar.isHidden() is False
    assert "Astramentis" in win.quick_snipe_lbl.text()

    # Check summary emission
    last_active, last_unread, last_lst = summaries[-1]
    assert last_active == 2
    assert last_unread == 3
    assert last_lst is a1

    # Marking g2 gone affects only watch 1 and decrements unread count
    win._on_ws_message(json.dumps({"gone": ["g2"]}), watch_id=wid1)
    assert s1.unread_count == 1
    assert s2.unread_count == 1
    assert win.total_unread_count() == 2
    assert "SATILDI" in s1.table.item(1, 1).text()
    assert "SATILDI" not in s2.table.item(0, 1).text()

    # Render multi-watch dark-theme preview PNG
    out_dir = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25"
    )
    win.resize(1020, 620)
    win.show()
    app.processEvents()
    multi_png = out_dir / "live_multi_watch_preview.png"
    win.grab().save(str(multi_png))
    assert multi_png.is_file()

    # mark_all_read clears unread counts and emits 0
    win.mark_all_read()
    assert win.total_unread_count() == 0
    assert summaries[-1][1] == 0
    win.close()

    # --- IngameDockWidget live pill & 1-click Hideout micro-button ---
    dock = IngameDockWidget()
    dock.set_hud_enabled(True)
    dock.update_hud_telemetry(
        div_rate=304.7,
        chaos_rate=10.7,
        map_timer_text="02:14",
        zone_state="map",
        maps_per_hr=14.0,
        deaths=0,
        build_ok=False,
    )

    ho_emitted: list[object] = []
    click_emitted: list[bool] = []
    dock.live_quick_hideout_requested.connect(ho_emitted.append)
    dock.live_search_clicked.connect(lambda: click_emitted.append(True))

    # Idle
    dock.set_live_status(0, 0, None)
    assert dock.live_pill_btn.objectName() == "DockLivePillIdle"
    assert dock.live_pill_btn.text() == "⚡ Canlı"
    assert dock.live_quick_ho_btn.isHidden() is True

    # Active watching (0 unread)
    dock.set_live_status(2, 0, None)
    assert dock.live_pill_btn.objectName() == "DockLivePillActive"
    assert dock.live_pill_btn.text() == "⚡ 2 Canlı"
    assert dock.live_quick_ho_btn.isHidden() is True

    # Unread drop waiting
    dock.set_live_status(2, 1, a1)
    assert dock.live_pill_btn.objectName() == "DockLivePillUnread"
    assert dock.live_pill_btn.text() == "⚡ 1 Yeni!"
    assert dock.live_quick_ho_btn.isHidden() is False
    assert "Astramentis" in dock.live_pill_btn.toolTip()
    assert "GemSnipe#7" in dock.live_quick_ho_btn.toolTip()

    # Click signals
    dock.live_pill_btn.click()
    dock.live_quick_ho_btn.click()
    assert click_emitted == [True]
    assert ho_emitted == [a1]

    # Render dock bar dark-theme preview PNG
    dock.show()
    app.processEvents()
    dock_png = out_dir / "ingame_dock_live_preview.png"
    dock.grab().save(str(dock_png))
    assert dock_png.is_file()
    dock.close()


def test_v142_collapsed_dock_truthful_ws_and_fallback_poll() -> None:
    from pathlib import Path
    from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget

    app = QApplication.instance() or QApplication([])
    assert app is not None
    set_language("tr")

    # 1. fetch_listings_by_ids_detailed & poll_newest_listings
    seen_sorts: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path.startswith("/api/trade/fetch/"):
            return httpx.Response(429, json={"error": {"message": "Rate limit"}})
        if req.method == "POST" and req.url.path.startswith("/api/trade/search/poe2/"):
            body = json.loads(req.content.decode())
            seen_sorts.append(body.get("sort"))
            return httpx.Response(200, json={"id": "POLL_Q", "total": 327, "result": []})
        return httpx.Response(404)

    rates = CurrencyRates(league="Standard", currency_to_exalted={"exalted": 1.0, "chaos": 10.0})
    client = Trade2Client(poesessid="sess_tok", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    items, ferr = client.fetch_listings_by_ids_detailed("Standard", "Q1", ["bad1"], rates)
    assert items == []
    assert "429" in ferr

    poll_res = client.poll_newest_listings("Standard", {"query": {"name": "Painter's Servant"}, "sort": {"price": "asc"}}, rates)
    assert poll_res.total == 327
    assert seen_sorts == [{"indexed": "desc"}]

    # 2. Truthful WS auth status + diagnostics + fallback poll baseline/new/manual
    win = LiveSearchWindow()
    win.set_rates(rates)
    p1 = {
        "query": {
            "status": {"option": "available"},
            "name": "Painter's Servant",
            "type": "Runemastered Torn Gloves",
            "filters": {"type_filters": {"filters": {"rarity": {"option": "unique"}}}},
        }
    }
    wid = win.add_or_update_watch(
        "Conquerors of Wraeclast",
        "Q_PS",
        "https://pathofexile2.com/trade/search/poe2/Conquerors/Q_PS/live",
        "sess_tok",
        label="Painter's Servant",
        query_payload=p1,
        auto_open=False,
    )
    sess = win._watches[wid]

    # Connected without auth:true must NOT show green CANLI
    win._on_watch_connected(wid)
    assert sess.auth_ok is False
    assert "DOĞRULANIYOR" in win.status_pill.text()
    assert "doğrulama bekleniyor" in sess.diag_lbl.text()

    # auth:false surfaces 401 + banner
    win._on_ws_message(json.dumps({"auth": False}), watch_id=wid)
    assert sess.auth_ok is False
    assert "401" in sess.status_lbl.text()
    assert win.banner_frame.isHidden() is False

    # auth:true verifies WS -> green CANLI
    win._on_ws_message(json.dumps({"auth": True}), watch_id=wid)
    assert sess.auth_ok is True
    assert "CANLI" in win.status_pill.text()
    assert "doğrulandı" in sess.diag_lbl.text()

    # poll_btn ON/OFF unmistakable styling
    win.poll_btn.setChecked(True)
    app.processEvents()
    assert "#122A33" in win.poll_btn.styleSheet()
    assert "●" in win.poll_btn.text()
    win.poll_btn.setChecked(False)
    app.processEvents()
    assert "#141821" in win.poll_btn.styleSheet()
    assert "○" in win.poll_btn.text()
    win.poll_btn.setChecked(True)

    # ws_ids_received + report_fetch_error visible on card diagnostic line
    win._on_ws_message(json.dumps({"new": ["x1", "x2"]}), watch_id=wid)
    assert sess.ws_ids_received == 2
    assert "ID: 2" in sess.diag_lbl.text()
    win.report_fetch_error("Q_PS", "HTTP 429 rate limit")
    assert "HTTP 429" in sess.diag_lbl.text()

    # First auto-poll baseline-seeds silently (0 unread alert)
    old_lst = TradeListing(
        listing_id="ps_old",
        seller="Old#1",
        indexed="2026-12-22T20:00:00Z",
        age_text="12dk",
        original_amount=2.0,
        original_currency="chaos",
        exalted_value=20.0,
        divine_value=0.07,
        item_name="Painter's Servant (Runemastered Torn Gloves)",
        hideout_token="ht_old",
    )
    new_lst = TradeListing(
        listing_id="ps_new",
        seller="Fresh#9",
        indexed="2026-12-22T20:59:00Z",
        age_text="5sn",
        original_amount=3.0,
        original_currency="chaos",
        exalted_value=30.0,
        divine_value=0.10,
        item_name="Painter's Servant (Runemastered Torn Gloves)",
        hideout_token="ht_new",
    )
    assert win.add_polled_listings("Q_PS", [old_lst], total=327, force_show=False) == 0
    assert win.total_unread_count() == 0
    assert "327" in sess.diag_lbl.text()

    # Second auto-poll detects ps_new as real NEW drop!
    assert win.add_polled_listings("Q_PS", [new_lst, old_lst], total=328, force_show=False) == 1
    assert win.total_unread_count() == 1
    assert sess.table is not None and sess.table.rowCount() == 1
    win.close()

    # 3. Collapsed mini-dock ([PoE2 »]) shows ⚡ N! + 1-click Hideout right below it!
    dock = IngameDockWidget()
    dock.set_hud_enabled(True)
    dock.set_collapsed(True)
    app.processEvents()
    assert dock.collapsed_live_wrap.isHidden() is False
    assert dock.hud_wrap.isHidden() is True
    assert dock.collapsed_live_btn.text() == "⚡"
    assert dock.collapsed_ho_btn.isHidden() is True

    # Active watching (0 unread)
    dock.set_live_status(1, 0, None)
    assert dock.collapsed_live_btn.text() == "⚡ 1"
    assert dock.collapsed_ho_btn.isHidden() is True

    # New listing arrived while collapsed!
    ho_clicks: list[object] = []
    open_clicks: list[bool] = []
    dock.live_quick_hideout_requested.connect(ho_clicks.append)
    dock.live_search_clicked.connect(lambda: open_clicks.append(True))

    dock.set_live_status(1, 2, new_lst)
    app.processEvents()
    assert dock.collapsed_live_btn.text() == "⚡ 2!"
    assert dock.collapsed_live_btn.objectName() == "DockLivePillUnread"
    assert dock.collapsed_ho_btn.isHidden() is False
    assert dock.collapsed_ho_btn.text() == "Hideout"
    assert "Painter's Servant" in dock.collapsed_ho_btn.toolTip()

    dock.collapsed_live_btn.click()
    dock.collapsed_ho_btn.click()
    assert open_clicks == [True]
    assert ho_clicks == [new_lst]

    out_dir = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25"
    )
    dock.show()
    app.processEvents()
    col_png = out_dir / "ingame_dock_collapsed_live_preview.png"
    dock.grab().save(str(col_png))
    assert col_png.is_file()
    dock.close()



