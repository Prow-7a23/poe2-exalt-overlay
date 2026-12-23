"""Unit and offscreen UI tests for regex_builder, alerts, RegexTabWidget, and quick replies."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay import alerts, win_hook
from poe2_exalt_overlay.i18n import get_language, set_language
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import CurrencyRates, ItemMod, ModOrigin, ParsedItem
from poe2_exalt_overlay.regex_builder import (
    REGEX_CHIPS,
    REGEX_CHIPS_BY_KEY,
    STASH_REGEX_LIMIT,
    analyze_waystone_mods,
    build_stash_regex,
)
from poe2_exalt_overlay.samples import SAMPLE_MAGIC_WAYSTONE, SAMPLE_RARE_BODY_ARMOUR
from poe2_exalt_overlay.ui.tabs.regex_tab import RegexTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25/regex_tab_preview.png"
)


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_waystone(
    mod_lines: list[str],
    *,
    rarity_pct: int | None = None,
    pack_size: int | None = None,
    drop_chance: int | None = None,
    tier: int = 15,
) -> ParsedItem:
    return ParsedItem(
        raw_text="Waystone",
        item_class="Waystones",
        rarity="Rare",
        base_type=f"Waystone (Tier {tier})",
        waystone_tier=tier,
        waystone_rarity=rarity_pct,
        waystone_pack_size=pack_size,
        waystone_drop_chance=drop_chance,
        mods=[
            ItemMod(raw_text=line, clean_text=line, origin=ModOrigin.EXPLICIT)
            for line in mod_lines
        ],
    )


def test_analyze_waystone_critical_vs_danger_and_nexus_ready() -> None:
    ws = _make_waystone(
        [
            "-8% maximum Player Resistances",
            "Monsters Penetrate 15% Elemental Resistances",
            "Players are Cursed with Elemental Weakness",
            "Players are Cursed with Temporal Chains",
            "Players have 40% less Recovery Rate of Life and Energy Shield",
            "Monsters have 280% increased Critical Hit Chance",
            "Monsters gain 25% of Damage as Extra Fire Damage",
            "Area contains patches of Chilled Ground",
            "Monsters reflect 18% of Physical Damage",  # Must NOT trigger fake PoE 1 reflect badge
        ],
        rarity_pct=75,
        pack_size=30,
        drop_chance=120,
    )
    badges = analyze_waystone_mods(ws)
    by_code = {b.code: b for b in badges}

    assert by_code["max_res"].level == "critical"
    assert "does NOT" in by_code["max_res"].detail
    assert by_code["ele_pen"].level == "critical"
    assert "does NOT" in by_code["ele_pen"].detail

    assert by_code["ele_weak"].level == "danger"
    assert "overcap" in by_code["ele_weak"].detail.lower()
    assert by_code["temp_chains"].level == "danger"
    assert by_code["less_recovery"].level == "danger"

    assert by_code["crit"].level == "warn"
    assert by_code["extra_fire"].level == "warn"
    assert by_code["ground_dmg"].level == "warn"

    assert by_code["nexus_ready"].level == "good"
    assert by_code["high_rarity"].level == "good"
    assert by_code["high_packsize"].level == "good"
    assert by_code["high_drop"].level == "good"

    # No fake PoE 1 instant reflect badge by default.
    assert not any("reflect" in b.code.lower() or "reflect" in b.label.lower() for b in badges)

    # Sorted by severity: critical -> danger -> warn -> good
    order = {"critical": 0, "danger": 1, "warn": 2, "good": 3}
    assert [order[b.level] for b in badges] == sorted(order[b.level] for b in badges)


def test_analyze_waystone_sample_and_ignores_normal_gear() -> None:
    sample_ws = parse_item_text(SAMPLE_MAGIC_WAYSTONE)
    ws_badges = analyze_waystone_mods(sample_ws)
    assert any(b.code == "flask_charges" and b.level == "warn" for b in ws_badges)
    assert not any(b.code == "nexus_ready" for b in ws_badges)

    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    assert analyze_waystone_mods(armour) == []

    # Precursor Tablet is analyzed (not ignored).
    tablet = ParsedItem(
        raw_text="Breach Precursor Tablet",
        item_class="Precursor Tablets",
        rarity="Magic",
        base_type="Breach Tablet",
        mods=[
            ItemMod(
                raw_text="Players are Cursed with Enfeeble",
                clean_text="Players are Cursed with Enfeeble",
                origin=ModOrigin.EXPLICIT,
            )
        ],
    )
    tab_badges = analyze_waystone_mods(tablet)
    assert any(b.code == "enfeeble" and b.level == "danger" for b in tab_badges)


def test_build_stash_regex_groups_langs_custom_and_limit() -> None:
    expected_keys = {
        "no_max_res",
        "no_ele_pen",
        "no_ele_weak",
        "no_temp_chains",
        "no_less_recovery",
        "no_crit",
        "no_ground_dmg",
        "t15_16",
        "rare_only",
        "high_rarity",
        "high_packsize",
        "nexus_4mod",
        "breach",
        "ritual",
        "delirium",
        "expedition",
        "abyss",
        "overseer",
        "irradiated",
        "temple",
        "ms_25",
        "life_70",
        "dual_res",
        "spirit",
        "plus_skill",
        "rarity",
        "open_socket",
        "magic_rare",
    }
    assert expected_keys == set(REGEX_CHIPS_BY_KEY.keys())
    assert len(REGEX_CHIPS) == 28

    empty = build_stash_regex([])
    assert empty.pattern == ""
    assert empty.length == 0
    assert empty.limit == STASH_REGEX_LIMIT
    assert empty.exceeds_limit is False
    assert empty.active_keys == []

    # Positive + negated groups + tablet OR grouping + custom terms (including !negated)
    res_en = build_stash_regex(
        ["breach", "ritual", "t15_16", "no_max_res", "no_ele_pen", "unknown_ignored"],
        lang="en",
        custom_terms=["+30% quality", "!burning"],
    )
    assert '"breach|ritual"' in res_en.pattern
    assert '"tier 1[56]"' in res_en.pattern
    assert '"+30% quality"' in res_en.pattern
    assert '"!max.*res|penetrat|burning"' in res_en.pattern
    assert res_en.active_keys == ["breach", "ritual", "t15_16", "no_max_res", "no_ele_pen"]
    assert res_en.length == len(res_en.pattern)
    assert res_en.exceeds_limit is False

    # Turkish client patterns differ cleanly from EN
    res_tr = build_stash_regex(["breach", "ritual", "t15_16", "no_max_res"], lang="tr")
    assert '"yarık|ritüel"' in res_tr.pattern
    assert '"kademe 1[56]"' in res_tr.pattern
    assert '"!maks.*dir"' in res_tr.pattern

    # Exceeds 250-char limit detection
    all_keys = [chip.key for chip in REGEX_CHIPS]
    over = build_stash_regex(all_keys, lang="en", custom_terms=["x" * 60])
    assert over.length > 250
    assert over.exceeds_limit is True


def test_classify_value_tier_and_play_chime_offscreen() -> None:
    rates = CurrencyRates(league="Standard", exalted_per_divine=200.0)
    assert alerts.classify_value_tier(0.0, rates) == 0
    assert alerts.classify_value_tier(-5.0, rates) == 0
    assert alerts.classify_value_tier(float("nan"), rates) == 0
    assert alerts.classify_value_tier(14.9, rates, mid_ex=15.0, high_div=1.0) == 0
    assert alerts.classify_value_tier(15.0, rates, mid_ex=15.0, high_div=1.0) == 1
    assert alerts.classify_value_tier(199.9, rates, mid_ex=15.0, high_div=1.0) == 1
    assert alerts.classify_value_tier(200.0, rates, mid_ex=15.0, high_div=1.0) == 2
    assert alerts.classify_value_tier(120.0, rates, mid_ex=15.0, high_div=0.5) == 2

    # Without a Divine rate, should not falsely classify 1 Ex as a jackpot.
    assert alerts.classify_value_tier(50.0, rates=None, mid_ex=15.0, high_div=1.0) == 1
    assert alerts.classify_value_tier(5.0, rates=None, mid_ex=15.0, high_div=1.0) == 0

    # Non-crashing no-op on Linux / offscreen
    alerts.play_value_chime(0, enabled=True, volume=0.8)
    alerts.play_value_chime(1, enabled=True, volume=0.8)
    alerts.play_value_chime(2, enabled=True, volume=0.8)
    alerts.play_value_chime(2, enabled=False, volume=0.8)
    alerts.play_value_chime(2, enabled=True, volume=0.0)


def test_live_drop_alert_wav_and_mocked_winsound() -> None:
    import io
    import struct
    import sys
    import types
    import wave

    wav_bytes = alerts.build_live_drop_wav(duration_s=3.0, volume=0.85)
    assert wav_bytes[:4] == b"RIFF"
    assert wav_bytes[8:12] == b"WAVE"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 22050
        dur = wf.getnframes() / float(wf.getframerate())
        assert 2.95 <= dur <= 3.05
        frames = wf.readframes(wf.getnframes())
    samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    assert max(abs(s) for s in samples) > 10000

    # Zero-volume returns valid silent WAV of same length
    silent = alerts.build_live_drop_wav(duration_s=3.0, volume=0.0)
    assert len(silent) == len(wav_bytes)

    # Mocked Windows winsound playback & stop
    calls: list[tuple[object, int]] = []
    fake_winsound = types.SimpleNamespace(
        SND_MEMORY=0x0004,
        SND_ASYNC=0x0001,
        SND_NODEFAULT=0x0002,
        PlaySound=lambda data, flags: calls.append((data, flags)),
        Beep=lambda freq, dur: None,
    )
    with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"winsound": fake_winsound}):
        assert alerts.play_live_drop_alert(enabled=True, duration_s=3.0) is True
        assert len(calls) == 1
        assert isinstance(calls[0][0], (bytes, bytearray)) and calls[0][0][:4] == b"RIFF"
        assert calls[0][1] == (0x0004 | 0x0001 | 0x0002)
        alerts.stop_live_drop_alert()
        assert calls[-1] == (None, 0)
        assert alerts.play_live_drop_alert(enabled=False, duration_s=3.0) is False



def test_send_quick_reply_preset_guards_and_delegates() -> None:
    calls: list[str] = []

    def _fake_send(cmd: str, **kwargs) -> bool:
        calls.append(cmd)
        return True

    with patch.object(win_hook, "send_poe2_chat_command", side_effect=_fake_send):
        assert win_hook.send_quick_reply_preset("") is False
        assert win_hook.send_quick_reply_preset("   \r\n  ") is False
        assert win_hook.send_quick_reply_preset("a" * 251) is False
        assert calls == []

        assert win_hook.send_quick_reply_preset("a" * 250) is True
        assert win_hook.send_quick_reply_preset("1 min\nin map\r\n\r\nty!") is True

    assert calls == ["a" * 250, "1 min in map ty!"]


def test_regex_tab_widget_offscreen_and_preview() -> None:
    app = _get_app()
    prev_lang = get_language()
    set_language("en")
    try:
        tab = RegexTabWidget()
        tab.setStyleSheet(DARK_QSS)
        tab.resize(860, 560)

        assert tab.regex_lang() == "en"
        assert tab.output_edit.text() == ""
        assert tab.copy_btn.isEnabled() is False
        assert tab.limit_banner.isVisible() is False

        # Toggle EN chips
        tab.set_selected_keys(["no_max_res", "no_ele_pen", "no_temp_chains", "t15_16", "breach", "ritual"])
        assert tab.copy_btn.isEnabled() is True
        assert '"breach|ritual"' in tab.output_edit.text()
        assert '"tier 1[56]"' in tab.output_edit.text()
        assert '"!max.*res|penetrat|temporal"' in tab.output_edit.text()

        # Copy feedback
        tab._on_copy_clicked()
        assert "Copied" in tab.copy_btn.text() or "✓" in tab.copy_btn.text()
        assert app.clipboard().text() == tab.output_edit.text()

        # Switch to TR client regex
        tab.set_regex_lang("tr")
        assert tab.regex_lang() == "tr"
        assert '"yarık|ritüel"' in tab.output_edit.text()
        assert "maks.*dir" in tab.output_edit.text()

        # Trigger >250 overflow banner
        tab.custom_input.setText("a" * 260)
        assert tab.current_result().exceeds_limit is True
        assert tab.limit_banner.isHidden() is False
        assert "#F46060" in tab.char_count_lbl.styleSheet()

        # Reset to clean EN visual state and render preview
        tab.clear_selection()
        assert tab.output_edit.text() == ""
        assert tab.limit_banner.isHidden() is True
        tab.set_regex_lang("en")
        tab.set_selected_keys(["no_max_res", "no_ele_pen", "no_temp_chains", "t15_16", "nexus_4mod", "breach", "ritual", "ms_25"])
        tab.custom_input.setText("spirit")
        tab._copied_timer.stop()
        tab._reset_copy_button()
        tab.retranslate_ui()
        tab.show()
        app.processEvents()

        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        pm = tab.grab()
        assert not pm.isNull()
        assert pm.save(str(PREVIEW_PATH), "PNG")
        tab.close()
    finally:
        set_language(prev_lang)
