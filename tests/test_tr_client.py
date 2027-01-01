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


def test_tr_dictionary_fixes_and_headers() -> None:
    data = load_tr_client_map()
    assert "gain #% of elemental damage as extra cold damage" not in data["mods"]
    assert "#% increased movement speed penalty while readied" not in data["mods"]
    assert "#% increased duration of ıgnite, shock and chill on enemies" not in data["mods"]
    assert "#% increased ıgnite magnitude" not in data["mods"]
    assert data["mods"].get("%# daha fazla maksimum can") == "#% more maximum Life"
    for ck in ("Emerald", "Ruby", "Sapphire"):
        assert data["classes"].get(ck) == "Jewels"
    assert data["headers"].get("Canavar Seviyesi") == "Monster Level"
    assert data["headers"].get("Kalan Dirilme") == "Revives Available"
    assert data["headers"].get("Paket Boyutu") == "Pack Size"
    assert data["headers"].get("Sınırlı") == "Limited to"
    assert data["headers"].get("Yetenek Verir") == "Grants Skill"
    assert data["headers"].get("Beceri Verir") == "Grants Skill"


def test_tr_multiline_req_spaced_roll_sign_variant_and_comma_decimal() -> None:
    tr_item = """Eşya Sınıfı: Gövde Zırhı
Nadirlik: Nadir
Bramble Coat
Kolezyum Zırhı
--------
Zırh: 727 (artırılmış)
--------
Gereksinimler:
Seviye: 54
Kuv: 86
Çev: 40
Zek: 20
--------
Eşya Seviyesi: 57
--------
%74 (68-79) zırh artışı
Soğuk Direncine +%26
Fiziksel hasarın %5,03 kadarını can olarak sömürürsün
"""
    item = parse_item_text(tr_item)
    assert item.req_level == 54
    assert item.req_str == 86
    assert item.req_dex == 40
    assert item.req_int == 20
    texts = [m.clean_text for m in item.mods]
    assert "74% increased Armour" in texts
    assert "+26% to Cold Resistance" in texts
    assert "Leeches 5.03% of Physical Damage as Life" in texts
    armour_mod = next(m for m in item.mods if m.clean_text == "74% increased Armour")
    assert armour_mod.roll_min == 68.0
    assert armour_mod.roll_max == 79.0
    assert armour_mod.values == [74.0]
    leech_mod = next(m for m in item.mods if "Leeches" in m.clean_text)
    assert leech_mod.values == [5.03]


def test_tr_waystone_headers_and_emerald_class() -> None:
    tr_ws = """Eşya Sınıfı: Yoltaşı
Nadirlik: Büyülü
Yoltaşı (Kademe 5)
--------
Canavar Seviyesi: 69
Kalan Dirilme: 5
Paket Boyutu: +%12 (artırılmış)
--------
Eşya Seviyesi: 69
"""
    ws = parse_item_text(tr_ws)
    assert ws.monster_level == 69
    assert ws.waystone_revives == 5
    assert ws.waystone_pack_size == 12
    assert ws.mods == []

    tr_jewel = """Eşya Sınıfı: Emerald
Nadirlik: Nadir
Zümrüt Parıltı
Zümrüt
--------
Sınırlı: 1
--------
Eşya Seviyesi: 78
"""
    jewel = parse_item_text(tr_jewel)
    assert jewel.item_class == "Jewels"
    assert jewel.base_type == "Emerald"
    assert jewel.mods == []


