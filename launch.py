"""PyInstaller ve dogrudan calistirma icin sifir-bagimlilikli guvenli baslatma noktasi."""

from __future__ import annotations

import faulthandler
import os
import platform
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

_FAULT_LOG_FH: TextIO | None = None
_MAX_STARTUP_LOG_BYTES = 1_048_576  # 1 MB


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


def _resolve_log_dir() -> Path:
    """Yazilabilir bir gunluk dizini cozer (kurumsal/kilitli sistemlerde bile basarili olur)."""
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


def _rotate_if_needed(log_path: Path, max_bytes: int = _MAX_STARTUP_LOG_BYTES) -> None:
    try:
        if log_path.exists() and log_path.stat().st_size > max_bytes:
            backup = log_path.with_name(f"{log_path.name}.1")
            os.replace(log_path, backup)
    except OSError:
        pass


def _enable_faulthandler(log_dir: Path) -> Path:
    global _FAULT_LOG_FH
    log_path = log_dir / "startup.log"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed(log_path)
        _FAULT_LOG_FH = log_path.open("a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_FAULT_LOG_FH, all_threads=True)
    except Exception:
        _FAULT_LOG_FH = None
    return log_path


def _format_diagnostics() -> str:
    try:
        cwd = os.getcwd()
    except Exception as exc:
        cwd = f"<unavailable: {exc}>"
    return (
        f"python={sys.version.splitlines()[0]}\n"
        f"os={platform.platform()} ({sys.platform})\n"
        f"frozen={getattr(sys, 'frozen', False)}\n"
        f"executable={sys.executable}\n"
        f"cwd={cwd}\n"
        f"argv={sys.argv!r}"
    )


def _show_fatal_error(exc: BaseException, log_path: Path, tb_text: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat()
    diag = _format_diagnostics()
    entry = f"\n=== FATAL BOOTSTRAP ERROR {stamp} ===\n{diag}\n{tb_text}\n"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(entry)
    except Exception:
        pass

    msg = (
        "PoE2 Exalt Overlay baslatilamadi.\n\n"
        f"Hata: {exc}\n"
        f"Gunluk dosyasi: {log_path}\n\n"
        "Guvenli modda baslatmak icin '--safe-mode' parametresini deneyin."
    )
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg, "PoE2 Exalt Overlay — Baslatma Hatasi", 0x10)
            return
        except Exception:
            pass
    try:
        sys.stderr.write(entry)
    except Exception:
        pass


def _bootstrap_and_run() -> int:
    log_dir = _resolve_log_dir()
    log_path = _enable_faulthandler(log_dir)
    try:
        from poe2_exalt_overlay.__main__ import main

        return int(main() or 0)
    except (SystemExit, KeyboardInterrupt):
        raise
    except BaseException as exc:
        tb_text = traceback.format_exc()
        _show_fatal_error(exc, log_path, tb_text)
        return 1


if __name__ == "__main__":
    sys.exit(_bootstrap_and_run())
