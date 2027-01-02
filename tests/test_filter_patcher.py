"""Tests for pure PoE 2 .filter safe patcher and FilterTabWidget UI."""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.filter_patcher import (
    BEGIN_MARKER,
    END_MARKER,
    build_filter_patch_block,
    compute_patch_stats,
    default_output_path,
    get_build_base_classes,
    patch_filter_file,
    strip_patch_block,
)
from poe2_exalt_overlay.i18n import get_language, set_language, t
from poe2_exalt_overlay.models import CurrencyRates, EconomyQuote
from poe2_exalt_overlay.ui.tabs.filter_tab import FilterTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/"
    "jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25/"
    "filter_tab_preview.png"
)


def _sample_rates(ex_per_div: float = 300.0) -> CurrencyRates:
    return CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=ex_per_div,
        exalted_per_chaos=14.0,
    )


def _sample_quotes() -> list[EconomyQuote]:
    return [
        EconomyQuote("Mirror of Kalandra", "", "Currency", 95000.0, 316.6, 6785.0),
        EconomyQuote("Divine Orb", "", "Currency", 300.0, 1.0, 21.4),
        EconomyQuote("Omen of Whittling", "", "Ritual", 450.0, 1.5, 32.1),
        EconomyQuote("Soul Core of Azcapa", "", "SoulCores", 320.0, 1.07, 22.8),
        EconomyQuote("Greater Iron Rune", "", "Runes", 45.0, 0.15, 3.2),
        EconomyQuote("Chaos Orb", "", "Currency", 14.0, 0.047, 1.0),
        EconomyQuote("Exalted Orb", "", "Currency", 1.0, 0.0033, 0.07),
        EconomyQuote("Omen of Amelioration", "", "Ritual", 85.0, 0.28, 6.0),
        EconomyQuote("Perfect Jeweller's Orb", "", "Currency", 180.0, 0.6, 12.8),
        EconomyQuote("Headhunter", "Heavy Belt", "UniqueAccessories", 12000.0, 40.0, 857.0),
    ]


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        if app.styleSheet() != DARK_QSS:
            app.setStyleSheet(DARK_QSS)
    return app


def test_filter_patcher_has_zero_qt_imports() -> None:
    src_path = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "filter_patcher.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("PySide", "PyQt", "qtpy"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("PySide", "PyQt", "qtpy"))


def test_default_output_path_avoids_overwrite() -> None:
    p = Path("/tmp/filters/NeverSink.filter")
    assert default_output_path(p) == Path("/tmp/filters/NeverSink_PoE2Exalt.filter")

    already = Path("/tmp/filters/NeverSink_PoE2Exalt.filter")
    out2 = default_output_path(already)
    assert out2 != already
    assert out2.suffix == ".filter"

    no_ext = Path("/tmp/filters/MyFilter")
    assert default_output_path(no_ext) == Path("/tmp/filters/MyFilter_PoE2Exalt.filter")


def test_build_filter_patch_block_tiers_and_bases() -> None:
    rates = _sample_rates(300.0)
    quotes = _sample_quotes()

    block = build_filter_patch_block(
        quotes,
        rates,
        preset_key="deadeye_lightning",
        high_div=1.0,
        mid_ex=15.0,
        include_build_bases=True,
    )

    assert block.startswith(BEGIN_MARKER)
    assert block.strip().endswith(END_MARKER)

    # S-tier items (≥ 300 Ex)
    assert '"Divine Orb"' in block
    assert '"Mirror of Kalandra"' in block
    assert '"Omen of Whittling"' in block
    assert '"Soul Core of Azcapa"' in block
    assert "SetFontSize 45" in block
    assert "PlayAlertSound 6 300" in block
    assert "MinimapIcon 0 Red Star" in block
    assert "PlayEffect Red" in block

    # A-tier items (15 <= ex < 300)
    assert '"Greater Iron Rune"' in block
    assert '"Omen of Amelioration"' in block
    assert '"Perfect Jeweller\'s Orb"' in block
    assert "SetFontSize 40" in block
    assert "PlayAlertSound 2 220" in block
    assert "MinimapIcon 1 Yellow Circle" in block
    assert "PlayEffect Yellow" in block

    # Below threshold / non-exchange unique excluded from Currency/Omen/Socketable patch
    assert '"Chaos Orb"' not in block
    assert '"Exalted Orb"' not in block
    assert '"Heavy Belt"' not in block

    # Build base highlight for deadeye_lightning
    assert 'Class == "Bows" "Quivers"' in block
    assert "deadeye_lightning" in block

    stats = compute_patch_stats(
        quotes,
        rates,
        preset_key="deadeye_lightning",
        high_div=1.0,
        mid_ex=15.0,
        include_build_bases=True,
    )
    assert stats.s_tier_count == 4
    assert stats.a_tier_count == 3
    assert stats.build_base_count == 2


@pytest.mark.parametrize(
    ("preset_key", "expected_classes"),
    [
        ("deadeye_lightning", ("Bows", "Quivers")),
        ("titan_slam", ("Two Hand Maces", "One Hand Maces", "Body Armours")),
        ("witch_minions", ("Sceptres", "Foci")),
        ("stormweaver_es", ("Wands", "Foci", "Staves")),
        ("invoker_crit", ("Quarterstaves",)),
        ("custom", ()),
    ],
)
def test_build_preset_classes(preset_key: str, expected_classes: tuple[str, ...]) -> None:
    assert get_build_base_classes(preset_key) == expected_classes
    block = build_filter_patch_block(
        [],
        _sample_rates(),
        preset_key=preset_key,
        include_build_bases=True,
    )
    for cls in expected_classes:
        assert f'"{cls}"' in block


