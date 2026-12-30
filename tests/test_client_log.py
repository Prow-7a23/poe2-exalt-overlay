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


def test_act5_and_act6_verified_town_names() -> None:
    from poe2_exalt_overlay.client_log import _is_hideout_area

    log_text = """
2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 60 area "G5_town" with seed 10
2026/12/19 11:00:02 101 [INFO Client 1234] : You have entered The Hideaway.
2026/12/19 11:10:00 102 [INFO Client 1234] Generating level 64 area "G6_town" with seed 11
2026/12/19 11:10:02 103 [INFO Client 1234] : You have entered All That Remains.
"""
    assert _is_hideout_area("The Hideaway") is False
    assert _is_hideout_area("All That Remains") is False
    status = parse_zone_status_from_text(log_text)
    assert status.in_hideout is False
    assert status.last_town == "All That Remains"

    g5_only = '2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 60 area "G5_town" with seed 10'
    assert parse_zone_status_from_text(g5_only).last_town == "The Hideaway"

    tr_g5 = "2026/12/19 11:00:02 101 [INFO Client 1234] : Gizli Yer bölgesine girdiniz."
    assert parse_zone_status_from_text(tr_g5).last_town == "Gizli Yer"


def test_parse_log_line_en_tr_death_level_whisper_and_fallback() -> None:
    from poe2_exalt_overlay.client_log import parse_log_line

    # Area generated with seed (language-independent fallback for KO/JA/ZH)
    ev_gen = parse_log_line(
        '2026/12/19 12:00:00 100 [INFO Client 1234] Generating level 79 area "MapCemetery" with seed 98765'
    )
    assert ev_gen is not None
    assert ev_gen.kind == "area_generated"
    assert ev_gen.area_id == "MapCemetery"
    assert ev_gen.area_level == 79
    assert ev_gen.instance_key == "mapcemetery#98765"

    # EN / TR deaths
    ev_death_en = parse_log_line("2026/12/19 12:01:00 101 [INFO Client 1234] : ExileHero has been slain.")
    assert ev_death_en is not None and ev_death_en.kind == "death"

    ev_death_tr1 = parse_log_line("2026/12/19 12:01:05 102 [INFO Client 1234] : Kahraman katledildi.")
    assert ev_death_tr1 is not None and ev_death_tr1.kind == "death"

    ev_death_tr2 = parse_log_line("2026/12/19 12:01:10 103 [INFO Client 1234] : Kahraman öldü.")
    assert ev_death_tr2 is not None and ev_death_tr2.kind == "death"

    # EN / TR level-ups
    ev_lvl_en = parse_log_line("2026/12/19 12:02:00 104 [INFO Client 1234] : ExileHero is now level 88.")
    assert ev_lvl_en is not None and ev_lvl_en.kind == "level_up" and ev_lvl_en.area_level == 88

    ev_lvl_tr1 = parse_log_line("2026/12/19 12:02:10 105 [INFO Client 1234] : Kahraman artık 89. seviyede.")
    assert ev_lvl_tr1 is not None and ev_lvl_tr1.kind == "level_up" and ev_lvl_tr1.area_level == 89

    ev_lvl_tr2 = parse_log_line("2026/12/19 12:02:20 106 [INFO Client 1234] : Kahraman 90. seviyeye ulaştı.")
    assert ev_lvl_tr2 is not None and ev_lvl_tr2.kind == "level_up" and ev_lvl_tr2.area_level == 90

    # Whispers must not be misclassified as deaths or level-ups
    ev_w1 = parse_log_line(
        "2026/12/19 12:03:00 107 [INFO Client 1234] @From Trader: ExileHero has been slain. You have entered Doom."
    )
    assert ev_w1 is not None and ev_w1.kind == "whisper"

    ev_w2 = parse_log_line("2026/12/19 12:03:05 108 [INFO Client 1234] @To Trader: ty ss")
    assert ev_w2 is not None and ev_w2.kind == "whisper"

    ev_w_tr = parse_log_line("2026/12/19 12:03:10 109 [INFO Client 1234] @Gelen Oyuncu: merhaba")
    assert ev_w_tr is not None and ev_w_tr.kind == "whisper"


