"""Client.txt Sığınak (Hideout) / son kasaba takibi ve F5 ayar testleri."""

from __future__ import annotations

from pathlib import Path

from poe2_exalt_overlay.client_log import (
    get_current_zone_status,
    parse_zone_status_from_text,
)
from poe2_exalt_overlay.config import AppConfig


def test_parse_zone_status_town_then_hideout() -> None:
    log_text = """
2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 1 area "G1_town" with seed 1
2026/12/19 11:00:05 101 [INFO Client 1234] : You have entered Clearfell Encampment.
2026/12/19 11:05:00 102 [INFO Client 1234] Generating level 50 area "G4_town" with seed 2
2026/12/19 11:05:03 103 [INFO Client 1234] : You have entered Kingsmarch.
2026/12/19 11:06:00 104 [INFO Client 1234] Generating level 65 area "HideoutShoreline" with seed 3
2026/12/19 11:06:02 105 [INFO Client 1234] : You have entered Shoreline Hideout.
"""
    status = parse_zone_status_from_text(log_text, log_path="Client.txt")
    assert status.in_hideout is True
    assert status.last_town == "Kingsmarch"
    assert "Hideout" in status.current_area


def test_parse_zone_status_non_english_internal_area_ids() -> None:
    # Türkçe/Japonca istemcide 'You have entered' yerelleşse bile Generating satırı sabittir
    log_text = """
2026/12/19 11:10:00 100 [INFO Client 1234] Generating level 35 area "G2_town" with seed 4
2026/12/19 11:12:00 101 [INFO Client 1234] Generating level 65 area "HideoutShrine" with seed 5
"""
    status = parse_zone_status_from_text(log_text)
    assert status.in_hideout is True
    assert status.last_town == "The Ardura Caravan"


def test_parse_zone_status_outside_hideout_and_missing_file(tmp_path: Path) -> None:
    log_text = """
2026/12/19 11:12:00 101 [INFO Client 1234] Generating level 65 area "HideoutShrine" with seed 5
2026/12/19 11:15:00 102 [INFO Client 1234] Generating level 35 area "G2_town" with seed 6
"""
    status = parse_zone_status_from_text(log_text)
    assert status.in_hideout is False
    assert status.last_town == "The Ardura Caravan"

    log_file = tmp_path / "Client.txt"
    log_file.write_text(log_text, encoding="utf-8")
    from_file = get_current_zone_status(str(log_file))
    assert from_file.in_hideout is False
    assert from_file.last_town == "The Ardura Caravan"

    missing = get_current_zone_status(str(tmp_path / "missing.txt"))
    assert missing.in_hideout is False


def test_config_hideout_fields_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(hotkey_hideout="F6", hideout_f5_open_world_map=False)
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.hotkey_hideout == "F6"
    assert loaded.hideout_f5_open_world_map is False


def test_turkish_hideout_casefolding_and_entered_lines() -> None:
    from poe2_exalt_overlay.client_log import _is_hideout_area

    assert _is_hideout_area("SIĞINAK") is True
    assert _is_hideout_area("Sığınağa") is True
    assert _is_hideout_area("Shoreline Hideout") is True
    assert _is_hideout_area("Clearfell Encampment") is False

    tr_log = """
2026/12/19 11:00:05 101 [INFO Client 1234] : Clearfell Encampment bölgesine girdiniz.
2026/12/19 11:05:00 102 [INFO Client 1234] Generating level 65 area "map_sunken_town_01" with seed 7
2026/12/19 11:06:00 103 [INFO Client 1234] : Sığınağa girdiniz.
"""
    status = parse_zone_status_from_text(tr_log)
    assert status.in_hideout is True
    assert status.last_town == "Clearfell Encampment"

    tr_log_named = """
2026/12/19 11:00:05 101 [INFO Client 1234] : Clearfell Encampment bölgesine girdiniz.
2026/12/19 11:06:00 103 [INFO Client 1234] : Shoreline Sığınağına girdiniz.
"""
    status_named = parse_zone_status_from_text(tr_log_named)
    assert status_named.in_hideout is True
    assert status_named.last_town == "Clearfell Encampment"


def test_map_town_area_id_not_mistaken_for_town() -> None:
    log_text = """
2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 1 area "G1_town" with seed 1
2026/12/19 11:05:00 101 [INFO Client 1234] Generating level 79 area "map_sunken_town_01" with seed 2
"""
    status = parse_zone_status_from_text(log_text)
    assert status.in_hideout is False
    assert status.last_town == "Clearfell Encampment"

