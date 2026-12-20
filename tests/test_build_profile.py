"""Tests for build_profile core logic, PoB2/.build import, upgrade_finder integration & BuildTabWidget UI."""

from __future__ import annotations

import base64
import json
import os
import zlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from poe2_exalt_overlay.build_profile import (
    BUILD_PRESETS,
    PRESET_ORDER,
    BuildProfile,
    aggregate_equipped_profile,
    evaluate_item_against_build,
    import_build_file,
    import_pob2_code,
    load_build_profile,
    save_build_profile,
)
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.models import (
    ArmourStats,
    ItemMod,
    ModOrigin,
    ParsedItem,
    TradeListing,
    WeaponStats,
)
from poe2_exalt_overlay.regex_builder import REGEX_CHIPS
from poe2_exalt_overlay.upgrade_finder import UpgradeFinder

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25/build_tab_preview.png"
)


def _mod(text: str) -> ItemMod:
    return ItemMod(raw_text=text, clean_text=text, origin=ModOrigin.EXPLICIT)


def _encode_pob_xml(xml_text: str, *, url_safe: bool = True) -> str:
    compressed = zlib.compress(xml_text.encode("utf-8"))
    raw = base64.b64encode(compressed).decode("ascii")
    if url_safe:
        return raw.replace("+", "-").replace("/", "_")
    return raw


def test_presets_cover_all_six_and_valid_regex_chips() -> None:
    expected = {
        "deadeye_lightning",
        "titan_slam",
        "witch_minions",
        "stormweaver_es",
        "invoker_crit",
        "custom",
    }
    assert set(BUILD_PRESETS.keys()) == expected
    assert set(PRESET_ORDER) == expected

    valid_chip_keys = {c.key for c in REGEX_CHIPS}
    for key, preset in BUILD_PRESETS.items():
        assert preset.key == key
        for chip_key in preset.danger_chips:
            assert chip_key in valid_chip_keys, f"{key} invalid danger chip {chip_key}"
        for chip_key in preset.regex_chips:
            assert chip_key in valid_chip_keys, f"{key} invalid regex chip {chip_key}"


def test_aggregate_equipped_profile_ele_penalty_and_zero_chaos_penalty() -> None:
    equipped = {
        "Zırh": ParsedItem(
            raw_text="",
            item_class="Body Armours",
            rarity="Rare",
            armour=ArmourStats(armour=500, spirit=40),
            mods=[
                _mod("+40% to Fire Resistance"),
                _mod("+35% to Cold Resistance"),
                _mod("+30% to Chaos Resistance"),
                _mod("+25 to Strength"),
            ],
        ),
        "Kask": ParsedItem(
            raw_text="",
            item_class="Helmets",
            rarity="Rare",
            armour=ArmourStats(evasion=300),
            mods=[
                _mod("+15% to all Elemental Resistances"),
                _mod("+20% to Fire and Lightning Resistances"),
                _mod("+20 to Dexterity and Intelligence"),
                _mod("+30 to Spirit"),
            ],
        ),
        "Silah (Ana El)": ParsedItem(
            raw_text="",
            item_class="Bows",
            rarity="Rare",
            weapon=WeaponStats(total_dps=400),
            mods=[_mod("+20% to Cold Resistance")],
        ),
        "Silah II (Ana El)": ParsedItem(
            raw_text="",
            item_class="Crossbows",
            rarity="Rare",
            weapon=WeaponStats(total_dps=350),
            mods=[_mod("+45% to Lightning Resistance")],
        ),
        "Silah III (Ana El)": ParsedItem(
            raw_text="",
            item_class="Wands",
            rarity="Rare",
            weapon=WeaponStats(total_dps=180),
            mods=[_mod("+33% to Fire Resistance")],
        ),
    }

    prof_s1 = aggregate_equipped_profile(equipped, BuildProfile(weapon_set=1, spirit_reserved=50))
    # Fire: 40 + 15 + 20 = 75 - 60 = 15 (sets 2 & 3 skipped)
    # Cold: 35 + 15 + 20 = 70 - 60 = 10 (set 1 bow included, sets 2 & 3 skipped)
    # Light: 15 + 20 = 35 - 60 = -25
    # Chaos: 30 (NO penalty in PoE 2!)
    assert prof_s1.fire_res == 15
    assert prof_s1.cold_res == 10
    assert prof_s1.lightning_res == -25
    assert prof_s1.chaos_res == 30
    assert prof_s1.req_str == 25
    assert prof_s1.req_dex == 20
    assert prof_s1.req_int == 20
    assert prof_s1.spirit_total == 70
    assert prof_s1.spirit_reserved == 50

    prof_s2 = aggregate_equipped_profile(equipped, BuildProfile(weapon_set=2))
    # Cold loses set 1 bow (-20), Light gains set 2 crossbow (+45), Set 3 skipped
    assert prof_s2.fire_res == 15
    assert prof_s2.cold_res == -10
    assert prof_s2.lightning_res == 20
    assert prof_s2.chaos_res == 30

    prof_s3 = aggregate_equipped_profile(equipped, BuildProfile(weapon_set=3))
    # Fire gains set 3 wand (+33), Cold/Light exclude sets 1 & 2
    assert prof_s3.fire_res == 48
    assert prof_s3.cold_res == -10
    assert prof_s3.lightning_res == -25
    assert prof_s3.chaos_res == 30