def test_client_log_tailer_incremental_partial_and_truncation(tmp_path: Path) -> None:
    from poe2_exalt_overlay.client_log import ClientLogTailer

    log_file = tmp_path / "Client.txt"
    log_file.write_text(
        '2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 79 area "MapOld" with seed 1\n',
        encoding="utf-8",
    )

    # Default start_at_end=True skips pre-existing history
    tailer = ClientLogTailer(log_file)
    assert tailer.resolved_path() == log_file
    assert tailer.poll() == []

    # Append generating + entered lines (metadata should propagate to area_entered)
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(
            '2026/12/19 12:00:00 200 [INFO Client 1234] Generating level 80 area "MapDunes" with seed 42\n'
        )
        fh.write("2026/12/19 12:00:01 201 [INFO Client 1234] : You have entered Dunes.\n")
        # Partial trailing line without newline
        fh.write("2026/12/19 12:00:05 202 [INFO Client 1234] : ExileHero has been")

    events = tailer.poll()
    assert [e.kind for e in events] == ["area_generated", "area_entered"]
    assert events[1].area_name == "Dunes"
    assert events[1].area_id == "MapDunes"
    assert events[1].area_level == 80
    assert events[1].instance_key == "mapdunes#42"

    # Second poll with no new bytes returns nothing
    assert tailer.poll() == []

    # Complete the partial line
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(" slain.\n")

    events2 = tailer.poll()
    assert len(events2) == 1
    assert events2[0].kind == "death"

    # Truncate/rotate file to smaller size: tailer must reset offset to 0
    log_file.write_text(
        "2026/12/19 12:10:00 300 [INFO Client 1234] : ExileHero is now level 91.\n",
        encoding="utf-8",
    )
    events3 = tailer.poll()
    assert len(events3) == 1
    assert events3[0].kind == "level_up"
    assert events3[0].area_level == 91

    # Explicit missing path returns None from resolved_path()
    missing = tmp_path / "missing_Client.txt"
    tailer.set_path(missing)
    assert tailer.resolved_path() is None
    assert tailer.poll() == []

    # Switch back with seek_end=False reads full file from start
    tailer.set_path(log_file, seek_end=False)
    assert tailer.resolved_path() == log_file
    events4 = tailer.poll()
    assert len(events4) == 1
    assert events4[0].kind == "level_up"


def test_normalize_client_class_name_tr_en_and_multilang() -> None:
    from poe2_exalt_overlay.client_log import _normalize_client_class_name

    # Turkish base classes (PoE 2 1.0 TR client)
    assert _normalize_client_class_name("Avcı") == "Huntress"
    assert _normalize_client_class_name("avci") == "Huntress"
    assert _normalize_client_class_name("AVCI") == "Huntress"
    assert _normalize_client_class_name("Korucu") == "Ranger"
    assert _normalize_client_class_name("Savaşçı") == "Warrior"
    assert _normalize_client_class_name("savasci") == "Warrior"
    assert _normalize_client_class_name("Cadı") == "Witch"
    assert _normalize_client_class_name("Büyücü") == "Sorceress"
    assert _normalize_client_class_name("Paralı Asker") == "Mercenary"
    assert _normalize_client_class_name("Keşiş") == "Monk"
    assert _normalize_client_class_name("Düellocu") == "Duelist"
    assert _normalize_client_class_name("Druid") == "Druid"
    assert _normalize_client_class_name("Gölge") == "Shadow"
    assert _normalize_client_class_name("Tapınakçı") == "Templar"
    assert _normalize_client_class_name("Yağmacı") == "Marauder"

    # Turkish ascendancies
    assert _normalize_client_class_name("Ölüm Gözü") == "Deadeye"
    assert _normalize_client_class_name("Yol Bulucu") == "Pathfinder"
    assert _normalize_client_class_name("Amazon") == "Amazon"
    assert _normalize_client_class_name("Ritüelist") == "Ritualist"
    assert _normalize_client_class_name("Şaman") == "Shaman"
    assert _normalize_client_class_name("Kahin") == "Oracle"
    assert _normalize_client_class_name("Suikastçı") == "Assassin"
    assert _normalize_client_class_name("Gladyatör") == "Gladiator"
    assert _normalize_client_class_name("Silah Ustası") == "Master at Arms"
    assert _normalize_client_class_name("Kan Büyücüsü") == "Blood Mage"
    assert _normalize_client_class_name("Cehennemci") == "Infernalist"
    assert _normalize_client_class_name("Fırtına Dokuyucu") == "Stormweaver"
    assert _normalize_client_class_name("Zaman Büyücüsü") == "Chronomancer"
    assert _normalize_client_class_name("Cadı Avcısı") == "Witchhunter"
    assert _normalize_client_class_name("Taktisyen") == "Tactician"
    assert _normalize_client_class_name("Titan") == "Titan"
    assert _normalize_client_class_name("Savaş Getiren") == "Warbringer"
    assert _normalize_client_class_name("Şövalye") == "Knight"

    # Canonical English (including I-prefixed names not broken by Turkish casefolding)
    assert _normalize_client_class_name("huntress") == "Huntress"
    assert _normalize_client_class_name("master at arms") == "Master at Arms"
    assert _normalize_client_class_name("acolyte of chayula") == "Acolyte of Chayula"
    assert _normalize_client_class_name("Invoker") == "Invoker"
    assert _normalize_client_class_name("Infiltrator") == "Infiltrator"
    assert _normalize_client_class_name("Infernalist") == "Infernalist"
    assert _normalize_client_class_name("knight") == "Knight"

    # Unrecognized / empty
    assert _normalize_client_class_name("  FutureAscendancy  ") == "FutureAscendancy"
    assert _normalize_client_class_name("   ") == ""


