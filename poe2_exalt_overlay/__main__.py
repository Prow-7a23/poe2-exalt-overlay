"""PoE2 Exalt Overlay ana giriş noktası ve CLI seçenekleri."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_STARTUP_LOG_NAME = "startup.log"
_STARTUP_LOG_MAX_BYTES = 1_048_576  # 1 MB
_STARTUP_SENTINEL_NAME = "startup_in_progress.flag"
_STARTUP_SENTINEL_MAX_AGE_S = 24 * 60 * 60  # 24 hours
_SOFTWARE_RENDER_ENV: dict[str, str] = {
    "QT_OPENGL": "software",
    "QSG_RHI_BACKEND": "software",
    "QT_QUICK_BACKEND": "software",
    "QT_ANGLE_PLATFORM": "warp",
}


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_probe_{os.getpid()}"
        with probe.open("w", encoding="utf-8") as fh:
            fh.write("ok")
        try:
            probe.unlink()
        except OSError:
            pass
        return True
    except Exception:
        return False


def _get_log_dir() -> Path:
    """Yazılabilir günlük dizinini döndürür (%LOCALAPPDATA% -> ~/.cache -> temp fallback)."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "PoE2ExaltOverlay" / "logs")
        else:
            candidates.append(Path.home() / "AppData" / "Local" / "PoE2ExaltOverlay" / "logs")
        candidates.append(Path.home() / ".cache" / "poe2-exalt-overlay")
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME")
        if xdg_cache:
            candidates.append(Path(xdg_cache) / "poe2-exalt-overlay")
        candidates.append(Path.home() / ".cache" / "poe2-exalt-overlay")

    fallback_temp = Path(tempfile.gettempdir()) / "PoE2ExaltOverlay" / "logs"
    candidates.append(fallback_temp)

    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if _is_dir_writable(candidate):
            return candidate
    return fallback_temp


def _append_startup_log(
    stage: str,
    detail: str = "",
    *,
    log_dir: Path | None = None,
    max_bytes: int = _STARTUP_LOG_MAX_BYTES,
) -> Path:
    """Başlatma aşamalarını startup.log dosyasına yazar (1 MB üstünde döndürür)."""
    target_dir = log_dir if log_dir is not None else _get_log_dir()
    log_path = target_dir / _STARTUP_LOG_NAME
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.stat().st_size > max_bytes:
            backup = log_path.with_name(f"{_STARTUP_LOG_NAME}.1")
            os.replace(log_path, backup)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"{stamp} [pid={os.getpid()}] {stage}"
        if detail:
            line += f": {detail}"
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass
    return log_path


def _get_startup_sentinel_path(log_dir: Path | None = None) -> Path:
    target_dir = log_dir if log_dir is not None else _get_log_dir()
    return target_dir / _STARTUP_SENTINEL_NAME


def _apply_software_rendering_env() -> None:
    for key, val in _SOFTWARE_RENDER_ENV.items():
        os.environ[key] = val


def _has_recent_startup_sentinel(
    log_dir: Path | None = None,
    *,
    now: float | None = None,
    max_age_s: float = _STARTUP_SENTINEL_MAX_AGE_S,
) -> bool:
    sentinel = _get_startup_sentinel_path(log_dir)
    try:
        if not sentinel.exists():
            return False
        mtime = sentinel.stat().st_mtime
        ref_now = time.time() if now is None else now
        age = ref_now - mtime
        return age < max_age_s
    except OSError:
        return False


def _write_startup_sentinel(log_dir: Path | None = None) -> Path:
    sentinel = _get_startup_sentinel_path(log_dir)
    try:
        sentinel.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat()
        sentinel.write_text(f"{stamp} pid={os.getpid()}\n", encoding="utf-8")
    except Exception:
        pass
    return sentinel


def _clear_startup_sentinel(log_dir: Path | None = None) -> None:
    sentinel = _get_startup_sentinel_path(log_dir)
    try:
        sentinel.unlink(missing_ok=True)
    except OSError:
        pass


def _configure_safe_mode(
    force_safe_mode: bool = False,
    *,
    log_dir: Path | None = None,
    now: float | None = None,
) -> bool:
    """--safe-mode veya önceki tamamlanmamış başlatma tespitinde yazılım çizimini açar."""
    if force_safe_mode:
        _apply_software_rendering_env()
        _append_startup_log("safe_mode", "Software rendering enabled via --safe-mode", log_dir=log_dir)
        return True
    if _has_recent_startup_sentinel(log_dir=log_dir, now=now):
        _apply_software_rendering_env()
        _append_startup_log(
            "safe_mode",
            "Previous launch did not finish initializing — enabling software rendering Safe Mode automatically",
            log_dir=log_dir,
        )
        return True
    return False


