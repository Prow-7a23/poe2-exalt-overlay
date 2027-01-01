"""Tests for v1.59.0: Official GGG OAuth 2.1 PKCE Character Sync, 6-Tab UI, Dock Opacity & Visible Tabs."""

from __future__ import annotations

import base64
import hashlib
import os
import socket
import struct
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import (
    DEFAULT_DOCK_VISIBLE_TABS,
    DOCK_TAB_KEYS,
    AppConfig,
)
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.models import CurrencyRates
from poe2_exalt_overlay.passive_tree_map import load_passive_tree_map
from poe2_exalt_overlay.poe_oauth import (
    OAUTH_SCOPES,
    OAUTH_TOKEN_URL,
    POE_API_BASE_URL,
    OAuthTokenState,
    PoECharacterSummary,
    PoEOAuthClient,
    PoEOAuthError,
    PoEOAuthStore,
    SyncedCharacter,
    build_authorize_url,
    encode_poe2_passive_tree_url,
    generate_pkce_pair,
    normalize_redirect_uri,
    parse_character_api_payload,
)
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget
from poe2_exalt_overlay.ui.passive_tree_dialog import PassiveTreePickerDialog
from poe2_exalt_overlay.ui.theme import DARK_QSS
from poe2_exalt_overlay.upgrade_finder import EquippedGearStore

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _sample_poe2_character_payload(passive_hashes: list[int], ws1_node: int, ws2_node: int) -> dict:
    return {
        "character": {
            "id": "char_duelgay_78",
            "name": "DuelGay",
            "realm": "poe2",
            "class": "Master at Arms",
            "league": "Conquerors of Wraeclast",
            "level": 78,
            "experience": 812_345_678,
            "current": True,
            "equipment": [
                {
                    "id": "eq_wep1",
                    "inventoryId": "Weapon",
                    "name": "Tempest Fang",
                    "typeLine": "Expert Dualstring Bow",
                    "baseType": "Expert Dualstring Bow",
                    "frameType": 2,
                    "ilvl": 79,
                    "icon": "https://web.poecdn.com/image/Art/2DItems/Weapons/TwoHandWeapons/Bows/Bow4.png",
                    "properties": [
                        {"name": "Physical Damage", "values": [["110-215", 1]]},
                        {"name": "Critical Hit Chance", "values": [["7.50%", 0]]},
                        {"name": "Attacks per Second", "values": [["1.45", 1]]},
                    ],
                    "requirements": [
                        {"name": "Level", "values": [["75", 0]]},
                        {"name": "Dex", "values": [["165", 0]]},
                    ],
                    "explicitMods": [
                        "125% increased Physical Damage",
                        "Adds 22 to 195 Lightning Damage",
                        "18% increased Attack Speed",
                        "+32 to Dexterity",
                    ],
                },
                {
                    "id": "eq_wep2",
                    "inventoryId": "Weapon2",
                    "name": "Storm Rod",
                    "typeLine": "Chiming Staff",
                    "baseType": "Chiming Staff",
                    "frameType": 2,
                    "ilvl": 76,
                    "explicitMods": ["+3 to Level of all Lightning Spell Skills"],
                },
                {
                    "id": "eq_wep3",
                    "inventoryId": "Weapon3",
                    "name": "Third Arsenal Blade",
                    "typeLine": "Broad Greatsword",
                    "baseType": "Broad Greatsword",
                    "frameType": 2,
                    "ilvl": 77,
                    "explicitMods": [
                        "140% increased Physical Damage",
                        "Causes Bleeding on Hit",
                    ],
                },
                {
                    "id": "eq_body",
                    "inventoryId": "BodyArmour",
                    "name": "Vortex Coat",
                    "typeLine": "Expert Pathfinder Coat",
                    "baseType": "Expert Pathfinder Coat",
                    "frameType": 2,
                    "ilvl": 78,
                    "properties": [
                        {"name": "Evasion Rating", "values": [["980", 1]]},
                        {"name": "Spirit", "values": [["45", 1]]},
                    ],
                    "explicitMods": [
                        "+145 to maximum Life",
                        "+42% to Fire Resistance",
                        "+39% to Cold Resistance",
                        "+45 to Spirit",
                    ],
                },
                {
                    "id": "eq_amu",
                    "inventoryId": "Amulet",
                    "name": "Soul Torc",
                    "typeLine": "Solar Amulet",
                    "baseType": "Solar Amulet",
                    "frameType": 2,
                    "ilvl": 78,
                    "implicitMods": ["+15 to Spirit"],
                    "enchantMods": ["Allocates Wild Storm"],
                    "explicitMods": [
                        "+35 to Intelligence",
                        "+28 to Strength",
                        "+38% to Lightning Resistance",
                        "+23% to Chaos Resistance",
                    ],
                },
                {
                    "id": "eq_fl0",
                    "inventoryId": "Flask",
                    "x": 0,
                    "name": "",
                    "typeLine": "Ultimate Life Flask",
                    "baseType": "Ultimate Life Flask",
                    "frameType": 1,
                    "ilvl": 75,
                    "explicitMods": ["40% increased Amount Recovered"],
                },
                {
                    "id": "eq_fl1",
                    "inventoryId": "Flask",
                    "x": 1,
                    "name": "",
                    "typeLine": "Ultimate Mana Flask",
                    "baseType": "Ultimate Mana Flask",
                    "frameType": 1,
                    "ilvl": 75,
                    "explicitMods": ["35% increased Recovery Rate"],
                },
                {
                    "id": "eq_ch0",
                    "inventoryId": "Flask",
                    "x": 2,
                    "name": "",
                    "typeLine": "Thawing Charm",
                    "baseType": "Thawing Charm",
                    "frameType": 1,
                    "ilvl": 74,
                    "implicitMods": ["Grants Immunity to Freeze"],
                },
                {
                    "id": "eq_ch1",
                    "inventoryId": "Flask",
                    "x": 3,
                    "name": "",
                    "typeLine": "Grounding Charm",
                    "baseType": "Grounding Charm",
                    "frameType": 1,
                    "ilvl": 74,
                    "implicitMods": ["Grants Immunity to Shock"],
                },
            ],
            "jewels": [
                {
                    "id": "jwl_1",
                    "name": "Hypnotic Spark",
                    "typeLine": "Emerald",
                    "baseType": "Emerald",
                    "frameType": 2,
                    "ilvl": 76,
                    "explicitMods": [
                        "14% increased Attack Damage",
                        "12% increased Lightning Damage",
                    ],
                }
            ],
            "skills": [
                {
                    "id": "sk_1",
                    "skill": {"typeLine": "Lightning Arrow", "properties": [{"name": "Level", "values": [["19", 0]]}]},
                    "allSupports": [
                        {"typeLine": "Martial Tempo"},
                        {"typeLine": "Lightning Infusion"},
                        {"typeLine": "Primal Armament"},
                    ],
                },
                {
                    "id": "sk_2",
                    "skill": {"typeLine": "Herald of Thunder"},
                    "allSupports": [{"typeLine": "Magnified Effect"}],
                },
            ],
            "passives": {
                "hashes": passive_hashes,
                "specialisations": {
                    "set1": [ws1_node],
                    "set2": [ws2_node],
                },
            },
        }
    }


