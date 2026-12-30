"""Tests for Zero-Client-ID poe.ninja CDN bucket bypass, Turkish-safe matching, and live Client.txt character sync."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from poe2_exalt_overlay.poe_oauth import (
    POE_NINJA_PROFILE_API_URL,
    PoEOAuthClient,
    PoEOAuthError,
    PoEOAuthStore,
    _norm_char_key,
    fetch_poe_ninja_characters,
)


@dataclass(frozen=True)
class _FakeDetectedClientChar:
    name: str
    char_class: str = ""
    level: int = 0
    timestamp: float = 0.0
    log_path: str = ""


def _sample_pob2_xml(char_name: str = "YeniAvci", level: int = 10) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
    <Build level="{level}" targetVersion="0_4" className="Huntress" ascendClassName="None" characterName="{char_name}" mainSocketGroup="1"/>
    <Tree activeSpec="1">
        <Spec id="1" nodes="101,102,103"/>
    </Tree>
    <Skills activeSkillSet="1">
        <SkillSet id="1">
            <Skill enabled="true">
                <Gem nameSpec="Lightning Spear" level="6" quality="0" enabled="true"/>
            </Skill>
        </SkillSet>
    </Skills>
    <Items activeItemSet="1">
        <Item id="1">
Rarity: RARE
Crimson Spike
Hardwood Spear
Physical Damage: 18-32
Critical Hit Chance: 5.00%
Attacks per Second: 1.50
Implicits: 0
Adds 4 to 14 Lightning Damage
        </Item>
        <ItemSet id="1">
            <Slot name="Weapon 1" itemId="1"/>
        </ItemSet>
    </Items>
</PathOfBuilding2>
"""


def test_norm_char_key_turkish_unicode_folding() -> None:
    assert _norm_char_key("KIZILYARA") == "kizilyara"
    assert _norm_char_key("KizilYara") == "kizilyara"
    assert _norm_char_key("KızılYara") == "kizilyara"
    assert _norm_char_key("  İSTANBUL ") == "istanbul"
    assert _norm_char_key("I\u0307stanbul") == "istanbul"
    assert _norm_char_key("AkinDeadeye") == "akindeadeye"


def test_fetch_poe_ninja_characters_time_buckets_and_zero_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixed_ts = 1_767_110_400.0  # exact epoch timestamp
    expected_5min = int(fixed_ts // 300)
    expected_1min = int(fixed_ts // 60)
    assert expected_5min > 0
    assert expected_1min > expected_5min
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.time.time", lambda: fixed_ts)

    seen_urls: list[str] = []

    def _fresh_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_urls.append(url)
        return httpx.Response(
            200,
            json=[
                {
                    "name": "KizilYara",
                    "level": 9,
                    "league": "Conquerors of Wraeclast",
                    "leagueUrl": "conquerors-of-wraeclast",
                    "className": "Huntress",
                    "isCurrent": True,
                    "skills": [{"name": "Lightning Spear"}],
                }
            ],
        )

    http = httpx.Client(transport=httpx.MockTransport(_fresh_handler))
    try:
        # Default 5-minute polite bucket
        res_default = fetch_poe_ninja_characters("akinba#0985", http_client=http)
        assert len(res_default) == 1
        assert seen_urls[-1] == f"{POE_NINJA_PROFILE_API_URL}/akinba-0985/{expected_5min}"

        # force_refresh=True uses 1-minute bucket
        res_force = fetch_poe_ninja_characters(
            "akinba#0985",
            http_client=http,
            force_refresh=True,
        )
        assert len(res_force) == 1
        assert seen_urls[-1] == f"{POE_NINJA_PROFILE_API_URL}/akinba-0985/{expected_1min}"

        # Explicit cache_bucket override
        fetch_poe_ninja_characters("akinba#0985", http_client=http, cache_bucket=42)
        assert seen_urls[-1] == f"{POE_NINJA_PROFILE_API_URL}/akinba-0985/42"
    finally:
        http.close()

    # Safety fallback to /0 when non-zero bucket returns 404
    fallback_urls: list[str] = []

    def _fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        fallback_urls.append(url)
        if url.endswith("/0"):
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "ElektrikSoku",
                        "level": 67,
                        "league": "Conquerors of Wraeclast",
                        "leagueUrl": "conquerors-of-wraeclast",
                        "className": "Stormweaver",
                        "isCurrent": True,
                    }
                ],
            )
        return httpx.Response(404, json={"error": "Not found"})

    http_fb = httpx.Client(transport=httpx.MockTransport(_fallback_handler))
    try:
        res_fb = fetch_poe_ninja_characters("akinba#0985", http_client=http_fb)
        assert len(res_fb) == 1
        assert res_fb[0]["name"] == "ElektrikSoku"
        assert fallback_urls == [
            f"{POE_NINJA_PROFILE_API_URL}/akinba-0985/{expected_5min}",
            f"{POE_NINJA_PROFILE_API_URL}/akinba-0985/0",
        ]
    finally:
        http_fb.close()

    # When both bucket and /0 return 404, raise PoEOAuthError(status_code=404) without looping
    not_found_urls: list[str] = []

    def _always_404(request: httpx.Request) -> httpx.Response:
        not_found_urls.append(str(request.url))
        return httpx.Response(404, json={"error": "Not found"})

    http_404 = httpx.Client(transport=httpx.MockTransport(_always_404))
    try:
        with pytest.raises(PoEOAuthError) as exc_info:
            fetch_poe_ninja_characters("akinba#0985", http_client=http_404)
        assert exc_info.value.status_code == 404
        assert len(not_found_urls) == 2
    finally:
        http_404.close()