def test_evaluate_item_against_build_cap_break_req_fail_spirit_and_ok() -> None:
    profile = BuildProfile(
        fire_res=90,
        cold_res=80,
        lightning_res=85,
        chaos_res=10,
        target_fire_res=75,
        target_cold_res=75,
        target_lightning_res=75,
        target_chaos_res=0,
        req_str=120,
        req_dex=120,
        req_int=100,
        spirit_total=120,
        spirit_reserved=100,
    )

    old_helm = ParsedItem(
        raw_text="",
        item_class="Helmets",
        armour=ArmourStats(energy_shield=180, spirit=30),
        mods=[_mod("+40% to Cold Resistance")],
    )
    bad_helm = ParsedItem(
        raw_text="",
        item_class="Helmets",
        armour=ArmourStats(energy_shield=240, spirit=0),
        req_int=114,
        mods=[_mod("+17% to Cold Resistance")],
    )
    res_bad = evaluate_item_against_build(bad_helm, profile, replaced_item=old_helm)
    assert not res_bad.ok
    # Cold: 80 - 40 + 17 = 57 vs 75 -> -18%
    assert any("Cold -18%" in msg and "CAP BREAK" in msg for msg in res_bad.cap_breaks)
    # Int: 100 vs 114 -> -14
    assert any("Int -14" in msg and "REQ FAIL" in msg for msg in res_bad.req_fails)
    # Spirit: 120 - 30 + 0 = 90 vs 100 -> -10
    assert any("Spirit -10" in msg for msg in res_bad.req_fails)
    assert all(color == "#F46060" for _sym, _lbl, color in res_bad.chips)

    good_helm = ParsedItem(
        raw_text="",
        item_class="Helmets",
        armour=ArmourStats(energy_shield=220, spirit=35),
        req_int=95,
        mods=[_mod("+42% to Cold Resistance")],
    )
    res_ok = evaluate_item_against_build(good_helm, profile, replaced_item=old_helm)
    assert res_ok.ok
    assert res_ok.cap_breaks == []
    assert res_ok.req_fails == []
    assert res_ok.chips[0][2] == "#3DDC84"
    assert "All Caps OK" in res_ok.chips[0][1]

    # Non-gear items are cleanly skipped
    currency = ParsedItem(raw_text="", item_class="Stackable Currency", name="Divine Orb")
    res_cur = evaluate_item_against_build(currency, profile)
    assert res_cur.ok
    assert res_cur.chips == []


