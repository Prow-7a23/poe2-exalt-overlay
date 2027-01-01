"""PoE2 Exalt Overlay v1.66.0 unit & offscreen Qt GUI tests for Zero-Latency Auto-Hideout Snipe Mode.

Covers:
1. SavedLiveWatch.auto_hideout JSON round-trip & legacy backward compatibility (False default).
2. Trade2Client.travel_to_hideout(lst, auto_confirm_in_demand=True) with httpx.MockTransport:
   - Direct 200 {"success": True} -> 1 POST, status == "success".
   - High-demand 200 {"continue": "c_tok_1"} followed by 200 {"success": True} -> completes both
     POSTs ({"token": ...} then {"token": ..., "continue": "c_tok_1"}) in one call -> status == "success".
   - Default auto_confirm_in_demand=False stops at status == "in_demand" (1 POST).
   - Safety cap: never issues a 3rd POST even if server returns {"continue": ...} twice.
3. End-to-end PoE2OverlayController + LiveSearchWindow + LiveVerticalDockWidget under offscreen Qt:
   - 4-way UI synchronization across per-watch ⚡ Oto-HO button, Filter Studio flt_auto_ho_chk,
     top-bar auto_ho_master_btn, and LiveVerticalDockWidget.auto_ho_btn (+ live_watches.json persistence).
   - Zero-click WebSocket drop snipe (Agnar ≤ 12 chaos) executing /api/trade/fetch + /api/trade/whisper
     (with high-demand continue auto-confirmation), transitioning LiveVerticalDockWidget card to
     "auto_sent" (⚡ Oto-Gidildi), displaying ⚡ OTO-HIDEOUT feedback in LiveSearchWindow, and launching
     ZERO browser popups.
   - Post-success 6s anti-yank cooldown blocking a second drop 100ms later from yanking the player out
     of the first seller's hideout, whereas a failed/already-sold first drop (404 Item no longer available)
     imposes 0s cooldown and immediately catches the very next drop.
   - Over-cap bait listing (500 Ex on a ≤ 10 Ex watch) is never auto-teleported, and multi-item WS frames
     snipe the cheapest eligible deal within bounds.
"""

from __future__ import annotations

import json
import time
import webbrowser
from pathlib import Path
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QPushButton

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.live_watches_store import LiveWatchStore, SavedLiveWatch
from poe2_exalt_overlay.models import CurrencyRates, ItemMod, ModOrigin, ParsedItem, TradeListing
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.ui.app import PoE2OverlayController
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow
from poe2_exalt_overlay.ui.theme import DARK_QSS, ensure_fusion_style


def _get_qapp() -> QApplication:
    inst = QApplication.instance()
    if not isinstance(inst, QApplication):
        inst = QApplication([])
    ensure_fusion_style(inst)
    if not inst.styleSheet():
        inst.setStyleSheet(DARK_QSS)
    return inst


def _flush_qt(app: QApplication) -> None:
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _wait_for_workers(app: QApplication, ctrl: PoE2OverlayController, timeout_s: float = 4.0) -> None:
    pool = QThreadPool.globalInstance()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        pool.waitForDone(50)
        _flush_qt(app)
        if not ctrl._active_workers and not getattr(ctrl, "_live_fetch_in_flight", False):
            # One extra event pump so queued finished signals deliver cleanly
            _flush_qt(app)
            if not ctrl._active_workers and not getattr(ctrl, "_live_fetch_in_flight", False):
                return
    raise AssertionError(
        f"Timed out waiting for background workers: active={len(ctrl._active_workers)}, "
        f"in_flight={getattr(ctrl, '_live_fetch_in_flight', False)}"
    )


def _patch_isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.live_watches_store.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.endgame_guide.get_config_dir", lambda: tmp_path)
    # Silence background audio thread during headless offscreen tests
    monkeypatch.setattr(
        "poe2_exalt_overlay.ui.live_search_window.play_live_drop_alert",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "poe2_exalt_overlay.ui.live_search_window.stop_live_drop_alert",
        lambda *a, **kw: None,
    )


