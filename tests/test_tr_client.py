"""Türkçe Path of Exile 2 oyun istemcisi (Ctrl+C / Ctrl+Alt+C) ayrıştırma testleri."""

from __future__ import annotations

from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import ModOrigin
from poe2_exalt_overlay.samples import SAMPLE_RARE_BOW
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.tr_item_normalizer import (
    is_poe2_item_text,
    is_turkish_poe2_item_text,
    load_tr_client_map,
    normalize_poe2_clipboard_text,
)

USER_TR_MAGIC_ARMOUR = """Eşya Sınıfı: Gövde Zırhı
Nadirlik: Büyülü
Mors Kalınlaştırılmış Kolezyum Zırhı
--------
Zırh: 727 (augmented)
--------
Gerektirdiği: Seviye 54, 86 Kuv
--------
Eşya Seviyesi: 57
--------
{ Yerleşik Değiştirici }
Cannot be Light Stunned
--------
{ Ön Ek Değiştirici "Kalınlaştırılmış" (Kademe: 4) — Zırh }
%74(68-79) zırh artışı
{ Son Ek Değiştirici "Mors" (Kademe: 4) — Elemental, Soğuk, Direnç }
Soğuk Direncine %+26(26-30)
"""


def test_tr_client_map_loaded() -> None:
    data = load_tr_client_map()
    assert data["classes"].get("Gövde Zırhı") == "Body Armours"
    assert data["bases"].get("Kolezyum Zırhı") == "Colosseum Plate"
    assert data["mods"].get("%# zırh artışı") == "#% increased Armour"
    assert data["mods"].get("soğuk direncine %+#") == "+#% to Cold Resistance"


def test_detection_helpers() -> None:
    assert is_poe2_item_text(USER_TR_MAGIC_ARMOUR) is True
    assert is_turkish_poe2_item_text(USER_TR_MAGIC_ARMOUR) is True
    assert is_poe2_item_text(SAMPLE_RARE_BOW) is True
    assert is_turkish_poe2_item_text(SAMPLE_RARE_BOW) is False
    assert is_poe2_item_text("merhaba dunya") is False
    assert is_poe2_item_text("") is False


def test_english_passthrough() -> None:
    assert normalize_poe2_clipboard_text(SAMPLE_RARE_BOW) == SAMPLE_RARE_BOW


def test_user_reported_turkish_magic_armour_end_to_end() -> None:
    item = parse_item_text(USER_TR_MAGIC_ARMOUR)
    assert item.item_class == "Body Armours"
    assert item.rarity == "Magic"
    assert item.base_type == "Colosseum Plate"
    assert item.item_level == 57
    assert item.req_level == 54
    assert item.req_str == 86
    assert item.armour is not None
    assert item.armour.armour == 727.0

    # Implicit mod kept in English
    implicits = [m for m in item.mods if m.origin == ModOrigin.IMPLICIT]
    assert len(implicits) == 1
    assert "Cannot be Light Stunned" in implicits[0].clean_text

    # Explicit mods normalized with tiers and values preserved
    explicits = [m for m in item.mods if m.origin == ModOrigin.EXPLICIT]
    assert len(explicits) == 2

    armour_mod = next(m for m in explicits if "Armour" in m.clean_text)
    assert armour_mod.tier == 4
    assert armour_mod.affix_type == "prefix"
    assert armour_mod.values[0] == 74.0
    assert armour_mod.roll_min == 68.0
    assert armour_mod.roll_max == 79.0

    cold_mod = next(m for m in explicits if "Cold Resistance" in m.clean_text)
    assert cold_mod.tier == 4
    assert cold_mod.affix_type == "suffix"
    assert cold_mod.values[0] == 26.0
    assert cold_mod.roll_min == 26.0
    assert cold_mod.roll_max == 30.0

    # Pseudo totals and Trade2 stat matcher work seamlessly
    assert item.pseudo_totals.get("total_ele_res") == 26.0
    matcher = StatMatcher()
    imp_stat_id, _, _ = matcher.match_mod(implicits[0], item.item_class)
    assert imp_stat_id == "implicit.stat_1000739259"
    cold_stat_id, _, _ = matcher.match_mod(cold_mod, item.item_class)
    assert cold_stat_id == "explicit.stat_4220027924"
    armour_stat_id, _, _ = matcher.match_mod(armour_mod, item.item_class)
    assert armour_stat_id == "explicit.stat_1062208444"


def test_turkish_plain_copy_and_corrupted_flag() -> None:
    plain_tr = """Eşya Sınıfı: Gövde Zırhı
Nadirlik: Normal
Kolezyum Zırhı
--------
Zırh: 418
--------
Gerektirdiği: Seviye 54, 86 Kuv
--------
Eşya Seviyesi: 60
--------
Bozulmuş
"""
    item = parse_item_text(plain_tr)
    assert item.item_class == "Body Armours"
    assert item.rarity == "Normal"
    assert item.base_type == "Colosseum Plate"
    assert item.item_level == 60
    assert item.corrupted is True
