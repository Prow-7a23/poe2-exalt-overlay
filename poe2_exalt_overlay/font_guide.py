"""Windows FontSubstitutes helper for changing Path of Exile 2's in-game font.

Uses the GGG ToS-safe Windows Registry ``FontSubstitutes`` mechanism to map
Path of Exile 2's ``Fontin`` and ``Fontin SmallCaps`` families to any
installed Windows font without modifying game files.

Pure-Python module (zero Qt dependencies).
"""

from __future__ import annotations

import codecs
import ctypes
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

FONT_SUBSTITUTES_REG_PATH = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
)
FONT_SUBSTITUTES_SUBKEY = (
    r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
)
POE2_FONT_KEYS: tuple[str, str] = ("Fontin", "Fontin SmallCaps")

_MAX_FONT_NAME_LENGTH = 64
_FORBIDDEN_REG_CHARS = frozenset({'"', "'", "\\", "[", "]", "="})
_INTERNAL_SPACES_RE = re.compile(r" +")


@dataclass(frozen=True)
class FontPreset:
    """Curated font recommendation for Path of Exile 2 readability."""

    name: str
    windows_builtin: bool
    badge: str
    note_key: str


RECOMMENDED_POE2_FONTS: tuple[FontPreset, ...] = (
    FontPreset(
        name="Bahnschrift",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.bahnschrift",
    ),
    FontPreset(
        name="Segoe UI",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.segoe_ui",
    ),
    FontPreset(
        name="Helvetica",
        windows_builtin=False,
        badge="Video",
        note_key="font.preset.helvetica",
    ),
    FontPreset(
        name="Arial",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.arial",
    ),
    FontPreset(
        name="Calibri",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.calibri",
    ),
    FontPreset(
        name="Verdana",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.verdana",
    ),
    FontPreset(
        name="Tahoma",
        windows_builtin=True,
        badge="Windows",
        note_key="font.preset.tahoma",
    ),
    FontPreset(
        name="Consolas",
        windows_builtin=True,
        badge="Mono",
        note_key="font.preset.consolas",
    ),
    FontPreset(
        name="Inter",
        windows_builtin=False,
        badge="Modern",
        note_key="font.preset.inter",
    ),
    FontPreset(
        name="Roboto",
        windows_builtin=False,
        badge="Modern",
        note_key="font.preset.roboto",
    ),
)


def sanitize_font_name(raw_name: str) -> str:
    """Validate and normalize a Windows font family name for safe ``.reg`` export.

    Strips leading/trailing spaces and collapses consecutive internal spaces.
    Raises ``ValueError`` if the name is empty, exceeds 64 characters, or
    contains control characters or characters that could inject ``.reg`` syntax.
    """
    if not isinstance(raw_name, str):
        raise ValueError("Font name must be a string.")

    for ch in raw_name:
        if ch in _FORBIDDEN_REG_CHARS:
            raise ValueError(f"Font name contains forbidden character: {ch!r}")
        if ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch).startswith("C"):
            raise ValueError("Font name contains control characters.")

    cleaned = _INTERNAL_SPACES_RE.sub(" ", raw_name.strip())
    if not cleaned:
        raise ValueError("Font name must not be empty.")
    if len(cleaned) > _MAX_FONT_NAME_LENGTH:
        raise ValueError(
            f"Font name exceeds maximum length of {_MAX_FONT_NAME_LENGTH} characters."
        )
    return cleaned


def build_apply_reg_content(font_name: str) -> str:
    """Build Windows Registry Editor 5.00 ``.reg`` content to apply *font_name*."""
    safe_name = sanitize_font_name(font_name)
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "; PoE2 Exalt Overlay - Path of Exile 2 Custom Font (FontSubstitutes)",
        "; Restart Windows after applying for changes to take effect.",
        f"[{FONT_SUBSTITUTES_REG_PATH}]",
        *(f'"{key}"="{safe_name}"' for key in POE2_FONT_KEYS),
        "",
    ]
    return "\r\n".join(lines)


def build_restore_reg_content() -> str:
    """Build Windows Registry Editor 5.00 ``.reg`` content to restore default PoE2 fonts."""
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "; PoE2 Exalt Overlay - Restore Path of Exile 2 Default Font (FontSubstitutes)",
        "; Restart Windows after applying for changes to take effect.",
        f"[{FONT_SUBSTITUTES_REG_PATH}]",
        *(f'"{key}"=-' for key in POE2_FONT_KEYS),
        "",
    ]
    return "\r\n".join(lines)


def write_reg_file(path: Path | str, content: str) -> Path:
    """Write ``.reg`` content as UTF-16LE with BOM and CRLF line endings."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = (
        content.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    )
    payload = codecs.BOM_UTF16_LE + normalized.encode("utf-16-le")
    target.write_bytes(payload)
    return target


def read_current_font_substitutes() -> dict[str, str]:
    """Read current PoE2 ``FontSubstitutes`` registry entries on Windows.

    Returns a dict containing any found string values for ``Fontin`` and
    ``Fontin SmallCaps``. On non-Windows platforms or if the registry key
    cannot be read, returns an empty dict.
    """
    if sys.platform != "win32":
        return {}

    try:
        import winreg
    except ImportError:
        return {}

    found: dict[str, str] = {}
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            FONT_SUBSTITUTES_SUBKEY,
            0,
            winreg.KEY_READ,
        ) as key:
            for font_key in POE2_FONT_KEYS:
                try:
                    value, _reg_type = winreg.QueryValueEx(key, font_key)
                except OSError:
                    continue
                if isinstance(value, str):
                    stripped = value.strip()
                    if stripped:
                        found[font_key] = stripped
    except OSError:
        return {}

    return found


def summarize_active_font(subs: dict[str, str]) -> str:
    """Return a concise display summary of active PoE2 font substitutes."""
    if not subs:
        return ""
    fontin = (subs.get("Fontin") or "").strip()
    smallcaps = (subs.get("Fontin SmallCaps") or "").strip()
    if fontin and smallcaps:
        if fontin == smallcaps:
            return fontin
        return f"{fontin} / {smallcaps}"
    return smallcaps or fontin


def apply_reg_file_via_uac(reg_path: Path | str) -> tuple[bool, str]:
    """Launch ``regedit.exe`` elevated via UAC to import *reg_path* on Windows."""
    if sys.platform != "win32":
        return (False, "not_windows")

    target = Path(reg_path)
    if not target.is_file():
        return (False, "file_not_found")

    try:
        rc = int(
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                "regedit.exe",
                f'"{target.resolve()}"',
                None,
                1,
            )
        )
    except Exception as exc:
        return (False, f"shell_exception:{exc}")

    if rc > 32:
        return (True, "")
    return (False, f"shell_error:{rc}")