def _make_listing(
    listing_id: str = "drop_sword_1",
    *,
    item_name: str = "Agnar (Vampiric Longsword)",
    amount: float = 5.0,
    currency: str = "chaos",
    exalted_value: float = 50.0,
    seller: str = "LaChèvreCosmique#0163",
    hideout_token: str = "ho_tok_agnar_1",
) -> TradeListing:
    parsed = ParsedItem(
        raw_text=f"Item Class: Two Hand Swords\nRarity: Unique\n{item_name}",
        item_class="Two Hand Swords",
        rarity="Unique",
        name="Agnar",
        base_type="Vampiric Longsword",
        item_level=78,
        mods=[
            ItemMod(
                raw_text="245% increased Physical Damage",
                clean_text="245% increased Physical Damage",
                values=[245.0],
                origin=ModOrigin.EXPLICIT,
            )
        ],
    )
    return TradeListing(
        listing_id=listing_id,
        seller=seller,
        indexed="2026-12-30T00:50:00Z",
        age_text="1 sn",
        original_amount=amount,
        original_currency=currency,
        exalted_value=exalted_value,
        divine_value=exalted_value / 120.0,
        sale_type="securable",
        gold_fee=950,
        item_name=item_name,
        item_level=78,
        seller_url="https://pathofexile2.com/trade/search/poe2/Standard/q_agnar",
        parsed_item=parsed,
        hideout_token=hideout_token,
        whisper_token=hideout_token,
        whisper_text=f"@{seller} Hi, I would like to buy your {item_name} listed for {amount:g} {currency}",
    )


def _build_price_capped_payload(
    *,
    name: str = "",
    type_line: str = "",
    max_price: float = 12.0,
    currency: str = "chaos",
) -> dict[str, Any]:
    q: dict[str, Any] = {
        "status": {"option": "securable"},
        "filters": {
            "trade_filters": {
                "filters": {
                    "price": {"max": max_price, "option": currency},
                }
            }
        },
    }
    if name:
        q["name"] = name
    if type_line:
        q["type"] = type_line
    return {"query": q, "sort": {"price": "asc"}}


def _make_fetch_entry(
    listing_id: str,
    *,
    name: str = "Agnar",
    type_line: str = "Vampiric Longsword",
    rarity: str = "Unique",
    amount: float = 5.0,
    currency: str = "chaos",
    seller: str = "LaChèvreCosmique#0163",
    hideout_token: str = "ht_agnar_1",
) -> dict[str, Any]:
    return {
        "id": listing_id,
        "listing": {
            "account": {"name": seller},
            "indexed": "2026-12-30T00:55:00Z",
            "price": {"amount": amount, "currency": currency},
            "fee": 880,
            "method": "securable",
            "hideout_token": hideout_token,
        },
        "item": {
            "rarity": rarity,
            "name": name,
            "typeLine": type_line,
            "ilvl": 79,
            "explicitMods": [
                "260% increased Physical Damage",
                "+18% to Critical Hit Chance",
                "Leeches 8% of Physical Damage as Life",
            ],
        },
    }


def _teardown_controller(app: QApplication, ctrl: PoE2OverlayController) -> None:
    QThreadPool.globalInstance().waitForDone(2000)
    ctrl._cleanup()
    ctrl.dashboard.close()
    ctrl.overlay.close()
    ctrl.dock.close()
    ctrl.live_vertical_dock.close()
    ctrl.live_search_win.close()
    _flush_qt(app)


# =====================================================================
# 1. SavedLiveWatch.auto_hideout Round-Trip & Legacy Compatibility
# =====================================================================
def test_saved_live_watch_auto_hideout_roundtrip_and_legacy_default(tmp_path: Path) -> None:
    store_path = tmp_path / "live_watches.json"
    store = LiveWatchStore(store_path)

    default_watch = SavedLiveWatch(
        watch_id="Standard:q_default",
        league="Standard",
        query_id="q_default",
        label="Djinn Barya",
    )
    assert default_watch.auto_hideout is False
    assert default_watch.to_dict()["auto_hideout"] is False

    armed_watch = SavedLiveWatch(
        watch_id="Conquerors of Wraeclast:q_agnar",
        league="Conquerors of Wraeclast",
        query_id="q_agnar",
        live_url="https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/q_agnar/live",
        label="Agnar",
        payload=_build_price_capped_payload(name="Agnar", max_price=12.0, currency="chaos"),
        hide_above_cap=True,
        expanded=True,
        auto_hideout=True,
    )
    assert armed_watch.to_dict()["auto_hideout"] is True

    store.save([armed_watch, default_watch])
    loaded = store.load()
    assert len(loaded) == 2
    assert loaded[0].watch_id == "Conquerors of Wraeclast:q_agnar"
    assert loaded[0].auto_hideout is True
    assert loaded[1].watch_id == "Standard:q_default"
    assert loaded[1].auto_hideout is False

    # Legacy live_watches.json missing the "auto_hideout" field must default cleanly to False
    legacy_raw = {
        "version": 1,
        "watches": [
            {
                "watch_id": "Standard:q_legacy",
                "league": "Standard",
                "query_id": "q_legacy",
                "live_url": "https://pathofexile2.com/trade/search/poe2/Standard/q_legacy/live",
                "label": "Legacy Watch",
                "payload": {"query": {"status": {"option": "securable"}}},
                "hide_above_cap": False,
                "expanded": True,
            }
        ],
    }
    store_path.write_text(json.dumps(legacy_raw), encoding="utf-8")
    loaded_legacy = store.load()
    assert len(loaded_legacy) == 1
    assert loaded_legacy[0].watch_id == "Standard:q_legacy"
    assert loaded_legacy[0].auto_hideout is False

    # String boolean coercion check
    from_str_true = SavedLiveWatch.from_dict(
        {"league": "Standard", "query_id": "q_str1", "auto_hideout": "true"}
    )
    from_str_false = SavedLiveWatch.from_dict(
        {"league": "Standard", "query_id": "q_str0", "auto_hideout": "0"}
    )
    assert from_str_true is not None and from_str_true.auto_hideout is True
    assert from_str_false is not None and from_str_false.auto_hideout is False