def test_list_and_sync_auto_upgrades_stale_ninja_char_with_turkish_client_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])
    fixed_ts = 1_767_110_700.0
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.time.time", lambda: fixed_ts)

    requested_urls: list[str] = []
    ninja_kizil_level = {"value": 9}

    def _handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(
            200,
            json=[
                {
                    "name": "ElektrikSoku",
                    "level": 67,
                    "league": "Conquerors of Wraeclast",
                    "leagueUrl": "conquerors-of-wraeclast",
                    "className": "Stormweaver",
                    "isCurrent": True,
                    "skills": [{"name": "Spark"}],
                },
                {
                    "name": "KizilYara",
                    "level": ninja_kizil_level["value"],
                    "league": "Conquerors of Wraeclast",
                    "leagueUrl": "conquerors-of-wraeclast",
                    "className": "Huntress",
                    "isCurrent": False,
                    "skills": [{"name": "Lightning Spear"}],
                },
                {
                    "name": "DuelGay",
                    "level": 41,
                    "league": "Standard",
                    "leagueUrl": "standard",
                    "className": "Duelist",
                    "isCurrent": False,
                    "skills": [],
                },
            ],
        )

    mock_http = httpx.Client(transport=httpx.MockTransport(_handler))
    store = PoEOAuthStore(base_dir=tmp_path / "cfg")
    client = PoEOAuthClient(client_id="", store=store, http_client=mock_http)
    try:
        # Turkish uppercase "KIZILYARA" must match poe.ninja's "KizilYara" and upgrade Lv 9 -> Lv 19
        live_char = _FakeDetectedClientChar(name="KIZILYARA", char_class="Huntress", level=19)
        chars = client.list_characters_auto(
            account_name="akinba#0985",
            client_log_char=live_char,
        )
        assert len(chars) == 3
        assert chars[0].id == "ninja:conquerors-of-wraeclast:KizilYara"
        assert chars[0].name == "KizilYara"
        assert chars[0].level == 19
        assert chars[0].current is True
        assert all(c.current is False for c in chars[1:])
        assert requested_urls[-1].endswith(f"/{int(fixed_ts // 300)}")

        # Sync without passing client_log_char again: still uses stored _last_client_char + updated cache
        snap, prof = client.sync_character_auto(
            "ninja:conquerors-of-wraeclast:KizilYara",
            account_name="akinba#0985",
        )
        assert snap.name == "KizilYara"
        assert snap.level == 19
        assert snap.char_class == "Huntress"
        assert prof is not None
        assert prof.level == 19
        persisted = store.load_synced_character()
        assert persisted is not None and persisted.level == 19

        # force_refresh=True on sync_character_auto MUST re-fetch poe.ninja with 1-min bucket
        # and STILL keep live Client.txt level if poe.ninja is still behind (Lv 14 < Lv 19)
        ninja_kizil_level["value"] = 14
        prev_req_count = len(requested_urls)
        snap2, prof2 = client.sync_character_auto(
            "ninja:conquerors-of-wraeclast:KIZILYARA",
            account_name="akinba#0985",
            force_refresh=True,
        )
        assert len(requested_urls) == prev_req_count + 1
        assert requested_urls[-1].endswith(f"/{int(fixed_ts // 60)}")
        assert snap2.level == 19
        assert prof2 is not None and prof2.level == 19

        # If poe.ninja later surpasses Client.txt (Lv 24 > Lv 19), never downgrade
        ninja_kizil_level["value"] = 24
        snap3, prof3 = client.sync_character_auto(
            "ninja:conquerors-of-wraeclast:KizilYara",
            account_name="akinba#0985",
            force_refresh=True,
        )
        assert snap3.level == 24
        assert prof3 is not None and prof3.level == 24
    finally:
        client.close()
        mock_http.close()


