# -*- mode: python ; coding: utf-8 -*-
"""Antivirüs dostu onedir PyInstaller derleme tanımı (UPX kapalı, PE sürüm bilgili)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ICON_PATH = ROOT / "packaging" / "app_icon.ico"
VERSION_PATH = ROOT / "packaging" / "version_info.txt"
MANIFEST_PATH = ROOT / "packaging" / "PoE2-Exalt-Overlay.manifest"

hiddenimports = collect_submodules("poe2_exalt_overlay") + [
    "PySide6.QtNetwork",
    "PySide6.QtWebSockets",
]

excludes = [
    "tkinter",
    "unittest",
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DAnimation",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtSql",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtTest",
]

a = Analysis(
    [str(ROOT / "launch.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "poe2_exalt_overlay" / "data"), "poe2_exalt_overlay/data"),
        (str(ROOT / "poe2_exalt_overlay" / "assets"), "poe2_exalt_overlay/assets"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PoE2-Exalt-Overlay",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH) if ICON_PATH.exists() else None,
    version=str(VERSION_PATH) if VERSION_PATH.exists() else None,
    manifest=str(MANIFEST_PATH) if MANIFEST_PATH.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PoE2-Exalt-Overlay",
)
