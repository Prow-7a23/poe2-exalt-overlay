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