def test_brand_new_client_txt_character_not_yet_on_poe_ninja(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])

    ninja_entries: list[dict[str, Any]] = [
        {
            "name": "ElektrikSoku",
            "level": 67,
            "league": "Conquerors of Wraeclast",
            "leagueUrl": "conquerors-of-wraeclast",
            "className": "Stormweaver",
            "isCurrent": True,
            "skills": [{"name": "Spark"}],
        }
    ]

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ninja_entries)

    mock_http = httpx.Client(transport=httpx.MockTransport(_handler))
    store = PoEOAuthStore(base_dir=tmp_path / "cfg")
    client = PoEOAuthClient(client_id="", store=store, http_client=mock_http)
    try:
        # Dict input also supported (no hard coupling to DetectedClientCharacter import)
        new_char = {"name": "YeniAvci", "char_class": "Huntress", "level": 12}
        chars = client.list_characters_auto(
            account_name="akinba#0985",
            client_log_char=new_char,
        )
        assert len(chars) == 2
        assert chars[0].id == "client:YeniAvci"
        assert chars[0].name == "YeniAvci"
        assert chars[0].char_class == "Huntress"
        assert chars[0].level == 12
        assert chars[0].league == "Conquerors of Wraeclast"
        assert chars[0].current is True
        assert chars[1].name == "ElektrikSoku"
        assert chars[1].current is False

        # Syncing client:YeniAvci creates clean SyncedCharacter + client_log BuildProfile and persists it
        snap, prof = client.sync_character_auto(
            "client:YeniAvci",
            account_name="akinba#0985",
        )
        assert snap.name == "YeniAvci"
        assert snap.char_class == "Huntress"
        assert snap.base_class == "Huntress"
        assert snap.ascendancy_class == ""
        assert snap.level == 12
        assert snap.league == "Conquerors of Wraeclast"
        assert snap.account_name == "akinba#0985"
        assert prof is not None
        assert prof.source == "client_log"
        assert prof.level == 12
        assert prof.char_class == "Huntress"

        saved = store.load_synced_character()
        assert saved is not None
        assert saved.name == "YeniAvci"
        assert saved.level == 12

        # If a local PoB2 XML for YeniAvci exists, client:YeniAvci smart-merges gear/passives & upgrades level
        builds_dir = tmp_path / "pob_builds"
        builds_dir.mkdir()
        (builds_dir / "YeniAvci.xml").write_text(
            _sample_pob2_xml(char_name="YeniAvci", level=10),
            encoding="utf-8",
        )
        snap_local, prof_local = client.sync_character_auto(
            "client:YeniAvci",
            account_name="akinba#0985",
            local_builds_dir=str(builds_dir),
        )
        assert snap_local.name == "YeniAvci"
        assert snap_local.level == 12  # upgraded from PoB2 Lv 10 to Client.txt Lv 12
        assert "Silah (Ana El)" in snap_local.equipped_by_slot
        assert set(snap_local.passive_hashes) == {101, 102, 103}
        assert prof_local is not None and prof_local.level == 12

        # Once YeniAvci appears on poe.ninja, force_refresh picks up the ninja entry + local gear
        ninja_entries.append(
            {
                "name": "YeniAvci",
                "level": 15,
                "league": "Conquerors of Wraeclast",
                "leagueUrl": "conquerors-of-wraeclast",
                "className": "Amazon",
                "isCurrent": True,
                "skills": [{"name": "Lightning Spear"}],
            }
        )
        snap_promoted, prof_promoted = client.sync_character_auto(
            "client:YeniAvci",
            account_name="akinba#0985",
            local_builds_dir=str(builds_dir),
            force_refresh=True,
        )
        assert snap_promoted.name == "YeniAvci"
        assert snap_promoted.char_class == "Amazon"
        assert snap_promoted.level == 15
        assert "Silah (Ana El)" in snap_promoted.equipped_by_slot
        assert prof_promoted is not None and prof_promoted.level == 15
    finally:
        client.close()
        mock_http.close()


