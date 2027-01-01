"""Startup reliability, crash bootstrap, Auto-Safe-Mode, and Windows packaging tests."""

from __future__ import annotations

import ast
import os
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from poe2_exalt_overlay import __main__ as main_mod

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_get_log_dir_falls_back_when_primary_unwritable(monkeypatch, tmp_path):
    primary_win = tmp_path / "locked_localappdata"
    home_dir = tmp_path / "home"
    temp_dir = tmp_path / "temp_root"
    primary_win.mkdir()
    home_dir.mkdir()
    temp_dir.mkdir()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(primary_win))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home_dir))
    monkeypatch.setattr(main_mod.tempfile, "gettempdir", lambda: str(temp_dir))

    locked_target = primary_win / "PoE2ExaltOverlay" / "logs"

    orig_writable = main_mod._is_dir_writable

    def fake_writable(path: Path) -> bool:
        if path == locked_target:
            return False
        return orig_writable(path)

    monkeypatch.setattr(main_mod, "_is_dir_writable", fake_writable)

    resolved = main_mod._get_log_dir()
    assert resolved == home_dir / ".cache" / "poe2-exalt-overlay"
    assert resolved.exists()


def test_get_log_dir_falls_back_to_temp_when_both_primary_and_home_unwritable(monkeypatch, tmp_path):
    primary_win = tmp_path / "locked_localappdata"
    home_dir = tmp_path / "locked_home"
    temp_dir = tmp_path / "temp_root"
    temp_dir.mkdir()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(primary_win))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home_dir))
    monkeypatch.setattr(main_mod.tempfile, "gettempdir", lambda: str(temp_dir))

    expected_temp = temp_dir / "PoE2ExaltOverlay" / "logs"
    orig_writable = main_mod._is_dir_writable

    def fake_writable(path: Path) -> bool:
        if path != expected_temp:
            return False
        return orig_writable(path)

    monkeypatch.setattr(main_mod, "_is_dir_writable", fake_writable)

    resolved = main_mod._get_log_dir()
    assert resolved == expected_temp
    assert resolved.exists()


def test_get_crash_log_path_uses_log_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(main_mod, "_get_log_dir", lambda: tmp_path)
    assert main_mod._get_crash_log_path() == tmp_path / "crash.log"


def test_append_startup_log_writes_and_rotates(tmp_path):
    log_path = main_mod._append_startup_log("boot", "initial launch", log_dir=tmp_path, max_bytes=128)
    assert log_path == tmp_path / "startup.log"
    content = log_path.read_text(encoding="utf-8")
    assert "boot: initial launch" in content

    # Write enough data to exceed max_bytes and trigger rotation on next append
    log_path.write_text("x" * 200, encoding="utf-8")
    main_mod._append_startup_log("healthy", "GUI event loop alive", log_dir=tmp_path, max_bytes=128)

    backup = tmp_path / "startup.log.1"
    assert backup.exists()
    assert backup.read_text(encoding="utf-8") == "x" * 200
    rotated_content = log_path.read_text(encoding="utf-8")
    assert "healthy: GUI event loop alive" in rotated_content
    assert "x" * 200 not in rotated_content


def test_auto_safe_mode_sentinel_triggers_software_rendering_and_clears_when_healthy(monkeypatch, tmp_path):
    for key in ("QT_OPENGL", "QSG_RHI_BACKEND", "QT_QUICK_BACKEND", "QT_ANGLE_PLATFORM"):
        monkeypatch.delenv(key, raising=False)

    # Without sentinel, safe mode is not enabled
    assert main_mod._configure_safe_mode(force_safe_mode=False, log_dir=tmp_path) is False
    assert "QT_OPENGL" not in os.environ

    # Simulate an incomplete previous startup
    sentinel = main_mod._write_startup_sentinel(log_dir=tmp_path)
    assert sentinel.exists()

    # Next launch detects fresh sentinel and enables software rendering
    assert main_mod._configure_safe_mode(force_safe_mode=False, log_dir=tmp_path) is True
    assert os.environ.get("QT_OPENGL") == "software"
    assert os.environ.get("QSG_RHI_BACKEND") == "software"
    assert os.environ.get("QT_QUICK_BACKEND") == "software"
    assert os.environ.get("QT_ANGLE_PLATFORM") == "warp"

    startup_log = (tmp_path / "startup.log").read_text(encoding="utf-8")
    assert "Previous launch did not finish initializing" in startup_log

    # Once GUI is healthy, sentinel is cleared and subsequent launch stays normal
    main_mod._clear_startup_sentinel(log_dir=tmp_path)
    assert not sentinel.exists()

    for key in ("QT_OPENGL", "QSG_RHI_BACKEND", "QT_QUICK_BACKEND", "QT_ANGLE_PLATFORM"):
        monkeypatch.delenv(key, raising=False)

    assert main_mod._configure_safe_mode(force_safe_mode=False, log_dir=tmp_path) is False
    assert "QT_OPENGL" not in os.environ


