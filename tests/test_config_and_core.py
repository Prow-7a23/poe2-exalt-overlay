"""Config coercion, atomic write, and core controller guard tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from poe2_exalt_overlay.config import AppConfig


def test_config_load_strict_coercion_and_nan_guards(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    defaults = AppConfig()
    cfg_path.write_text(
        json.dumps(
            {
                "dashboard_overlay_mode": "false",
                "show_ingame_dock": "0",
                "auto_check_updates": "no",
                "show_whats_new": "off",
                "instant_buyout_only": "false",
                "hideout_f5_open_world_map": "false",
                "show_dashboard_on_start": "0",
                "overlay_opacity": "nan",
                "dashboard_opacity": "inf",
                "min_roll_ratio": "-inf",
                "upgrade_budget": "nan",
                "character_level": True,
                "hotkey_price_check": 123,
                "hotkey_open_trade": "   ",
                "hotkey_hideout": None,
                "upgrade_budget_currency": "mirror",
                "language": 999,
            }
        ),
        encoding="utf-8",
    )

    loaded = AppConfig.load(cfg_path)
    assert loaded.dashboard_overlay_mode is False
    assert loaded.show_ingame_dock is False
    assert loaded.auto_check_updates is False
    assert loaded.show_whats_new is False
    assert loaded.instant_buyout_only is False
    assert loaded.hideout_f5_open_world_map is False
    assert loaded.show_dashboard_on_start is False

    assert loaded.overlay_opacity == defaults.overlay_opacity
    assert loaded.dashboard_opacity == defaults.dashboard_opacity
    assert loaded.min_roll_ratio == defaults.min_roll_ratio
    assert loaded.upgrade_budget == defaults.upgrade_budget
    assert loaded.character_level == defaults.character_level

    assert loaded.hotkey_price_check == defaults.hotkey_price_check
    assert loaded.hotkey_open_trade == defaults.hotkey_open_trade
    assert loaded.hotkey_hideout == defaults.hotkey_hideout
    assert loaded.upgrade_budget_currency == defaults.upgrade_budget_currency
    assert loaded.language == defaults.language


def test_config_load_bool_strings_true_and_valid_currency(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "dashboard_overlay_mode": "true",
                "show_ingame_dock": "1",
                "instant_buyout_only": "yes",
                "hideout_f5_open_world_map": "on",
                "upgrade_budget_currency": "divine",
                "overlay_opacity": 0.1,
                "dashboard_opacity": 2.0,
                "min_roll_ratio": 0.2,
                "character_level": 150,
                "upgrade_budget": -5,
            }
        ),
        encoding="utf-8",
    )

    loaded = AppConfig.load(cfg_path)
    assert loaded.dashboard_overlay_mode is True
    assert loaded.show_ingame_dock is True
    assert loaded.instant_buyout_only is True
    assert loaded.hideout_f5_open_world_map is True
    assert loaded.upgrade_budget_currency == "divine"
    assert loaded.overlay_opacity == 0.45
    assert loaded.dashboard_opacity == 1.0
    assert loaded.min_roll_ratio == 0.5
    assert loaded.character_level == 100
    assert loaded.upgrade_budget == 0.0


def test_config_save_is_atomic_and_preserves_existing_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "config.json"
    original = AppConfig(league="Standard", account_name="Tester")
    original.save(cfg_path)
    before_text = cfg_path.read_text(encoding="utf-8")

    # No lingering temp files on normal save
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]

    # If os.replace fails, original file stays intact and temp file is cleaned up
    def _boom(_src: str, _dst: Path) -> None:
        raise OSError("disk failure")

    monkeypatch.setattr(os, "replace", _boom)
    updated = AppConfig(league="Hardcore", account_name="Other")
    with pytest.raises(OSError, match="disk failure"):
        updated.save(cfg_path)

    assert cfg_path.read_text(encoding="utf-8") == before_text
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_controller_hotkey_ignores_stale_clipboard_when_copy_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from poe2_exalt_overlay.ui import app as app_mod

    cls = app_mod.PoE2OverlayController
    ticker_msgs: list[str] = []
    checked: list[str] = []
    ctrl = SimpleNamespace(
        HK_PRICE_CHECK=cls.HK_PRICE_CHECK,
        HK_OPEN_TRADE=cls.HK_OPEN_TRADE,
        HK_QUICK_SEARCH=cls.HK_QUICK_SEARCH,
        HK_TOGGLE_DASHBOARD=cls.HK_TOGGLE_DASHBOARD,
        HK_HIDEOUT=cls.HK_HIDEOUT,
        _game_hwnd_to_restore=777,
        _known_overlay_hwnds=lambda: set(),
        _hotkey_vk=lambda _hid: 0x44,
        dashboard=SimpleNamespace(
            isVisible=lambda: True,
            ticker_lbl=SimpleNamespace(setText=ticker_msgs.append),
        ),
        tray=SimpleNamespace(showMessage=lambda *args: None),
        check_clipboard_text=lambda txt, pos: checked.append(txt),
        app=SimpleNamespace(clipboard=lambda: SimpleNamespace(text=lambda: "Item Class: Rings\nRarity: Rare\nOld Item")),
    )

    monkeypatch.setattr(app_mod, "trigger_poe2_copy", lambda *_a, **_kw: (False, 999, (10, 20)))
    monkeypatch.setattr(app_mod.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))

    cls._on_win32_hotkey(ctrl, cls.HK_PRICE_CHECK)
    assert checked == []
    assert ctrl._game_hwnd_to_restore == 777
    assert len(ticker_msgs) == 1

    cls._on_win32_hotkey(ctrl, cls.HK_OPEN_TRADE)
    assert checked == []
    assert ctrl._game_hwnd_to_restore == 777


def test_controller_trade_search_updates_matching_history_entry() -> None:
    from types import SimpleNamespace

    from poe2_exalt_overlay.models import CurrencyRates, ParsedItem, PriceCheckContext, TradeSearchResult
    from poe2_exalt_overlay.ui import app as app_mod

    cls = app_mod.PoE2OverlayController
    saved = 0

    def _save() -> None:
        nonlocal saved
        saved += 1

    item_a = ParsedItem(raw_text="RAW_A", rarity="Rare", name="Item A", base_type="Ring")
    ctx_a = PriceCheckContext(
        item=item_a, league="Standard", rates=CurrencyRates(league="Standard"), trade_url="https://t/a"
    )
    ctx_other = PriceCheckContext(
        item=ParsedItem(raw_text="RAW_C"),
        league="Standard",
        rates=CurrencyRates(league="Standard"),
        trade_url="https://t/c",
    )

    ctrl = SimpleNamespace(
        _ctx_history_ids={},
        _shutting_down=False,
        config=SimpleNamespace(
            history=[
                {"id": "id-b", "title": "Item B", "price": "5 Ex", "league": "Standard", "trade_url": "https://t/b", "raw_text": "RAW_B"},
                {"id": "id-a", "title": "Item A", "price": "1 Ex", "league": "Standard", "trade_url": "https://t/a", "raw_text": "RAW_A"},
            ],
            save=_save,
        ),
        dashboard=SimpleNamespace(set_history=lambda _h: None),
        overlay=SimpleNamespace(set_trade_result=lambda _r: None),
        pricer=SimpleNamespace(
            run_trade_search=lambda *_a, **_kw: TradeSearchResult(query_id="q", total=2, trade_url="https://t/a", median_exalted=42.0)
        ),
        _spawn=lambda fn, on_done, _on_err=None: on_done(fn()),
    )
    ctrl._find_history_entry_for_context = lambda c: cls._find_history_entry_for_context(ctrl, c)
    cls._bind_context_history_id(ctrl, ctx_a, "id-a")

    cls._run_trade_search(ctrl, ctx_a, [], False, True, True)
    assert ctrl.config.history[0]["price"] == "5 Ex"
    assert ctrl.config.history[1]["price"].startswith("~42")
    assert saved == 1

    # Unmatched item (e.g. shop preview) must not overwrite history[0]
    cls._run_trade_search(ctrl, ctx_other, [], False, True, True)
    assert ctrl.config.history[0]["price"] == "5 Ex"
    assert saved == 1


def test_controller_save_ui_layout_preserves_overlay_and_dock_on_empty_reset() -> None:
    from types import SimpleNamespace

    from poe2_exalt_overlay.ui import app as app_mod

    cls = app_mod.PoE2OverlayController
    reset_calls: list[str] = []
    ctrl = SimpleNamespace(
        _last_dock_pos=[120, 40],
        _last_overlay_layout={"width": 460, "pos": [10, 20]},
        config=SimpleNamespace(ui_layout={}, save=lambda: None),
        dock=SimpleNamespace(position_default=lambda: reset_calls.append("dock")),
        overlay=SimpleNamespace(reset_ui_layout=lambda **_kw: reset_calls.append("overlay")),
    )

    # Simulate DashboardWindow.reset_ui_layout() replacing config.ui_layout={} and emitting {}
    cls._save_ui_layout(ctrl, {})
    assert ctrl.config.ui_layout == {
        "dock_pos": [120, 40],
        "overlay": {"width": 460, "pos": [10, 20]},
    }
    assert reset_calls == []


def test_controller_cleanup_stops_timers_and_waits_before_closing_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from poe2_exalt_overlay.ui import app as app_mod

    cls = app_mod.PoE2OverlayController
    events: list[str] = []

    class _FakeTimer:
        def __init__(self, name: str) -> None:
            self.name = name

        def stop(self) -> None:
            events.append(f"stop:{self.name}")

    class _FakePool:
        def waitForDone(self, timeout_ms: int) -> bool:
            events.append(f"wait:{timeout_ms}")
            return True

    ctrl = SimpleNamespace(
        _shutting_down=False,
        _dock_watch_timer=_FakeTimer("dock"),
        _whats_new_timer=_FakeTimer("whats_new"),
        _update_check_timer=_FakeTimer("update"),
        dock=SimpleNamespace(hide=lambda: events.append("dock:hide")),
        stash_highlight=SimpleNamespace(hide=lambda: events.append("stash:hide")),
        dashboard=SimpleNamespace(flush_ui_layout=lambda: events.append("dash:flush")),
        overlay=SimpleNamespace(flush_ui_layout=lambda: events.append("ov:flush")),
        _batch_cancel=SimpleNamespace(set=lambda: events.append("cancel:batch")),
        _update_cancel=SimpleNamespace(set=lambda: events.append("cancel:update")),
        hotkey_filter=SimpleNamespace(unregister_all=lambda: events.append("hk:unreg")),
        economy=SimpleNamespace(close=lambda: events.append("close:economy")),
        trade=SimpleNamespace(close=lambda: events.append("close:trade")),
        updater=SimpleNamespace(close=lambda: events.append("close:updater")),
    )

    monkeypatch.setattr(app_mod.QThreadPool, "globalInstance", staticmethod(lambda: _FakePool()))

    cls._cleanup(ctrl)
    assert ctrl._shutting_down is True
    assert "stop:dock" in events
    assert "stop:whats_new" in events
    assert "stop:update" in events
    assert "stash:hide" in events
    wait_idx = events.index("wait:1500")
    assert wait_idx < events.index("close:economy")
    assert wait_idx < events.index("close:trade")
    assert wait_idx < events.index("close:updater")



def test_pricer_routes_lineage_support_gem_to_economy_and_sets_hint() -> None:
    from types import SimpleNamespace

    from poe2_exalt_overlay.models import CurrencyRates, EconomyQuote, TradeSearchResult
    from poe2_exalt_overlay.pricer import PriceChecker
    from poe2_exalt_overlay.stat_matcher import StatMatcher

    quote = EconomyQuote(
        name="Guatelitzi's Ablation",
        base_type="Guatelitzi's Ablation",
        category="LineageSupportGems",
        exalted_value=9.14,
        divine_value=0.03,
        chaos_value=0.69,
        source="poe.ninja",
    )
    fake_econ = SimpleNamespace(
        resolve_league=lambda _lg: "Conquerors of Wraeclast",
        get_rates=lambda _lg: CurrencyRates(league="Conquerors of Wraeclast", exalted_per_divine=296.5, exalted_per_chaos=13.3),
        lookup_item=lambda _lg, item: quote if item.name == "Guatelitzi's Ablation" else None,
        lookup_unidentified_unique=lambda _lg, _bt: [],
    )
    fake_trade = SimpleNamespace(
        set_poesessid=lambda _s: None,
        search_and_fetch=lambda *_a, **_kw: TradeSearchResult(
            query_id="q1",
            total=0,
            trade_url="https://www.pathofexile.com/trade2/search/poe2/Standard/q1",
            listings=[],
            warning="No listings matched these filters.",
        ),
    )
    pricer = PriceChecker(AppConfig(), fake_econ, StatMatcher(), fake_trade)
    raw = """Item Class: Support Gems
Rarity: Gem
Guatelitzi's Ablation
--------
Support, Lineage
--------
When an Offering from Supported Skills dies, Regenerate 5% of your Life and Mana per second
Offerings from Supported Skills grant you a Power Charge every 4 seconds
"""
    ctx = pricer.prepare_check(raw)
    assert ctx.mode == "economy"
    assert ctx.economy_quote is not None
    assert ctx.economy_quote.exalted_value == 9.14
    assert ctx.economy_quote.category == "LineageSupportGems"

    res = pricer.run_trade_search(ctx, ctx.filter_rows, use_base_type=True, instant_only=True)
    assert res.warning is not None
    assert "Currency Exchange" in res.warning or "Alva" in res.warning