def test_tr_nominative_variants_helper() -> None:
    from poe2_exalt_overlay.client_normalizer import _tr_nominative_variants

    # Vowel-stem -s- buffer
    assert "başlıklı maske" in _tr_nominative_variants("başlıklı maskesi")
    assert "bağlı çizme" in _tr_nominative_variants("bağlı çizmesi")
    assert "altın kolye" in _tr_nominative_variants("altın kolyesi")
    assert "can şişe" in _tr_nominative_variants("can şişesi")
    assert "denizci şapka" in _tr_nominative_variants("denizci şapkası")
    assert "avcı ayakkabı" in _tr_nominative_variants("avcı ayakkabısı")
    assert "barok targe" in _tr_nominative_variants("barok targesi")
    assert "avcı palto" in _tr_nominative_variants("avcı paltosu")
    assert "altın manto" in _tr_nominative_variants("altın mantosu")
    assert "ipek cübbe" in _tr_nominative_variants("ipek cübbesi")
    assert "bez sargı" in _tr_nominative_variants("bez sargısı")
    assert "adak elbise" in _tr_nominative_variants("adak elbisesi")
    assert "barbar dövüş sopa" in _tr_nominative_variants("barbar dövüş sopası")
    assert "bilenmiş pençe" in _tr_nominative_variants("bilenmiş pençesi")
    assert "hilal balta" in _tr_nominative_variants("hilal baltası")
    assert "kül asa" in _tr_nominative_variants("kül asası")

    # Consonant-softening reversal (ğ/c/b/d -> k/ç/p/t, ng -> nk)
    assert "topaz yüzük" in _tr_nominative_variants("topaz yüzüğü")
    assert "avcı başlık" in _tr_nominative_variants("avcı başlığı")
    assert "akoya mızrak" in _tr_nominative_variants("akoya mızrağı")
    assert "dengeli uzun kılıç" in _tr_nominative_variants("dengeli uzun kılıcı")
    assert "altın taç" in _tr_nominative_variants("altın tacı")
    assert "dövme çekiç" in _tr_nominative_variants("dövme çekici")
    assert "kobra kırbaç" in _tr_nominative_variants("kobra kırbacı")
    assert "dal çelenk" in _tr_nominative_variants("dal çelengi")

    # Bare 3rd-person possessive vowel drop
    assert "altın kalkan" in _tr_nominative_variants("altın kalkanı")
    assert "altın eldiven" in _tr_nominative_variants("altın eldiveni")
    assert "asker büyük miğfer" in _tr_nominative_variants("asker büyük miğferi")
    assert "kolezyum zırh" in _tr_nominative_variants("kolezyum zırhı")
    assert "ağır kemer" in _tr_nominative_variants("ağır kemeri")
    assert "topaz tılsım" in _tr_nominative_variants("topaz tılsımı")
    assert "demir rün" in _tr_nominative_variants("demir rünü")
    assert "bozulma alamet" in _tr_nominative_variants("bozulma alameti")

    # Irregular vowel-drop stems & apostrophe loanwords
    assert "göğüs" in _tr_nominative_variants("göğsü")
    assert "boyun" in _tr_nominative_variants("boynu")
    assert "omuz" in _tr_nominative_variants("omzu")
    assert "alın" in _tr_nominative_variants("alnı")
    assert "burun" in _tr_nominative_variants("burnu")
    assert "uçurum mühür" in _tr_nominative_variants("uçurum mührü")
    assert "claymore" in _tr_nominative_variants("claymore'u")
    assert "cinquedea" in _tr_nominative_variants("cinquedea'sı")


def test_tr_nominative_bases_and_plural_classes_end_to_end() -> None:
    cases = [
        ("Yüzükler", "Normal", ["Topaz Yüzük"], "Rings", "Topaz Ring"),
        ("Yüzükler", "Nadir", ["Kıvılcım Halkası", "Safir Yüzük"], "Rings", "Sapphire Ring"),
        (
            "Çift Elli Kılıçlar",
            "Nadir",
            ["Kıyamet Kesicisi", "Dengeli Uzun Kılıç"],
            "Two Hand Swords",
            "Balanced Longsword",
        ),
        ("Başlıklar", "Normal", ["Avcı Başlık"], "Helmets", "Hunter Hood"),
        ("Miğferler", "Normal", ["Asker Büyük Miğfer"], "Helmets", "Soldier Greathelm"),
        ("Kasklar", "Normal", ["Başlıklı Maske"], "Helmets", "Hooded Mask"),
        ("Mızraklar", "Normal", ["Akoya Mızrak"], "Spears", "Akoyan Spear"),
        ("Tılsımlar", "Normal", ["Topaz Tılsım"], "Charms", "Topaz Charm"),
        ("Başlıklar", "Normal", ["Dal Çelenk"], "Helmets", "Twig Circlet"),
        ("Yüzükler", "Normal", ["Uçurum Mühür"], "Rings", "Abyssal Signet"),
    ]
    for cls_tr, rarity_tr, name_lines, exp_cls, exp_base in cases:
        raw = "\n".join([
            f"Eşya Sınıfı: {cls_tr}",
            f"Nadirlik: {rarity_tr}",
            *name_lines,
            "--------",
            "Eşya Seviyesi: 65",
        ])
        norm = normalize_poe2_clipboard_text(raw)
        assert f"Item Class: {exp_cls}" in norm
        assert exp_base in norm
        parsed = parse_item_text(raw)
        assert parsed.item_class == exp_cls
        assert parsed.base_type == exp_base


