"""PoE2 Exalt Overlay ana giriş noktası ve CLI seçenekleri."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import AppConfig
from .economy_client import EconomyClient
from .pricer import PriceChecker
from .samples import SAMPLE_ADEPT_RUNE, SAMPLE_DIVINE_ORB, SAMPLE_RARE_BOW, SAMPLE_UNIQUE_WEAPON
from .stat_matcher import StatMatcher
from .trade_client import Trade2Client


def _run_demo_cli() -> int:
    """Canlı poe.ninja fiyatlarını ve Trade2 sorgu üretimini konsolda test eder."""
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
    import os

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "PoE2ExaltOverlay" / "logs" / "crash.log"
    return Path.home() / ".cache" / "poe2-exalt-overlay" / "crash.log"


def _log_and_show_crash(exc_type, exc_value, exc_tb) -> None:
    import traceback
    from datetime import datetime, timezone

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
        import time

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


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PoE2ExaltOverlay.App")
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoE2 Exalt Overlay")
    parser.add_argument("--dashboard", action="store_true", help="Kontrol panelini aç")
    parser.add_argument("--demo", action="store_true", help="Örnek eşya ile overlay'i göster")
    parser.add_argument("--demo-cli", action="store_true", help="Terminalde canlı piyasa testi çalıştır")
    parser.add_argument("--check-file", type=str, default="", help="Belirtilen dosyadaki eşya metnini sorgula")
    parser.add_argument("--updated-from", type=str, default="", help="Güncelleme sonrası önceki sürüm bilgisi")
    parser.add_argument("--relaunch-admin", action="store_true", help="Wait briefly for previous instance to exit")
    args = parser.parse_args(argv)

    if args.demo_cli:
        return _run_demo_cli()

    sys.excepthook = _log_and_show_crash
    _set_windows_app_id()

    if sys.platform == "win32" and getattr(sys, "frozen", False) and not args.demo and not args.check_file:
        # After an auto-update or admin relaunch, give the previous process a few seconds to exit cleanly.
        wait_ms = 6000 if (args.updated_from or args.relaunch_admin) else 0
        if not _acquire_single_instance_mutex(wait_ms=wait_ms):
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

    try:
        from PySide6.QtWidgets import QApplication
        from .ui.app import PoE2OverlayController

        qt_app = QApplication(sys.argv)
        controller = PoE2OverlayController(qt_app)

        demo_text: str | None = None
        if args.check_file:
            demo_text = Path(args.check_file).read_text(encoding="utf-8")
        elif args.demo:
            demo_text = SAMPLE_RARE_BOW

        show_dash = True if args.dashboard else (False if args.demo or args.check_file else None)
        controller.start(
            show_dashboard=show_dash,
            demo_text=demo_text,
            updated_from=args.updated_from.strip(),
        )
        return qt_app.exec()
    except Exception:
        _log_and_show_crash(*sys.exc_info())
        return 1


if __name__ == "__main__":
    sys.exit(main())
