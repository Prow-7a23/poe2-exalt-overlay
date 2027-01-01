"""Pytest global fixtures — ensures Windows QT_QPA_PLATFORM=offscreen loads real Segoe UI .ttf fonts."""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import shutil
import sys
import tempfile


def _configure_windows_offscreen_fonts() -> None:
    """Populate QT_QPA_FONTDIR with Segoe UI/Arial .ttf files on Windows offscreen QPA.

    On Windows, Qt's qoffscreen.dll uses QBasicFontDatabase without DirectWrite/GDI; if
    QT_QPA_FONTDIR is unset, Qt falls back to a fixed ~10px/char dummy monospace font (~1.75x wider).
    Staging only the core UI .ttf files avoids scanning hundreds of .ttc fonts while matching real Windows UI metrics.
    """
    if sys.platform != "win32":
        return
    if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
        return
    if os.environ.get("QT_QPA_FONTDIR"):
        return

    win_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if not win_dir.is_dir():
        return

    wanted = (
        "segoeui.ttf",
        "segoeuib.ttf",
        "segoeuii.ttf",
        "segoeuiz.ttf",
        "seguisym.ttf",
        "arial.ttf",
        "arialbd.ttf",
    )
    stage_dir = Path(tempfile.mkdtemp(prefix="poe2_qt_fonts_"))
    copied = 0
    for fname in wanted:
        src = win_dir / fname
        if src.is_file():
            try:
                shutil.copy2(src, stage_dir / fname)
                copied += 1
            except OSError:
                pass
    if copied > 0:
        os.environ["QT_QPA_FONTDIR"] = str(stage_dir)
        atexit.register(lambda p=stage_dir: shutil.rmtree(p, ignore_errors=True))
    else:
        shutil.rmtree(stage_dir, ignore_errors=True)


_configure_windows_offscreen_fonts()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_trade_host_for_upstream_tests():
    """Keep upstream tests deterministic on Global host and Exalted display despite fork defaults."""
    from poe2_exalt_overlay.config import (
        get_display_currency,
        get_display_exalted_per_chaos,
        get_trade_host,
        set_display_currency,
        set_display_exalted_per_chaos,
        set_trade_host,
    )

    prev_host = get_trade_host()
    prev_cur = get_display_currency()
    prev_rate = get_display_exalted_per_chaos()
    set_trade_host("pathofexile2.com")
    set_display_currency("exalted")
    set_display_exalted_per_chaos(0.0)
    try:
        yield
    finally:
        set_trade_host(prev_host)
        set_display_currency(prev_cur)
        set_display_exalted_per_chaos(prev_rate)
