"""Tüm 11 resmi PoE 2 oyun istemcisi dili (EN + 10 yerel dil) için normalleştirme testleri."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from poe2_exalt_overlay.client_normalizer import (
    _LANG_ITEM_CLASS_MARKERS,
    detect_poe2_item_lang,
    is_poe2_item_text,
    load_client_lang_map,
    normalize_poe2_clipboard_text,
)
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.samples import SAMPLE_RARE_BOW

ALL_LOCAL_LANGS = ["tr", "fr", "de", "pt", "ru", "th", "tw", "es", "kr", "jp"]


@pytest.mark.parametrize("lang", ALL_LOCAL_LANGS)
def test_client_map_integrity(lang: str) -> None:
    data = load_client_lang_map(lang)
    assert data["lang"] == lang
    assert data["item_class_markers"]
    # Every marker stored in JSON must be listed in fast detection table
    assert set(data["item_class_markers"]) <= set(_LANG_ITEM_CLASS_MARKERS[lang])
    assert len(data["classes"]) >= 40
    assert len(data["bases"]) >= 700
    assert len(data["mods"]) >= 350
    # Must contain Item Class & Rarity headers
    header_vals = set(data["headers"].values())
    assert "Item Class" in header_vals
    assert "Rarity" in header_vals
    assert "Item Level" in header_vals
    assert "Requirements" in header_vals
    # Verify no stray /tr/ prefix leaked into base names
    for en_base in data["bases"].values():
        assert not en_base.startswith("/tr/")


@pytest.mark.parametrize("lang", ALL_LOCAL_LANGS)
def test_synthetic_item_detection_and_parse_per_language(lang: str) -> None:
    data = load_client_lang_map(lang)
    # Build a realistic item snippet directly from each language's actual dictionary entries
    ic_label = next(k for k, v in data["headers"].items() if v == "Item Class")
    rar_label = next(k for k, v in data["headers"].items() if v == "Rarity")
    ilvl_label = next(k for k, v in data["headers"].items() if v == "Item Level")
    armour_label = next(k for k, v in data["headers"].items() if v == "Armour")
    req_label = next(k for k, v in data["headers"].items() if v == "Requirements")
    corrupted_flag = next(k for k, v in data["flags"].items() if v == "Corrupted")
    normal_rarity = next(k for k, v in data["rarities"].items() if v == "Normal")
    body_class_loc = next(
        (k for k, v in data["classes"].items() if v == "Body Armours"),
        next(iter(data["classes"].keys())),
    )
    body_class_en = data["classes"][body_class_loc]
    sample_base_loc, sample_base_en = next(iter(data["bases"].items()))

    colon = "：" if lang == "jp" else ":"
    text = "\n".join([
        f"{ic_label}{colon} {body_class_loc}",
        f"{rar_label}{colon} {normal_rarity}",
        sample_base_loc,
        "--------",
        f"{armour_label}{colon} 500",
        "--------",
        f"{req_label}{colon} 50",
        "--------",
        f"{ilvl_label}{colon} 75",
        "--------",
        corrupted_flag,
    ])

    assert is_poe2_item_text(text) is True
    assert detect_poe2_item_lang(text) == lang

    parsed = parse_item_text(text)
    assert parsed.item_class == body_class_en
    assert parsed.rarity == "Normal"
    assert parsed.base_type == sample_base_en
    assert parsed.item_level == 75
    assert parsed.corrupted is True
    assert parsed.armour is not None
    assert parsed.armour.armour == 500.0


def test_real_style_german_japanese_russian_items() -> None:
    de_item = """Gegenstandsklasse: Körperrüstungen