# =====================================================================
# 2. Trade2Client.travel_to_hideout(auto_confirm_in_demand=...)
# =====================================================================
def test_travel_to_hideout_direct_success_auto_confirm_two_posts_and_legacy_default() -> None:
    valid_sess = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    posted_payloads: list[dict[str, Any]] = []
    mode = {"scenario": "direct_ok"}

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "https://pathofexile2.com/api/trade/whisper"
        assert f"POESESSID={valid_sess}" in request.headers.get("Cookie", "")
        body = json.loads(request.content.decode("utf-8"))
        posted_payloads.append(body)

        sc = mode["scenario"]
        if sc == "direct_ok":
            return httpx.Response(200, json={"success": True})
        if sc == "in_demand_then_ok":
            if "continue" not in body:
                return httpx.Response(200, json={"continue": "c_tok_1"})
            assert body["continue"] == "c_tok_1"
            return httpx.Response(200, json={"success": True})
        if sc == "infinite_continue":
            return httpx.Response(200, json={"continue": f"c_loop_{len(posted_payloads)}"})
        raise AssertionError(f"Unknown scenario: {sc}")

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=valid_sess, http_client=http_client)
    try:
        # Case A: Direct 200 {"success": True} with auto_confirm_in_demand=True -> 1 POST, status == "success"
        mode["scenario"] = "direct_ok"
        posted_payloads.clear()
        lst_direct = _make_listing("d1", hideout_token="tok_direct")
        res_direct = client.travel_to_hideout(lst_direct, auto_confirm_in_demand=True)
        assert res_direct.status == "success"
        assert posted_payloads == [{"token": "tok_direct"}]
        assert lst_direct.continue_token == ""

        # Case B: High-demand 200 {"continue": "c_tok_1"} -> 200 {"success": True}
        # Automatically completes BOTH POSTs in a single call and returns status == "success"!
        mode["scenario"] = "in_demand_then_ok"
        posted_payloads.clear()
        lst_hot = _make_listing("d2", hideout_token="tok_hot")
        res_hot = client.travel_to_hideout(lst_hot, auto_confirm_in_demand=True)
        assert res_hot.status == "success"
        assert posted_payloads == [
            {"token": "tok_hot"},
            {"token": "tok_hot", "continue": "c_tok_1"},
        ]
        assert lst_hot.continue_token == ""

        # Case C: Default auto_confirm_in_demand=False still stops at status == "in_demand" (1 POST)
        mode["scenario"] = "in_demand_then_ok"
        posted_payloads.clear()
        lst_legacy = _make_listing("d3", hideout_token="tok_legacy")
        res_legacy = client.travel_to_hideout(lst_legacy)
        assert res_legacy.status == "in_demand"
        assert res_legacy.continue_token == "c_tok_1"
        assert lst_legacy.continue_token == "c_tok_1"
        assert posted_payloads == [{"token": "tok_legacy"}]

        # Case D: Safety cap — never sends a 3rd POST if 2nd POST still returns {"continue": ...}
        mode["scenario"] = "infinite_continue"
        posted_payloads.clear()
        lst_loop = _make_listing("d4", hideout_token="tok_loop")
        res_loop = client.travel_to_hideout(lst_loop, auto_confirm_in_demand=True)
        assert len(posted_payloads) == 2
        assert posted_payloads == [
            {"token": "tok_loop"},
            {"token": "tok_loop", "continue": "c_loop_1"},
        ]
        assert res_loop.status == "in_demand"
        assert res_loop.continue_token == "c_loop_2"
    finally:
        http_client.close()