def test_tr_possessive_forms_still_work() -> None:
    possessive_cases = [
        ("Yüzük", "Topaz Yüzüğü", "Rings", "Topaz Ring"),
        ("Çift Elli Kılıç", "Dengeli Uzun Kılıcı", "Two Hand Swords", "Balanced Longsword"),
        ("Başlık", "Avcı Başlığı", "Helmets", "Hunter Hood"),
        ("Gövde Zırhı", "Kolezyum Zırhı", "Body Armours", "Colosseum Plate"),
    ]
    for cls_tr, base_tr, exp_cls, exp_base in possessive_cases:
        raw = f"Eşya Sınıfı: {cls_tr}\nNadirlik: Normal\n{base_tr}\n--------\nEşya Seviyesi: 70\n"
        parsed = parse_item_text(raw)
        assert parsed.item_class == exp_cls
        assert parsed.base_type == exp_base


def test_tr_magic_and_quality_tier_prefixes_and_dotless_i() -> None:
    cases = [
        ("Yüzükler", "Büyülü", "Kıvılcımlı Topaz Yüzük", "Rings", "Topaz Ring"),
        ("Yüzükler", "Büyülü", "Üstün Kıvılcımlı Topaz Yüzük", "Rings", "Topaz Ring"),
        ("Çift Elli Kılıçlar", "Normal", "Üstün Dengeli Uzun Kılıç", "Two Hand Swords", "Balanced Longsword"),
        ("Çift Elli Kılıçlar", "Büyülü", "Üstün Dengeli Uzun Kılıç", "Two Hand Swords", "Balanced Longsword"),
        ("Başlıklar", "Normal", "Olağanüstü Avcı Başlık", "Helmets", "Hunter Hood"),
        ("Yüzükler", "Normal", "Kaliteli Topaz Yüzük", "Rings", "Topaz Ring"),
        # Exact base starting with "Kaliteli " must NOT be stripped
        ("Kemerler", "Normal", "Kaliteli Kemer", "Belts", "Fine Belt"),
        # Exact rune starting with "Üstün " must NOT be stripped
        ("Soketlenebilir", "Normal", "Üstün Asalet Rünü", "Socketable", "Greater Rune of Nobility"),
        # Tier prefixes
        ("Başlıklar", "Normal", "Rün İşlemeli Avcı Başlık", "Helmets", "Runeforged Hunter Hood"),
        ("Gövde Zırhları", "Normal", "Rün Ustalıklı İpek Cübbe", "Body Armours", "Runemastered Silk Robe"),
        ("Yüzükler", "Normal", "Gelişmiş Topaz Yüzük", "Rings", "Advanced Topaz Ring"),
        ("Başlıklar", "Normal", "Uzman Avcı Başlık", "Helmets", "Expert Hunter Hood"),
        ("Yüzükler", "Normal", "Zenginleştirilmiş Topaz Yüzük", "Rings", "Enriched Topaz Ring"),
        ("Başlıklar", "Büyülü", "Kıvılcımlı Rün İşlemeli Avcı Başlık", "Helmets", "Runeforged Hunter Hood"),
        # Turkish I / İ mismatch resilience
        ("Gövde Zırhları", "Normal", "Ipek Cübbe", "Body Armours", "Silk Robe"),
        ("Gövde Zırhları", "Büyülü", "Kıvılcımlı Ipek Cübbe", "Body Armours", "Silk Robe"),
    ]
    for cls_tr, rarity_tr, line, exp_cls, exp_base in cases:
        raw = f"Eşya Sınıfı: {cls_tr}\nNadirlik: {rarity_tr}\n{line}\n--------\nEşya Seviyesi: 72\n"
        parsed = parse_item_text(raw)
        assert parsed.item_class == exp_cls, f"Class mismatch for {line}"
        assert parsed.base_type == exp_base, f"Base mismatch for {line}: got {parsed.base_type!r}"