Seltenheit: Selten
Sturmhaut
--------
Rüstung: 812 (erhöht)
--------
Erfordert: Stufe 60, 102 Stärke
--------
Gegenstandsstufe: 72
--------
Verderbt"""
    assert detect_poe2_item_lang(de_item) == "de"
    p_de = parse_item_text(de_item)
    assert p_de.rarity == "Rare"
    assert p_de.item_level == 72
    assert p_de.req_level == 60
    assert p_de.req_str == 102
    assert p_de.corrupted is True
    assert p_de.armour is not None and p_de.armour.armour == 812.0

    ru_item = """Класс предмета: Нательные доспехи
Редкость: Волшебный
--------
Броня: 450
--------
Требуется: Уровень 42, 70 Сила
--------
Уровень предмета: 50"""
    assert detect_poe2_item_lang(ru_item) == "ru"
    p_ru = parse_item_text(ru_item)
    assert p_ru.rarity == "Magic"
    assert p_ru.item_level == 50
    assert p_ru.req_level == 42
    assert p_ru.req_str == 70
    assert p_ru.armour is not None and p_ru.armour.armour == 450.0

    jp_item = """アイテムクラス：ボディアーマー
レアリティ：レア
--------
アーマー：620
--------
装備条件：レベル 55、筋力 90
--------
アイテムレベル：68"""
    assert detect_poe2_item_lang(jp_item) == "jp"
    p_jp = parse_item_text(jp_item)
    assert p_jp.rarity == "Rare"
    assert p_jp.item_level == 68
    assert p_jp.req_level == 55
    assert p_jp.req_str == 90
    assert p_jp.armour is not None and p_jp.armour.armour == 620.0


def test_english_passthrough_and_tw_pseudo_preference() -> None:
    assert detect_poe2_item_lang(SAMPLE_RARE_BOW) == "en"
    assert normalize_poe2_clipboard_text(SAMPLE_RARE_BOW) == SAMPLE_RARE_BOW
    # Verify tw prefers explicit/real cold resistance over pseudo total when available
    tw = load_client_lang_map("tw")
    assert tw["rarities"].get("普通") == "Normal"
    raw_tw_mods = json.loads(
        (Path("poe2_exalt_overlay/data/client_maps/tw.json")).read_text(encoding="utf-8")
    )["mods"]
    assert any("cold resistance" in v.lower() and "total" not in v.lower() for v in raw_tw_mods.values())


def test_multiline_requirements_across_locales_and_fr_polarity() -> None:
    samples = {
        "de": (
            """Gegenstandsklasse: Zweihandschwerter
Seltenheit: Selten
Test
Langschwert
--------
Anforderungen:
Stufe: 65
Stärke: 120
Geschicklichkeit: 80
--------
Gegenstandsstufe: 70""",
            (65, 120, 80, None),
        ),
        "fr": (
            """Classe d'objet: Armures
Rareté: Rare
Test
Plastron
--------
Prérequis:
Niveau: 65
For: 120
--------
Niveau de l'objet: 70""",
            (65, 120, None, None),
        ),
        "ru": (
            """Класс предмета: Доспехи
Редкость: Редкий
Тест
Латы
--------
Требования:
Уровень: 65
Сила: 120
--------
Уровень предмета: 70""",
            (65, 120, None, None),
        ),
        "jp": (
            """アイテムクラス：ボディアーマー
レアリティ：レア
テスト
プレート
--------
装備条件：
レベル：65
筋力：120
--------
アイテムレベル：70""",
            (65, 120, None, None),
        ),
    }
    for lang, (text, (exp_lvl, exp_str, exp_dex, exp_int)) in samples.items():
        assert detect_poe2_item_lang(text) == lang
        parsed = parse_item_text(text)
        assert (parsed.req_level, parsed.req_str, parsed.req_dex, parsed.req_int) == (
            exp_lvl,
            exp_str,
            exp_dex,
            exp_int,
        ), f"Failed for {lang}"

    fr = load_client_lang_map("fr")
    inverted = [
        (k, v)
        for k, v in fr["mods"].items()
        if "reduced " in k.lower() and "increased " in v.lower()
    ]
    assert inverted == []

