"""Çok dilli destek (TR / EN / ZH) birim testleri."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.craft_advisor import CraftAdvisor
from poe2_exalt_overlay.economy_client import get_category_label
from poe2_exalt_overlay.i18n import (
    SUPPORTED_LANGUAGES,
    get_language,
    normalize_language,
    set_language,
    shop_verdict_label,
    slot_label,
    t,
)
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.locales import LOCALES, en
from poe2_exalt_overlay.models import CurrencyRates, EconomyQuote, TradeListing
from poe2_exalt_overlay.samples import (
    SAMPLE_DESECRATED_SWORD,
    SAMPLE_LEVELING_SWORD,
    SAMPLE_RARE_BOW,
)
from poe2_exalt_overlay.shop_tracker import evaluate_pricing_verdict
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.upgrade_finder import SLOT_ORDER, UpgradeFinder

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)(?:[:!][^}]*)?\}")

ALL_UI_LANGS = ("tr", "en", "fr", "de", "pt", "ru", "th", "zh-tw", "zh", "es", "ko", "ja")


def test_locale_catalogs_have_exact_parity_and_placeholders() -> None:
    expected_labels = [
        ("tr", "Türkçe"),
        ("en", "English"),
        ("fr", "Français"),
        ("de", "Deutsch"),
        ("pt", "Português (Brasil)"),
        ("ru", "Русский"),
        ("th", "ไทย"),
        ("zh-tw", "繁體中文"),
        ("zh", "简体中文"),
        ("es", "Español"),
        ("ko", "한국어"),
        ("ja", "日本語"),
    ]
    assert list(SUPPORTED_LANGUAGES) == expected_labels
    assert set(LOCALES) == set(ALL_UI_LANGS)

    en_keys = set(en.STRINGS)
    assert len(en_keys) >= 1800

    for lang_code in ALL_UI_LANGS:
        cat = LOCALES[lang_code]
        cat_keys = set(cat)
        assert cat_keys == en_keys, f"EN vs {lang_code} mismatch: missing={sorted(en_keys - cat_keys)[:10]} extra={sorted(cat_keys - en_keys)[:10]}"
        for key in sorted(en_keys):
            val = cat[key]
            assert isinstance(val, str) and val.strip(), f"Empty string {lang_code}.{key}"
            ph_en = set(_PLACEHOLDER_RE.findall(en.STRINGS[key]))
            ph_cur = set(_PLACEHOLDER_RE.findall(val))
            assert ph_en == ph_cur, f"Placeholder mismatch for {lang_code}.{key}: {ph_cur} vs {ph_en}"


def test_config_language_default_normalization_and_roundtrip(tmp_path: Path) -> None:
    assert AppConfig().language == "tr"
    assert normalize_language("TR-tr") == "tr"
    assert normalize_language("en_US") == "en"
    assert normalize_language("us") == "en"
    assert normalize_language("fr-FR") == "fr"
    assert normalize_language("de_DE") == "de"
    assert normalize_language("pt-BR") == "pt"
    assert normalize_language("ru-RU") == "ru"
    assert normalize_language("th-TH") == "th"
    assert normalize_language("zh-TW") == "zh-tw"
    assert normalize_language("zh_Hant") == "zh-tw"
    assert normalize_language("zh-HK") == "zh-tw"
    assert normalize_language("tw") == "zh-tw"
    assert normalize_language("zh-CN") == "zh"
    assert normalize_language("zh_Hans") == "zh"
    assert normalize_language("zh") == "zh"
    assert normalize_language("es-ES") == "es"
    assert normalize_language("sp") == "es"
    assert normalize_language("ko-KR") == "ko"
    assert normalize_language("kr") == "ko"
    assert normalize_language("ja-JP") == "ja"
    assert normalize_language("jp") == "ja"
    assert normalize_language("xx-unknown") == "tr"
    assert normalize_language("") == "tr"

    for lang in ALL_UI_LANGS:
        p = tmp_path / f"cfg_{lang}.json"
        AppConfig(language=lang).save(p)
        loaded = AppConfig.load(p)
        assert loaded.language == lang

    raw_zh = tmp_path / "cfg_zh_cn.json"
    raw_zh.write_text('{"language": "zh-CN"}', encoding="utf-8")
    assert AppConfig.load(raw_zh).language == "zh"

    raw_tw = tmp_path / "cfg_zh_tw.json"
    raw_tw.write_text('{"language": "zh-TW"}', encoding="utf-8")
    assert AppConfig.load(raw_tw).language == "zh-tw"

    raw_bad = tmp_path / "cfg_bad.json"
    raw_bad.write_text('{"language": "zz"}', encoding="utf-8")
    assert AppConfig.load(raw_bad).language == "tr"


def test_multilang_wait_changelog_and_stat_search(tmp_path: Path) -> None:
    from poe2_exalt_overlay.changelog import CHANGELOG_ENTRIES, render_entry_html
    from poe2_exalt_overlay.trade_client import format_rate_wait_duration

    prev = get_language()
    try:
        durations = {}
        for lang in ALL_UI_LANGS:
            set_language(lang)
            durations[lang] = format_rate_wait_duration(125)
            assert durations[lang]
        assert "sn" in durations["tr"]
        assert "m" in durations["en"]
        assert "Min." in durations["de"]
        assert "분" in durations["ko"]
        assert "分" in durations["ja"]
        assert "นาที" in durations["th"]
        assert "мин" in durations["ru"]

        # Changelog must not fall back to Turkish headers for non-TR/EN/ZH languages
        entry = CHANGELOG_ENTRIES[0]
        assert "Nouveautés" in render_entry_html(entry, lang="fr")
        assert "Neue Funktionen" in render_entry_html(entry, lang="de")
        assert "新機能" in render_entry_html(entry, lang="ja")
        assert "Yenilikler" not in render_entry_html(entry, lang="fr")
        assert "Yenilikler" not in render_entry_html(entry, lang="de")
        assert "Yenilikler" not in render_entry_html(entry, lang="ja")

        # Multilingual stat search finds Fire Resistance across all new scripts
        matcher = StatMatcher(cache_dir=tmp_path)
        entries = matcher.catalog_entries_for_class("Rings")
        for query in (
            "résistance au feu",
            "feuerwiderstand",
            "resistência a fogo",
            "сопротивление огню",
            "ต้านทานไฟ",
            "火焰抗性",
            "resistencia al fuego",
            "화염 저항",
            "火耐性",
        ):
            assert any(
                query in str(e.get("search_text") or "")
                and "fire resistance" in str(e.get("ref") or "").lower()
                for e in entries
            ), f"Stat search alias missing for: {query!r}"
    finally:
        set_language(prev)


def test_backend_engines_localize_in_tr_en_zh_and_preserve_canonical_keys(tmp_path: Path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)
    bow = parse_item_text(SAMPLE_RARE_BOW)
    sword = parse_item_text(SAMPLE_LEVELING_SWORD)
    desec = parse_item_text(SAMPLE_DESECRATED_SWORD)
    rates = CurrencyRates(league="Conquerors of Wraeclast", exalted_per_divine=195.8, exalted_per_chaos=6.35)
    quotes = [
        EconomyQuote(
            name="Blacksmith's Whetstone",
            base_type="Blacksmith's Whetstone",
            category="Currency",
            exalted_value=0.5,
            divine_value=0.0025,
            chaos_value=0.08,
        ),
        EconomyQuote(
            name="Exalted Orb",
            base_type="Exalted Orb",
            category="Currency",
            exalted_value=1.0,
            divine_value=0.005,
            chaos_value=0.16,
        ),
    ]
    advisor = CraftAdvisor()

    try:
        # Canonical slot keys must never be translated internally
        assert SLOT_ORDER[0] == "Silah (Ana El)"
        assert SLOT_ORDER[2] == "Kask"

        # Empty item error in TR / EN / ZH
        set_language("tr")
        assert get_language() == "tr"
        with pytest.raises(ValueError, match="boş"):
            parse_item_text("   ")

        set_language("en")
        with pytest.raises(ValueError, match="empty"):
            parse_item_text("   ")

        set_language("zh")
        with pytest.raises(ValueError, match="空"):
            parse_item_text("   ")

        # Category & shop verdict labels
        labels = {}
        verdicts = {}
        dps_labels = {}
        plan_headlines = {}
        plan_phases = {}
        for lang in ("tr", "en", "zh"):
            set_language(lang)
            labels[lang] = get_category_label("Runes")
            verdict_code, v_lbl, _, _, _ = evaluate_pricing_verdict(50.0, 100.0)
            assert verdict_code == "very_low"
            verdicts[lang] = v_lbl
            assert shop_verdict_label("fair") == t("shop.verdict.fair")

            flt_rows = matcher.build_filter_rows(bow)
            dps_labels[lang] = flt_rows[0].label

            plan = advisor.build_craft_plan(
                desec,
                league="Conquerors of Wraeclast",
                quotes=quotes,
                rates=rates,
            )
            plan_headlines[lang] = plan.verdict_headline
            plan_phases[lang] = plan.recommendations[0].phase_label
            # Official English PoE2 currency names stay immutable across locales
            curr_names = [r.currency_name for r in plan.recommendations]
            assert "Well of Souls" in curr_names
            assert "Exalted Orb" in curr_names

        assert len(set(labels.values())) == 3
        assert len(set(verdicts.values())) == 3
        assert "Toplam DPS" in dps_labels["tr"]
        assert "Total DPS" in dps_labels["en"]
        assert "总 DPS" in dps_labels["zh"]
        assert len(set(plan_headlines.values())) == 3
        assert len(set(plan_phases.values())) == 3

        # Slot display labels change while canonical SLOT_ORDER remains unchanged
        set_language("en")
        assert slot_label("Silah (Ana El)") == "Weapon (Main)"
        assert SLOT_ORDER[0] == "Silah (Ana El)"
        set_language("zh")
        assert slot_label("Silah (Ana El)") == "主手武器"
        assert SLOT_ORDER[0] == "Silah (Ana El)"
        set_language("tr")
        assert slot_label("Silah (Ana El)") == "Silah (Ana El)"

        # UpgradeFinder labels localize dynamically
        from poe2_exalt_overlay.economy_client import EconomyClient
        from poe2_exalt_overlay.trade_client import Trade2Client

        econ = EconomyClient(cache_dir=tmp_path)
        try:
            finder = UpgradeFinder(AppConfig(), econ, matcher, Trade2Client())
            cand_item = parse_item_text(SAMPLE_LEVELING_SWORD.replace("Adds 12 to 24 Physical Damage", "Adds 25 to 45 Physical Damage"))
            lst = TradeListing(
                listing_id="c1",
                seller="Seller1",
                indexed="",
                age_text="5dk",
                original_amount=10,
                original_currency="exalted",
                exalted_value=10.0,
                divine_value=0.05,
                sale_type="securable",
                parsed_item=cand_item,
            )
            set_language("en")
            cand_en = finder.compare_candidate(sword, lst)
            set_language("zh")
            cand_zh = finder.compare_candidate(sword, lst)
            assert cand_en.primary_label == "Total DPS"
            assert cand_zh.primary_label == "总 DPS"
        finally:
            econ.close()
    finally:
        set_language("tr")