def test_client_only_fallback_league_when_no_poe_ninja_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])

    store = PoEOAuthStore(base_dir=tmp_path / "cfg")
    client = PoEOAuthClient(client_id="", store=store)
    try:
        det = _FakeDetectedClientChar(name="YeniAvci", char_class="Huntress", level=12)
        chars = client.list_characters_auto(
            account_name="",
            client_log_char=det,
            fallback_league="Dawn of the Hunt",
        )
        assert len(chars) == 1
        assert chars[0].id == "client:YeniAvci"
        assert chars[0].league == "Dawn of the Hunt"
        assert chars[0].current is True

        snap, prof = client.sync_character_auto("client:YeniAvci", fallback_league="Dawn of the Hunt")
        assert snap.name == "YeniAvci"
        assert snap.league == "Dawn of the Hunt"
        assert snap.level == 12
        assert prof is not None and prof.source == "client_log"
    finally:
        client.close()


def test_dashboard_set_character_list_client_prefix_and_turkish_case_match() -> None:
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.config import AppConfig
    from poe2_exalt_overlay.i18n import set_language
    from poe2_exalt_overlay.poe_oauth import PoECharacterSummary
    from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow

    app = QApplication.instance() or QApplication([])
    set_language("tr")
    dash = DashboardWindow(AppConfig(language="tr"))
    try:
        chars = [
            PoECharacterSummary(
                id="client:KizilYara",
                name="KizilYara",
                char_class="Huntress",
                league="Conquerors of Wraeclast",
                level=19,
                current=True,
            ),
            PoECharacterSummary(
                id="ninja:conquerors-of-wraeclast:ElektrikSoku",
                name="ElektrikSoku",
                char_class="Stormweaver",
                league="Conquerors of Wraeclast",
                level=67,
                current=False,
            ),
        ]

        # Plain Turkish-uppercase selection matches KizilYara and preserves client: prefix
        dash.set_character_list(
            chars,
            selected_league="Conquerors of Wraeclast",
            selected_name="KIZILYARA",
        )
        assert dash.hdr_char_combo.currentData() == "client:KizilYara"
        assert "KizilYara" in dash.hdr_char_combo.currentText()
        assert "19" in dash.hdr_char_combo.currentText()
        assert dash.config.selected_char_name == "client:KizilYara"

        # Prefixed client:KIZILYARA also matches cleanly
        dash.set_character_list(
            chars,
            selected_league="Conquerors of Wraeclast",
            selected_name="client:KIZILYARA",
        )
        assert dash.hdr_char_combo.currentData() == "client:KizilYara"

        # Manual header dropdown selection still emits char_sync_requested with exact identifier
        emitted: list[str] = []
        dash.char_sync_requested.connect(emitted.append)
        dash.hdr_char_combo.setCurrentIndex(1)
        app.processEvents()
        dash.hdr_char_combo.setCurrentIndex(0)
        app.processEvents()
        assert emitted == [
            "ninja:conquerors-of-wraeclast:ElektrikSoku",
            "client:KizilYara",
        ]
    finally:
        dash.close()
        dash.deleteLater()
        app.processEvents()
        set_language("tr")


