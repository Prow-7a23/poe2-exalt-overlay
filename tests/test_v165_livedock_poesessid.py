"""PoE2 Exalt Overlay v1.65.0 unit & offscreen Qt GUI tests.

Covers:
1. AppConfig.show_live_vertical_dock load/save roundtrip & ui_layout["live_vertical_dock_pos"] persistence.
2. Trade2Client.verify_poesessid(...) with httpx.MockTransport (missing, invalid format, valid + 5m cache +
   force/cookie-change invalidation, expired 401/403/302->/login + 404 fallback, and reactive expiry on
   travel_to_hideout 401/403).
3. LiveVerticalDockWidget vertical geometry (height > width), instant drop alert + 1-click Hideout snipe,
   drop state transitions (sending/sent/in_demand/sold/auth_required), expired POESESSID renewal badge,
   and LiveSearchWindow "Dikey Bar" collapse-to-vertical-dock flow.
4. Copyable/selectable UI labels (enable_selectable_labels) on DashboardWindow POESESSID labels while
   preserving clickable custom cards (_ChoiceOptionRowFrame in Endgame) and frameless drag grips.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.models import ItemMod, ModOrigin, ParsedItem, TradeListing
from poe2_exalt_overlay.trade_client import PoeSessionCheckResult, Trade2Client
from poe2_exalt_overlay.ui.app import PoE2OverlayController
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow
from poe2_exalt_overlay.ui.live_vertical_dock import LiveVerticalDockWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS, enable_selectable_labels, ensure_fusion_style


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


def _make_sample_listing(
    listing_id: str = "drop_djinn_01",
    *,
    item_name: str = "Djinn Barya",
    rarity: str = "Currency",
    amount: float = 5.0,
    currency: str = "exalted",
    seller: str = "SanctumRunner",
    hideout_token: str = "ho_tok_test_123456",
) -> TradeListing:
    parsed = ParsedItem(
        raw_text=f"Item Class: Inscribed Ultimatum\nRarity: {rarity}\n{item_name}",
        item_class="Trial Coins",
        rarity=rarity,
        name=item_name,
        base_type=item_name,
        item_level=80,
        area_level=80,
        num_trials=4,
        mods=[
            ItemMod(
                raw_text="+25% Monster Pack Size",
                clean_text="+25% Monster Pack Size",
                values=[25.0],
                origin=ModOrigin.EXPLICIT,
            )
        ],
    )
    return TradeListing(
        listing_id=listing_id,
        seller=seller,
        indexed="2026-12-29T23:00:00Z",
        age_text="2 sn",
        original_amount=amount,
        original_currency=currency,
        exalted_value=amount if currency == "exalted" else amount * 120.0,
        divine_value=(amount / 120.0) if currency == "exalted" else amount,
        sale_type="securable",
        gold_fee=1250,
        item_name=item_name,
        item_level=80,
        seller_url="https://pathofexile2.com/trade2/search/poe2/Standard/q_djinn",
        parsed_item=parsed,
        hideout_token=hideout_token,
        whisper_token=hideout_token,
        whisper_text=f"@{seller} Hi, I would like to buy your {item_name} listed for {amount:g} {currency}",
    )


# =====================================================================
# 1. AppConfig.show_live_vertical_dock & live_vertical_dock_pos
# =====================================================================
def test_app_config_show_live_vertical_dock_and_pos_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"

    default_cfg = AppConfig()
    assert default_cfg.show_live_vertical_dock is True

    # Save False + custom live_vertical_dock_pos
    cfg_false = AppConfig(
        language="tr",
        show_ingame_dock=True,
        show_live_vertical_dock=False,
        ui_layout={
            "dock_pos": [420, 10],
            "live_vertical_dock_pos": [18, 224],
        },
    )
    cfg_false.save(cfg_file)

    loaded_false = AppConfig.load(cfg_file)
    assert loaded_false.show_live_vertical_dock is False
    assert loaded_false.ui_layout.get("live_vertical_dock_pos") == [18, 224]
    assert loaded_false.ui_layout.get("dock_pos") == [420, 10]

    # Flip back to True + updated position and round-trip
    loaded_false.show_live_vertical_dock = True
    loaded_false.ui_layout["live_vertical_dock_pos"] = [28, 312]
    loaded_false.save(cfg_file)

    loaded_true = AppConfig.load(cfg_file)
    assert loaded_true.show_live_vertical_dock is True
    assert loaded_true.ui_layout.get("live_vertical_dock_pos") == [28, 312]

    # Legacy config without show_live_vertical_dock defaults cleanly to True
    raw_legacy = json.loads(cfg_file.read_text(encoding="utf-8"))
    raw_legacy.pop("show_live_vertical_dock", None)
    cfg_file.write_text(json.dumps(raw_legacy), encoding="utf-8")
    loaded_legacy = AppConfig.load(cfg_file)
    assert loaded_legacy.show_live_vertical_dock is True

    # String boolean parsing via _BOOL_FIELDS
    raw_legacy["show_live_vertical_dock"] = "false"
    cfg_file.write_text(json.dumps(raw_legacy), encoding="utf-8")
    assert AppConfig.load(cfg_file).show_live_vertical_dock is False


# =====================================================================
# 2. Trade2Client.verify_poesessid & Reactive Expiry via MockTransport
# =====================================================================
def test_verify_poesessid_missing_and_invalid_format() -> None:
    calls: list[str] = []
    expired_events: list[PoeSessionCheckResult] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"accountName": "ShouldNotBeCalled"})

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid="", http_client=http_client)
    client.on_auth_expired = expired_events.append
    try:
        res_empty = client.verify_poesessid()
        assert res_empty.state == "missing"
        assert res_empty.is_valid is False
        assert res_empty.needs_renewal is False
        assert calls == []
        assert expired_events == []

        # Malformed short / separator cookie fails fast without network traffic
        client.set_poesessid("bad_short")
        res_bad = client.verify_poesessid()
        assert res_bad.state == "expired"
        assert res_bad.detail == "invalid_format"
        assert res_bad.needs_renewal is True
        assert calls == []
        assert len(expired_events) == 1
        assert expired_events[0].state == "expired"
    finally:
        http_client.close()


def test_verify_poesessid_valid_caching_force_and_cookie_change() -> None:
    valid_sess_1 = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    valid_sess_2 = "f0e1d2c3b4a5968778695a4b3c2d1e0f"
    seen_cookies: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        cookie_hdr = request.headers.get("Cookie", "")
        seen_cookies.append(cookie_hdr)
        assert request.url.path == "/character-window/get-account-name"
        if valid_sess_2 in cookie_hdr:
            return httpx.Response(200, json={"accountName": "SecondExile#7777"})
        return httpx.Response(200, json={"accountName": "ExileHunter#1234"})

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=valid_sess_1, http_client=http_client)
    try:
        res1 = client.verify_poesessid(force=False)
        assert res1.state == "valid"
        assert res1.is_valid is True
        assert res1.needs_renewal is False
        assert res1.account_name == "ExileHunter#1234"
        assert res1.http_status == 200
        assert len(seen_cookies) == 1
        assert client.last_poesessid_result() == res1

        # Second call within 5-minute TTL returns cached result with 0 network requests
        res_cached = client.verify_poesessid(force=False)
        assert res_cached is res1
        assert len(seen_cookies) == 1

        # force=True bypasses 5-minute cache and re-fetches
        res_forced = client.verify_poesessid(force=True)
        assert res_forced.state == "valid"
        assert res_forced.account_name == "ExileHunter#1234"
        assert len(seen_cookies) == 2

        # Changing cookie via set_poesessid invalidates cache and fetches new account
        client.set_poesessid(valid_sess_2)
        assert client.last_poesessid_result() is None
        res2 = client.verify_poesessid(force=False)
        assert res2.state == "valid"
        assert res2.account_name == "SecondExile#7777"
        assert len(seen_cookies) == 3
    finally:
        http_client.close()


@pytest.mark.parametrize(
    ("status_code", "headers", "json_body"),
    [
        (401, {}, {"error": {"message": "Unauthorized"}}),
        (403, {}, {"error": {"message": "Forbidden"}}),
        (302, {"Location": "https://www.pathofexile.com/login"}, None),
        (200, {}, {"accountName": False}),
    ],
)
def test_verify_poesessid_expired_responses_fire_on_auth_expired(
    status_code: int,
    headers: dict[str, str],
    json_body: dict[str, Any] | None,
) -> None:
    sess = "deadbeefcafebabe0123456789abcdef"
    expired_callbacks: list[PoeSessionCheckResult] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login":
            raise AssertionError("verify_poesessid must not auto-follow redirect to /login")
        if json_body is not None:
            return httpx.Response(status_code, headers=headers, json=json_body)
        return httpx.Response(status_code, headers=headers, text="")

    # Pass follow_redirects=True on httpx.Client to prove send(..., follow_redirects=False) works!
    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=sess, http_client=http_client)
    client.on_auth_expired = expired_callbacks.append
    try:
        res = client.verify_poesessid(force=True)
        assert res.state == "expired"
        assert res.is_valid is False
        assert res.needs_renewal is True
        assert res.http_status == status_code
        assert len(expired_callbacks) == 1
        assert expired_callbacks[0] is res
        cached = client.last_poesessid_result()
        assert cached is not None and cached.state == "expired"
    finally:
        http_client.close()


@pytest.mark.parametrize("whisper_http_code", [401, 403])
def test_reactive_expiry_when_hideout_teleport_returns_401_or_403(whisper_http_code: int) -> None:
    sess = "0123456789abcdef0123456789abcdef"
    expired_callbacks: list[PoeSessionCheckResult] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://pathofexile2.com/api/trade/whisper"
        return httpx.Response(
            whisper_http_code,
            json={"error": {"code": 3, "message": "Unauthorized"}},
        )

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=sess, http_client=http_client)
    client.on_auth_expired = expired_callbacks.append
    try:
        listing = _make_sample_listing()
        act = client.travel_to_hideout(listing)
        assert act.status == "auth_required"
        assert act.http_status == whisper_http_code
        assert len(expired_callbacks) == 1
        assert expired_callbacks[0].state == "expired"
        assert expired_callbacks[0].needs_renewal is True
        assert expired_callbacks[0].http_status == whisper_http_code

        last_res = client.last_poesessid_result()
        assert last_res is not None
        assert last_res.state == "expired"
        assert last_res.needs_renewal is True
    finally:
        http_client.close()


# =====================================================================
# 3. LiveVerticalDockWidget Geometry, Snipe Drop Flow & Collapse Button
# =====================================================================
def test_live_vertical_dock_geometry_drop_snipe_states_and_poesessid_alert() -> None:
    app = _get_qapp()
    set_language("tr")
    dock = LiveVerticalDockWidget()
    dock.show()
    _flush_qt(app)
    try:
        # 1) Vertical orientation (height > width) in idle expanded rail
        assert dock.height() > dock.width(), f"Expected vertical idle rail, got {dock.width()}x{dock.height()}"

        # Active watching rail also maintains vertical orientation
        dock.set_watches_summary(
            [
                {
                    "watch_id": "w_djinn",
                    "label": "Djinn Barya",
                    "active": True,
                    "connected": True,
                    "price_hint": "≤5 Ex",
                    "unread": 0,
                },
                {
                    "watch_id": "w_astra",
                    "label": "Astramentis",
                    "active": True,
                    "connected": True,
                    "price_hint": "≤12 Div",
                    "unread": 0,
                },
            ],
            active_count=2,
            total_count=2,
        )
        _flush_qt(app)
        assert dock.height() > dock.width(), f"Expected vertical active rail, got {dock.width()}x{dock.height()}"
        assert "2" in dock.status_pill_lbl.text()

        # Collapsed slim rail also maintains strict vertical orientation (height > width)
        dock.set_collapsed(True)
        _flush_qt(app)
        assert dock.is_collapsed() is True
        assert dock.width() <= 78
        assert dock.height() > dock.width(), f"Expected vertical slim rail, got {dock.width()}x{dock.height()}"

        dock.set_collapsed(False)
        _flush_qt(app)

        # 2) push_drop immediately activates alertState="unread", renders item & price,
        #    and clicking ⚡ Hideout emits hideout_requested with exact TradeListing & clears unread!
        hideout_payloads: list[TradeListing] = []
        ack_count = 0
        dock.hideout_requested.connect(hideout_payloads.append)
        dock.acknowledge_alerts_requested.connect(lambda: None)

        def _on_ack() -> None:
            nonlocal ack_count
            ack_count += 1

        dock.acknowledge_alerts_requested.connect(_on_ack)

        listing = _make_sample_listing(
            "drop_djinn_99",
            item_name="Djinn Barya",
            rarity="Currency",
            amount=5.0,
            currency="exalted",
        )
        dock.push_drop(
            listing,
            watch_label="Djinn Barya ≤5 Ex",
            watch_id="w_djinn",
            live_url="https://pathofexile2.com/trade2/search/poe2/Standard/q_djinn/live",
            mark_unread=True,
        )
        _flush_qt(app)

        assert dock.has_unread_alert() is True
        assert dock.frame.property("alertState") == "unread"
        assert dock.drop_count() == 1
        assert dock.latest_drop_listing() is listing
        assert dock.height() > dock.width()

        card = dock._drop_cards[0]
        assert "Djinn Barya" in card.item_lbl.text()
        assert card.price_lbl.text() == "5 exalted"
        assert "Hideout" in card.hideout_btn.text()
        assert card.hideout_btn.isEnabled() is True

        # Click ⚡ Hideout -> emits hideout_requested(listing) and clears unread alert
        card.hideout_btn.click()
        _flush_qt(app)
        assert hideout_payloads == [listing]
        assert hideout_payloads[0] is listing
        assert dock.has_unread_alert() is False
        assert dock.frame.property("alertState") == "none"
        assert ack_count == 1

        # 3) update_drop_state("sent") and ("sold") update the button state cleanly
        dock.update_drop_state("drop_djinn_99", "sending")
        _flush_qt(app)
        assert card.action_state() == "sending"
        assert card.hideout_btn.isEnabled() is False

        dock.update_drop_state("drop_djinn_99", "sent")
        _flush_qt(app)
        assert card.action_state() == "sent"
        assert card.hideout_btn.property("actionState") == "sent"
        assert card.hideout_btn.isEnabled() is True
        assert card.hideout_btn.text() == t("livedock.hideout_sent")

        dock.update_drop_state("drop_djinn_99", "sold")
        _flush_qt(app)
        assert card.action_state() == "sold"
        assert card.hideout_btn.property("actionState") == "sold"
        assert card.hideout_btn.isEnabled() is False
        assert card.hideout_btn.text() == t("livedock.hideout_sold")

        # 4) set_poesessid_state("expired") reveals ⚠ POESESSID Yenile button & clicking emits signal
        renew_clicks: list[bool] = []
        dock.renew_poesessid_requested.connect(lambda: renew_clicks.append(True))

        dock.set_poesessid_state("valid", account_name="ExileHunter#1234")
        _flush_qt(app)
        assert dock.poesessid_alert_btn.isHidden() is True
        assert dock.session_valid_lbl.isVisible() is True

        dock.set_poesessid_state("expired", detail="HTTP 401")
        _flush_qt(app)
        assert dock.poesessid_alert_btn.isVisible() is True
        assert dock.poesessid_alert_btn.text() == t("livedock.poesessid_expired_btn")
        assert "POESESSID" in dock.poesessid_alert_btn.text()

        dock.poesessid_alert_btn.click()
        _flush_qt(app)
        assert len(renew_clicks) == 1
    finally:
        dock.close()
        _flush_qt(app)


def test_live_search_window_vertical_bar_button_collapses_into_vertical_dock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")

    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)

    # First verify standalone LiveSearchWindow button & signal
    standalone_live = LiveSearchWindow()
    min_signals: list[bool] = []
    standalone_live.minimize_to_vertical_dock_requested.connect(lambda: min_signals.append(True))
    try:
        assert standalone_live.vertical_dock_btn.text() == t("live.top.to_vertical_dock")
        standalone_live.vertical_dock_btn.click()
        _flush_qt(app)
        assert len(min_signals) == 1
    finally:
        standalone_live.close()

    # Next verify full PoE2OverlayController collapse flow & position persistence
    cfg = AppConfig(
        language="tr",
        show_ingame_dock=False,
        show_live_vertical_dock=False,
        ui_layout={"live_vertical_dock_pos": [22, 180]},
    )
    cfg.save(tmp_path / "config.json")
    ctrl = PoE2OverlayController(app, config=cfg)
    try:
        assert ctrl.live_vertical_dock.isVisible() is False

        ctrl.live_search_win.show()
        _flush_qt(app)
        assert ctrl.live_search_win.isVisible() is True

        # Clicking "◧ Dikey Bar" hides LiveSearchWindow and shows LiveVerticalDockWidget
        ctrl.live_search_win.vertical_dock_btn.click()
        _flush_qt(app)
        assert ctrl.live_search_win.isVisible() is False
        assert ctrl.live_vertical_dock.isVisible() is True

        # Emitting position_changed persists live_vertical_dock_pos to config.json
        ctrl.live_vertical_dock.position_changed.emit(34, 260)
        _flush_qt(app)
        reloaded = AppConfig.load(tmp_path / "config.json")
        assert reloaded.ui_layout.get("live_vertical_dock_pos") == [34, 260]
    finally:
        ctrl._cleanup()
        ctrl.dashboard.close()
        ctrl.overlay.close()
        ctrl.dock.close()
        ctrl.live_vertical_dock.close()
        ctrl.live_search_win.close()
        _flush_qt(app)


# =====================================================================
# 4. Copyable / Selectable Labels & Clickable Card Safety Regression
# =====================================================================
def test_selectable_labels_enabled_on_poesessid_and_safe_on_clickable_choice_cards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")

    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.endgame_guide.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)

    cfg = AppConfig(language="tr", show_live_vertical_dock=True)
    dash = DashboardWindow(cfg)
    dash.show()
    _flush_qt(app)
    try:
        # 1) POESESSID form label, status label, expiry banner label, and guide steps label are selectable
        poesessid_form_lbl = dash._settings_form_labels["dash.set.lbl.poesessid"]
        assert bool(
            poesessid_form_lbl.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
        ), "POESESSID form label must be selectable by mouse"

        assert bool(
            dash.poesessid_guide_steps_lbl.textInteractionFlags()
            & Qt.TextInteractionFlag.TextSelectableByMouse
        ), "POESESSID guide steps label must be selectable by mouse"

        dash.set_poesessid_check_state("expired", detail="HTTP 401")
        _flush_qt(app)
        assert dash.poesessid_expired_banner.isVisible() is True
        assert bool(
            dash.poesessid_status_lbl.textInteractionFlags()
            & Qt.TextInteractionFlag.TextSelectableByMouse
        ), "poesessid_status_lbl must be selectable by mouse"
        assert bool(
            dash.poesessid_expired_banner_lbl.textInteractionFlags()
            & Qt.TextInteractionFlag.TextSelectableByMouse
        ), "poesessid_expired_banner_lbl must be selectable by mouse"

        # Clicking top banner "🔑 POESESSID Yenile" switches to Settings & opens POESESSID guide
        dash.tabs.setCurrentIndex(0)
        _flush_qt(app)
        dash.poesessid_banner_renew_btn.click()
        _flush_qt(app)
        assert dash.poesessid_guide_card.isVisible() is True

        # Transitioning to valid hides the expired banner and displays account name
        dash.set_poesessid_check_state("valid", account_name="ExileHunter#1234")
        _flush_qt(app)
        assert dash.poesessid_expired_banner.isHidden() is True
        assert "ExileHunter#1234" in dash.poesessid_status_lbl.text()

        # 2) Endgame _ChoiceOptionRowFrame clickable cards MUST NOT have selectable child QLabels
        #    so left-clicking directly on a child QLabel still selects the choice option!
        endgame_tab = dash.endgame_tab
        dash.tabs.setCurrentWidget(endgame_tab)
        endgame_tab._select_tree("abyss")
        _flush_qt(app)

        assert endgame_tab.atlas_canvas.selected_node == ("abyss", 25524)
        assert set(endgame_tab._choice_opt_refs.keys()) == {1, 2, 3}

        # Re-run enable_selectable_labels directly on endgame_tab to ensure dynamic cards stay protected
        enable_selectable_labels(endgame_tab)
        _flush_qt(app)

        for opt_idx, row_frame in endgame_tab._choice_opt_refs.items():
            child_labels = row_frame.findChildren(QLabel)
            assert child_labels, f"Expected child QLabels inside _ChoiceOptionRowFrame[{opt_idx}]"
            for child_lbl in child_labels:
                assert not bool(
                    child_lbl.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
                ), f"Child QLabel {child_lbl.text()!r} inside _ChoiceOptionRowFrame must not eat mouse clicks"

        # Simulate actual mouse clicks directly on a child QLabel inside option [1] and option [3]
        opt1_frame = endgame_tab._choice_opt_refs[1]
        opt1_label = next(lbl for lbl in opt1_frame.findChildren(QLabel) if (lbl.text() or "").strip())
        QTest.mouseClick(opt1_label, Qt.MouseButton.LeftButton)
        _flush_qt(app)
        assert endgame_tab.atlas_canvas.active_choice("abyss", 25524) == 1

        opt3_frame = endgame_tab._choice_opt_refs[3]
        opt3_label = next(lbl for lbl in opt3_frame.findChildren(QLabel) if (lbl.text() or "").strip())
        QTest.mouseClick(opt3_label, Qt.MouseButton.LeftButton)
        _flush_qt(app)
        assert endgame_tab.atlas_canvas.active_choice("abyss", 25524) == 3

        # Direct mouseClick on the _ChoiceOptionRowFrame itself also works
        QTest.mouseClick(endgame_tab._choice_opt_refs[2], Qt.MouseButton.LeftButton)
        _flush_qt(app)
        assert endgame_tab.atlas_canvas.active_choice("abyss", 25524) == 2

        # 3) Frameless LiveVerticalDockWidget & drag grip labels remain protected
        vdock = LiveVerticalDockWidget()
        try:
            assert enable_selectable_labels(vdock) == 0
            for grip_lbl in (vdock.grip_dots_lbl, vdock.brand_title_lbl, vdock.slim_grip_lbl):
                assert not bool(
                    grip_lbl.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
                )
        finally:
            vdock.close()
    finally:
        dash.close()
        _flush_qt(app)


def test_verify_poesessid_my_account_fallback_and_rate_limit() -> None:
    sess = "99887766554433221100aabbccddeeff"
    mode = {"account_html": '<a href="/logout">Logout</a>', "status": 200}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/character-window/get-account-name":
            if mode["status"] == 429:
                return httpx.Response(429, headers={"Retry-After": "10"})
            return httpx.Response(404, text="Not Found")
        if request.url.path == "/my-account":
            return httpx.Response(200, text=str(mode["account_html"]))
        raise AssertionError(f"Unexpected URL: {request.url}")

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=sess, http_client=http_client)
    try:
        # 404 on primary -> 200 /my-account containing /logout -> valid
        res_valid = client.verify_poesessid(force=True)
        assert res_valid.state == "valid"
        assert res_valid.is_valid is True

        # 404 on primary -> 200 /my-account containing /login form -> expired
        mode["account_html"] = '<form action="/login" method="post"></form>'
        res_exp = client.verify_poesessid(force=True)
        assert res_exp.state == "expired"
        assert res_exp.needs_renewal is True

        # 429 -> rate_limited (not marked expired)
        mode["status"] = 429
        res_rl = client.verify_poesessid(force=True)
        assert res_rl.state == "rate_limited"
        assert res_rl.needs_renewal is False
    finally:
        http_client.close()


def test_live_vertical_dock_collapsed_auto_peek_max_three_drops_and_dashboard_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")

    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.endgame_guide.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)

    dock = LiveVerticalDockWidget()
    dock.show()
    _flush_qt(app)
    try:
        # Collapse into ultra-slim vertical strip, then push 4 unread drops:
        # dock auto-peeks expanded drop stack & trims oldest beyond 3 cards!
        dock.set_collapsed(True)
        _flush_qt(app)
        assert dock.slim_wrap.isVisible() is True
        assert dock.expanded_wrap.isVisible() is False

        for idx in range(4):
            dock.push_drop(
                _make_sample_listing(
                    f"drop_{idx}",
                    item_name=f"Astramentis #{idx}",
                    rarity="Unique",
                    amount=10.0 + idx,
                    currency="divine",
                ),
                mark_unread=True,
            )
        _flush_qt(app)

        assert dock.drop_count() == 3
        assert [c.listing_id for c in dock._drop_cards] == ["drop_3", "drop_2", "drop_1"]
        assert dock.expanded_wrap.isVisible() is True
        assert dock.drops_box.isVisible() is True
        assert dock.height() > dock.width()

        # Verify in_demand and auth_required button states
        dock.update_drop_state("drop_3", "in_demand")
        _flush_qt(app)
        assert dock._drop_cards[0].hideout_btn.text() == t("livedock.hideout_confirm")
        assert dock._drop_cards[0].hideout_btn.isEnabled() is True

        renew_emitted: list[bool] = []
        dock.renew_poesessid_requested.connect(lambda: renew_emitted.append(True))
        dock.update_drop_state("drop_3", "auth_required")
        _flush_qt(app)
        dock._drop_cards[0].hideout_btn.click()
        _flush_qt(app)
        assert len(renew_emitted) == 1
    finally:
        dock.close()

    # Verify DashboardWindow show_live_vertical_dock_chk & layout preservation
    cfg = AppConfig(
        language="tr",
        show_live_vertical_dock=False,
        ui_layout={"live_vertical_dock_pos": [16, 196]},
    )
    dash = DashboardWindow(cfg)
    saved_payloads: list[dict[str, Any]] = []
    dash.settings_saved.connect(saved_payloads.append)
    try:
        assert dash.show_live_vertical_dock_chk.isChecked() is False
        dash.show_live_vertical_dock_chk.setChecked(True)
        dash._save_settings()
        assert saved_payloads and saved_payloads[-1]["show_live_vertical_dock"] is True
        captured = dash.capture_ui_layout()
        assert captured.get("live_vertical_dock_pos") == [16, 196]
    finally:
        dash.close()
        _flush_qt(app)