# =====================================================================
# 3. Four-Way UI Synchronization & Persistence Across Restart
# =====================================================================
def test_auto_hideout_ui_controls_four_way_sync_and_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    valid_sess = "0123456789abcdef0123456789abcdef"
    cfg = AppConfig(
        language="tr",
        league="Conquerors of Wraeclast",
        poesessid=valid_sess,
        show_ingame_dock=False,
        show_live_vertical_dock=True,
    )
    cfg.save(tmp_path / "config.json")

    ctrl = PoE2OverlayController(app, config=cfg)
    try:
        lsw: LiveSearchWindow = ctrl.live_search_win
        vdock = ctrl.live_vertical_dock
        lsw.show()
        vdock.show()
        _flush_qt(app)

        # Initial empty state: all Auto-Hideout controls disarmed
        assert lsw.flt_auto_ho_chk.isChecked() is False
        assert lsw.auto_ho_master_btn.isChecked() is False
        assert lsw.auto_ho_master_btn.text() == f"○ {t('live.auto_ho.top_off')}"
        assert vdock.is_auto_hideout_enabled() is False
        assert vdock.auto_ho_btn.isChecked() is False
        assert vdock.slim_auto_ho_btn.isChecked() is False
        assert vdock.auto_ho_btn.text() == "⚡"

        # 1) Arm Filter Studio flt_auto_ho_chk and add watch -> all 4 UI surfaces arm synchronously!
        lsw.flt_auto_ho_chk.setChecked(True)
        assert lsw.current_filter_spec().auto_hideout is True

        rates = CurrencyRates(
            league="Conquerors of Wraeclast",
            exalted_per_chaos=10.0,
            exalted_per_divine=120.0,
            currency_to_exalted={"exalted": 1.0, "chaos": 10.0, "divine": 120.0},
        )
        lsw.set_rates(rates)
        payload = _build_price_capped_payload(name="Agnar", max_price=12.0, currency="chaos")
        wid = lsw.add_or_update_watch(
            league="Conquerors of Wraeclast",
            query_id="q_agnar_sync",
            live_url="https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/q_agnar_sync/live",
            poesessid=valid_sess,
            label="Agnar",
            query_payload=payload,
            auto_open=False,
        )
        lsw._on_ws_message(json.dumps({"auth": True}), watch_id=wid)
        _flush_qt(app)

        sess = lsw._watches[wid]
        assert sess.auto_hideout is True
        assert sess.auto_ho_btn is not None
        assert sess.auto_ho_btn.isChecked() is True
        assert sess.auto_ho_btn.text() == f"● {t('live.auto_ho.watch_btn')}"
        assert lsw.auto_ho_master_btn.isChecked() is True
        assert lsw.auto_ho_master_btn.text() == f"● {t('live.auto_ho.top_on', count=1)}"
        assert vdock.is_auto_hideout_enabled() is True
        assert vdock.auto_ho_btn.isChecked() is True
        assert vdock.slim_auto_ho_btn.isChecked() is True
        assert vdock.auto_ho_btn.text() == "⚡1"

        # Watch pill on vertical dock has ⚡ prefix and autoHideout="true" property
        watch_btns = [
            w for w in vdock.watches_list_wrap.findChildren(QPushButton) if w.objectName() == "LiveWatchRowBtn"
        ]
        assert len(watch_btns) == 1
        assert "⚡ Agnar" in watch_btns[0].text()
        assert watch_btns[0].property("autoHideout") == "true"

        # clear_filters resets flt_auto_ho_chk to False, while _edit_watch restores the watch's auto_hideout!
        lsw.clear_filters()
        assert lsw.flt_auto_ho_chk.isChecked() is False
        lsw._edit_watch(wid)
        assert lsw.flt_auto_ho_chk.isChecked() is True

        # 2) Disarm via per-watch ⚡ Oto-HO button -> syncs top bar, vertical dock, watch pill & disk JSON
        sess.auto_ho_btn.click()
        _flush_qt(app)
        assert sess.auto_hideout is False
        assert sess.auto_ho_btn.isChecked() is False
        assert sess.auto_ho_btn.text() == f"○ {t('live.auto_ho.watch_btn')}"
        assert lsw.auto_ho_master_btn.isChecked() is False
        assert lsw.auto_ho_master_btn.text() == f"○ {t('live.auto_ho.top_off')}"
        assert vdock.is_auto_hideout_enabled() is False
        assert vdock.auto_ho_btn.isChecked() is False
        assert vdock.auto_ho_btn.text() == "⚡"

        saved_disk_off = LiveWatchStore(tmp_path / "live_watches.json").load()
        assert len(saved_disk_off) == 1 and saved_disk_off[0].auto_hideout is False

        # 3) Arm via LiveVerticalDockWidget.auto_ho_btn -> syncs LiveSearchWindow master, watch pill & disk JSON
        vdock.auto_ho_btn.click()
        _flush_qt(app)
        assert sess.auto_hideout is True
        assert sess.auto_ho_btn.isChecked() is True
        assert lsw.auto_ho_master_btn.isChecked() is True
        assert lsw.auto_ho_master_btn.text() == f"● {t('live.auto_ho.top_on', count=1)}"
        assert vdock.is_auto_hideout_enabled() is True
        assert vdock.auto_ho_btn.text() == "⚡1"

        saved_disk_on = LiveWatchStore(tmp_path / "live_watches.json").load()
        assert len(saved_disk_on) == 1 and saved_disk_on[0].auto_hideout is True

        # 4) Disarm via top-bar auto_ho_master_btn -> 1-click safety disarm syncs everywhere
        lsw.auto_ho_master_btn.click()
        _flush_qt(app)
        assert sess.auto_hideout is False
        assert vdock.is_auto_hideout_enabled() is False
        assert sess.auto_ho_btn.isChecked() is False

        # Re-arm via top-bar auto_ho_master_btn before testing startup restore
        lsw.auto_ho_master_btn.click()
        _flush_qt(app)
        assert sess.auto_hideout is True
        assert vdock.is_auto_hideout_enabled() is True
    finally:
        _teardown_controller(app, ctrl)

    # 5) Restart controller -> restores auto_hideout=True from live_watches.json and syncs vertical dock!
    ctrl2 = PoE2OverlayController(app, config=cfg)
    try:
        _flush_qt(app)
        assert ctrl2.live_search_win.auto_hideout_watch_count() == 1
        assert ctrl2.live_search_win.auto_ho_master_btn.isChecked() is True
        assert ctrl2.live_vertical_dock.is_auto_hideout_enabled() is True
        assert ctrl2.live_vertical_dock.auto_ho_btn.text() == "⚡1"
    finally:
        _teardown_controller(app, ctrl2)