def test_import_pob2_code_valid_and_poe1_rejection() -> None:
    xml_poe2 = """<?xml version="1.0" encoding="UTF-8"?>
    <PathOfBuilding2>
      <Build name="Stormweaver Crit" level="92" className="Sorceress" ascendClassName="Stormweaver"
             targetVersion="0_1" activeWeaponSet="3" preset="stormweaver_es">
        <PlayerStat stat="FireResist" value="75"/>
        <PlayerStat stat="FireResistOverCap" value="22"/>
        <PlayerStat stat="ColdResist" value="75"/>
        <PlayerStat stat="ColdResistOverCap" value="10"/>
        <PlayerStat stat="LightningResist" value="75"/>
        <PlayerStat stat="LightningResistOverCap" value="15"/>
        <PlayerStat stat="ChaosResist" value="35"/>
        <PlayerStat stat="Str" value="80"/>
        <PlayerStat stat="Dex" value="95"/>
        <PlayerStat stat="Int" value="240"/>
        <PlayerStat stat="Spirit" value="160"/>
        <PlayerStat stat="SpiritUnreserved" value="40"/>
      </Build>
    </PathOfBuilding2>"""

    code = "pob2:" + _encode_pob_xml(xml_poe2, url_safe=True).rstrip("=")
    prof, err = import_pob2_code(code)
    assert err is None
    assert prof is not None
    assert prof.source == "pob2"
    assert prof.name == "Stormweaver Crit"
    assert prof.char_class == "Stormweaver"
    assert prof.level == 92
    assert prof.weapon_set == 3
    assert prof.preset_key == "stormweaver_es"
    assert prof.fire_res == 97
    assert prof.cold_res == 85
    assert prof.lightning_res == 90
    assert prof.chaos_res == 35
    assert prof.req_int == 240
    assert prof.spirit_total == 160
    assert prof.spirit_reserved == 120

    # Reject PoE 1 code by targetVersion
    xml_poe1_ver = """<PathOfBuilding>
      <Build level="95" targetVersion="3_25" className="Witch" ascendClassName="Necromancer"/>
    </PathOfBuilding>"""
    prof1, err1 = import_pob2_code(_encode_pob_xml(xml_poe1_ver))
    assert prof1 is None
    assert err1 is not None and "PoE 1" in err1

    # Reject PoE 1 code by className
    xml_poe1_cls = """<PathOfBuilding>
      <Build level="90" className="Duelist" ascendClassName="Slayer"/>
    </PathOfBuilding>"""
    prof2, err2 = import_pob2_code(_encode_pob_xml(xml_poe1_cls))
    assert prof2 is None
    assert err2 is not None and "PoE 1" in err2

    # Invalid strings
    p_bad, e_bad = import_pob2_code("not-valid-b64!!!")
    assert p_bad is None
    assert e_bad is not None


def test_import_build_file_json_and_atomic_save_load(tmp_path: Path) -> None:
    payload = {
        "name": "Deadeye Mapper",
        "class": "Deadeye",
        "level": 88,
        "preset_key": "deadeye_lightning",
        "weapon_set": 2,
        "resistances": {"fire": 88, "cold": 82, "lightning": 91, "chaos": 12},
        "attributes": {"str": 70, "dex": 210, "int": 95},
        "spirit": {"total": 130, "reserved": 100},
    }
    prof, err = import_build_file(json.dumps(payload))
    assert err is None
    assert prof is not None
    assert prof.source == "dotbuild"
    assert prof.char_class == "Deadeye"
    assert prof.weapon_set == 2
    assert prof.fire_res == 88
    assert prof.req_dex == 210
    assert prof.spirit_total == 130
    assert prof.spirit_reserved == 100

    # PoE 1 JSON rejected
    bad_prof, bad_err = import_build_file(json.dumps({"game": "poe1", "name": "Old Build"}))
    assert bad_prof is None
    assert bad_err is not None and "PoE 1" in bad_err

    # Atomic save/load roundtrip
    path = tmp_path / "build_profile.json"
    save_build_profile(prof, path)
    loaded = load_build_profile(path)
    assert loaded == prof

    # Corrupt file falls back cleanly
    path.write_text("{corrupt", encoding="utf-8")
    fallback = load_build_profile(path)
    assert isinstance(fallback, BuildProfile)
    assert fallback.preset_key == "custom"