def test_build_block_sanitizes_and_dedups_s_over_a() -> None:
    quotes = [
        EconomyQuote('Divine "Orb"\n#bad', "", "Currency", 350.0, 1.16, 25.0),
        EconomyQuote("Omen of Whittling", "", "Ritual", 500.0, 1.66, 35.0),
        EconomyQuote("Omen of Whittling", "", "Ritual", 40.0, 0.13, 2.8),
    ]
    block = build_filter_patch_block(quotes, _sample_rates(300.0), high_div=1.0, mid_ex=15.0)
    assert block.count('"Omen of Whittling"') == 1
    assert '"Divine Orb bad"' in block
    assert "\n#bad" not in block


def test_patch_filter_file_never_modifies_source_and_is_idempotent(tmp_path: Path) -> None:
    src = tmp_path / "BaseFilter.filter"
    original_content = (
        "# User base filter\r\n"
        "Show\r\n"
        '    Class == "Stackable Currency"\r\n'
        "    SetFontSize 35\r\n"
    )
    src.write_bytes(original_content.encode("utf-8"))
    original_bytes = src.read_bytes()

    out = default_output_path(src)
    block1 = build_filter_patch_block(_sample_quotes(), _sample_rates(300.0), preset_key="titan_slam")
    written = patch_filter_file(src, out, block1)

    assert written == out
    assert src.read_bytes() == original_bytes  # source untouched byte-for-byte
    text1 = out.read_text(encoding="utf-8")
    assert text1.count(BEGIN_MARKER) == 1
    assert text1.count(END_MARKER) == 1
    assert "# User base filter" in text1
    assert "titan_slam" in text1

    # Re-patching from the already-patched output into a third file replaces old block cleanly
    out2 = tmp_path / "BaseFilter_RePatched.filter"
    block2 = build_filter_patch_block(_sample_quotes(), _sample_rates(300.0), preset_key="invoker_crit")
    patch_filter_file(out, out2, block2)

    text2 = out2.read_text(encoding="utf-8")
    assert text2.count(BEGIN_MARKER) == 1
    assert text2.count(END_MARKER) == 1
    assert "titan_slam" not in text2
    assert "invoker_crit" in text2
    assert strip_patch_block(text2) == strip_patch_block(text1)
    assert src.read_bytes() == original_bytes


def test_patch_filter_file_rejects_same_source_and_symlink(tmp_path: Path) -> None:
    src = tmp_path / "My.filter"
    src.write_text("Show\n    SetFontSize 32\n", encoding="utf-8")
    block = build_filter_patch_block(_sample_quotes(), _sample_rates())

    with pytest.raises(ValueError):
        patch_filter_file(src, src, block)

    with pytest.raises(ValueError):
        patch_filter_file(src, src.parent / "." / src.name, block)

    link = tmp_path / "MyLink.filter"
    try:
        os.symlink(src, link)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(ValueError):
            patch_filter_file(src, link, block)

    with pytest.raises(FileNotFoundError):
        patch_filter_file(tmp_path / "missing.filter", tmp_path / "out.filter", block)

    assert src.read_text(encoding="utf-8") == "Show\n    SetFontSize 32\n"


def test_filter_tab_widget_offscreen_and_preview(tmp_path: Path) -> None:
    app = _ensure_qapp()
    prev_lang = get_language()
    try:
        set_language("tr")
        tab = FilterTabWidget()
        tab.setStyleSheet(DARK_QSS)
        tab.resize(940, 620)
        tab.set_market_data(_sample_rates(300.0), _sample_quotes())
        tab.set_preset_key("deadeye_lightning")

        assert "Divine Orb" in tab.current_patch_block()
        assert "deadeye_lightning" in tab.current_patch_block()
        assert "S: 4 · A: 3 · Bases: 2" in tab.stats_pill.text()

        # Verify source -> safe output flow and signal emission
        src = tmp_path / "NeverSink_SemiStrict.filter"
        src_text = 'Show\n    Rarity == Unique\n    SetFontSize 40\n'
        src.write_text(src_text, encoding="utf-8")

        emitted: list[str] = []
        tab.filter_generated.connect(emitted.append)
        tab.set_source_path(src)
        assert tab.output_path().endswith("NeverSink_SemiStrict_PoE2Exalt.filter")

        tab.generate_btn.click()
        assert len(emitted) == 1
        saved = Path(emitted[0])
        assert saved.exists()
        assert src.read_text(encoding="utf-8") == src_text
        assert BEGIN_MARKER in saved.read_text(encoding="utf-8")
        assert t("dash.filter.saved") in tab.status_lbl.text()

        # Force same-path error check
        tab.out_edit.setText(str(src))
        tab._on_generate_clicked()
        assert tab.status_lbl.text() == t("dash.filter.err_same")

        # Restore safe output path & capture preview screenshot
        tab.out_edit.setText(str(default_output_path(src)))
        tab._set_status("saved", default_output_path(src).name)
        tab.show()
        app.processEvents()
        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        pixmap = tab.grab()
        assert pixmap.save(str(PREVIEW_PATH))
        assert PREVIEW_PATH.exists() and PREVIEW_PATH.stat().st_size > 0

        # Check language switching (en, zh, tr)
        for lang in ("en", "zh", "tr"):
            set_language(lang)
            tab.retranslate_ui()
            assert tab.header_lbl.text() == t("dash.filter.hdr", lang=lang)
            assert tab.generate_btn.text() == t("dash.filter.generate", lang=lang)
            assert tab.preset_pill.text() == t("dash.build.preset.deadeye_lightning", lang=lang)
    finally:
        set_language(prev_lang)