# =====================================================================
# 4. E2E Zero-Click WS Drop Snipe, 6s Anti-Yank Cooldown, 0s Post-404 Retry & Over-Cap Bait Guard
# =====================================================================
def test_e2e_ws_drop_zero_click_auto_hideout_cooldown_404_retry_and_over_cap_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    # Spy on every possible browser launch path to assert ZERO browser popups
    opened_urls: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **kw: (opened_urls.append(str(url)), True)[1])
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        staticmethod(lambda qurl: (opened_urls.append(qurl.toString()), True)[1]),
    )

    valid_sess = "feedfacecafebeef0123456789abcdef"
    fetch_calls: list[str] = []
    whisper_calls: list[dict[str, Any]] = []

    fetch_db: dict[str, dict[str, Any]] = {
        "drop_sword_1": _make_fetch_entry(
            "drop_sword_1",
            name="Agnar",
            type_line="Vampiric Longsword",
            amount=5.0,
            currency="chaos",
            seller="LaChèvreCosmique#0163",
            hideout_token="ht_sword_1",
        ),
        "drop_sword_2": _make_fetch_entry(
            "drop_sword_2",
            name="Agnar",
            type_line="Vampiric Longsword",
            amount=6.0,
            currency="chaos",
            seller="SecondSeller#2222",
            hideout_token="ht_sword_2",
        ),
        "drop_sold_404": _make_fetch_entry(
            "drop_sold_404",
            name="Agnar",
            type_line="Vampiric Longsword",
            amount=4.0,
            currency="chaos",
            seller="TooLateSeller#0404",
            hideout_token="ht_sold_404",
        ),
        "drop_fresh_after_404": _make_fetch_entry(
            "drop_fresh_after_404",
            name="Agnar",
            type_line="Vampiric Longsword",
            amount=7.0,
            currency="chaos",
            seller="FastCatchSeller#7777",
            hideout_token="ht_fresh_after_404",
        ),
        "drop_bait_500ex": _make_fetch_entry(
            "drop_bait_500ex",
            name="Djinn Barya",
            type_line="Djinn Barya",
            rarity="Currency",
            amount=500.0,
            currency="exalted",
            seller="PriceFixerBait#9999",
            hideout_token="ht_bait_500ex",
        ),
        "drop_deal_9ex": _make_fetch_entry(
            "drop_deal_9ex",
            name="Djinn Barya",
            type_line="Djinn Barya",
            rarity="Currency",
            amount=9.0,
            currency="exalted",
            seller="DecentSeller#0009",
            hideout_token="ht_deal_9ex",
        ),
        "drop_deal_4ex": _make_fetch_entry(
            "drop_deal_4ex",
            name="Djinn Barya",
            type_line="Djinn Barya",
            rarity="Currency",
            amount=4.0,
            currency="exalted",
            seller="CheapestDeal#0004",
            hideout_token="ht_deal_4ex",
        ),
    }

    def _mock_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path.startswith("/api/trade/fetch/"):
            ids_part = req.url.path.removeprefix("/api/trade/fetch/")
            req_ids = [x.strip() for x in ids_part.split(",") if x.strip()]
            fetch_calls.append(",".join(req_ids))
            results = [fetch_db[i] for i in req_ids if i in fetch_db]
            return httpx.Response(200, json={"result": results})

        if req.method == "POST" and req.url.path == "/api/trade/whisper":
            body = json.loads(req.content.decode("utf-8"))
            whisper_calls.append(body)
            tok = body.get("token")
            if tok == "ht_sword_1":
                # High-demand weapon: requires continue token confirmation!
                if "continue" not in body:
                    return httpx.Response(200, json={"continue": "c_tok_sword_1"})
                assert body["continue"] == "c_tok_sword_1"
                return httpx.Response(200, json={"success": True})
            if tok == "ht_sold_404":
                return httpx.Response(
                    404,
                    json={"error": {"code": 2, "message": "Item no longer available."}},
                )
            return httpx.Response(200, json={"success": True})

        if req.url.path == "/character-window/get-account-name":
            return httpx.Response(200, json={"accountName": "BuyerExile#1111"})

        return httpx.Response(404, json={"error": {"message": f"Unhandled {req.url}"}})

    cfg = AppConfig(
        language="tr",
        league="Conquerors of Wraeclast",
        poesessid=valid_sess,
        show_ingame_dock=False,
        show_live_vertical_dock=True,
    )
    cfg.save(tmp_path / "config.json")

    http_client = httpx.Client(transport=httpx.MockTransport(_mock_handler), follow_redirects=True)
    ctrl = PoE2OverlayController(app, config=cfg)
    monkeypatch.setattr(ctrl, "_open_url", lambda url: opened_urls.append(str(url)))
    old_http = ctrl.trade.http
    ctrl.trade = Trade2Client(poesessid=valid_sess, http_client=http_client)
    old_http.close()

    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_chaos=10.0,
        exalted_per_divine=120.0,
        currency_to_exalted={"exalted": 1.0, "chaos": 10.0, "divine": 120.0},
    )
    ctrl._shop_rates = rates
    ctrl.live_search_win.set_rates(rates)

    try:
        lsw = ctrl.live_search_win
        vdock = ctrl.live_vertical_dock
        lsw.show()
        vdock.show()
        _flush_qt(app)

        # -----------------------------------------------------------------
        # A) Armed watch: Agnar ≤ 12 chaos (cap = 120 Ex). Simulate WS drop with ZERO clicks!
        # -----------------------------------------------------------------
        agnar_payload = _build_price_capped_payload(name="Agnar", max_price=12.0, currency="chaos")
        wid_agnar = lsw.add_or_update_watch(
            league="Conquerors of Wraeclast",
            query_id="q_agnar",
            live_url="https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/q_agnar/live",
            poesessid=valid_sess,
            label="Agnar",
            query_payload=agnar_payload,
            auto_hideout=True,
            auto_open=False,
        )
        lsw._on_ws_message(json.dumps({"auth": True}), watch_id=wid_agnar)
        _flush_qt(app)

        armed_flag, min_ex, cap_ex, snap_wid = lsw.get_auto_hideout_spec_for_query("q_agnar")
        assert armed_flag is True
        assert min_ex == 0.0
        assert cap_ex == pytest.approx(120.0)
        assert snap_wid == wid_agnar

        # Fire live WebSocket drop frame — NO user clicks!
        lsw._on_ws_message('{"result": ["drop_sword_1"], "count": 1}', watch_id=wid_agnar)
        _wait_for_workers(app, ctrl)

        assert fetch_calls == ["drop_sword_1"]
        # Both initial POST and high-demand continue confirmation POST completed automatically!
        assert whisper_calls == [
            {"token": "ht_sword_1"},
            {"token": "ht_sword_1", "continue": "c_tok_sword_1"},
        ]
        assert vdock.drop_count() == 1
        top_card = vdock._drop_cards[0]
        assert top_card.listing_id == "drop_sword_1"
        assert top_card.action_state() == "auto_sent"
        assert top_card.hideout_btn.text() == "⚡ Oto-Gidildi"
        assert "⚡ OTO-HIDEOUT" in lsw.action_lbl.text()
        assert "Agnar (Vampiric Longsword)" in lsw.action_lbl.text()
        assert "5 chaos" in lsw.action_lbl.text()
        assert "LaChèvreCosmique#0163" in lsw.action_lbl.text()
        assert opened_urls == []

        # -----------------------------------------------------------------
        # B) 6s Post-Success Anti-Yank Cooldown: 2nd drop ~100ms later does NOT yank player!
        # -----------------------------------------------------------------
        assert ctrl._auto_ho_cooldown_until > time.monotonic() + 3.0
        lsw._on_ws_message('{"result": ["drop_sword_2"], "count": 1}', watch_id=wid_agnar)
        _wait_for_workers(app, ctrl)

        # drop_sword_2 was fetched and shown in vertical dock as manual "ready", with ZERO extra whisper POSTs
        assert fetch_calls == ["drop_sword_1", "drop_sword_2"]
        assert len(whisper_calls) == 2
        assert vdock._drop_cards[0].listing_id == "drop_sword_2"
        assert vdock._drop_cards[0].action_state() == "ready"
        assert opened_urls == []

        # -----------------------------------------------------------------
        # C) Failed / Already-Sold 404 Drop Imposes 0s Cooldown -> Immediately Catches Next Drop!
        # -----------------------------------------------------------------
        with ctrl._auto_ho_lock:
            ctrl._auto_ho_cooldown_until = 0.0

        lsw._on_ws_message('{"result": ["drop_sold_404"], "count": 1}', watch_id=wid_agnar)
        _wait_for_workers(app, ctrl)

        assert fetch_calls[-1] == "drop_sold_404"
        assert whisper_calls[-1] == {"token": "ht_sold_404"}
        assert vdock._drop_cards[0].listing_id == "drop_sold_404"
        assert vdock._drop_cards[0].action_state() == "sold"
        assert ctrl._auto_ho_cooldown_until == 0.0
        assert opened_urls == []

        # Immediately (0ms wait) another weapon drops -> caught and auto-teleported right away!
        lsw._on_ws_message('{"result": ["drop_fresh_after_404"], "count": 1}', watch_id=wid_agnar)
        _wait_for_workers(app, ctrl)

        assert fetch_calls[-1] == "drop_fresh_after_404"
        assert whisper_calls[-1] == {"token": "ht_fresh_after_404"}
        assert vdock._drop_cards[0].listing_id == "drop_fresh_after_404"
        assert vdock._drop_cards[0].action_state() == "auto_sent"
        assert vdock._drop_cards[0].hideout_btn.text() == "⚡ Oto-Gidildi"
        assert "FastCatchSeller#7777" in lsw.action_lbl.text()
        assert opened_urls == []

        # -----------------------------------------------------------------
        # D) Over-Cap Bait Listing (500 Ex on a ≤ 10 Ex watch) is NEVER Auto-Teleported,
        #    and Multi-Item WS Batch Snipes Cheapest Deal Within Cap!
        # -----------------------------------------------------------------
        with ctrl._auto_ho_lock:
            ctrl._auto_ho_cooldown_until = 0.0

        djinn_payload = _build_price_capped_payload(name="Djinn Barya", max_price=10.0, currency="exalted")
        wid_djinn = lsw.add_or_update_watch(
            league="Conquerors of Wraeclast",
            query_id="q_djinn_10ex",
            live_url="https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/q_djinn_10ex/live",
            poesessid=valid_sess,
            label="Djinn Barya",
            query_payload=djinn_payload,
            hide_above_cap=True,
            auto_hideout=True,
            auto_open=False,
        )
        lsw._on_ws_message(json.dumps({"auth": True}), watch_id=wid_djinn)
        _flush_qt(app)

        whisper_count_before_bait = len(whisper_calls)
        lsw._on_ws_message('{"result": ["drop_bait_500ex"], "count": 1}', watch_id=wid_djinn)
        _wait_for_workers(app, ctrl)

        assert fetch_calls[-1] == "drop_bait_500ex"
        # ZERO whisper requests fired for 500 Ex bait on a ≤ 10 Ex watch!
        assert len(whisper_calls) == whisper_count_before_bait
        assert opened_urls == []

        # Multi-item WS frame with [500 Ex bait, 9 Ex deal, 4 Ex cheapest deal] -> snipes 4 Ex deal!
        lsw._on_ws_message(
            '{"result": ["drop_bait_500ex", "drop_deal_9ex", "drop_deal_4ex"], "count": 3}',
            watch_id=wid_djinn,
        )
        _wait_for_workers(app, ctrl)

        assert whisper_calls[-1] == {"token": "ht_deal_4ex"}
        assert "CheapestDeal#0004" in lsw.action_lbl.text()
        assert opened_urls == []
    finally:
        _teardown_controller(app, ctrl)
        http_client.close()


