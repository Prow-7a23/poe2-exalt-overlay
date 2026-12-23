"""Path of Exile 2 logs/Client.txt üzerinden pasif Sığınak (Hideout) ve son kasaba takibi."""

from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

_TAIL_BYTES = 512 * 1024  # 512 KB — büyük Client.txt dosyalarında bile anlık okuma

LogEventKind = Literal["area_generated", "area_entered", "death", "level_up", "whisper", "server_notice"]

_LOG_TS_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2}):(\d{2})")
_ENTERED_RE = re.compile(r"\]\s*:\s*You have entered (.+?)\.\s*$")
_ENTERED_PATTERNS: tuple[re.Pattern[str], ...] = (
    _ENTERED_RE,
    re.compile(r"\]\s*:\s*(.+?)\s+bölgesine girdiniz\.\s*$", re.IGNORECASE),
    re.compile(r"\]\s*:\s*(Sığınağa|.+?Sığınağına)\s+girdiniz\.\s*$", re.IGNORECASE),
)
_GENERATING_RE = re.compile(
    r'Generating level (\d+) area "([^"]+)"(?:\s+with seed\s+(\d+))?'
)
_WHISPER_RE = re.compile(r"\]\s*@(?:From|To|Gelen|Giden)\s+", re.IGNORECASE)
_DEATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\]\s*:\s*.+?\s+has been slain\.\s*$", re.IGNORECASE),
    re.compile(r"\]\s*:\s*.+?\s+(?:katledildi|öldü)\.\s*$", re.IGNORECASE),
)
_LEVEL_UP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\]\s*:\s*.+?\s+is now level\s+(\d+)\.\s*$", re.IGNORECASE),
    re.compile(
        r"\]\s*:\s*(?:.+?\s+)?(?:artık\s+)?(\d+)\.\s*seviye"
        r"(?:de(?:siniz)?|ye\s+ulaştı| oldu)?\.?\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"\]\s*:\s*.+?\s+seviye\s+(\d+)\s+oldu\.?\s*$", re.IGNORECASE),
)
# System-channel only (anchored on "] :" so player chat/whispers can never spoof alerts)
_SERVER_NOTICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\]\s*:\s*(The (?:realm|servers?) (?:will be restarting|is restarting|are restarting|will go down|is going down).*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*((?:Server|Realm) (?:restart|maintenance).*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*((?:Scheduled|Emergency) maintenance.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*(Deploying (?:patch|hotfix).*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*((?:Sunucu|Diyar).*(?:yeniden başlatılacak|bakım|kapanacak|devre dışı).*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*((?:Planlı|Acil)\s+bakım.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\]\s*:\s*(服务器.*(?:重启|维护|停服|关闭).*)$",
    ),
)
_NOTICE_MINUTES_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bin\s+(\d+)\s*min(?:ute)?s?\b", re.IGNORECASE),
    re.compile(r"(\d+)\s*(?:dakika|dk)\s*(?:içinde|sonra)", re.IGNORECASE),
    re.compile(r"(\d+)\s*分钟"),
)
_NOTICE_UNDER_MIN_RE = re.compile(
    r"(?:less than a minute|under a minute|1\s*dakikadan\s*az|不到\s*1\s*分钟)",
    re.IGNORECASE,
)
_TOWN_AREA_ID_RE = re.compile(r"^(?:g\d+|act\d+|endgame)_town(?:_\d+)?$", re.IGNORECASE)

# Dil bağımsız dahili bölge kimlikleri (Generating level ... area "...")
# G5_town ("The Hideaway") and G6_town ("All That Remains") verified via PoE2DB (PoE 2 1.0).
_TOWN_AREA_ID_MAP: dict[str, str] = {
    "g1_town": "Clearfell Encampment",
    "g2_town": "The Ardura Caravan",
    "g3_town": "Ziggurat Encampment",
    "g4_town": "Kingsmarch",
    "g5_town": "The Hideaway",
    "g6_town": "All That Remains",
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
    "the hideaway",
    "hideaway",
    "gizli yer",
    "all that remains",
    "sığınak",
)


@dataclass(frozen=True)
class ZoneStatus:
    current_area: str = ""
    in_hideout: bool = False
    last_town: str = ""
    log_path: str = ""


@dataclass(frozen=True)
class LogEvent:
    kind: LogEventKind
    timestamp: float
    area_name: str = ""
    area_id: str = ""
    area_level: int | None = None
    instance_key: str = ""
    raw_line: str = ""
    notice_text: str = ""
    notice_minutes: int | None = None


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


def _parse_log_timestamp(line: str, fallback: float | None = None) -> float:
    m = _LOG_TS_RE.match(line)
    if m:
        try:
            year, month, day, hour, minute, second = (int(g) for g in m.groups())
            return datetime(year, month, day, hour, minute, second).timestamp()
        except ValueError:
            pass
    return time.time() if fallback is None else fallback


def _make_instance_key(area_id: str, seed: str | None) -> str:
    base = area_id.strip().lower()
    if not base:
        return ""
    if seed:
        return f"{base}#{seed.strip()}"
    return base


def parse_log_line(line: str, fallback_ts: float | None = None) -> LogEvent | None:
    """Parse a single Client.txt line into a structured LogEvent, or None if irrelevant."""
    stripped = line.rstrip("\r\n")
    if not stripped:
        return None

    m_gen = _GENERATING_RE.search(stripped)
    if m_gen:
        level = int(m_gen.group(1))
        area_id = m_gen.group(2).strip()
        seed = m_gen.group(3)
        town = _town_name_from_area_id(area_id)
        area_name = town or (area_id if _is_hideout_area(area_id) else "")
        return LogEvent(
            kind="area_generated",
            timestamp=_parse_log_timestamp(stripped, fallback_ts),
            area_name=area_name,
            area_id=area_id,
            area_level=level,
            instance_key=_make_instance_key(area_id, seed),
            raw_line=stripped,
        )

    if _WHISPER_RE.search(stripped):
        return LogEvent(
            kind="whisper",
            timestamp=_parse_log_timestamp(stripped, fallback_ts),
            raw_line=stripped,
        )

    entered = _match_entered_area(stripped)
    if entered:
        return LogEvent(
            kind="area_entered",
            timestamp=_parse_log_timestamp(stripped, fallback_ts),
            area_name=entered,
            raw_line=stripped,
        )

    for pat in _DEATH_PATTERNS:
        if pat.search(stripped):
            return LogEvent(
                kind="death",
                timestamp=_parse_log_timestamp(stripped, fallback_ts),
                raw_line=stripped,
            )

    for pat in _LEVEL_UP_PATTERNS:
        m_lvl = pat.search(stripped)
        if m_lvl:
            return LogEvent(
                kind="level_up",
                timestamp=_parse_log_timestamp(stripped, fallback_ts),
                area_level=int(m_lvl.group(1)),
                raw_line=stripped,
            )

    for pat in _SERVER_NOTICE_PATTERNS:
        m_notice = pat.search(stripped)
        if m_notice:
            notice_msg = m_notice.group(1).strip()
            mins: int | None = None
            if _NOTICE_UNDER_MIN_RE.search(notice_msg):
                mins = 0
            else:
                for mpat in _NOTICE_MINUTES_PATTERNS:
                    mm = mpat.search(notice_msg)
                    if mm:
                        try:
                            mins = int(mm.group(1))
                        except (TypeError, ValueError):
                            mins = None
                        break
            return LogEvent(
                kind="server_notice",
                timestamp=_parse_log_timestamp(stripped, fallback_ts),
                raw_line=stripped,
                notice_text=notice_msg,
                notice_minutes=mins,
            )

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


class ClientLogTailer:
    """Incremental byte-offset tailer for PoE 2 logs/Client.txt.

    Reads only newly appended bytes on each `poll()`, handles truncation/rotation
    by resetting offset to 0 when the file shrinks or changes inode, and closes
    the file handle immediately after each read so Windows file locking never blocks PoE 2.
    """

    def __init__(self, path: Path | str | None = None, *, start_at_end: bool = True) -> None:
        self._explicit_path: Path | None = Path(path) if path else None
        self._active_path: Path | None = None
        self._offset: int = 0
        self._inode: int | None = None
        self._remainder: bytes = b""
        self._start_at_end: bool = bool(start_at_end)
        self._pending_gen: LogEvent | None = None

        resolved = self.resolved_path()
        if resolved is not None:
            self._bind_path(resolved, seek_end=self._start_at_end)

    def resolved_path(self) -> Path | None:
        """Return the active Client.txt path if it exists, or None."""
        if self._explicit_path is not None:
            return self._explicit_path if self._explicit_path.is_file() else None
        return find_poe2_client_log()

    def set_path(self, path: Path | str | None, *, seek_end: bool | None = None) -> None:
        """Switch the watched Client.txt path (`None` enables auto-discovery)."""
        new_explicit = Path(path) if path else None
        if new_explicit == self._explicit_path and seek_end is None:
            return
        self._explicit_path = new_explicit
        self._active_path = None
        self._offset = 0
        self._inode = None
        self._remainder = b""
        self._pending_gen = None
        resolved = self.resolved_path()
        if resolved is not None:
            should_seek_end = self._start_at_end if seek_end is None else bool(seek_end)
            self._bind_path(resolved, seek_end=should_seek_end)

    def seek_to_end(self) -> None:
        """Move the read offset to the current end of the resolved file."""
        resolved = self.resolved_path()
        if resolved is not None:
            self._bind_path(resolved, seek_end=True)

    def seek_to_start(self) -> None:
        """Reset the read offset to byte 0."""
        self._offset = 0
        self._remainder = b""
        self._pending_gen = None

    def _bind_path(self, path: Path, *, seek_end: bool) -> None:
        self._active_path = path
        self._remainder = b""
        self._pending_gen = None
        try:
            st = path.stat()
            self._inode = getattr(st, "st_ino", None) or None
            self._offset = st.st_size if seek_end else 0
        except OSError:
            self._inode = None
            self._offset = 0

    def _attach_pending_generation(self, ev: LogEvent) -> LogEvent:
        pending = self._pending_gen
        if pending is None:
            return ev
        # Clear pending once consumed by an area_entered event within 60s
        if abs(ev.timestamp - pending.timestamp) <= 60.0:
            self._pending_gen = None
            return LogEvent(
                kind=ev.kind,
                timestamp=ev.timestamp,
                area_name=ev.area_name,
                area_id=pending.area_id,
                area_level=pending.area_level,
                instance_key=pending.instance_key,
                raw_line=ev.raw_line,
            )
        self._pending_gen = None
        return ev

    def poll(self) -> list[LogEvent]:
        """Read newly appended bytes and return parsed LogEvents."""
        path = self.resolved_path()
        if path is None:
            return []

        if self._active_path != path:
            # First time a previously missing file appears, read from byte 0
            # so no initial lines written right after creation are missed.
            seek_end = self._start_at_end and self._active_path is None and self._explicit_path is None
            self._bind_path(path, seek_end=seek_end)

        try:
            st = path.stat()
            size = st.st_size
            ino = getattr(st, "st_ino", None) or None
        except OSError:
            return []

        # Truncation or log rotation detection
        if size < self._offset or (self._inode is not None and ino is not None and ino != self._inode):
            self._offset = 0
            self._remainder = b""
            self._pending_gen = None
            self._inode = ino

        if size == self._offset:
            return []

        try:
            with path.open("rb") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
        except OSError:
            return []

        if not chunk:
            return []

        self._offset += len(chunk)
        self._inode = ino
        data = self._remainder + chunk

        # Hold back incomplete trailing line until newline arrives
        last_nl = data.rfind(b"\n")
        if last_nl == -1:
            self._remainder = data
            return []

        complete = data[: last_nl + 1]
        self._remainder = data[last_nl + 1 :]
        text = complete.decode("utf-8", errors="ignore")

        events: list[LogEvent] = []
        for raw_line in text.splitlines():
            ev = parse_log_line(raw_line)
            if ev is None:
                continue
            if ev.kind == "area_generated":
                self._pending_gen = ev
                events.append(ev)
            elif ev.kind == "area_entered":
                events.append(self._attach_pending_generation(ev))
            else:
                events.append(ev)
        return events


def parse_zone_status_from_text(log_text: str, log_path: str = "") -> ZoneStatus:
    """Client.txt metninin son satırlarından mevcut bölgeyi, hideout durumunu ve son kasabayı çözer."""
    current_area = ""
    in_hideout = False
    last_town = ""

    for line in log_text.splitlines():
        m_gen = _GENERATING_RE.search(line)
        if m_gen:
            area_id = m_gen.group(2).strip()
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