def test_pkce_s256_and_redirect_uri_validation() -> None:
    verifier, challenge = generate_pkce_pair()
    assert 40 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    assert challenge == expected

    clean_uri, host, port, path = normalize_redirect_uri("http://127.0.0.1:45678/callback")
    assert clean_uri == "http://127.0.0.1:45678/callback"
    assert host == "127.0.0.1"
    assert port == 45678
    assert path == "/callback"

    # Reject non-loopback or HTTPS redirect URIs per GGG Public Client policy
    with pytest.raises(PoEOAuthError):
        normalize_redirect_uri("https://evil.example.com/callback")
    with pytest.raises(PoEOAuthError):
        normalize_redirect_uri("http://192.168.1.10:45678/callback")
    with pytest.raises(PoEOAuthError):
        normalize_redirect_uri("http://127.0.0.1:80/callback")

    auth_url = build_authorize_url(
        client_id="my_public_poe2_overlay",
        redirect_uri=clean_uri,
        state="state123",
        code_challenge=challenge,
    )
    parsed = urlparse(auth_url)
    qs = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "www.pathofexile.com"
    assert parsed.path == "/oauth/authorize"
    assert qs["client_id"] == ["my_public_poe2_overlay"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["code_challenge"] == [challenge]
    assert qs["scope"] == [" ".join(OAUTH_SCOPES)]


def test_loopback_pkce_login_token_refresh_and_store_roundtrip(tmp_path: Path) -> None:
    port = _free_local_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    store = PoEOAuthStore(base_dir=tmp_path)

    token_calls: list[dict[str, str]] = []
    api_auth_headers: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == OAUTH_TOKEN_URL:
            form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            token_calls.append(form)
            if form.get("grant_type") == "authorization_code":
                assert form.get("code") == "auth_code_xyz"
                assert form.get("code_verifier")
                return httpx.Response(
                    200,
                    json={
                        "access_token": "acc_initial_token",
                        "refresh_token": "ref_token_v1",
                        "token_type": "bearer",
                        "expires_in": 36000,
                        "username": "AkinExile#1234",
                        "sub": "sub-001",
                        "scope": " ".join(OAUTH_SCOPES),
                    },
                )
            if form.get("grant_type") == "refresh_token":
                assert form.get("refresh_token") == "ref_token_v1"
                return httpx.Response(
                    200,
                    json={
                        "access_token": "acc_rotated_token",
                        "refresh_token": "ref_token_v2",
                        "token_type": "bearer",
                        "expires_in": 36000,
                        "username": "AkinExile#1234",
                    },
                )
        if url == f"{POE_API_BASE_URL}/character/poe2":
            auth_hdr = request.headers.get("Authorization", "")
            api_auth_headers.append(auth_hdr)
            if auth_hdr == "Bearer acc_initial_token":
                # Simulate expired access token triggering automatic refresh_token rotation
                return httpx.Response(401, json={"error": {"message": "Unauthorized"}})
            assert auth_hdr == "Bearer acc_rotated_token"
            return httpx.Response(
                200,
                headers={
                    "X-Rate-Limit-Policy": "character-list-request-limit",
                    "X-Rate-Limit-Rules": "Account",
                    "X-Rate-Limit-Account": "2:10:60",
                    "X-Rate-Limit-Account-State": "1:10:0",
                },
                json={
                    "characters": [
                        {
                            "id": "c1",
                            "name": "DuelGay",
                            "realm": "poe2",
                            "class": "Master at Arms",
                            "league": "Conquerors of Wraeclast",
                            "level": 78,
                            "current": True,
                        },
                        {
                            "id": "c2",
                            "name": "StormAkin",
                            "realm": "poe2",
                            "class": "Stormweaver",
                            "league": "Standard",
                            "level": 91,
                            "current": False,
                        },
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"message": "Not Found"}})

    mock_http = httpx.Client(transport=httpx.MockTransport(_handler))
    client = PoEOAuthClient(
        client_id="user_custom_client",
        redirect_uri=redirect_uri,
        store=store,
        http_client=mock_http,
    )
    try:
        def _fake_browser(auth_url: str) -> None:
            qs = parse_qs(urlparse(auth_url).query)
            st = qs["state"][0]

            def _hit_callback() -> None:
                time.sleep(0.05)
                cb = f"{redirect_uri}?code=auth_code_xyz&state={st}"
                with httpx.Client(timeout=5.0) as local_http:
                    r = local_http.get(cb)
                    assert r.status_code == 200

            threading.Thread(target=_hit_callback, daemon=True).start()

        tok = client.run_interactive_pkce_login(_fake_browser, timeout_s=15.0)
        assert tok.access_token == "acc_initial_token"
        assert tok.username == "AkinExile#1234"
        assert client.is_authenticated

        # Token file saved with 0o600 permissions on POSIX
        assert store.token_path.exists()
        if os.name == "posix":
            assert (store.token_path.stat().st_mode & 0o777) == 0o600

        # Fetch character list -> triggers 401 -> auto refresh_token rotation -> succeeds
        chars = client.list_poe2_characters()
        assert len(chars) == 2
        assert chars[0].name == "DuelGay"
        assert chars[0].level == 78
        assert api_auth_headers == ["Bearer acc_initial_token", "Bearer acc_rotated_token"]
        assert client.tokens.access_token == "acc_rotated_token"
        assert client.tokens.refresh_token == "ref_token_v2"

        # State mismatch must be rejected
        def _tampered_browser(_auth_url: str) -> None:
            def _hit_bad() -> None:
                time.sleep(0.05)
                with httpx.Client(timeout=5.0) as local_http:
                    r = local_http.get(f"{redirect_uri}?code=stolen&state=wrong_state")
                    assert r.status_code == 400

            threading.Thread(target=_hit_bad, daemon=True).start()

        with pytest.raises(PoEOAuthError):
            client.run_interactive_pkce_login(_tampered_browser, timeout_s=15.0)
    finally:
        client.close()
        mock_http.close()


def test_parse_poe2_character_payload_passive_tree_url_and_viewer_dialog(tmp_path: Path) -> None:
    app = _get_app()
    set_language("tr")
    tree = load_passive_tree_map()
    assert tree is not None and len(tree.nodes) > 100

    # Pick 6 connected passive node IDs from the real PoE 2 tree so allocated edges render too
    sample_ids: list[int] = []
    for edge in tree.edges[:6]:
        if edge.src_id not in sample_ids:
            sample_ids.append(edge.src_id)
        if edge.dst_id not in sample_ids:
            sample_ids.append(edge.dst_id)
        if len(sample_ids) >= 6:
            break
    ws1_node = sample_ids[-2]
    ws2_node = sample_ids[-1]
    core_hashes = sample_ids[:-2]

    payload = _sample_poe2_character_payload(core_hashes, ws1_node, ws2_node)
    synced = parse_character_api_payload(payload, account_name="AkinExile#1234")

    assert synced.name == "DuelGay"
    assert synced.char_class == "Master at Arms"
    assert synced.base_class == "Duelist"
    assert synced.league == "Conquerors of Wraeclast"
    assert synced.level == 78
    assert synced.compact_dock_label() == "DuelGay (78)"
    assert synced.header_label() == "DuelGay · Master at Arms (Lv 78)"
    assert synced.recommended_ascendancy_preset() == "barya_asc4"  # Lv 78 -> 4th Ascendancy Barya

    # Weapon Sets 1..3 + Armour + Amulet + Flasks (x=0,1) + Charms (x=2,3)
    assert "Silah (Ana El)" in synced.equipped_by_slot
    assert "Silah II (Ana El)" in synced.equipped_by_slot
    assert "Silah III (Ana El)" in synced.equipped_by_slot
    assert "Zırh" in synced.equipped_by_slot
    assert "Kolye" in synced.equipped_by_slot
    assert "Can Şişesi" in synced.equipped_by_slot
    assert "Mana Şişesi" in synced.equipped_by_slot
    assert "Tılsım 1" in synced.equipped_by_slot
    assert "Tılsım 2" in synced.equipped_by_slot
    assert len(synced.jewels) == 1
    assert len(synced.skills) == 2
    assert synced.skills[0].name == "Lightning Arrow"
    assert "Martial Tempo" in synced.skills[0].supports
    assert synced.anoint_notable_name == "Wild Storm"

    # Passive allocation + Weapon Set specialisation nodes
    alloc = synced.allocated_passive_set()
    assert set(core_hashes).issubset(alloc)
    assert ws1_node in alloc and ws2_node in alloc
    ws_map = synced.weapon_set_node_map()
    assert ws_map[ws1_node] == 1
    assert ws_map[ws2_node] == 2

    # Official GGG Version 7 passive skill tree URL encoding check
    url = synced.passive_tree_url()
    assert url.startswith("https://pathofexile2.com/game/passive-skill-tree/")
    b64_part = url.rsplit("/", 1)[-1]
    padded = b64_part + "=" * ((4 - len(b64_part) % 4) % 4)
    raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    version, cls_byte, asc_byte = struct.unpack(">IBB", raw[:6])
    assert version == 7
    assert cls_byte == 8  # Duelist
    assert asc_byte == 1  # Master at Arms

    # Cache roundtrip via PoEOAuthStore & EquippedGearStore.replace_all
    store = PoEOAuthStore(base_dir=tmp_path)
    store.save_synced_character(synced)
    reloaded = store.load_synced_character()
    assert reloaded is not None
    assert reloaded.name == "DuelGay"
    assert len(reloaded.equipped_by_slot) == len(synced.equipped_by_slot)
    assert reloaded.equipped_by_slot["Silah (Ana El)"].icon_url.endswith("Bow4.png")

    gear_store = EquippedGearStore(path=tmp_path / "equipped_gear.json")
    gear_store.replace_all(synced.equipped_by_slot)
    loaded_gear = gear_store.load_all()
    assert "Silah III (Ana El)" in loaded_gear
    assert "Tılsım 1" in loaded_gear

    # BuildProfile extraction (source == 'oauth', PoE 2 1.0 -60% map ele penalty, 0% chaos penalty)
    prof = synced.to_build_profile()
    assert prof.source == "oauth"
    assert "DuelGay" in prof.name
    assert prof.fire_res == 42 + prof.map_ele_penalty
    assert prof.cold_res == 39 + prof.map_ele_penalty
    assert prof.lightning_res == 38 + prof.map_ele_penalty
    assert prof.chaos_res == 23
    assert "lightning" in prof.damage_types

    # Interactive PassiveTreePickerDialog in viewer_only mode
    dlg = PassiveTreePickerDialog(
        None,
        initial_notable_id=synced.anoint_notable_id,
        allocated_ids=alloc,
        weapon_set_ids=ws_map,
        character_title=synced.header_label(),
        viewer_only=True,
    )
    try:
        dlg.resize(940, 620)
        dlg.show()
        app.processEvents()
        assert dlg.alloc_badge.isVisible()
        assert str(len(alloc)) in dlg.alloc_badge.text()
        if ARTIFACT_DIR.is_dir():
            dlg.grab().save(str(ARTIFACT_DIR / "character_passive_tree_preview.png"))
    finally:
        dlg.close()


def test_consolidated_6_tabs_header_oauth_bar_and_dock_customization(tmp_path: Path) -> None:
    app = _get_app()
    set_language("tr")
    cfg = AppConfig(
        language="tr",
        dock_opacity=0.88,
        dock_visible_tabs=["market", "shop", "upgrade", "craft", "endgame"],
        oauth_client_id="akin_poe2_overlay",
        char_sync_interval_min=30,
    )
    cfg_path = tmp_path / "v1590_cfg.json"
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.dock_opacity == 0.88
    assert loaded.dock_visible_tabs == ["market", "shop", "upgrade", "craft", "endgame"]
    assert loaded.oauth_client_id == "akin_poe2_overlay"
    assert loaded.char_sync_interval_min == 30

    dash = DashboardWindow(loaded)
    dock = IngameDockWidget("F9")
    try:
        # 1. Verify 6 ultra-compact top-level tabs and all navigation routes
        assert dash.tabs.count() == 6
        routes = [
            (0, dash.open_market_tab, 0, "_mkt_shop_stack", 0),
            (1, dash.open_shop_tab, 0, "_mkt_shop_stack", 1),
            (2, dash.open_upgrade_tab, 1, "_char_upg_stack", 0),
            (6, dash.open_build_tab, 1, "_char_upg_stack", 1),
            (3, dash.open_craft_tab, 2, None, 0),
            (7, dash.open_endgame_tab, 3, "_end_asc_stack", 0),
            (8, dash.open_ascendancy_tab, 3, "_end_asc_stack", 1),
            (4, dash.open_regex_tab, 4, "_tools_hist_stack", 0),
            (5, dash.open_session_tab, 4, "_tools_hist_stack", 1),
            (9, dash.open_settings_tab, 5, None, 0),
        ]
        for code, fn, top_idx, stack_attr, sub_idx in routes:
            fn()
            assert dash.tabs.currentIndex() == top_idx
            if stack_attr:
                assert getattr(dash, stack_attr).currentIndex() == sub_idx
            dash.navigate_logical_tab(code)
            assert dash.tabs.currentIndex() == top_idx
            if stack_attr:
                assert getattr(dash, stack_attr).currentIndex() == sub_idx

        dash.open_font_tab()
        assert dash.tabs.currentIndex() == 4 and dash._tools_hist_stack.currentIndex() == 2
        dash.open_history_tab()
        assert dash.tabs.currentIndex() == 4 and dash._tools_hist_stack.currentIndex() == 3
        dash.open_test_tab()
        assert dash.tabs.currentIndex() == 4 and dash._tools_hist_stack.currentIndex() == 4

        # 2. Verify Header OAuth & Character Sync Selector (image_4.png red box)
        dash.set_rates_header(
            CurrencyRates(league="Conquerors of Wraeclast", exalted_per_divine=357.0, exalted_per_chaos=10.3)
        )
        chars = [
            PoECharacterSummary(
                id="c1",
                name="DuelGay",
                char_class="Master at Arms",
                league="Conquerors of Wraeclast",
                level=78,
                current=True,
            ),
            PoECharacterSummary(
                id="c2",
                name="WitchAkin",
                char_class="Infernalist",
                league="Standard",
                level=90,
                current=False,
            ),
        ]
        dash.set_oauth_state(True, username="AkinExile#1234")
        dash.set_character_list(
            chars,
            selected_league="Conquerors of Wraeclast",
            selected_name="DuelGay",
        )

        payload = _sample_poe2_character_payload([1001, 1002, 1003], 2001, 2002)
        synced = parse_character_api_payload(payload, account_name="AkinExile#1234")
        dash.set_synced_character(synced)

        dash.open_upgrade_tab()
        dash.resize(1120, 680)
        dash.show()
        app.processEvents()

        assert not dash.hdr_oauth_connect_btn.isVisible()
        assert dash.hdr_char_league_combo.isVisible()
        assert dash.hdr_char_combo.isVisible()
        assert dash.hdr_char_sync_btn.isVisible()
        assert dash.hdr_char_tree_btn.isVisible()
        assert dash.hdr_char_combo.currentData() == "DuelGay"
        assert "DuelGay" in dash.hdr_char_combo.currentText()
        assert "78" in dash.hdr_char_combo.currentText()

        # Verify Build & Ascendancy tabs received the synced character banner
        assert "DuelGay" in dash.build_tab.oauth_char_title_lbl.text()
        assert dash.ascendancy_tab.char_sync_btn.isHidden() is False
        assert "DuelGay" in dash.ascendancy_tab.char_sync_btn.text()

        if ARTIFACT_DIR.is_dir():
            dash.grab().save(str(ARTIFACT_DIR / "dashboard_v1590_oauth_preview.png"))
            dash.open_settings_tab()
            app.processEvents()
            dash.grab().save(str(ARTIFACT_DIR / "settings_v1590_compact_preview.png"))

        # 3. Verify Mini Bar `DuelGay (78)` left of `1 Div = 357 Ex`, visible tabs & opacity (image_3.png)
        dock.set_hud_enabled(True)
        dock.set_dock_opacity(0.88)
        dock.set_visible_tabs(["market", "shop", "upgrade", "craft", "endgame"])
        dock.set_character_badge("DuelGay", 78, "Master at Arms", show=True)
        dock.update_hud_telemetry(
            div_rate=357.0,
            chaos_rate=10.3,
            zone_state="idle",
            deaths=0,
            build_ok=True,
        )
        dock.show()
        app.processEvents()

        assert dock.dock_opacity() == 0.88
        assert dock.visible_tabs() == ["market", "shop", "upgrade", "craft", "endgame"]
        for key in DOCK_TAB_KEYS:
            btn = dock._tab_buttons[key]
            assert btn.isVisible() == (key in {"market", "shop", "upgrade", "craft", "endgame"})

        assert dock.hud_char_lbl.isVisible()
        assert dock.hud_char_lbl.text() == "DuelGay (78)"
        assert dock.hud_div_lbl.isVisible()
        assert dock.hud_div_lbl.text() == "1 Div = 357 Ex"
        # Character badge must sit strictly to the left of `1 Div = 357 Ex`
        assert dock.hud_char_lbl.geometry().x() < dock.hud_div_lbl.geometry().x()

        # Clicking the character chip navigates to Upgrade/Character tab (logical code 2)
        clicked_codes: list[int] = []
        dock.tab_requested.connect(clicked_codes.append)
        dock.hud_char_lbl.click()
        dock.btn_endgame.click()
        assert clicked_codes == [2, 7]

        # Opacity clamping checks
        dock.set_dock_opacity(0.1)
        assert dock.dock_opacity() == 0.45
        dock.set_dock_opacity(1.5)
        assert dock.dock_opacity() == 1.0
        dock.set_visible_tabs(list(DEFAULT_DOCK_VISIBLE_TABS))
        assert dock.visible_tabs() == list(DEFAULT_DOCK_VISIBLE_TABS)

        if ARTIFACT_DIR.is_dir():
            dock.set_dock_opacity(0.93)
            app.processEvents()
            dock.grab().save(str(ARTIFACT_DIR / "ingame_dock_v1590_preview.png"))
    finally:
        dash.close()
        dock.close()
        set_language("tr")


def test_oauth_cancel_login_and_favicon_probe_releases_port_immediately(tmp_path: Path) -> None:
    port = _free_local_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    client = PoEOAuthClient(
        client_id="user_custom_client",
        redirect_uri=redirect_uri,
        store=PoEOAuthStore(base_dir=tmp_path),
    )
    ready_evt = threading.Event()
    caught: list[Exception] = []

    def _on_url(_url: str) -> None:
        ready_evt.set()

    def _runner() -> None:
        try:
            client.run_interactive_pkce_login(_on_url, timeout_s=30.0)
        except Exception as exc:
            caught.append(exc)

    t0 = time.monotonic()
    th = threading.Thread(target=_runner, daemon=True)
    th.start()
    try:
        assert ready_evt.wait(timeout=3.0)
        with httpx.Client(timeout=2.0) as local_http:
            fav = local_http.get(f"http://127.0.0.1:{port}/favicon.ico")
            assert fav.status_code == 204
        client.cancel_login()
        th.join(timeout=2.0)
        elapsed = time.monotonic() - t0
        assert not th.is_alive()
        assert elapsed < 2.0
        assert len(caught) == 1 and isinstance(caught[0], PoEOAuthError)
        # Re-starting OAuth login on the exact same port immediately after cancel must bind cleanly
        ready_evt2 = threading.Event()
        caught2: list[Exception] = []

        def _runner2() -> None:
            try:
                client.run_interactive_pkce_login(lambda _u: ready_evt2.set(), timeout_s=15.0)
            except Exception as exc:
                caught2.append(exc)

        th2 = threading.Thread(target=_runner2, daemon=True)
        th2.start()
        assert ready_evt2.wait(timeout=3.0)
        client.cancel_login()
        th2.join(timeout=2.0)
        assert not th2.is_alive()
        assert len(caught2) == 1 and isinstance(caught2[0], PoEOAuthError)
    finally:
        client.close()


def test_controller_oauth_login_runs_browser_on_main_gui_thread_with_cancel_and_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtCore import QThread
    from poe2_exalt_overlay.ui.app import PoE2OverlayController

    app = _get_app()
    set_language("tr")
    port = _free_local_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"

    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: tmp_path)

    cfg = AppConfig(
        language="tr",
        dashboard_overlay_mode=True,
        oauth_client_id="poe2exalt",
        oauth_redirect_uri=redirect_uri,
    )
    ctrl = PoE2OverlayController(app, config=cfg)
    launched_calls: list[tuple[str, bool]] = []

    def _fake_launch(url: str) -> bool:
        is_gui_thread = QThread.currentThread() == ctrl.thread()
        launched_calls.append((url, is_gui_thread))
        return True

    monkeypatch.setattr(ctrl, "_launch_url", _fake_launch)
    try:
        ctrl.dashboard.open_settings_tab()
        ctrl.dashboard.show()
        app.processEvents()
        assert ctrl.dashboard.isVisible()
        assert ctrl.dashboard.is_overlay_mode() is True

        # Trigger OAuth login while Dashboard is in Always-On-Top Overlay Mode ("Oyun Üstü")
        ctrl.dashboard.settings_oauth_login_btn.click()
        deadline = time.monotonic() + 3.0
        while not launched_calls and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)

        assert len(launched_calls) == 1
        auth_url, ran_on_gui_thread = launched_calls[0]
        assert ran_on_gui_thread is True
        assert auth_url.startswith("https://www.pathofexile.com/oauth/authorize?")
        assert "client_id=poe2exalt" in auth_url
        # Dashboard MUST remain visible on Settings (never hidden from worker thread!)
        assert ctrl.dashboard.isVisible()

        # While waiting: Login button becomes "✕ İptal" (enabled) & Sync button becomes "🌐 Aç / Kopyala" (enabled)
        assert ctrl.dashboard.settings_oauth_login_btn.isEnabled()
        assert "İptal" in ctrl.dashboard.settings_oauth_login_btn.text()
        assert ctrl.dashboard.settings_char_sync_btn.isEnabled()
        assert "Kopyala" in ctrl.dashboard.settings_char_sync_btn.text()

        # Clicking "🌐 Aç / Kopyala" copies auth_url to clipboard and re-opens on GUI thread
        ctrl.dashboard.settings_char_sync_btn.click()
        app.processEvents()
        assert len(launched_calls) == 2
        assert launched_calls[1][1] is True
        assert app.clipboard().text() == auth_url

        # Clicking "✕ İptal" aborts immediately without waiting 180s
        ctrl.dashboard.settings_oauth_login_btn.click()
        app.processEvents()
        assert ctrl._char_sync_in_flight is False
        assert ctrl.dashboard.settings_oauth_login_btn.isEnabled()
        assert "Yetkilendir" in ctrl.dashboard.settings_oauth_login_btn.text()
        assert "iptal" in ctrl.dashboard.oauth_status_lbl.text().lower()

        # Calling ctrl._open_url from a background worker thread must also marshal safely to the GUI thread
        bg_done = threading.Event()

        def _bg_open() -> None:
            ctrl._open_url("https://pathofexile2.com/trade2")
            bg_done.set()

        threading.Thread(target=_bg_open, daemon=True).start()
        assert bg_done.wait(timeout=2.0)
        deadline = time.monotonic() + 2.0
        while len(launched_calls) < 3 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert len(launched_calls) == 3
        assert launched_calls[2] == ("https://pathofexile2.com/trade2", True)
    finally:
        ctrl._cleanup()
        ctrl.dashboard.close()
        ctrl.overlay.close()
        ctrl.dock.close()
        set_language("tr")