# =====================================================================
# 5. Poll Fallback Baseline Safety, Poll Auto-Hideout & 401 Auth Required
# =====================================================================
def test_poll_fallback_baseline_safety_new_drop_auto_hideout_and_401_auth_required(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    opened_urls: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **kw: (opened_urls.append(str(url)), True)[1])
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        staticmethod(lambda qurl: (opened_urls.append(qurl.toString()), True)[1]),
    )

    valid_sess = "aabbccddeeff00112233445566778899"
    whisper_calls: list[dict[str, Any]] = []

    def _mock_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/api/trade/whisper":
            body = json.loads(req.content.decode("utf-8"))
            whisper_calls.append(body)
            if body.get("token") == "ht_auth_401":
                return httpx.Response(
                    401,
                    json={"error": {"code": 3, "message": "Unauthorized"}},
                )
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"accountName": "PollExile#1000"})

    cfg = AppConfig(
        language="tr",
        league="Conquerors of Wraeclast",
        poesessid=valid_sess,
        show_ingame_dock=False,
        show_live_vertical_dock=True,
    )
    cfg.save(tmp_path / "config.json")

    http_client = httpx.Client(transport=httpx.MockTransport(_mock_handler), follow_redirects=True)
    ctrl = PoE2OverlayController(app, config=cfg)
    monkeypatch.setattr(ctrl, "_open_url", lambda url: opened_urls.append(str(url)))
    old_http = ctrl.trade.http
    ctrl.trade = Trade2Client(poesessid=valid_sess, http_client=http_client)
    old_http.close()

    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_chaos=10.0,
        exalted_per_divine=120.0,
        currency_to_exalted={"exalted": 1.0, "chaos": 10.0, "divine": 120.0},
    )
    ctrl._shop_rates = rates
    ctrl.live_search_win.set_rates(rates)

    try:
        lsw = ctrl.live_search_win
        vdock = ctrl.live_vertical_dock
        lsw.show()
        vdock.show()
        _flush_qt(app)

        payload = _build_price_capped_payload(name="Agnar", max_price=12.0, currency="chaos")
        wid = lsw.add_or_update_watch(
            league="Conquerors of Wraeclast",
            query_id="q_poll_agnar",
            live_url="https://pathofexile2.com/trade/search/poe2/Conquerors%20of%20Wraeclast/q_poll_agnar/live",
            poesessid=valid_sess,
            label="Agnar",
            query_payload=payload,
            auto_hideout=True,
            auto_open=False,
        )
        _flush_qt(app)
        assert wid in lsw._watches

        # 1) Initial baseline poll (even with force_show=True) seeds baseline WITHOUT auto-teleporting
        baseline_lst = _make_listing(
            "poll_baseline_1",
            amount=8.0,
            currency="chaos",
            exalted_value=80.0,
            seller="OldListingSeller#0001",
            hideout_token="ht_baseline_1",
        )
        lsw.add_polled_listings(
            "q_poll_agnar",
            [baseline_lst],
            total=1,
            force_show=True,
            all_result_ids=["poll_baseline_1"],
        )
        _wait_for_workers(app, ctrl)
        assert whisper_calls == []

        # 2) Subsequent poll finds a brand-new drop -> triggers auto_hideout_requested -> auto_sent!
        poll_drop = _make_listing(
            "poll_new_drop_1",
            amount=5.0,
            currency="chaos",
            exalted_value=50.0,
            seller="PollCatchSeller#5555",
            hideout_token="ht_poll_drop_1",
        )
        lsw.add_polled_listings(
            "q_poll_agnar",
            [poll_drop, baseline_lst],
            total=2,
            all_result_ids=["poll_new_drop_1", "poll_baseline_1"],
        )
        _wait_for_workers(app, ctrl)
        assert whisper_calls == [{"token": "ht_poll_drop_1"}]
        assert vdock._drop_cards[0].listing_id == "poll_new_drop_1"
        assert vdock._drop_cards[0].action_state() == "auto_sent"
        assert vdock._drop_cards[0].hideout_btn.text() == "⚡ Oto-Gidildi"
        assert "PollCatchSeller#5555" in lsw.action_lbl.text()
        assert opened_urls == []

        # 3) Expired POESESSID (HTTP 401) marks vertical dock card "auth_required" with ZERO browser popups
        with ctrl._auto_ho_lock:
            ctrl._auto_ho_cooldown_until = 0.0
        poll_401 = _make_listing(
            "poll_auth_401",
            amount=5.0,
            currency="chaos",
            exalted_value=50.0,
            seller="ExpiredCookieSeller#0401",
            hideout_token="ht_auth_401",
        )
        lsw.add_polled_listings(
            "q_poll_agnar",
            [poll_401, poll_drop, baseline_lst],
            total=3,
            all_result_ids=["poll_auth_401", "poll_new_drop_1", "poll_baseline_1"],
        )
        _wait_for_workers(app, ctrl)
        assert whisper_calls[-1] == {"token": "ht_auth_401"}
        assert vdock._drop_cards[0].listing_id == "poll_auth_401"
        assert vdock._drop_cards[0].action_state() == "auth_required"
        assert opened_urls == []
    finally:
        _teardown_controller(app, ctrl)
        http_client.close()