def test_parse_level_up_en_tr_and_multilang() -> None:
    from poe2_exalt_overlay.client_log import _parse_level_up_line, parse_log_line

    # English
    assert _parse_level_up_line("] : KizilYara (Huntress) is now level 19.") == ("KizilYara", "Huntress", 19)
    assert _parse_level_up_line("] : KizilYara is now level 19.") == ("KizilYara", "", 19)

    ev_tr = parse_log_line(
        "2026/12/19 12:05:00 100 [INFO Client 1234] : KizilYara (Avcı) artık 19. seviyede."
    )
    assert ev_tr is not None
    assert ev_tr.kind == "level_up"
    assert ev_tr.char_name == "KizilYara"
    assert ev_tr.char_class == "Huntress"
    assert ev_tr.area_level == 19

    # Turkish variants
    assert _parse_level_up_line("] : KizilYara (Avcı) artık 19. seviyede.") == ("KizilYara", "Huntress", 19)
    assert _parse_level_up_line("] : KizilYara (Avcı) 19. seviyeye ulaştı.") == ("KizilYara", "Huntress", 19)
    assert _parse_level_up_line("] : KizilYara (Avcı) seviye 19 oldu.") == ("KizilYara", "Huntress", 19)
    assert _parse_level_up_line("] : KizilYara (Avcı) şimdi 19. seviye.") == ("KizilYara", "Huntress", 19)
    assert _parse_level_up_line("] : 19. seviyedesiniz.") == ("", "", 19)
    assert _parse_level_up_line("] : Artık 19. seviyedesiniz.") == ("", "", 19)

    # Multi-language (DE, FR, ES, PT, RU, JA, KO, ZH-CN, ZH-TW)
    assert _parse_level_up_line("] : Greta (Jägerin) ist jetzt Stufe 19.") == ("Greta", "Huntress", 19)
    assert _parse_level_up_line("] : Camille (Chasseresse) est maintenant niveau 19.") == ("Camille", "Huntress", 19)
    assert _parse_level_up_line("] : Sofia (Cazadora) ahora es nivel 19.") == ("Sofia", "Huntress", 19)
    assert _parse_level_up_line("] : Bruna (Caçadora) agora está no nível 19.") == ("Bruna", "Huntress", 19)
    assert _parse_level_up_line("] : Ivan (Воин) достиг 19 уровня.") == ("Ivan", "Warrior", 19)
    assert _parse_level_up_line("] : Anna (Ведьма) достигла 19 уровня.") == ("Anna", "Witch", 19)
    assert _parse_level_up_line("] : Kenji (ハントレス) はレベル19になりました。") == ("Kenji", "Huntress", 19)
    assert _parse_level_up_line("] : Minji (헌트리스) 캐릭터가 19 레벨이 되었습니다.") == ("Minji", "Huntress", 19)
    assert _parse_level_up_line("] : Lin (女猎手) 现在是 19 级。") == ("Lin", "Huntress", 19)
    assert _parse_level_up_line("] : Lin (女獵手) 現在為 19 級。") == ("Lin", "Huntress", 19)

    # Level bounds (1..100)
    assert _parse_level_up_line("] : KizilYara (Huntress) is now level 1.") == ("KizilYara", "Huntress", 1)
    assert _parse_level_up_line("] : KizilYara (Huntress) is now level 100.") == ("KizilYara", "Huntress", 100)
    assert _parse_level_up_line("] : KizilYara (Huntress) is now level 0.") is None
    assert _parse_level_up_line("] : KizilYara (Huntress) is now level 101.") is None


def test_level_up_rejects_chat_channel_spoofing() -> None:
    from poe2_exalt_overlay.client_log import _parse_level_up_line, parse_log_line

    spoof_lines = [
        "2026/12/19 12:02:00 104 [INFO Client 1234] @From Troll: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] @To Troll: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] #GlobalUser: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] $TradeUser: FakeChar (Avcı) artık 99. seviyede.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] %PartyUser: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] &GuildUser: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] LocalUser: FakeChar (Huntress) is now level 99.",
        "2026/12/19 12:02:00 104 [INFO Client 1234] #Troll: [INFO Client 1] : FakeChar (Huntress) is now level 99.",
        "FakeChar (Huntress) is now level 99.",
    ]
    for line in spoof_lines:
        assert _parse_level_up_line(line) is None, f"Should reject spoof line: {line}"
        ev = parse_log_line(line)
        assert ev is None or ev.kind != "level_up", f"Should not parse as level_up: {line}"


