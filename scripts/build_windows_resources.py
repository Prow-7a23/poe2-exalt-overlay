"""Windows ikon (.ico) ve PE sürüm bilgisi (version_info.txt) dosyalarını üretir."""

from __future__ import annotations

import os
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING_DIR = ROOT / "packaging"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poe2_exalt_overlay import __app_name__, __version__  # noqa: E402


def _version_tuple(ver: str) -> tuple[int, int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", ver)]
    while len(nums) < 4:
        nums.append(0)
    return (nums[0], nums[1], nums[2], nums[3])


def _write_ico_from_pngs(png_entries: list[tuple[int, bytes]], out_path: Path) -> None:
    """PNG verilerini standart çok çözünürlüklü Windows ICO kapsayıcısına yazar."""
    count = len(png_entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    dir_entries: list[bytes] = []
    blobs: list[bytes] = []
    for size, data in png_entries:
        dim = 0 if size >= 256 else size
        dir_entries.append(
            struct.pack(
                "<BBBBHHII",
                dim,
                dim,
                0,
                0,
                1,
                32,
                len(data),
                offset,
            )
        )
        blobs.append(data)
        offset += len(data)
    out_path.write_bytes(header + b"".join(dir_entries) + b"".join(blobs))


def generate_icon(out_path: Path) -> Path:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    from poe2_exalt_overlay.ui.theme import create_exalt_icon

    app = QApplication.instance() or QApplication([])
    _ = app
    icon = create_exalt_icon(256)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    png_entries: list[tuple[int, bytes]] = []
    for sz in sizes:
        pm = icon.pixmap(sz, sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        png_entries.append((sz, bytes(buf.data())))
        buf.close()
    _write_ico_from_pngs(png_entries, out_path)
    return out_path


def generate_version_info(out_path: Path, version: str = __version__) -> Path:
    vt = _version_tuple(version)
    ver_str = f"{vt[0]}.{vt[1]}.{vt[2]}.{vt[3]}"
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={vt},
    prodvers={vt},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'PoE2 Exalt Overlay Contributors'),
          StringStruct('FileDescription', 'PoE2 Exalt Overlay - Path of Exile 2 Price Checker and Trade Studio'),
          StringStruct('FileVersion', '{ver_str}'),
          StringStruct('InternalName', 'PoE2-Exalt-Overlay'),
          StringStruct('LegalCopyright', 'Open Source (MIT)'),
          StringStruct('OriginalFilename', 'PoE2-Exalt-Overlay.exe'),
          StringStruct('ProductName', '{__app_name__}'),
          StringStruct('ProductVersion', '{version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    out_path.write_text(content, encoding="utf-8")
    return out_path


def main() -> int:
    PACKAGING_DIR.mkdir(parents=True, exist_ok=True)
    ico_path = generate_icon(PACKAGING_DIR / "app_icon.ico")
    ver_path = generate_version_info(PACKAGING_DIR / "version_info.txt")
    print(f"Generated: {ico_path} ({ico_path.stat().st_size} bytes)")
    print(f"Generated: {ver_path} (version {__version__})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
