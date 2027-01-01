"""PoE2 Exalt Overlay v1.65.0 – v1.66.1 unit & offscreen Qt GUI tests.

Covers:
1. AppConfig.show_live_vertical_dock load/save roundtrip & ui_layout["live_vertical_dock_pos"] persistence.
2. Trade2Client.verify_poesessid(...) via POST https://pathofexile2.com/api/trade/whisper with httpx.MockTransport:
   - Missing & invalid format fast-fail.
   - Authenticated pathofexile2.com POESESSID (HTTP 400 Invalid query, HTTP 404 Resource not found, HTTP 422, HTTP 200)
     -> state == "valid" (zero unrecognized_account_page), 10-minute (_SESSION_CACHE_TTL_S = 600.0) cache,
     force/cookie-change invalidation, and self.http.cookies always kept empty.
   - Expired / anonymous POESESSID (HTTP 401 {"error":{"code":8,"message":"Unauthorized"}} with
     Set-Cookie: POESESSID=anon123) -> state == "expired", detail == "anonymous_or_expired", self.http.cookies cleared.
   - Cloudflare HTTP 403 HTML challenge -> state == "network_error" (does NOT falsely mark POESESSID expired),
     and travel_to_hideout / LiveSearchWindow HTTP 403 does NOT falsely mark POESESSID expired while HTTP 401 DOES.
3. Auto-save on clicking "✓ Kontrol Et" in DashboardWindow Settings (saves to config.poesessid, updates
   trade.poesessid & live_search_win._poesessid, clears stale HTTP 401 badges on paused watches, and clears
   red expired banners everywhere).
4. DashboardWindow Settings _poesessid_row_box zero right-edge clipping at narrow/medium widths (w = 960, 1040, 1060).
5. 5-Way Easy Open/Close for Left Vertical Mini-Bar (LiveVerticalDockWidget ✕ close_btn / slim_close_btn,
   IngameDockWidget ◧ live_vdock_toggle_btn, DashboardWindow show_live_vertical_dock_chk, System Tray
   _act_toggle_live_vdock, LiveSearchWindow ◧ Dikey Bar) + smart non-obstructing auto-hide while DashboardWindow is open.
6. LiveVerticalDockWidget vertical geometry (height > width), instant drop alert + 1-click Hideout snipe,
   drop state transitions, and copyable/selectable UI labels safety.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QBoxLayout, QLabel

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.models import ItemMod, ModOrigin, ParsedItem, TradeListing
from poe2_exalt_overlay.trade_client import (
    _SESSION_CACHE_TTL_S,
    PoeSessionCheckResult,
    Trade2Client,
)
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


def _wait_for_workers(app: QApplication, ctrl: PoE2OverlayController, timeout_s: float = 4.0) -> None:
    pool = QThreadPool.globalInstance()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        pool.waitForDone(50)
        _flush_qt(app)
        if not ctrl._active_workers and not getattr(ctrl, "_live_fetch_in_flight", False):
            _flush_qt(app)
            if not ctrl._active_workers and not getattr(ctrl, "_live_fetch_in_flight", False):
                return
    raise AssertionError(
        f"Timed out waiting for background workers: active={len(ctrl._active_workers)}"
    )


def _patch_isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.live_watches_store.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.endgame_guide.get_config_dir", lambda: tmp_path)


def _teardown_controller(app: QApplication, ctrl: PoE2OverlayController) -> None:
    QThreadPool.globalInstance().waitForDone(2000)
    ctrl._cleanup()
    ctrl.dashboard.close()
    ctrl.overlay.close()
    ctrl.dock.close()
    ctrl.live_vertical_dock.close()
    ctrl.live_search_win.close()
    _flush_qt(app)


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
# 2. Trade2Client.verify_poesessid via POST /api/trade/whisper & Cloudflare 403 Guard
# =====================================================================
def test_verify_poesessid_missing_and_invalid_format() -> None:
    calls: list[str] = []
    expired_events: list[PoeSessionCheckResult] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"success": True})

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


def test_verify_poesessid_valid_whisper_probe_10min_caching_and_empty_cookie_jar() -> None:
    assert _SESSION_CACHE_TTL_S == 600.0

    valid_sess_400 = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    valid_sess_404 = "b2c3d4e5f60718293a4b5c6d7e8f90a1"
    valid_sess_200 = "f0e1d2c3b4a5968778695a4b3c2d1e0f"
    seen_requests: list[tuple[str, str, str, dict[str, Any]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        cookie_hdr = request.headers.get("Cookie", "")
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append((request.method, str(request.url), cookie_hdr, body))
        assert request.method == "POST"
        assert str(request.url) == "https://pathofexile2.com/api/trade/whisper"
        assert body == {"token": "poe2_session_check"}
        assert request.headers.get("Origin") == "https://pathofexile2.com"
        assert request.headers.get("X-Requested-With") == "XMLHttpRequest"

        if valid_sess_404 in cookie_hdr:
            return httpx.Response(
                404,
                headers={"Set-Cookie": "POESESSID=stray_cookie_404; Path=/; HttpOnly"},
                json={"error": {"code": 6, "message": "Resource not found"}},
            )
        if valid_sess_200 in cookie_hdr:
            return httpx.Response(
                200,
                headers={"Set-Cookie": "POESESSID=stray_cookie_200; Path=/; HttpOnly"},
                json={"accountName": "SecondExile#7777"},
            )
        return httpx.Response(
            400,
            headers={"Set-Cookie": "POESESSID=stray_cookie_400; Path=/; HttpOnly"},
            json={"error": {"code": 2, "message": "Invalid query"}},
        )

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    http_client.cookies.set("POESESSID", "preexisting_anon_cookie")
    client = Trade2Client(poesessid=valid_sess_400, http_client=http_client)
    try:
        # __init__ immediately clears preexisting cookies in self.http.cookies
        assert len(client.http.cookies) == 0

        # 1) HTTP 400 {"error":{"code":2,"message":"Invalid query"}} -> authenticated valid!
        res1 = client.verify_poesessid(force=False)
        assert res1.state == "valid"
        assert res1.is_valid is True
        assert res1.needs_renewal is False
        assert res1.http_status == 400
        assert res1.detail == "trade2_whisper_auth_ok"
        assert "unrecognized_account_page" not in res1.detail
        assert len(seen_requests) == 1
        assert len(client.http.cookies) == 0
        assert client.last_poesessid_result() == res1

        # 2) Cached for 10 minutes (600s): even 9 minutes (540s) later, 0 extra HTTP requests!
        with client._lock:
            client._last_session_check = (
                valid_sess_400,
                PoeSessionCheckResult(
                    state="valid",
                    checked_at=time.time() - 540.0,
                    http_status=400,
                    detail="trade2_whisper_auth_ok",
                ),
            )
        res_cached_9m = client.verify_poesessid(force=False)
        assert res_cached_9m.state == "valid"
        assert len(seen_requests) == 1

        # After >10 minutes (605s), cache expires and re-verifies cleanly
        with client._lock:
            client._last_session_check = (
                valid_sess_400,
                PoeSessionCheckResult(
                    state="valid",
                    checked_at=time.time() - 605.0,
                    http_status=400,
                    detail="trade2_whisper_auth_ok",
                ),
            )
        res_reprobed = client.verify_poesessid(force=False)
        assert res_reprobed.state == "valid"
        assert len(seen_requests) == 2
        assert len(client.http.cookies) == 0

        # 3) force=True bypasses 10-minute cache
        res_forced = client.verify_poesessid(force=True)
        assert res_forced.state == "valid"
        assert len(seen_requests) == 3

        # 4) HTTP 404 {"error":{"code":6,"message":"Resource not found"}} -> authenticated valid!
        client.set_poesessid(valid_sess_404)
        assert client.last_poesessid_result() is None
        res_404 = client.verify_poesessid(force=False)
        assert res_404.state == "valid"
        assert res_404.http_status == 404
        assert res_404.detail == "trade2_whisper_auth_ok"
        assert "unrecognized_account_page" not in res_404.detail
        assert len(seen_requests) == 4
        assert len(client.http.cookies) == 0

        # 5) HTTP 200 JSON response -> authenticated valid!
        client.set_poesessid(valid_sess_200)
        res_200 = client.verify_poesessid(force=False)
        assert res_200.state == "valid"
        assert res_200.http_status == 200
        assert res_200.account_name == "SecondExile#7777"
        assert len(seen_requests) == 5
        assert len(client.http.cookies) == 0
    finally:
        http_client.close()


@pytest.mark.parametrize(
    ("status_code", "headers", "json_body", "expected_detail"),
    [
        (
            401,
            {"Set-Cookie": "POESESSID=anon123; Path=/; Secure; HttpOnly"},
            {"error": {"code": 8, "message": "Unauthorized"}},
            "anonymous_or_expired",
        ),
        (
            401,
            {},
            {"error": {"code": 8, "message": "Unauthorized"}},
            "Unauthorized",
        ),
        (
            400,
            {},
            {"error": {"code": 8, "message": "Unauthorized"}},
            "Unauthorized",
        ),
        (
            302,
            {"Location": "https://pathofexile2.com/login"},
            None,
            "redirect:https://pathofexile2.com/login",
        ),
        (
            200,
            {},
            {"accountName": False},
            "account_name_false",
        ),
    ],
)
def test_verify_poesessid_expired_responses_fire_on_auth_expired_and_clear_cookie_jar(
    status_code: int,
    headers: dict[str, str],
    json_body: dict[str, Any] | None,
    expected_detail: str,
) -> None:
    sess = "deadbeefcafebabe0123456789abcdef"
    expired_callbacks: list[PoeSessionCheckResult] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login":
            raise AssertionError("verify_poesessid must not auto-follow redirect to /login")
        assert str(request.url) == "https://pathofexile2.com/api/trade/whisper"
        if json_body is not None:
            return httpx.Response(status_code, headers=headers, json=json_body)
        return httpx.Response(status_code, headers=headers, text="")

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=sess, http_client=http_client)
    client.on_auth_expired = expired_callbacks.append
    try:
        res = client.verify_poesessid(force=True)
        assert res.state == "expired"
        assert res.is_valid is False
        assert res.needs_renewal is True
        assert res.http_status == status_code
        assert res.detail == expected_detail
        assert len(client.http.cookies) == 0
        assert len(expired_callbacks) == 1
        assert expired_callbacks[0] is res
        cached = client.last_poesessid_result()
        assert cached is not None and cached.state == "expired"
    finally:
        http_client.close()


def test_cloudflare_403_does_not_falsely_expire_poesessid_while_401_does() -> None:
    app = _get_qapp()
    set_language("tr")

    sess = "0123456789abcdef0123456789abcdef"
    expired_callbacks: list[PoeSessionCheckResult] = []
    mode: dict[str, Any] = {"kind": "cf_403"}

    def _handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://pathofexile2.com/api/trade/whisper"
        kind = mode["kind"]
        if kind == "cf_403":
            return httpx.Response(
                403,
                headers={
                    "Content-Type": "text/html; charset=UTF-8",
                    "Set-Cookie": "__cf_bm=cf_token_123; Path=/; HttpOnly",
                },
                text="<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>Cloudflare</body></html>",
            )
        if kind == "rate_429":
            return httpx.Response(429, headers={"Retry-After": "10"}, json={"error": {"code": 4, "message": "Rate limit"}})
        if kind == "unauth_401":
            return httpx.Response(
                401,
                headers={"Set-Cookie": "POESESSID=anon_rotated_99; Path=/; HttpOnly"},
                json={"error": {"code": 8, "message": "Unauthorized"}},
            )
        raise AssertionError(f"Unknown mock mode: {kind}")

    http_client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    client = Trade2Client(poesessid=sess, http_client=http_client)
    client.on_auth_expired = expired_callbacks.append
    try:
        # 1) verify_poesessid encountering Cloudflare 403 HTML challenge -> network_error (NOT expired!)
        res_cf = client.verify_poesessid(force=True)
        assert res_cf.state == "network_error"
        assert res_cf.http_status == 403
        assert res_cf.needs_renewal is False
        assert expired_callbacks == []
        assert len(client.http.cookies) == 0
        last_after_cf = client.last_poesessid_result()
        assert last_after_cf is None or last_after_cf.state != "expired"

        # 2) verify_poesessid encountering HTTP 429 -> rate_limited (NOT expired!)
        mode["kind"] = "rate_429"
        res_rl = client.verify_poesessid(force=True)
        assert res_rl.state == "rate_limited"
        assert res_rl.needs_renewal is False
        assert expired_callbacks == []

        # 3) travel_to_hideout encountering Cloudflare 403 -> status == "auth_required",
        #    but MUST NOT mark POESESSID expired!
        mode["kind"] = "cf_403"
        listing = _make_sample_listing()
        act_403 = client.travel_to_hideout(listing)
        assert act_403.status == "auth_required"
        assert act_403.http_status == 403
        assert expired_callbacks == []
        assert len(client.http.cookies) == 0
        last_after_ho_403 = client.last_poesessid_result()
        assert last_after_ho_403 is None or last_after_ho_403.state != "expired"

        # 4) travel_to_hideout encountering genuine HTTP 401 -> DOES mark POESESSID expired & clears cookie jar!
        mode["kind"] = "unauth_401"
        act_401 = client.travel_to_hideout(listing)
        assert act_401.status == "auth_required"
        assert act_401.http_status == 401
        assert len(expired_callbacks) == 1
        assert expired_callbacks[0].state == "expired"
        assert expired_callbacks[0].needs_renewal is True
        assert expired_callbacks[0].http_status == 401
        assert len(client.http.cookies) == 0
        last_after_ho_401 = client.last_poesessid_result()
        assert last_after_ho_401 is not None and last_after_ho_401.state == "expired"
    finally:
        http_client.close()

    # 5) LiveSearchWindow._notify_auth_expired(403) does NOT mark POESESSID expired, while 401 DOES
    lsw = LiveSearchWindow()
    auth_signals: list[tuple[int, str]] = []
    lsw.auth_expired_detected.connect(lambda code, reason: auth_signals.append((code, reason)))
    try:
        lsw.set_poesessid(sess)
        lsw._notify_auth_expired(403, "HTTP 403")
        _flush_qt(app)
        assert lsw._poesessid_expired_banner_active is False
        assert auth_signals == []

        lsw._notify_auth_expired(401, "HTTP 401")
        _flush_qt(app)
        assert lsw._poesessid_expired_banner_active is True
        assert len(auth_signals) == 1 and auth_signals[0][0] == 401
    finally:
        lsw.close()
        _flush_qt(app)


# =====================================================================
# 3. v1.66.1 Auto-Save on "✓ Kontrol Et", Settings Zero-Clipping & 5-Way Left Vertical Mini-Bar
# =====================================================================
def test_poesessid_check_btn_auto_saves_and_clears_stale_401_and_banners_everywhere(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    old_expired_sess = "deadbeefcafebabe0123456789abcdef"
    fresh_valid_sess = "11223344556677889900aabbccddeeff"
    probe_cookies: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        cookie_hdr = request.headers.get("Cookie", "")
        probe_cookies.append(cookie_hdr)
        if fresh_valid_sess in cookie_hdr:
            return httpx.Response(
                400,
                headers={"Set-Cookie": "POESESSID=anon_ignored; Path=/; HttpOnly"},
                json={"error": {"code": 2, "message": "Invalid query"}},
            )
        return httpx.Response(
            401,
            headers={"Set-Cookie": "POESESSID=anon_expired; Path=/; HttpOnly"},
            json={"error": {"code": 8, "message": "Unauthorized"}},
        )

    cfg = AppConfig(
        language="tr",
        poesessid=old_expired_sess,
        show_ingame_dock=False,
        show_live_vertical_dock=True,
    )
    cfg.save(tmp_path / "config.json")

    ctrl = PoE2OverlayController(app, config=cfg)
    mock_http = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=True)
    old_http = ctrl.trade.http
    ctrl.trade.http = mock_http
    try:
        ctrl.dashboard.show()
        ctrl.live_search_win.show()
        _flush_qt(app)

        # Create a paused watch in LiveSearchWindow carrying a stale HTTP 401 badge & error
        wid = ctrl.live_search_win.add_or_update_watch(
            "Standard",
            "q_djinn_401",
            "https://pathofexile2.com/trade/search/poe2/Standard/q_djinn_401/live",
            old_expired_sess,
            label="Djinn Barya",
            auto_open=False,
        )
        sess_watch = ctrl.live_search_win._watches[wid]
        sess_watch.status_text = "HTTP 401"
        sess_watch.status_color = "#F87171"
        sess_watch.last_ws_error = "HTTP 401"
        ctrl.live_search_win._last_explicit_status = ("HTTP 401", "#F87171")
        ctrl.live_search_win._refresh_watch_header(sess_watch)

        # Trigger expired check on old POESESSID so red banners appear across all 3 surfaces
        ctrl.verify_poesessid_async(old_expired_sess, force=True, user_initiated=False)
        _wait_for_workers(app, ctrl)

        assert ctrl.dashboard.poesessid_expired_banner.isVisible() is True
        assert ctrl.live_search_win._poesessid_expired_banner_active is True
        assert ctrl.live_search_win.banner_frame.isVisible() is True
        assert ctrl.live_vertical_dock.poesessid_alert_btn.isHidden() is False
        assert sess_watch.status_lbl is not None and sess_watch.status_lbl.text() == "HTTP 401"

        # Now user opens Settings, pastes a fresh valid POESESSID into dashboard.poesessid_edit,
        # and clicks "✓ Kontrol Et" (poesessid_check_btn) WITHOUT clicking "Kaydet" (poesessid_save_btn)!
        ctrl.dashboard.open_settings_tab()
        _flush_qt(app)
        ctrl.dashboard.poesessid_edit.setText(fresh_valid_sess)
        ctrl.dashboard.poesessid_check_btn.click()
        _wait_for_workers(app, ctrl)

        # 1) Auto-saved to config (in memory & on disk), Trade2Client, and LiveSearchWindow!
        assert ctrl.config.poesessid == fresh_valid_sess
        assert AppConfig.load(tmp_path / "config.json").poesessid == fresh_valid_sess
        assert ctrl.trade.poesessid == fresh_valid_sess
        assert ctrl.live_search_win._poesessid == fresh_valid_sess
        assert len(ctrl.trade.http.cookies) == 0

        # 2) Stale HTTP 401 badge/error on paused watch in LiveSearchWindow is cleared!
        assert sess_watch.last_ws_error == ""
        assert sess_watch.status_text == t("live.status.stopped")
        assert sess_watch.status_lbl.text() == t("live.status.stopped")
        assert ctrl.live_search_win._last_explicit_status[0] == t("live.status.stopped")

        # 3) Red expired banners cleared everywhere + emerald auto-saved feedback shown!
        assert ctrl.dashboard.poesessid_expired_banner.isHidden() is True
        assert ctrl.dashboard.poesessid_status_lbl.isVisible() is True
        assert ctrl.dashboard.poesessid_status_lbl.text() == t("poesessid.auto_saved_valid")
        assert ctrl.live_search_win._poesessid_expired_banner_active is False
        assert ctrl.live_search_win.banner_frame.isHidden() is True
        assert ctrl.live_search_win.settings_btn.text() == t("live.btn.settings")
        assert ctrl.live_vertical_dock.poesessid_alert_btn.isHidden() is True

        # 4) Periodic background check skips HTTP probe while a watch has connected=True & auth_ok=True
        before_cnt = len(probe_cookies)
        sess_watch.connected = True
        sess_watch.auth_ok = True
        ctrl._on_poesessid_periodic_check()
        _wait_for_workers(app, ctrl)
        assert len(probe_cookies) == before_cnt
        sess_watch.connected = False
        sess_watch.auth_ok = False
    finally:
        old_http.close()
        mock_http.close()
        _teardown_controller(app, ctrl)


@pytest.mark.parametrize("window_width", [960, 1040, 1060])
def test_settings_poesessid_row_box_zero_clipping_at_narrow_and_medium_widths(
    window_width: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    cfg = AppConfig(language="tr", show_live_vertical_dock=True)
    dash = DashboardWindow(cfg)
    dash.resize(window_width, 840)
    dash.show()
    _flush_qt(app)
    try:
        # Open Settings tab and scroll POESESSID section into view
        dash.focus_poesessid_settings(open_guide=False)
        dash.resize(window_width, 840)
        _flush_qt(app)

        assert dash._poesessid_row_box.direction() == QBoxLayout.Direction.TopToBottom

        controls = [
            ("poesessid_edit", dash.poesessid_edit),
            ("poesessid_eye_btn", dash.poesessid_eye_btn),
            ("poesessid_help_btn", dash.poesessid_help_btn),
            ("poesessid_check_btn", dash.poesessid_check_btn),
            ("poesessid_save_btn", dash.poesessid_save_btn),
        ]
        for name, widget in controls:
            assert widget.isVisible() is True, f"{name} must be visible at width={window_width}"
            assert widget.width() > 0 and widget.height() > 0
            tl = widget.mapTo(dash, QPoint(0, 0))
            br = widget.mapTo(dash, QPoint(widget.width(), widget.height()))
            assert tl.x() >= 0, f"{name} clipped on left edge ({tl.x()}) at width={window_width}"
            assert br.x() <= dash.width(), (
                f"{name} clipped on right edge ({br.x()} > {dash.width()}) at width={window_width}"
            )

        # Verify the 3 stacked action buttons sit below poesessid_edit without horizontal overlap
        edit_bottom = dash.poesessid_edit.mapTo(dash, QPoint(0, dash.poesessid_edit.height())).y()
        help_tl = dash.poesessid_help_btn.mapTo(dash, QPoint(0, 0))
        help_br = dash.poesessid_help_btn.mapTo(
            dash, QPoint(dash.poesessid_help_btn.width(), dash.poesessid_help_btn.height())
        )
        check_tl = dash.poesessid_check_btn.mapTo(dash, QPoint(0, 0))
        check_br = dash.poesessid_check_btn.mapTo(
            dash, QPoint(dash.poesessid_check_btn.width(), dash.poesessid_check_btn.height())
        )
        save_tl = dash.poesessid_save_btn.mapTo(dash, QPoint(0, 0))

        assert help_tl.y() >= edit_bottom
        assert help_br.x() <= check_tl.x()
        assert check_br.x() <= save_tl.x()
    finally:
        dash.close()
        _flush_qt(app)


def test_five_way_left_vertical_minibar_open_close_and_dashboard_smart_visibility(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

    cfg = AppConfig(
        language="tr",
        show_ingame_dock=True,
        show_live_vertical_dock=True,
    )
    cfg.save(tmp_path / "config.json")

    ctrl = PoE2OverlayController(app, config=cfg)
    ctrl._dock_watch_timer.stop()
    try:
        _flush_qt(app)
        # Dashboard starts hidden -> LiveVerticalDockWidget is visible & all toggles are checked
        assert ctrl.dashboard.isVisible() is False
        assert ctrl.live_vertical_dock.isVisible() is True
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is True
        assert ctrl.dock.is_live_vertical_dock_enabled() is True
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is True
        assert ctrl._act_toggle_live_vdock.isChecked() is True

        # -----------------------------------------------------------------
        # Way 1a: Clicking ✕ (close_btn) on expanded LiveVerticalDockWidget
        # -----------------------------------------------------------------
        ctrl.live_vertical_dock.close_btn.click()
        _flush_qt(app)
        assert ctrl.live_vertical_dock.isVisible() is False
        assert ctrl.config.show_live_vertical_dock is False
        assert AppConfig.load(tmp_path / "config.json").show_live_vertical_dock is False
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is False
        assert ctrl.dock.is_live_vertical_dock_enabled() is False
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is False
        assert ctrl._act_toggle_live_vdock.isChecked() is False

        # -----------------------------------------------------------------
        # Way 2: Clicking ◧ (live_vdock_toggle_btn) on top horizontal IngameDockWidget
        # -----------------------------------------------------------------
        ctrl.dock.show()
        _flush_qt(app)
        assert ctrl.dock.live_vdock_toggle_btn.isVisible() is True
        ctrl.dock.live_vdock_toggle_btn.click()
        _flush_qt(app)
        assert ctrl.config.show_live_vertical_dock is True
        assert AppConfig.load(tmp_path / "config.json").show_live_vertical_dock is True
        assert ctrl.live_vertical_dock.isVisible() is True
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is True
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is True
        assert ctrl._act_toggle_live_vdock.isChecked() is True

        # Top dock ◧ toggle remains visible and functional in collapsed top-dock mode too
        ctrl.dock.set_collapsed(True)
        _flush_qt(app)
        assert ctrl.dock.live_vdock_toggle_btn.isVisible() is True
        ctrl.dock.set_collapsed(False)
        _flush_qt(app)

        # -----------------------------------------------------------------
        # Way 1b: Clicking ✕ (slim_close_btn) on collapsed LiveVerticalDockWidget
        # -----------------------------------------------------------------
        ctrl.live_vertical_dock.set_collapsed(True)
        _flush_qt(app)
        assert ctrl.live_vertical_dock.slim_close_btn.isVisible() is True
        ctrl.live_vertical_dock.slim_close_btn.click()
        _flush_qt(app)
        assert ctrl.live_vertical_dock.isVisible() is False
        assert ctrl.config.show_live_vertical_dock is False
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is False
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is False
        assert ctrl._act_toggle_live_vdock.isChecked() is False
        ctrl.live_vertical_dock.set_collapsed(False)

        # -----------------------------------------------------------------
        # Way 3: Checking show_live_vertical_dock_chk in DashboardWindow Settings
        #        + Smart Non-Obstruction while DashboardWindow is open!
        # -----------------------------------------------------------------
        ctrl.show_dashboard()
        _flush_qt(app)
        assert ctrl.dashboard.isVisible() is True
        assert ctrl.live_vertical_dock.isVisible() is False

        ctrl.dashboard.show_live_vertical_dock_chk.setChecked(True)
        _flush_qt(app)
        assert ctrl.config.show_live_vertical_dock is True
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is True
        assert ctrl._act_toggle_live_vdock.isChecked() is True
        # Smart non-obstruction: stays hidden while DashboardWindow is open so it never covers Settings!
        assert ctrl.live_vertical_dock.isVisible() is False

        # As soon as DashboardWindow closes, LiveVerticalDockWidget appears automatically!
        ctrl.toggle_dashboard_overlay()
        _flush_qt(app)
        assert ctrl.dashboard.isVisible() is False
        assert ctrl.live_vertical_dock.isVisible() is True

        # Re-opening DashboardWindow hides LiveVerticalDockWidget automatically, and hiding restores it!
        ctrl.show_dashboard()
        _flush_qt(app)
        assert ctrl.live_vertical_dock.isVisible() is False
        ctrl.dashboard.hide()
        _flush_qt(app)
        assert ctrl.live_vertical_dock.isVisible() is True

        # -----------------------------------------------------------------
        # Way 4: Toggling System Tray action (_act_toggle_live_vdock)
        # -----------------------------------------------------------------
        ctrl._act_toggle_live_vdock.setChecked(False)
        _flush_qt(app)
        assert ctrl.config.show_live_vertical_dock is False
        assert ctrl.live_vertical_dock.isVisible() is False
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is False
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is False

        # -----------------------------------------------------------------
        # Way 5: Clicking "◧ Dikey Bar" (vertical_dock_btn) in LiveSearchWindow
        # -----------------------------------------------------------------
        ctrl.live_search_win.show()
        _flush_qt(app)
        ctrl.live_search_win.vertical_dock_btn.click()
        _flush_qt(app)
        assert ctrl.live_search_win.isVisible() is False
        assert ctrl.config.show_live_vertical_dock is True
        assert ctrl.live_vertical_dock.isVisible() is True
        assert ctrl.dashboard.show_live_vertical_dock_chk.isChecked() is True
        assert ctrl.dock.live_vdock_toggle_btn.isChecked() is True
        assert ctrl._act_toggle_live_vdock.isChecked() is True
    finally:
        _teardown_controller(app, ctrl)


# =====================================================================
# 4. LiveVerticalDockWidget Geometry, Snipe Drop Flow & Collapse Button
# =====================================================================
def test_live_vertical_dock_geometry_drop_snipe_states_and_poesessid_alert() -> None:
    app = _get_qapp()
    set_language("tr")
    dock = LiveVerticalDockWidget()
    dock.show()
    _flush_qt(app)
    try:
        # 1) Vertical orientation (height > width) in idle expanded rail + new ✕ close button present
        assert dock.height() > dock.width(), f"Expected vertical idle rail, got {dock.width()}x{dock.height()}"
        assert dock.close_btn.isVisible() is True
        assert dock.close_btn.text() == "✕"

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

        # Collapsed slim rail also maintains strict vertical orientation (height > width) + slim ✕ button
        dock.set_collapsed(True)
        _flush_qt(app)
        assert dock.is_collapsed() is True
        assert dock.width() <= 78
        assert dock.height() > dock.width(), f"Expected vertical slim rail, got {dock.width()}x{dock.height()}"
        assert dock.slim_close_btn.isVisible() is True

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
    _patch_isolated_env(monkeypatch, tmp_path)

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
        _teardown_controller(app, ctrl)


# =====================================================================
# 5. Copyable / Selectable Labels & Clickable Card Safety Regression
# =====================================================================
def test_selectable_labels_enabled_on_poesessid_and_safe_on_clickable_choice_cards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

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


def test_live_vertical_dock_collapsed_auto_peek_max_three_drops_and_dashboard_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_qapp()
    set_language("tr")
    _patch_isolated_env(monkeypatch, tmp_path)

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
    toggle_signals: list[bool] = []
    dash.settings_saved.connect(saved_payloads.append)
    dash.live_vertical_dock_toggled.connect(toggle_signals.append)
    try:
        assert dash.show_live_vertical_dock_chk.isChecked() is False
        dash.show_live_vertical_dock_chk.setChecked(True)
        assert toggle_signals == [True]
        dash._save_settings()
        assert saved_payloads and saved_payloads[-1]["show_live_vertical_dock"] is True
        captured = dash.capture_ui_layout()
        assert captured.get("live_vertical_dock_pos") == [16, 196]
    finally:
        dash.close()
        _flush_qt(app)
