"""Tests for pure SessionTracker and offscreen SessionTabWidget."""

from __future__ import annotations

import ast
import math
from pathlib import Path

from poe2_exalt_overlay.client_log import LogEvent
from poe2_exalt_overlay.session_tracker import (
    SessionTracker,
    load_snapshot,
    save_snapshot,
)


def test_session_tracker_has_zero_qt_imports() -> None:
    src = Path("poe2_exalt_overlay/session_tracker.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "PySide" not in alias.name and "Qt" not in alias.name
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert "PySide" not in mod and "Qt" not in mod


def test_portal_reentry_does_not_double_count_and_hideout_pct_math() -> None:
    clock = [1000.0]
    tracker = SessionTracker(now_fn=lambda: clock[0])
    tracker.set_divine_rate(100.0)
    tracker.start()

    # Enter Map A (Dunes, seed 1) at t=1000
    tracker.ingest_events([
        LogEvent(
            kind="area_generated",
            timestamp=1000.0,
            area_id="MapDunes",
            area_level=79,
            instance_key="mapdunes#1",
        ),
        LogEvent(
            kind="area_entered",
            timestamp=1001.0,
            area_name="Dunes",
            area_id="MapDunes",
            area_level=79,
            instance_key="mapdunes#1",
        ),
    ])

    # Run 120s in Dunes, portal back to hideout at t=1120
    clock[0] = 1120.0
    tracker.ingest_events([
        LogEvent(kind="area_entered", timestamp=1120.0, area_name="Shoreline Hideout"),
    ])

    # Stay 60s in hideout, re-enter same Dunes instance via portal (no seed on entered line)
    clock[0] = 1180.0
    tracker.ingest_events([
        LogEvent(kind="area_entered", timestamp=1180.0, area_name="Dunes"),
    ])

    # Die once and run 60s more, then finish at t=1240
    clock[0] = 1200.0
    tracker.ingest_events([
        LogEvent(kind="death", timestamp=1200.0),
    ])
    clock[0] = 1240.0
    tracker.add_realized_profit(250.0)  # 2.5 Div in 240s => 37.5 Div/hr

    snap = tracker.snapshot()
    assert snap.is_running is True
    assert snap.maps_completed == 1  # NOT double-counted on portal re-entry
    assert math.isclose(snap.elapsed_s, 240.0, rel_tol=1e-6)
    assert math.isclose(snap.hideout_s, 60.0, rel_tol=1e-6)
    assert math.isclose(snap.hideout_pct, 25.0, rel_tol=1e-6)
    assert snap.active_map_name == "Dunes"
    assert math.isclose(snap.active_map_elapsed_s, 180.0, rel_tol=1e-6)
    assert math.isclose(snap.maps_per_hour, 15.0, rel_tol=1e-6)
    assert math.isclose(snap.div_per_hour, 37.5, rel_tol=1e-6)
    assert snap.deaths == 1
    assert len(snap.recent_zones) == 2  # Dunes (paired) + Shoreline Hideout

    # Open a brand-new Dunes instance (different seed!) -> MUST count as map #2
    tracker.ingest_events([
        LogEvent(
            kind="area_generated",
            timestamp=1240.0,
            area_id="MapDunes",
            area_level=80,
            instance_key="mapdunes#2",
        ),
        LogEvent(
            kind="area_entered",
            timestamp=1241.0,
            area_name="Dunes",
            area_id="MapDunes",
            area_level=80,
            instance_key="mapdunes#2",
        ),
    ])
    snap2 = tracker.snapshot()
    assert snap2.maps_completed == 2
    assert snap2.active_map_level == 80


def test_korean_area_id_fallback_and_level_up_tracking() -> None:
    clock = [2000.0]
    tracker = SessionTracker(now_fn=lambda: clock[0])
    tracker.start()

    # Only area_generated (simulating non-EN/TR client whose entered line isn't matched)
    tracker.ingest_events([
        LogEvent(kind="area_generated", timestamp=2000.0, area_id="MapCemetery", area_level=78, instance_key="mapcemetery#7"),
    ])
    clock[0] = 2120.0
    tracker.ingest_events([
        LogEvent(kind="level_up", timestamp=2120.0, area_level=85),
        LogEvent(kind="level_up", timestamp=2125.0, area_level=87),
        LogEvent(kind="area_generated", timestamp=2130.0, area_id="HideoutShrine", area_level=65, instance_key="hideoutshrine#1"),
    ])
    clock[0] = 2190.0
    snap = tracker.snapshot()
    assert snap.maps_completed == 1
    assert snap.active_map_name == "MapCemetery"
    assert math.isclose(snap.active_map_elapsed_s, 130.0, rel_tol=1e-6)
    assert math.isclose(snap.hideout_s, 60.0, rel_tol=1e-6)
    assert snap.levels_gained == 3  # +1 for first observed 85, +2 from 85->87
    assert snap.current_in_hideout is True


def test_recent_zones_capped_at_50_and_pause_reset() -> None:
    clock = [5000.0]
    tracker = SessionTracker(now_fn=lambda: clock[0])
    tracker.start()

    for i in range(60):
        clock[0] += 10.0
        tracker.ingest_events([
            LogEvent(
                kind="area_generated",
                timestamp=clock[0],
                area_id=f"MapZone{i}",
                area_level=75,
                instance_key=f"mapzone{i}#{i}",
            ),
        ])

    snap = tracker.snapshot()
    assert snap.maps_completed == 60
    assert len(snap.recent_zones) == 50
    assert snap.recent_zones[0].area_id == "MapZone10"
    assert snap.recent_zones[-1].area_id == "MapZone59"

    # Pause ignores new time and events
    tracker.pause()
    clock[0] += 500.0
    tracker.ingest_events([LogEvent(kind="death", timestamp=clock[0])])
    paused_snap = tracker.snapshot()
    assert paused_snap.is_running is False
    assert paused_snap.deaths == 0
    assert math.isclose(paused_snap.elapsed_s, snap.elapsed_s, rel_tol=1e-6)

    # Reset zeroes counters
    tracker.reset()
    reset_snap = tracker.snapshot()
    assert reset_snap.maps_completed == 0
    assert reset_snap.elapsed_s == 0.0
    assert reset_snap.recent_zones == []


def test_atomic_save_and_load_snapshot(tmp_path: Path) -> None:
    clock = [3000.0]
    tracker = SessionTracker(now_fn=lambda: clock[0])
    tracker.set_divine_rate(84.0)
    tracker.start()
    tracker.ingest_events([
        LogEvent(kind="area_generated", timestamp=3000.0, area_id="MapSavannah", area_level=81, instance_key="mapsavannah#9"),
        LogEvent(kind="area_entered", timestamp=3001.0, area_name="Savannah", area_id="MapSavannah", area_level=81, instance_key="mapsavannah#9"),
    ])
    clock[0] = 3180.0
    tracker.add_realized_profit(168.0)
    snap = tracker.snapshot()

    out = tmp_path / "session.json"
    save_snapshot(snap, out)
    loaded = load_snapshot(out)
    assert loaded is not None
    assert loaded.active_map_name == "Savannah"
    assert loaded.maps_completed == 1
    assert math.isclose(loaded.exalted_earned, 168.0, rel_tol=1e-6)
    assert math.isclose(loaded.divine_rate, 84.0, rel_tol=1e-6)
    assert len(loaded.recent_zones) == 1

    # Corrupt file returns None cleanly
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid json", encoding="utf-8")
    assert load_snapshot(bad) is None
    assert load_snapshot(tmp_path / "missing.json") is None


def test_session_tab_widget_offscreen_and_preview(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.i18n import get_language, set_language
    from poe2_exalt_overlay.ui.tabs.session_tab import SessionTabWidget
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    app = QApplication.instance() or QApplication([])
    prev_lang = get_language()
    try:
        set_language("tr")
        widget = SessionTabWidget()
        widget.setStyleSheet(DARK_QSS)
        widget.resize(960, 520)

        clock = [1766160000.0]
        tracker = SessionTracker(now_fn=lambda: clock[0])
        tracker.set_divine_rate(84.0)
        tracker.start()
        tracker.ingest_events([
            LogEvent(kind="area_generated", timestamp=clock[0], area_id="G5_town", area_level=60, instance_key="g5_town#1"),
            LogEvent(kind="area_entered", timestamp=clock[0] + 1, area_name="The Hideaway", area_id="G5_town", area_level=60, instance_key="g5_town#1"),
        ])
        clock[0] += 45.0
        tracker.ingest_events([
            LogEvent(kind="area_generated", timestamp=clock[0], area_id="MapCemetery", area_level=79, instance_key="mapcemetery#10"),
            LogEvent(kind="area_entered", timestamp=clock[0] + 1, area_name="Cemetery", area_id="MapCemetery", area_level=79, instance_key="mapcemetery#10"),
        ])
        clock[0] += 185.0
        tracker.ingest_events([
            LogEvent(kind="death", timestamp=clock[0] - 40),
            LogEvent(kind="area_entered", timestamp=clock[0], area_name="Shoreline Hideout"),
        ])
        clock[0] += 60.0
        tracker.ingest_events([
            LogEvent(kind="area_generated", timestamp=clock[0], area_id="MapSavannah", area_level=81, instance_key="mapsavannah#11"),
            LogEvent(kind="area_entered", timestamp=clock[0] + 1, area_name="Savannah", area_id="MapSavannah", area_level=81, instance_key="mapsavannah#11"),
        ])
        clock[0] += 140.0
        tracker.ingest_events([LogEvent(kind="level_up", timestamp=clock[0] - 10, area_level=92)])
        tracker.add_realized_profit(210.0)

        snap = tracker.snapshot()
        widget.update_snapshot(snap, log_path=r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt")
        app.processEvents()

        assert widget.card_map.value_lbl.text() == "Savannah"
        assert widget.card_deaths.value_lbl.text() == "1"
        assert widget.zones_table.rowCount() == 4
        assert widget.log_status_lbl.text() == "● Client.txt"

        # Verify update_snapshot(snap) without log_path keeps previous path
        widget.update_snapshot(snap)
        assert widget.log_status_lbl.text() == "● Client.txt"

        # Render preview PNG
        preferred_preview = Path(
            "/home/antigravity/.gemini/jetski/brain/v1/default/"
            "jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25/"
            "session_tab_preview.png"
        )
        try:
            preferred_preview.parent.mkdir(parents=True, exist_ok=True)
            preview_path = preferred_preview
        except OSError:
            preview_path = tmp_path / "session_tab_preview.png"
        pixmap = widget.grab()
        assert pixmap.save(str(preview_path), "PNG")
        assert preview_path.is_file() and preview_path.stat().st_size > 1000

        # Retranslate across all supported languages
        for lang in ("en", "zh", "tr"):
            set_language(lang)
            widget.retranslate_ui()
            app.processEvents()

        # Signal emission check
        toggled: list[bool] = []
        reset_hits: list[bool] = []
        widget.toggle_running_requested.connect(toggled.append)
        widget.reset_requested.connect(lambda: reset_hits.append(True))
        widget.toggle_btn.click()
        widget.reset_btn.click()
        assert toggled == [False]  # currently running -> requests pause
        assert reset_hits == [True]
    finally:
        set_language(prev_lang)