def test_tr_all_common_plural_item_classes() -> None:
    expected_classes = {
        "Yüzükler": "Rings",
        "Başlıklar": "Helmets",
        "Kasklar": "Helmets",
        "Miğferler": "Helmets",
        "Eldivenler": "Gloves",
        "Çizmeler": "Boots",
        "Ayakkabılar": "Boots",
        "Gövde Zırhları": "Body Armours",
        "Zırhlar": "Body Armours",
        "Kolyeler": "Amulets",
        "Kemerler": "Belts",
        "Tek Elli Kılıçlar": "One Hand Swords",
        "Çift Elli Kılıçlar": "Two Hand Swords",
        "İki Elli Kılıçlar": "Two Hand Swords",
        "Tek Elli Baltalar": "One Hand Axes",
        "Çift Elli Baltalar": "Two Hand Axes",
        "Tek Elli Topuzlar": "One Hand Maces",
        "Çift Elli Topuzlar": "Two Hand Maces",
        "Mızraklar": "Spears",
        "Yaylar": "Bows",
        "Arbaletler": "Crossbows",
        "Asalar": "Staves",
        "Değnekler": "Wands",
        "Dövüş Sopaları": "Quarterstaves",
        "Septerler": "Sceptres",
        "Hançerler": "Daggers",
        "Pençeler": "Claws",
        "Gürzler": "Flails",
        "Kalkanlar": "Shields",
        "Kule Kalkanları": "Shields",
        "Armalı Kalkanlar": "Shields",
        "Küçük Kalkanlar": "Bucklers",
        "Odaklar": "Foci",
        "Sadaklar": "Quivers",
        "Can Şişeleri": "Life Flasks",
        "Mana Şişeleri": "Mana Flasks",
        "Tılsımlar": "Charms",
        "Mücevherler": "Jewels",
        "Yoltaşları": "Waystones",
        "Talismanlar": "Talismans",
        "Tuzaklar": "Traps",
        "Yadigârlar": "Relics",
        "Alametler": "Omen",
    }
    for tr_cls, en_cls in expected_classes.items():
        raw = f"Eşya Sınıfı: {tr_cls}\nNadirlik: Normal\nTopaz Yüzük\n--------\nEşya Seviyesi: 50\n"
        norm = normalize_poe2_clipboard_text(raw)
        assert norm.splitlines()[0] == f"Item Class: {en_cls}", f"Failed for {tr_cls}: {norm.splitlines()[0]}"


def test_load_client_lang_map_cleans_stale_lang_prefix(monkeypatch, tmp_path) -> None:
    import json

    from poe2_exalt_overlay import client_normalizer, data_updater

    fake_tr = tmp_path / "tr.json"
    fake_tr.write_text(
        json.dumps(
            {
                "lang": "tr",
                "headers": {"Eşya Sınıfı": "Item Class", "Nadirlik": "Rarity"},
                "rarities": {"normal": "Normal"},
                "classes": {"Tek Elli Kılıç": "One Hand Swords"},
                "bases": {
                    "Kanlı Kılıcı": "/tr/Bloodied Blade",
                    "Topaz Yüzüğü": "Topaz Ring",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        data_updater,
        "resolve_data_file",
        lambda rel: fake_tr if rel == "client_maps/tr.json" else None,
    )
    client_normalizer.load_client_lang_map.cache_clear()
    try:
        loaded = client_normalizer.load_client_lang_map("tr")
        assert loaded["bases"]["Kanlı Kılıcı"] == "Bloodied Blade"
        assert loaded["bases_low"]["kanlı kılıcı"] == "Bloodied Blade"
        assert loaded["bases_low"]["kanlı kılıç"] == "Bloodied Blade"
        assert loaded["bases_low"]["topaz yüzük"] == "Topaz Ring"
    finally:
        client_normalizer.load_client_lang_map.cache_clear()


