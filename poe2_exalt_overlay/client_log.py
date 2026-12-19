"""Path of Exile 2 logs/Client.txt üzerinden pasif Sığınak (Hideout) ve son kasaba takibi."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

_TAIL_BYTES = 512 * 1024  # 512 KB — büyük Client.txt dosyalarında bile anlık okuma

_ENTERED_RE = re.compile(r"\]\s*:\s*You have entered (.+?)\.\s*$")
_ENTERED_PATTERNS: tuple[re.Pattern[str], ...] = (
    _ENTERED_RE,
    re.compile(r"\]\s*:\s*(.+?)\s+bölgesine girdiniz\.\s*$", re.IGNORECASE),
    re.compile(r"\]\s*:\s*(Sığınağa|.+?Sığınağına)\s+girdiniz\.\s*$", re.IGNORECASE),
)
_GENERATING_RE = re.compile(r'Generating level \d+ area "([^"]+)"')
_TOWN_AREA_ID_RE = re.compile(r"^(?:g\d+|act\d+|endgame)_town(?:_\d+)?$", re.IGNORECASE)

# Dil bağımsız dahili bölge kimlikleri (Generating level ... area "...")
_TOWN_AREA_ID_MAP: dict[str, str] = {
    "g1_town": "Clearfell Encampment",
    "g2_town": "The Ardura Caravan",
    "g3_town": "Ziggurat Encampment",
    "g4_town": "Kingsmarch",
    "g5_town": "Act 5 Town",
    "g6_town": "Act 6 Town",
    "endgame_town": "The Ziggurat Refuge",
}

_KNOWN_TOWN_NAMES_LOW: tuple[str, ...] = (
    "clearfell encampment",
    "the ardura caravan",
    "ardura caravan",
    "ziggurat encampment",
    "the ziggurat refuge",
    "ziggurat refuge",
    "kingsmarch",
    "sığınak",
)


@dataclass(frozen=True)
class ZoneStatus:
    current_area: str = ""
    in_hideout: bool = False
    last_town: str = ""
    log_path: str = ""


def _tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _is_hideout_area(area: str) -> bool:
    stripped = area.strip()
    if not stripped:
        return False
    low = stripped.lower()
    tr_low = _tr_lower(stripped)
    return "hideout" in low or "sığınak" in tr_low or "sığınağ" in tr_low


def _town_name_from_area_id(area_id: str) -> str | None:
    low = area_id.strip().lower()
    if low in _TOWN_AREA_ID_MAP:
        return _TOWN_AREA_ID_MAP[low]
    if low.startswith(("map_", "maps_")):
        return None
    if _TOWN_AREA_ID_RE.match(low):
        return area_id
    return None


def _is_entered_town_name(name: str) -> bool:
    low = _tr_lower(name.strip())
    if not low or _is_hideout_area(low):
        return False
    return any(t in low for t in _KNOWN_TOWN_NAMES_LOW if t != "sığınak")


def _match_entered_area(line: str) -> str | None:
    for pat in _ENTERED_PATTERNS:
        m = pat.search(line)
        if m:
            return m.group(1).strip()
    return None


def candidate_poe2_log_paths() -> list[Path]:
    """Windows üzerinde yaygın Path of Exile 2 Client.txt konumlarını döndürür."""
    candidates: list[Path] = []
    if sys.platform != "win32":
        return candidates

    # Steam, Standalone ve Epic yaygın dizinleri
    drives = ["C:", "D:", "E:", "F:"]
    program_files_86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
    rel_paths = [
        r"Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"Grinding Gear Games\Path of Exile 2\logs\Client.txt",
        r"Epic Games\PathOfExile2\logs\Client.txt",
        r"Games\Path of Exile 2\logs\Client.txt",
    ]
    for base in (program_files_86, program_files):
        for rel in rel_paths:
            candidates.append(Path(base) / rel)
    for drv in drives:
        for rel in rel_paths:
            candidates.append(Path(drv + "\\") / rel)

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[Path] = []
    for p in candidates:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def find_poe2_client_log(custom_path: str = "") -> Path | None:
    if custom_path.strip():
        cp = Path(custom_path.strip())
        if cp.is_file():
            return cp
    existing = [p for p in candidate_poe2_log_paths() if p.is_file()]
    if not existing:
        return None
    # Pick the most recently modified Client.txt when multiple installs exist
    return max(existing, key=lambda p: p.stat().st_mtime)


def parse_zone_status_from_text(log_text: str, log_path: str = "") -> ZoneStatus:
    """Client.txt metninin son satırlarından mevcut bölgeyi, hideout durumunu ve son kasabayı çözer."""
    current_area = ""
    in_hideout = False
    last_town = ""

    for line in log_text.splitlines():
        m_gen = _GENERATING_RE.search(line)
        if m_gen:
            area_id = m_gen.group(1).strip()
            if _is_hideout_area(area_id):
                current_area = area_id
                in_hideout = True
            else:
                town = _town_name_from_area_id(area_id)
                if town:
                    last_town = town
                    current_area = town
                    in_hideout = False
                else:
                    current_area = area_id
                    in_hideout = False
            continue

        entered = _match_entered_area(line)
        if entered:
            if _is_hideout_area(entered):
                current_area = entered
                in_hideout = True
            else:
                current_area = entered
                in_hideout = False
                if _is_entered_town_name(entered):
                    last_town = entered

    return ZoneStatus(
        current_area=current_area,
        in_hideout=in_hideout,
        last_town=last_town,
        log_path=log_path,
    )


def get_current_zone_status(custom_path: str = "") -> ZoneStatus:
    """Client.txt son 512 KB'ını pasif okuyup güncel bölge durumunu döndürür."""
    path = find_poe2_client_log(custom_path)
    if path is None:
        return ZoneStatus()
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > _TAIL_BYTES:
                fh.seek(size - _TAIL_BYTES)
            chunk = fh.read()
        text = chunk.decode("utf-8", errors="ignore")
        return parse_zone_status_from_text(text, log_path=str(path))
    except Exception:
        return ZoneStatus(log_path=str(path))
