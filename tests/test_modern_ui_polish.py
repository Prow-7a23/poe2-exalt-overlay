"""Regression tests for Modern UI polish, Reduced Motion, a11y, OAuth headers, and collapsed vertical dock."""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton, QTableWidget, QWidget

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget
from poe2_exalt_overlay.ui.live_search_window import LiveSearchWindow
from poe2_exalt_overlay.ui.live_vertical_dock import LiveVerticalDockWidget
from poe2_exalt_overlay.ui.news_ticker import NewsTickerBar
from poe2_exalt_overlay.ui.table_perf import batch_table_update
from poe2_exalt_overlay.ui.theme import DARK_QSS, apply_accessible_names, set_widget_state
from poe2_exalt_overlay.ui.update_dialogs import _open_safe_https_url
from PySide6.QtCore import QUrl


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


def test_config_reduced_motion_roundtrip(tmp_path) -> None:
    cfg = AppConfig(reduced_motion=True)
    p = tmp_path / "cfg.json"
    cfg.save(p)
    loaded = AppConfig.load(p)
    assert loaded.reduced_motion is True


def test_theme_focus_rings_and_design_tokens() -> None:
    assert "QPushButton:focus" in DARK_QSS
    assert "QTabBar::tab:focus" in DARK_QSS
    assert 'QPushButton[variant="hero"]' in DARK_QSS
    assert 'QLabel[tone="muted"]' in DARK_QSS


def test_apply_accessible_names_and_set_widget_state() -> None:
    _app()
    host = QWidget()
    btn = QPushButton("×", host)
    btn.setToolTip("Kapat\nPencereyi gizle")
    updated = apply_accessible_names(host)
    assert updated >= 1
    assert btn.accessibleName() == "Kapat"
    assert set_widget_state(btn, variant="danger") is True
    assert set_widget_state(btn, variant="danger") is False


def test_batch_table_update_restores_state() -> None:
    _app()
    tbl = QTableWidget(0, 2)
    tbl.setSortingEnabled(True)
    with batch_table_update(tbl):
        assert tbl.updatesEnabled() is False
        assert tbl.isSortingEnabled() is False
        assert tbl.signalsBlocked() is True
        tbl.setRowCount(3)
    assert tbl.updatesEnabled() is True
    assert tbl.isSortingEnabled() is True
    assert tbl.signalsBlocked() is False
    assert tbl.rowCount() == 3


def test_collapsed_vertical_dock_compact_2x2_and_reduced_motion() -> None:
    _app()
    dock = LiveVerticalDockWidget()
    dock.set_watches_summary(
        [{"watch_id": "w1", "label": "Djinn Barya", "active": True, "unread": 0}],
        active_count=1,
        total_count=1,
    )
    dock.set_collapsed(True)
    assert dock.is_collapsed() is True
    assert dock.frame.property("collapsed") == "true"
    assert dock.width() <= 72
    assert dock.height() > dock.width()
    assert dock.height() < 235

    dock.set_reduced_motion(True)
    assert dock._reduced_motion is True
    assert not dock._alert_timer.isActive()


def test_news_ticker_and_ingame_dock_reduced_motion() -> None:
    _app()
    bar = NewsTickerBar()
    bar.set_reduced_motion(True)
    assert bar.marquee._reduced_motion is True
    assert not bar.marquee._timer.isActive()

    dock = IngameDockWidget()
    dock.set_reduced_motion(True)
    dock.set_live_status(active_count=1, unread_count=2)
    assert not dock._live_alert_timer.isActive()


def test_live_search_window_reduced_motion() -> None:
    _app()
    win = LiveSearchWindow()
    win.set_reduced_motion(True)
    assert win._reduced_motion is True
    assert not win._alert_pulse_timer.isActive()


def test_safe_https_url_rejects_non_https(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        "poe2_exalt_overlay.ui.update_dialogs.QDesktopServices.openUrl",
        lambda u: opened.append(u.toString()) or True,
    )
    _open_safe_https_url(QUrl("file:///etc/passwd"))
    _open_safe_https_url(QUrl("javascript:alert(1)"))
    _open_safe_https_url(QUrl("https://github.com/akinba/poe2-exalt-overlay"))
    assert opened == ["https://github.com/akinba/poe2-exalt-overlay"]


def test_craft_item_visual_card_and_socketables_icons() -> None:
    _app()
    from poe2_exalt_overlay.craft_advisor import CraftAdvisor
    from poe2_exalt_overlay.item_parser import parse_item_text
    from poe2_exalt_overlay.models import CurrencyRates
    from poe2_exalt_overlay.ui.item_socket_visual import CraftItemVisualCard
    from poe2_exalt_overlay.ui.tabs.socketables_panel import SocketablesPanel

    raw = (
        "Item Class: Two Hand Swords\n"
        "Rarity: Unique\n"
        "Agnar\n"
        "Vampiric Longsword\n"
        "--------\n"
        "Physical Damage: 16-24\n"
        "Attacks per Second: 1.25\n"
        "--------\n"
        "Sockets: S S\n"
        "--------\n"
        "Item Level: 51\n"
        "--------\n"
        "+6.41% to Critical Hit Chance\n"
    )
    item = parse_item_text(raw)
    plan = CraftAdvisor().build_craft_plan(item, rates=CurrencyRates(league="Conquerors of Wraeclast"))

    card = CraftItemVisualCard()
    panel = SocketablesPanel()
    panel.slots_visual_changed.connect(card.set_sockets_state)
    card.slot_clicked.connect(panel.select_slot)

    card.set_item(item, total_sockets=2)
    panel.set_plan(plan, rates=plan.rates)

    assert card._total_sockets == 2
    assert len(card._slot_rects) == 2
    assert panel.table.rowCount() > 0
    assert not panel.table.item(0, 0).icon().isNull()

    # Clicking slot 1 on visual card selects slot 1 in simulator
    card.slot_clicked.emit(1)
    assert panel._active_slot == 1
    assert card._active_slot == 1