def _run_demo_cli() -> int:
    """Canlı poe.ninja fiyatlarını ve Trade2 sorgu üretimini konsolda test eder."""
    from .config import AppConfig
    from .economy_client import EconomyClient
    from .pricer import PriceChecker
    from .samples import SAMPLE_ADEPT_RUNE, SAMPLE_DIVINE_ORB, SAMPLE_RARE_BOW, SAMPLE_UNIQUE_WEAPON
    from .stat_matcher import StatMatcher
    from .trade_client import Trade2Client

    cfg = AppConfig.load()
    econ = EconomyClient()
    matcher = StatMatcher()
    trade = Trade2Client()
    pricer = PriceChecker(cfg, econ, matcher, trade)

    try:
        league = econ.resolve_league(cfg.league)
        rates = econ.get_rates(league)
        print(f"Aktif Lig: {league}")
        print(f"Kur: 1 Divine = {rates.exalted_per_divine:.1f} Exalted | 1 Chaos = {rates.exalted_per_chaos:.1f} Exalted")
        print("-" * 60)

        for title, sample_txt in [
            ("Adept Rune (x5)", SAMPLE_ADEPT_RUNE),
            ("Divine Orb (x3)", SAMPLE_DIVINE_ORB),
            ("Unique Silah", SAMPLE_UNIQUE_WEAPON),
            ("Rare Yay (Q14)", SAMPLE_RARE_BOW),
        ]:
            ctx = pricer.prepare_check(sample_txt)
            print(f"[{title}] Mod={ctx.mode} | Eşya={ctx.item.display_title}")
            if ctx.economy_quote:
                q = ctx.economy_quote
                total = q.exalted_value * ctx.item.stack_size
                print(f"  Birim: {q.exalted_value:.2f} Exalted ({q.divine_value:.3f} Div)")
                if ctx.item.stack_size > 1:
                    print(f"  {ctx.item.stack_size}x Toplam: {total:.2f} Exalted")
            if ctx.item.weapon:
                w = ctx.item.weapon
                print(f"  Silah DPS: Ham={w.total_dps} | Q20={w.total_dps_q20} | pDPS={w.phys_dps} | eDPS={w.ele_dps}")
            enabled_filters = [f.label for f in ctx.filter_rows if f.enabled]
            if enabled_filters:
                print(f"  Aktif Trade2 Filtreleri ({len(enabled_filters)}): {', '.join(enabled_filters[:4])}")
            print(f"  Trade2 URL: {ctx.trade_url[:110]}...")
        return 0
    finally:
        econ.close()
        trade.close()


def _get_crash_log_path() -> Path:
    return _get_log_dir() / "crash.log"


def _log_and_show_crash(exc_type, exc_value, exc_tb) -> None:
    import traceback

    tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    log_path = _get_crash_log_path()
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat()
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== {stamp} ===\n{tb_text}\n")
    except Exception:
        pass

    msg = (
        "PoE2 Exalt Overlay beklenmedik bir hata ile karşılaştı.\n\n"
        f"Hata: {exc_value}\n"
        f"Günlük dosyası: {log_path}"
    )
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg, "PoE2 Exalt Overlay — Hata", 0x10)
            return
        except Exception:
            pass
    sys.stderr.write(tb_text + "\n")


_INSTANCE_MUTEX_HANDLE = None


def _acquire_single_instance_mutex(wait_ms: int = 0) -> bool:
    """Windows'ta aynı anda birden fazla kopya açılıp kısayol çakışması olmasını önler."""
    global _INSTANCE_MUTEX_HANDLE
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        error_already_exists = 183
        deadline = time.monotonic() + (wait_ms / 1000.0)
        while True:
            handle = kernel32.CreateMutexW(None, False, "Local\\PoE2ExaltOverlaySingleInstance")
            last_err = kernel32.GetLastError()
            if handle and last_err != error_already_exists:
                _INSTANCE_MUTEX_HANDLE = handle
                return True
            if handle:
                kernel32.CloseHandle(handle)
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.25)
    except Exception:
        return True


def _release_single_instance_mutex() -> None:
    global _INSTANCE_MUTEX_HANDLE
    if _INSTANCE_MUTEX_HANDLE and sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.CloseHandle(_INSTANCE_MUTEX_HANDLE)
        except Exception:
            pass
        _INSTANCE_MUTEX_HANDLE = None