def test_parse_latest_character_progression_and_switch() -> None:
    from poe2_exalt_overlay.client_log import parse_latest_character_from_text

    # Empty or anonymous-only logs yield None
    assert parse_latest_character_from_text("") is None
    assert (
        parse_latest_character_from_text(
            "2026/12/19 12:00:00 100 [INFO Client 1234] : 19. seviyedesiniz.\n"
        )
        is None
    )

    # Same character progressing + preserving class when omitted + ascending + spoof ignored
    base_log = """
2026/12/19 10:00:00 100 [INFO Client 1234] : KizilYara (Avcı) artık 18. seviyede.
2026/12/19 10:15:00 101 [INFO Client 1234] : KizilYara is now level 19.
"""
    preserved = parse_latest_character_from_text(base_log, log_path="Client.txt")
    assert preserved is not None
    assert preserved.name == "KizilYara"
    assert preserved.char_class == "Huntress"
    assert preserved.level == 19

    log_text = base_log + """
2026/12/19 10:30:00 102 [INFO Client 1234] : KizilYara (Amazon) artık 25. seviyede.
2026/12/19 10:35:00 103 [INFO Client 1234] #GlobalTroll: [x] : Spoofed (Titan) is now level 100.
"""
    detected = parse_latest_character_from_text(log_text, log_path="Client.txt")
    assert detected is not None
    assert detected.name == "KizilYara"
    assert detected.char_class == "Amazon"
    assert detected.level == 25
    assert detected.timestamp > 0.0
    assert detected.log_path == "Client.txt"

    # Switching to a newer alt character with a lower level replaces active character
    switched_log = log_text + (
        "2026/12/19 11:00:00 200 [INFO Client 1234] : DemirYumruk (Savaşçı) 12. seviyeye ulaştı.\n"
    )
    switched = parse_latest_character_from_text(switched_log, log_path="Client.txt")
    assert switched is not None
    assert switched.name == "DemirYumruk"
    assert switched.char_class == "Warrior"
    assert switched.level == 12


def test_get_latest_client_character_from_file_and_tail_fallback(tmp_path: Path) -> None:
    from poe2_exalt_overlay.client_log import (
        _TAIL_BYTES,
        ClientLogTailer,
        get_latest_client_character,
    )

    missing = get_latest_client_character(str(tmp_path / "missing_Client.txt"))
    assert missing is None

    log_file = tmp_path / "Client.txt"
    log_file.write_text(
        "2026/12/19 12:00:00 100 [INFO Client 1234] : KizilYara (Avcı) artık 19. seviyede.\n"
        "2026/12/19 12:05:00 101 [INFO Client 1234] : You have entered Clearfell Encampment.\n",
        encoding="utf-8",
    )
    found = get_latest_client_character(str(log_file))
    assert found is not None
    assert found.name == "KizilYara"
    assert found.char_class == "Huntress"
    assert found.level == 19
    assert found.log_path == str(log_file)

    # Real-time tailer emits char_name & normalized char_class on live level-up
    tailer = ClientLogTailer(log_file, start_at_end=True)
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write("2026/12/19 12:12:00 102 [INFO Client 1234] : KizilYara (Avcı) artık 20. seviyede.\n")
    live_events = tailer.poll()
    assert len(live_events) == 1
    assert live_events[0].kind == "level_up"
    assert live_events[0].char_name == "KizilYara"
    assert live_events[0].char_class == "Huntress"
    assert live_events[0].area_level == 20

    # Place level-up older than _TAIL_BYTES (512 KB) but within 2 MB fallback window
    filler_line = '2026/12/19 12:10:00 200 [INFO Client 1234] Generating level 79 area "MapCemetery" with seed 1\n'
    filler_count = (_TAIL_BYTES // len(filler_line)) + 200
    large_log = tmp_path / "LargeClient.txt"
    large_log.write_text(
        "2026/12/19 11:00:00 100 [INFO Client 1234] : KizilYara (Fırtına Dokuyucu) artık 72. seviyede.\n"
        + (filler_line * filler_count),
        encoding="utf-8",
    )
    found_large = get_latest_client_character(str(large_log))
    assert found_large is not None
    assert found_large.name == "KizilYara"
    assert found_large.char_class == "Stormweaver"
    assert found_large.level == 72
    assert found_large.log_path == str(large_log)



