"""Tests for PoE 2 1.0 offline cheat sheet data, tag explanations, and CheatSheetOverlay UI."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.i18n import get_language, set_language, t
from poe2_exalt_overlay.ui.cheatsheet_overlay import (
    SECTION_KEYS,
    CheatSheetOverlay,
    explain_tag,
    load_cheatsheets,
)

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25/"
    "cheatsheet_overlay_preview.png"
)

LANGS = ("tr", "en", "zh")

REQUIRED_GLOSSARY_CODES = {
    "DESC",
    "FRAC",
    "SANCT",
    "CORR",
    "MIRR",
    "EXP",
    "IMP",
    "RUNE",
    "SPIRIT",
    "DEF",
    "DPS",
    "META",
    "PSD",
    "WAYSTONE",
    "TABLET",
    "NEXUS",
}


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def restore_lang():
    prev = get_language()
    yield
    set_language(prev)


def test_cheatsheets_schema_and_multilang_completeness():
    data = load_cheatsheets()
    assert data["schema_version"] == 1
    assert data["game_version"] == "1.0"
    assert "sections" in data

    sections = data["sections"]
    assert set(sections.keys()) == set(SECTION_KEYS)

    for sec in ("acts", "bosses", "crafting"):
        entries = sections[sec]
        assert isinstance(entries, list) and len(entries) >= 5
        ids = set()
        for entry in entries:
            assert entry["id"] not in ids
            ids.add(entry["id"])
            assert str(entry.get("tag", "")).strip()
            for lang in LANGS:
                assert str(entry["title"][lang]).strip(), f"{sec}.{entry['id']}.title.{lang}"
                assert str(entry["subtitle"][lang]).strip(), f"{sec}.{entry['id']}.subtitle.{lang}"
                bullets = entry["bullets"][lang]
                assert isinstance(bullets, list) and len(bullets) >= 3
                assert all(str(b).strip() for b in bullets)

    glossary = sections["glossary"]
    assert isinstance(glossary, list)
    codes = {str(e["code"]).upper() for e in glossary}
    assert REQUIRED_GLOSSARY_CODES.issubset(codes)
    for entry in glossary:
        for lang in LANGS:
            assert str(entry["title"][lang]).strip()
            assert str(entry["description"][lang]).strip()


def test_cheatsheets_poe2_patch10_accuracy():
    data = load_cheatsheets()
    acts_blob = str(data["sections"]["acts"])
    bosses_blob = str(data["sections"]["bosses"])
    crafting_blob = str(data["sections"]["crafting"])

    # Real Act 5 / Act 6 & resistance penalty rules
    assert "The Hideaway" in acts_blob
    assert "Gizli Yer" in acts_blob
    assert "All That Remains" in acts_blob
    assert "-60%" in acts_blob
    assert "0%" in acts_blob
    assert "Act 1" in acts_blob and "Act 6" in acts_blob

    # Key Pinnacle / endgame bosses
    for boss in ("Arbiter of Ash", "Atziri", "Xesht", "Olroth", "King in the Mists", "Zarokh"):
        assert boss in bosses_blob

    # Key PoE 2 crafting / omen entries
    for term in (
        "Greater Exalted Orb",
        "Perfect Exalted Orb",
        "35+",
        "50+",
        "Sinistral Exaltation",
        "Dextral Exaltation",
        "Greater Exaltation",
        "Catalysing Exaltation",
        "Omen of Whittling",
        "Omen of Light",
        "Omen of Abyssal Echoes",
        "Omen of Putrefaction",
        "Forgemark",
        "Catalyst",
        "Uncut Skill Gem",
    ):
        assert term in crafting_blob


def test_explain_tag_languages_and_aliases():
    for lang in LANGS:
        desc = explain_tag("DESC", lang=lang)
        frac = explain_tag("FRAC", lang=lang)
        assert desc is not None and desc[0] and desc[1]
        assert frac is not None and frac[0] and frac[1]

    # Case-insensitive + alias lookup
    assert explain_tag("desc", lang="en") == explain_tag("DES", lang="en")
    assert explain_tag("DESEC", lang="tr") == explain_tag("DESC", lang="tr")
    assert explain_tag("pseudo", lang="en") == explain_tag("PSD", lang="en")

    # Active language default
    set_language("tr")
    tr_title, _ = explain_tag("FRAC")
    set_language("zh")
    zh_title, _ = explain_tag("FRAC")
    assert tr_title != zh_title

    # Unknown / empty returns None
    assert explain_tag("") is None
    assert explain_tag("NONEXISTENT_BADGE") is None


def test_cheatsheet_overlay_search_tabs_retranslate_and_preview(qapp):
    set_language("tr")
    ov = CheatSheetOverlay()
    try:
        # Frameless, always-on-top, clean 560x520 default
        flags = ov.windowFlags()
        assert bool(flags & Qt.WindowType.FramelessWindowHint)
        assert bool(flags & Qt.WindowType.WindowStaysOnTopHint)
        assert ov.width() == 560
        assert ov.height() == 520

        # 4 tabs using cs.* keys (Qt escapes '&' as '&&' to prevent mnemonic underscore)
        assert ov.tabs.count() == 4
        assert ov.tabs.tabText(0).replace("&&", "&") == t("cs.tab.acts")
        assert ov.tabs.tabText(1).replace("&&", "&") == t("cs.tab.bosses")
        assert ov.tabs.tabText(2).replace("&&", "&") == t("cs.tab.crafting")
        assert ov.tabs.tabText(3).replace("&&", "&") == t("cs.tab.glossary")

        # open_section switches tab & filters
        ov.open_section("bosses", "Xesht")
        qapp.processEvents()
        assert ov.isVisible()
        assert ov.active_section() == "bosses"
        assert ov.visible_card_count("bosses") == 1
        assert "(1)" in ov.tabs.tabText(1)

        # Auto-jump when section omitted and query is an exact badge code
        ov.open_section("", "FRAC")
        qapp.processEvents()
        assert ov.active_section() == "glossary"
        assert ov.visible_card_count("glossary") >= 1

        # Empty search result handled gracefully
        ov.open_section("acts", "zzz_no_such_term_xyz")
        qapp.processEvents()
        assert ov.visible_card_count("acts") == 0

        # Language switch updates title, placeholder, tabs & cards
        for lang in ("en", "zh", "tr"):
            set_language(lang)
            ov.retranslate_ui()
            ov.open_section("acts", "")
            qapp.processEvents()
            assert ov.windowTitle() == t("cs.title")
            assert ov.search_edit.placeholderText() == t("cs.search_ph")
            assert ov.tabs.tabText(0).replace("&&", "&") == t("cs.tab.acts")
            assert ov.visible_card_count("acts") == 8

        # Render preview screenshot (Turkish default view with Acts cards)
        set_language("tr")
        ov.retranslate_ui()
        ov.open_section("acts", "")
        ov.resize(560, 520)
        qapp.processEvents()
        qapp.processEvents()
        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        pixmap = ov.grab()
        assert not pixmap.isNull()
        assert pixmap.save(str(PREVIEW_PATH), "PNG")
        assert PREVIEW_PATH.stat().st_size > 5_000

        # Escape closes overlay
        QTest.keyClick(ov, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert not ov.isVisible()
    finally:
        ov.close()
        ov.deleteLater()