def _focus_existing_instance_window() -> bool:
    """Windows'ta zaten çalışan PoE2 Exalt Overlay penceresini bulup öne getirir."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        sw_restore = 9
        dashboard_matches: list[int] = []
        generic_matches: list[int] = []

        enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
            if "PoE2 Exalt Overlay" in title:
                if "PoE2 Exalt Overlay —" in title:
                    dashboard_matches.append(hwnd)
                else:
                    generic_matches.append(hwnd)
            return True

        user32.EnumWindows(enum_proc_type(_enum_cb), 0)

        target_hwnd: int | None = None
        if dashboard_matches:
            target_hwnd = dashboard_matches[0]
        elif generic_matches:
            target_hwnd = generic_matches[0]
        else:
            hwnd = user32.FindWindowW(None, "PoE2 Exalt Overlay")
            if hwnd and user32.IsWindowVisible(hwnd):
                target_hwnd = hwnd

        if target_hwnd:
            user32.ShowWindow(target_hwnd, sw_restore)
            user32.SetForegroundWindow(target_hwnd)
            return True
        return False
    except Exception:
        return False


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PoE2ExaltOverlay.App")
    except Exception:
        pass


def _reset_saved_ui_layout() -> None:
    """Kayıtlı pencere konumlarını temizler (kopuk monitörde takılan pencereler için)."""
    try:
        from .config import AppConfig

        cfg = AppConfig.load()
        cfg.ui_layout = {}
        cfg.save()
        _append_startup_log("reset_layout", "Cleared saved ui_layout positions")
    except Exception as exc:
        _append_startup_log("reset_layout", f"Failed to clear ui_layout: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoE2 Exalt Overlay")
    parser.add_argument("--dashboard", action="store_true", help="Kontrol panelini aç")
    parser.add_argument("--demo", action="store_true", help="Örnek eşya ile overlay'i göster")
    parser.add_argument("--demo-cli", action="store_true", help="Terminalde canlı piyasa testi çalıştır")
    parser.add_argument("--check-file", type=str, default="", help="Belirtilen dosyadaki eşya metnini sorgula")
    parser.add_argument("--updated-from", type=str, default="", help="Güncelleme sonrası önceki sürüm bilgisi")
    parser.add_argument("--relaunch-admin", action="store_true", help="Wait briefly for previous instance to exit")
    parser.add_argument("--safe-mode", action="store_true", help="Yazılım OpenGL/çizim güvenli modunu zorla")
    parser.add_argument("--reset-layout", action="store_true", help="Kayıtlı pencere konumlarını sıfırla")
    args = parser.parse_args(argv)

    if args.demo_cli:
        return _run_demo_cli()

    sys.excepthook = _log_and_show_crash
    _set_windows_app_id()
    log_dir = _get_log_dir()
    _append_startup_log(
        "boot",
        f"frozen={getattr(sys, 'frozen', False)} safe_mode_arg={args.safe_mode} reset_layout={args.reset_layout}",
        log_dir=log_dir,
    )

    if sys.platform == "win32" and getattr(sys, "frozen", False) and not args.demo and not args.check_file:
        # After an auto-update or admin relaunch, give the previous process a few seconds to finish exiting cleanly.
        wait_ms = 6000 if (args.updated_from or args.relaunch_admin) else 0
        if not _acquire_single_instance_mutex(wait_ms=wait_ms):
            _append_startup_log("mutex", "Another instance is already running", log_dir=log_dir)
            if _focus_existing_instance_window():
                _append_startup_log("mutex", "Brought existing window to foreground", log_dir=log_dir)
                return 0
            try:
                import ctypes

                ctypes.windll.user32.MessageBoxW(
                    0,
                    "PoE2 Exalt Overlay zaten çalışıyor.\nSistem tepsisindeki (saatin yanındaki) ikondan açabilir veya F9 tuşuna basabilirsiniz.",
                    "PoE2 Exalt Overlay",
                    0x40,
                )
            except Exception:
                pass
            return 0
        _append_startup_log("mutex", "Acquired single-instance mutex", log_dir=log_dir)

    if args.reset_layout:
        _reset_saved_ui_layout()

    auto_safe_mode = _configure_safe_mode(force_safe_mode=args.safe_mode, log_dir=log_dir)
    _write_startup_sentinel(log_dir=log_dir)

    try:
        from PySide6.QtCore import QCoreApplication, Qt, QTimer
        from PySide6.QtWidgets import QApplication

        if auto_safe_mode:
            try:
                QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL, True)
            except Exception:
                pass

        _append_startup_log("qt_app", f"Creating QApplication (safe_mode={auto_safe_mode})", log_dir=log_dir)
        qt_app = QApplication(sys.argv)

        from .ui.app import PoE2OverlayController

        _append_startup_log("controller_init", "Initializing PoE2OverlayController", log_dir=log_dir)
        controller = PoE2OverlayController(qt_app)

        demo_text: str | None = None
        if args.check_file:
            demo_text = Path(args.check_file).read_text(encoding="utf-8")
        elif args.demo:
            from .samples import SAMPLE_RARE_BOW

            demo_text = SAMPLE_RARE_BOW

        show_dash = True if args.dashboard else (False if args.demo or args.check_file else None)
        controller.start(
            show_dashboard=show_dash,
            demo_text=demo_text,
            updated_from=args.updated_from.strip(),
        )
        _append_startup_log("started", f"show_dashboard={show_dash}", log_dir=log_dir)

        def _mark_startup_healthy() -> None:
            _clear_startup_sentinel(log_dir=log_dir)
            _append_startup_log("healthy", "GUI event loop alive", log_dir=log_dir)

        QTimer.singleShot(2500, _mark_startup_healthy)
        exit_code = qt_app.exec()
        _clear_startup_sentinel(log_dir=log_dir)
        return exit_code
    except Exception:
        _log_and_show_crash(*sys.exc_info())
        return 1


if __name__ == "__main__":
    sys.exit(main())