def test_controller_auto_switch_status_messages_and_live_level_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.client_log import DetectedClientCharacter, LogEvent
    from poe2_exalt_overlay.config import AppConfig
    from poe2_exalt_overlay.i18n import set_language, t
    from poe2_exalt_overlay.poe_oauth import (
        PoECharacterSummary,
        SyncedCharacter,
        SyncedSkillGroup,
    )
    from poe2_exalt_overlay.ui.app import PoE2OverlayController

    app = QApplication.instance() or QApplication([])
    set_language("en")

    cfg_dir = tmp_path / "app_cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.default_poe2_build_dirs", lambda: [])
    monkeypatch.setattr("poe2_exalt_overlay.ui.dashboard_window.default_poe2_build_dirs", lambda: [])

    ctrl = PoE2OverlayController(
        app,
        config=AppConfig(
            language="en",
            account_name="akinba#0985",
            league="Conquerors of Wraeclast",
            selected_char_league="Standard",
            selected_char_name="ninja:standard:ElektrikSoku",
        ),
    )

    def _sync_spawn(fn: Any, on_done: Any, on_err: Any = None) -> None:
        try:
            res = fn()
        except Exception as exc:
            if on_err is not None:
                on_err(str(exc))
            return
        on_done(res)

    monkeypatch.setattr(ctrl, "_spawn", _sync_spawn)

    try:
        # Pre-seed previous state: ElektrikSoku was previously selected & synced
        ctrl._cached_char_list = [
            PoECharacterSummary(
                id="ninja:standard:ElektrikSoku",
                name="ElektrikSoku",
                char_class="Stormweaver",
                league="Standard",
                level=67,
                current=True,
            )
        ]
        ctrl._synced_character = SyncedCharacter(
            name="ElektrikSoku",
            char_class="Stormweaver",
            league="Standard",
            level=67,
        )
        ctrl._manual_char_selection = True

        # Brand-new isCurrent=True character KizilYara arrives from poe.ninja / Client.txt
        list_calls: list[dict[str, Any]] = []
        sync_calls: list[dict[str, Any]] = []
        live_kizil = DetectedClientCharacter(
            name="KizilYara",
            char_class="Huntress",
            level=19,
            timestamp=1000.0,
        )
        monkeypatch.setattr(
            "poe2_exalt_overlay.ui.app.get_latest_client_character",
            lambda _path="": live_kizil,
        )

        def _fake_list_auto(**kwargs: Any) -> list[PoECharacterSummary]:
            list_calls.append(dict(kwargs))
            return [
                PoECharacterSummary(
                    id="ninja:conquerors-of-wraeclast:KizilYara",
                    name="KizilYara",
                    char_class="Huntress",
                    league="Conquerors of Wraeclast",
                    level=19,
                    current=True,
                ),
                PoECharacterSummary(
                    id="ninja:standard:ElektrikSoku",
                    name="ElektrikSoku",
                    char_class="Stormweaver",
                    league="Standard",
                    level=67,
                    current=False,
                ),
            ]

        def _fake_sync_auto(identifier: str, **kwargs: Any) -> tuple[SyncedCharacter, None]:
            sync_calls.append({"identifier": identifier, **kwargs})
            return (
                SyncedCharacter(
                    name="KizilYara",
                    char_class="Huntress",
                    base_class="Huntress",
                    league="Conquerors of Wraeclast",
                    level=19,
                    account_name="akinba#0985",
                    skills=[
                        SyncedSkillGroup(name="Lightning Spear"),
                        SyncedSkillGroup(name="Barrage"),
                    ],
                ),
                None,
            )

        monkeypatch.setattr(ctrl.poe_oauth, "list_characters_auto", _fake_list_auto)
        monkeypatch.setattr(ctrl.poe_oauth, "sync_character_auto", _fake_sync_auto)

        # 1) Auto-switch from ElektrikSoku (Standard) to brand-new KizilYara (Conquerors of Wraeclast)
        ctrl.refresh_poe2_character_list(auto_sync_selected=True, background=False)
        assert list_calls[-1]["force_refresh"] is True
        assert list_calls[-1]["client_log_char"] == live_kizil
        assert list_calls[-1]["fallback_league"] == "Conquerors of Wraeclast"
        assert sync_calls[-1]["identifier"] == "ninja:conquerors-of-wraeclast:KizilYara"
        assert sync_calls[-1]["force_refresh"] is True
        assert sync_calls[-1]["client_log_char"] == live_kizil

        assert ctrl.config.selected_char_name == "ninja:conquerors-of-wraeclast:KizilYara"
        assert ctrl.config.selected_char_league == "Conquerors of Wraeclast"
        assert ctrl._manual_char_selection is False
        assert ctrl.dashboard.hdr_char_combo.currentData() == "ninja:conquerors-of-wraeclast:KizilYara"
        assert ctrl._synced_character is not None
        assert ctrl._synced_character.name == "KizilYara"
        assert ctrl._synced_character.level == 19

        # 2) Skills-only poe.ninja character uses char.sync.done_status_skills (not "0 gear, 0 passives")
        expected_skills_status = t(
            "char.sync.done_status_skills",
            name="KizilYara",
            level=19,
            skills=2,
        )
        assert ctrl.dashboard.oauth_status_lbl.text() == expected_skills_status

        # 3) Live Client.txt-only character preserves client: prefix and uses char.sync.live_client_level
        ctrl._apply_synced_character(
            SyncedCharacter(
                name="YeniAvci",
                char_class="Huntress",
                base_class="Huntress",
                league="Conquerors of Wraeclast",
                level=12,
            ),
            identifier="client:YeniAvci",
        )
        assert ctrl.config.selected_char_name == "client:YeniAvci"
        assert ctrl.dashboard.oauth_status_lbl.text() == t(
            "char.sync.live_client_level",
            name="YeniAvci",
            level=12,
        )

        # 4) Live level-up on the currently synced character updates spins, badge, cache, and store
        ctrl._cached_char_list = [
            PoECharacterSummary(
                id="client:YeniAvci",
                name="YeniAvci",
                char_class="Huntress",
                league="Conquerors of Wraeclast",
                level=12,
                current=True,
            )
        ]
        ctrl._handle_client_log_level_up(
            LogEvent(
                kind="level_up",
                timestamp=2000.0,
                area_level=13,
                char_name="YENIAVCI",
                char_class="",
            )
        )
        assert ctrl._synced_character.level == 13
        assert ctrl.config.character_level == 13
        assert ctrl.dashboard.char_level_spin.value() == 13
        assert ctrl.dashboard.upg_max_lvl_spin.value() == 13
        assert ctrl._cached_char_list[0].level == 13
        assert ctrl.dock.hud_char_lbl.text() == "YeniAvci (13)"
        persisted = ctrl.poe_oauth.store.load_synced_character()
        assert persisted is not None and persisted.level == 13

        # 5) Live level-up on a different character clears manual flag and triggers background refresh
        refresh_calls: list[dict[str, Any]] = []
        monkeypatch.setattr(
            ctrl,
            "refresh_poe2_character_list",
            lambda **kw: refresh_calls.append(dict(kw)),
        )
        ctrl._manual_char_selection = True
        ctrl._handle_client_log_level_up(
            LogEvent(
                kind="level_up",
                timestamp=3000.0,
                area_level=20,
                char_name="KizilYara",
                char_class="Huntress",
            )
        )
        assert ctrl._manual_char_selection is False
        assert ctrl._live_client_char is not None
        assert ctrl._live_client_char.name == "KizilYara"
        assert ctrl._live_client_char.level == 20
        assert refresh_calls == [{"auto_sync_selected": True, "background": True}]

        # 6) _resolve_live_client_character prefers higher level for same char & self._live_client_char on tie
        monkeypatch.setattr(
            "poe2_exalt_overlay.ui.app.get_latest_client_character",
            lambda _path="": DetectedClientCharacter(
                name="KIZILYARA",
                char_class="Huntress",
                level=18,
                timestamp=3500.0,
            ),
        )
        resolved = ctrl._resolve_live_client_character()
        assert resolved is not None and resolved.level == 20

        monkeypatch.setattr(
            "poe2_exalt_overlay.ui.app.get_latest_client_character",
            lambda _path="": DetectedClientCharacter(
                name="OtherHero",
                char_class="Monk",
                level=50,
                timestamp=3000.0,  # tie with self._live_client_char -> prefer self._live_client_char
            ),
        )
        resolved_tie = ctrl._resolve_live_client_character()
        assert resolved_tie is not None and resolved_tie.name == "KizilYara"
    finally:
        ctrl._cleanup()
        for attr in ("dashboard", "overlay", "dock", "live_search_win", "cheatsheet", "stash_highlight"):
            win = getattr(ctrl, attr, None)
            if win is not None:
                win.close()
                win.deleteLater()
        app.processEvents()
        set_language("tr")