def test_upgrade_finder_cap_aware_comparison() -> None:
    finder = UpgradeFinder(
        config=AppConfig(),
        economy=MagicMock(),
        matcher=MagicMock(),
        trade=MagicMock(),
    )
    current = ParsedItem(
        raw_text="Current Body",
        item_class="Body Armours",
        rarity="Rare",
        armour=ArmourStats(armour=400),
        mods=[_mod("+40% to Cold Resistance")],
    )
    cand_item = ParsedItem(
        raw_text="Upgrade Body",
        item_class="Body Armours",
        rarity="Rare",
        armour=ArmourStats(armour=700),
        req_str=160,
        mods=[_mod("+10% to Cold Resistance")],
    )
    listing = TradeListing(
        listing_id="lst1",
        seller="seller",
        indexed="",
        age_text="1m",
        original_amount=10,
        original_currency="exalted",
        exalted_value=10.0,
        divine_value=0.1,
        item_name="Upgrade Body",
        parsed_item=cand_item,
    )
    profile = BuildProfile(
        fire_res=85,
        cold_res=80,
        lightning_res=85,
        chaos_res=0,
        req_str=140,
    )

    # Backwards-compatible default (no build_profile)
    base_res = finder.compare_candidate(current, listing)
    assert base_res.verdict == "big_upgrade"

    # With build_profile + keep_caps_and_reqs=True -> penalized & uncertain + warnings in cons
    cap_res = finder.compare_candidate(
        current,
        listing,
        build_profile=profile,
        keep_caps_and_reqs=True,
    )
    assert cap_res.score < base_res.score - 50.0
    assert cap_res.verdict == "uncertain"
    assert any("CAP BREAK" in c for c in cap_res.cons)
    assert any("REQ FAIL" in c for c in cap_res.cons)


def test_build_tab_widget_offscreen_and_preview() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.i18n import get_language
    from poe2_exalt_overlay.ui.tabs.build_tab import BuildTabWidget
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    qapp = QApplication.instance() or QApplication([])
    prev_lang = get_language()
    try:
        set_language("en")

        w = BuildTabWidget()
        w.setStyleSheet(DARK_QSS)
        w.resize(980, 680)

        emitted_presets: list[str] = []
        emitted_syncs: list[bool] = []
        emitted_profiles: list[BuildProfile] = []
        w.preset_applied.connect(emitted_presets.append)
        w.sync_equipped_requested.connect(lambda: emitted_syncs.append(True))
        w.profile_changed.connect(emitted_profiles.append)

        prof = BuildProfile(
            name="Deadeye Lightning Mapper",
            preset_key="deadeye_lightning",
            char_class="Deadeye",
            level=91,
            weapon_set=1,
            map_ele_penalty=-60,
            fire_res=92,
            cold_res=57,  # broken! -18%
            lightning_res=81,
            chaos_res=24,
            req_str=95,
            req_dex=215,
            req_int=102,
            spirit_total=130,
            spirit_reserved=100,
            source="pob2",
        )
        w.set_profile(prof)
        assert w.profile().fire_res == 92
        assert "CAP BREAK" in w.cold_card.badge_lbl.text()
        assert "OK" in w.fire_card.badge_lbl.text()
        assert "STATUS" not in w.overall_status_pill.text()

        w.apply_preset_btn.click()
        assert emitted_presets == ["deadeye_lightning"]

        w.sync_btn.click()
        assert emitted_syncs == [True]

        w.res_spins["cold"].setValue(80)
        assert emitted_profiles and emitted_profiles[-1].cold_res == 80
        assert "OK" in w.cold_card.badge_lbl.text()

        # PoB2 import through UI
        xml_ok = """<PathOfBuilding2>
          <Build name="UI Test" level="77" className="Monk" activeWeaponSet="2">
            <PlayerStat stat="FireResist" value="75"/>
            <PlayerStat stat="ColdResist" value="75"/>
            <PlayerStat stat="LightningResist" value="75"/>
            <PlayerStat stat="ChaosResist" value="15"/>
            <PlayerStat stat="Spirit" value="100"/>
          </Build>
        </PathOfBuilding2>"""
        w.import_edit.setText(_encode_pob_xml(xml_ok))
        w.import_btn.click()
        assert w.profile().name == "UI Test"
        assert w.profile().weapon_set == 2
        assert w.import_banner.objectName() == "SuccessBanner"

        # Retranslate works across TR/EN/ZH
        for lang in ("tr", "zh", "en"):
            set_language(lang)
            w.retranslate_ui()
            assert w.title_lbl.text()

        # Render realistic preview image
        w.set_profile(prof)
        w.import_banner.setVisible(False)
        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        w.show()
        qapp.processEvents()
        pm = w.grab()
        assert pm.save(str(PREVIEW_PATH), "PNG")
        assert PREVIEW_PATH.exists() and PREVIEW_PATH.stat().st_size > 1000
        w.close()
    finally:
        set_language(prev_lang)