def test_stale_startup_sentinel_does_not_trigger_auto_safe_mode(monkeypatch, tmp_path):
    for key in ("QT_OPENGL", "QSG_RHI_BACKEND", "QT_QUICK_BACKEND", "QT_ANGLE_PLATFORM"):
        monkeypatch.delenv(key, raising=False)

    sentinel = main_mod._write_startup_sentinel(log_dir=tmp_path)
    stale_time = time.time() - (25 * 3600)
    os.utime(sentinel, (stale_time, stale_time))

    assert main_mod._configure_safe_mode(force_safe_mode=False, log_dir=tmp_path) is False
    assert "QT_OPENGL" not in os.environ


def test_force_safe_mode_enables_software_rendering(monkeypatch, tmp_path):
    for key in ("QT_OPENGL", "QSG_RHI_BACKEND", "QT_QUICK_BACKEND", "QT_ANGLE_PLATFORM"):
        monkeypatch.delenv(key, raising=False)

    assert main_mod._configure_safe_mode(force_safe_mode=True, log_dir=tmp_path) is True
    assert os.environ.get("QT_OPENGL") == "software"
    assert os.environ.get("QSG_RHI_BACKEND") == "software"
    assert os.environ.get("QT_QUICK_BACKEND") == "software"
    assert os.environ.get("QT_ANGLE_PLATFORM") == "warp"


def test_launch_py_has_no_top_level_package_import():
    launch_path = REPO_ROOT / "launch.py"
    tree = ast.parse(launch_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("poe2_exalt_overlay")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("poe2_exalt_overlay")


def test_windows_manifest_is_valid_xml_with_required_settings():
    manifest_path = REPO_ROOT / "packaging" / "PoE2-Exalt-Overlay.manifest"
    assert manifest_path.exists()
    raw = manifest_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)

    # Check requestedExecutionLevel level="asInvoker" uiAccess="false"
    exec_levels = [el for el in root.iter() if el.tag.endswith("requestedExecutionLevel")]
    assert len(exec_levels) == 1
    assert exec_levels[0].attrib.get("level") == "asInvoker"
    assert exec_levels[0].attrib.get("uiAccess") == "false"

    # Check Windows 10/11 compatibility GUID
    supported_os = [el.attrib.get("Id") for el in root.iter() if el.tag.endswith("supportedOS")]
    assert "{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}" in supported_os

    # Check DPI awareness and longPathAware
    dpi_aware = [el.text for el in root.iter() if el.tag.endswith("dpiAware")]
    dpi_awareness = [el.text for el in root.iter() if el.tag.endswith("dpiAwareness")]
    long_path = [el.text for el in root.iter() if el.tag.endswith("longPathAware")]
    assert "true/pm" in dpi_aware
    assert "PerMonitorV2" in dpi_awareness
    assert "true" in long_path


def test_pyinstaller_spec_references_manifest():
    spec_path = REPO_ROOT / "packaging" / "PoE2-Exalt-Overlay.spec"
    text = spec_path.read_text(encoding="utf-8")
    assert "PoE2-Exalt-Overlay.manifest" in text
    assert "manifest=str(MANIFEST_PATH) if MANIFEST_PATH.exists() else None" in text


def test_installer_iss_has_safe_mode_shortcut_and_lowest_privileges():
    iss_path = REPO_ROOT / "packaging" / "installer.iss"
    text = iss_path.read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in text
    assert 'Name: "{autoprograms}\\{#MyAppName} (Safe Mode)"' in text
    assert 'Parameters: "--safe-mode --dashboard"' in text
