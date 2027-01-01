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
_CHAR_TAIL_MAX_BYTES = 2 * 1024 * 1024  # 2 MB — son karakter seviye atlama fallback taraması

LogEventKind = Literal["area_generated", "area_entered", "death", "level_up", "whisper", "server_notice"]

_LOG_TS_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2}):(\d{2})")
_SYS_PREFIX = r"^[^\]]*\]\s*:\s*"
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
# System-channel only (anchored on first "] :" so @From/#/$ /%/& player chat cannot spoof level-ups)
_LEVEL_UP_PATTERNS: tuple[re.Pattern[str], ...] = (
    # English: "Name (Class) is now level 19." / "Name is now level 19."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+is\s+now\s+level\s+(?P<level>\d+)\.?\s*$",
        re.IGNORECASE,
    ),
    # Turkish: "Name (Avcı) artık 19. seviyede." / "Name (Avcı) 19. seviyeye ulaştı." /
    # "Name (Avcı) şimdi 19. seviye." / "19. seviyedesiniz."
    re.compile(
        _SYS_PREFIX
        + r"(?:(?!(?:art[ıi]k|şimdi)\s)(?P<actor>.+?)\s+)?"
        + r"(?:(?:art[ıi]k|şimdi)\s+)?"
        + r"(?P<level>\d+)\.\s*seviye(?:de(?:siniz)?|ye\s+ula[şs]t[ıi]|\s+oldu)?\.?\s*$",
        re.IGNORECASE,
    ),
    # Turkish: "Name (Avcı) seviye 19 oldu."
    re.compile(
        _SYS_PREFIX
        + r"(?:(?!(?:art[ıi]k|şimdi)\s)(?P<actor>.+?)\s+)?"
        + r"(?:(?:art[ıi]k|şimdi)\s+)?"
        + r"seviye\s+(?P<level>\d+)\s+oldu\.?\s*$",
        re.IGNORECASE,
    ),
    # German: "Name (Class) ist jetzt Stufe 19."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+ist\s+jetzt\s+Stufe\s+(?P<level>\d+)\.?\s*$",
        re.IGNORECASE,
    ),
    # French: "Name (Class) est maintenant niveau 19."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+est\s+maintenant\s+(?:de\s+)?niveau\s+(?P<level>\d+)\.?\s*$",
        re.IGNORECASE,
    ),
    # Spanish: "Name (Class) ahora es nivel 19."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+ahora\s+es\s+(?:de\s+)?nivel\s+(?P<level>\d+)\.?\s*$",
        re.IGNORECASE,
    ),
    # Portuguese: "Name (Class) agora está no nível 19."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+agora\s+(?:est[áa]\s+no|[ée])\s+n[íi]vel\s+(?P<level>\d+)\.?\s*$",
        re.IGNORECASE,
    ),
    # Russian: "Name (Class) достиг 19 уровня." / "Name (Class) достигла 19 уровня."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s+(?:достигл[ао]?|достиг|теперь)\s+(?P<level>\d+)(?:-го)?\s+уровня\.?\s*$",
        re.IGNORECASE,
    ),
    # Japanese: "Name (Class) はレベル19になりました。"
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s*は\s*レベル\s*(?P<level>\d+)\s*になりました[。.]?\s*$"
    ),
    # Korean: "Name (Class) 캐릭터가 19 레벨이 되었습니다."
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s*(?:캐릭터가|이\(가\)|[이가])\s*(?P<level>\d+)\s*레벨이\s*되었습니다[。.]?\s*$"
    ),
    # Chinese (Simplified & Traditional): "Name (Class) 现在是 19 级。" / "現在為 19 級。"
    re.compile(
        _SYS_PREFIX + r"(?P<actor>.+?)\s*(?:现在是|現在為|現在是|现在达到|現在達到|已达到|已達到)\s*(?P<level>\d+)\s*[级級][。.]?\s*$"
    ),
)
_LEVEL_UP_ACTOR_CLASS_RE = re.compile(r"^(?P<name>.+?)\s*[\(（](?P<cls>[^()（）]+)[\)）]\s*$")
_TR_LEVEL_UP_ADVERBS = frozenset({"artık", "artik", "şimdi", "simdi"})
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
    char_name: str = ""
    char_class: str = ""


@dataclass(frozen=True)
class DetectedClientCharacter:
    name: str = ""
    char_class: str = ""
    level: int = 0
    timestamp: float = 0.0
    log_path: str = ""


# Localized PoE 2 base classes and ascendancies -> canonical English display name.
# Verified against PoE 2 1.0 TR client ("Avcı" = Huntress, "Korucu" = Ranger).
_CLIENT_CLASS_NAME_MAP: dict[str, str] = {
    # Canonical English base classes
    "ranger": "Ranger",
    "warrior": "Warrior",
    "witch": "Witch",
    "sorceress": "Sorceress",
    "mercenary": "Mercenary",
    "monk": "Monk",
    "huntress": "Huntress",
    "duelist": "Duelist",
    "druid": "Druid",
    "shadow": "Shadow",
    "templar": "Templar",
    "marauder": "Marauder",
    # Canonical English ascendancies
    "deadeye": "Deadeye",
    "pathfinder": "Pathfinder",
    "titan": "Titan",
    "warbringer": "Warbringer",
    "smith of kitava": "Smith of Kitava",
    "infernalist": "Infernalist",
    "blood mage": "Blood Mage",
    "lich": "Lich",
    "stormweaver": "Stormweaver",
    "chronomancer": "Chronomancer",
    "witchhunter": "Witchhunter",
    "gemling legionnaire": "Gemling Legionnaire",
    "tactician": "Tactician",
    "invoker": "Invoker",
    "acolyte of chayula": "Acolyte of Chayula",
    "amazon": "Amazon",
    "ritualist": "Ritualist",
    "master at arms": "Master at Arms",
    "gladiator": "Gladiator",
    "shaman": "Shaman",
    "oracle": "Oracle",
    "assassin": "Assassin",
    "infiltrator": "Infiltrator",
    "knight": "Knight",
    # Turkish (PoE 2 1.0 TR client) base classes
    "avcı": "Huntress",
    "avci": "Huntress",
    "korucu": "Ranger",
    "savaşçı": "Warrior",
    "savasci": "Warrior",
    "cadı": "Witch",
    "cadi": "Witch",
    "büyücü": "Sorceress",
    "buyucu": "Sorceress",
    "paralı asker": "Mercenary",
    "parali asker": "Mercenary",
    "keşiş": "Monk",
    "kesis": "Monk",
    "düellocu": "Duelist",
    "duellocu": "Duelist",
    "gölge": "Shadow",
    "golge": "Shadow",
    "tapınakçı": "Templar",
    "tapinakci": "Templar",
    "yağmacı": "Marauder",
    "yagmaci": "Marauder",
    # Turkish ascendancies
    "ölüm gözü": "Deadeye",
    "olum gozu": "Deadeye",
    "yol bulucu": "Pathfinder",
    "ritüelist": "Ritualist",
    "rituelist": "Ritualist",
    "şaman": "Shaman",
    "saman": "Shaman",
    "kahin": "Oracle",
    "kâhin": "Oracle",
    "suikastçı": "Assassin",
    "suikastci": "Assassin",
    "gladyatör": "Gladiator",
    "gladyator": "Gladiator",
    "silah ustası": "Master at Arms",
    "silah ustasi": "Master at Arms",
    "kan büyücüsü": "Blood Mage",
    "kan buyucusu": "Blood Mage",
    "cehennemci": "Infernalist",
    "fırtına dokuyucu": "Stormweaver",
    "firtina dokuyucu": "Stormweaver",
    "zaman büyücüsü": "Chronomancer",
    "zaman buyucusu": "Chronomancer",
    "cadı avcısı": "Witchhunter",
    "cadi avcisi": "Witchhunter",
    "taktisyen": "Tactician",
    "savaş getiren": "Warbringer",
    "savas getiren": "Warbringer",
    "şövalye": "Knight",
    "sovalye": "Knight",
    "çağırıcı": "Invoker",
    "cagirici": "Invoker",
    "sızıcı": "Infiltrator",
    "sizici": "Infiltrator",
    # German base classes
    "waldläuferin": "Ranger",
    "waldlauferin": "Ranger",
    "jägerin": "Huntress",
    "jagerin": "Huntress",
    "krieger": "Warrior",
    "hexe": "Witch",
    "zauberin": "Sorceress",
    "söldner": "Mercenary",
    "soldner": "Mercenary",
    "mönch": "Monk",
    "monch": "Monk",
    "duellant": "Duelist",
    "druide": "Druid",
    "schatten": "Shadow",
    "templer": "Templar",
    "marodeur": "Marauder",
    # French base classes
    "rôdeuse": "Ranger",
    "rodeuse": "Ranger",
    "chasseresse": "Huntress",
    "guerrier": "Warrior",
    "sorcière": "Witch",
    "sorciere": "Witch",
    "ensorceleuse": "Sorceress",
    "mercenaire": "Mercenary",
    "moine": "Monk",
    "duelliste": "Duelist",
    "ombre": "Shadow",
    "templier": "Templar",
    "maraudeur": "Marauder",
    # Spanish base classes
    "exploradora": "Ranger",
    "cazadora": "Huntress",
    "guerrero": "Warrior",
    "bruja": "Witch",
    "hechicera": "Sorceress",
    "mercenario": "Mercenary",
    "monje": "Monk",
    "duelista": "Duelist",
    "druida": "Druid",
    "sombra": "Shadow",
    "templario": "Templar",
    "merodeador": "Marauder",
    # Portuguese base classes
    "patrulheira": "Ranger",
    "caçadora": "Huntress",
    "cacadora": "Huntress",
    "guerreiro": "Warrior",
    "bruxa": "Witch",
    "feiticeira": "Sorceress",
    "mercenário": "Mercenary",
    "monge": "Monk",
    "templário": "Templar",
    # Russian unambiguous base classes
    "воин": "Warrior",
    "ведьма": "Witch",
    "чародейка": "Sorceress",
    "волшебница": "Sorceress",
    "наёмник": "Mercenary",
    "наемник": "Mercenary",
    "монах": "Monk",
    "дуэлянт": "Duelist",
    "друид": "Druid",
    "бандит": "Shadow",
    "жрец": "Templar",
    "дикарь": "Marauder",
    "копейщица": "Huntress",
    # Japanese base classes
    "レンジャー": "Ranger",
    "ハントレス": "Huntress",
    "ウォリアー": "Warrior",
    "ウィッチ": "Witch",
    "ソーサレス": "Sorceress",
    "マーセナリー": "Mercenary",
    "モンク": "Monk",
    "デュエリスト": "Duelist",
    "ドルイド": "Druid",
    "シャドウ": "Shadow",
    "テンプラー": "Templar",
    "マローダー": "Marauder",
    # Korean base classes
    "레인저": "Ranger",
    "헌트리스": "Huntress",
    "워리어": "Warrior",
    "위치": "Witch",
    "소서리스": "Sorceress",
    "머서너리": "Mercenary",
    "몽크": "Monk",
    "듀얼리스트": "Duelist",
    "드루이드": "Druid",
    "섀도우": "Shadow",
    "템플러": "Templar",
    "머로더": "Marauder",
    # Chinese (Simplified & Traditional) base classes
    "游侠": "Ranger",
    "遊俠": "Ranger",
    "女猎手": "Huntress",
    "女獵手": "Huntress",
    "女猎人": "Huntress",
    "女獵人": "Huntress",
    "战士": "Warrior",
    "戰士": "Warrior",
    "女巫": "Witch",
    "魔巫": "Sorceress",
    "法师": "Sorceress",
    "法師": "Sorceress",
    "佣兵": "Mercenary",
    "傭兵": "Mercenary",
    "武僧": "Monk",
    "决斗者": "Duelist",
    "決鬥者": "Duelist",
    "德鲁伊": "Druid",
    "德魯伊": "Druid",
    "暗影刺客": "Shadow",
    "暗影": "Shadow",
    "圣堂武僧": "Templar",
    "聖堂武僧": "Templar",
    "野蛮人": "Marauder",
    "野蠻人": "Marauder",
}


def _tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _normalize_client_class_name(raw_class: str) -> str:
    """Normalize a localized or unnormalized PoE 2 class/ascendancy name to canonical English."""
    cleaned = " ".join((raw_class or "").strip().split())
    if not cleaned:
        return ""
    low = cleaned.lower()
    if low in _CLIENT_CLASS_NAME_MAP:
        return _CLIENT_CLASS_NAME_MAP[low]
    tr_low = _tr_lower(cleaned)
    if tr_low in _CLIENT_CLASS_NAME_MAP:
        return _CLIENT_CLASS_NAME_MAP[tr_low]
    return cleaned


def _parse_level_up_line(line: str) -> tuple[str, str, int] | None:
    """Parse a system-channel level-up line into (char_name, canonical_class, level)."""
    stripped = line.strip()
    if not stripped:
        return None
    for pat in _LEVEL_UP_PATTERNS:
        m = pat.search(stripped)
        if not m:
            continue
        try:
            level = int(m.group("level"))
        except (TypeError, ValueError, IndexError):
            return None
        if not (1 <= level <= 100):
            return None

        actor_raw = (m.groupdict().get("actor") or "").strip()
        if not actor_raw:
            return ("", "", level)

        char_name = actor_raw
        char_class = ""
        m_cls = _LEVEL_UP_ACTOR_CLASS_RE.match(actor_raw)
        if m_cls:
            char_name = m_cls.group("name").strip()
            char_class = _normalize_client_class_name(m_cls.group("cls"))

        if not char_class and _tr_lower(char_name) in _TR_LEVEL_UP_ADVERBS:
            return ("", "", level)

        # Guard against spoofed chat prefixes leaking into actor text
        if not char_name or char_name[0] in "@#$%&" or ":" in char_name or "]" in char_name:
            return None

        return (char_name, char_class, level)
    return None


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

    lvl_parsed = _parse_level_up_line(stripped)
    if lvl_parsed is not None:
        char_name, char_class, level = lvl_parsed
        return LogEvent(
            kind="level_up",
            timestamp=_parse_log_timestamp(stripped, fallback_ts),
            area_level=level,
            raw_line=stripped,
            char_name=char_name,
            char_class=char_class,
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


def parse_latest_character_from_text(
    log_text: str,
    log_path: str = "",
) -> DetectedClientCharacter | None:
    """Scan Client.txt lines in order and return the most recent active character from level-ups."""
    latest: DetectedClientCharacter | None = None
    for line in log_text.splitlines():
        if "]" not in line or ":" not in line:
            continue
        parsed = _parse_level_up_line(line)
        if parsed is None:
            continue
        char_name, char_class, level = parsed
        if not char_name or not (1 <= level <= 100):
            continue
        ts = _parse_log_timestamp(line, fallback=0.0)
        if latest is not None and latest.name.casefold() == char_name.casefold():
            latest = DetectedClientCharacter(
                name=char_name,
                char_class=char_class or latest.char_class,
                level=max(latest.level, level),
                timestamp=ts or latest.timestamp,
                log_path=log_path,
            )
        else:
            latest = DetectedClientCharacter(
                name=char_name,
                char_class=char_class,
                level=level,
                timestamp=ts,
                log_path=log_path,
            )
    return latest


def _read_tail_text(path: Path, max_bytes: int) -> str:
    size = path.stat().st_size
    with path.open("rb") as fh:
        truncated = size > max_bytes
        if truncated:
            fh.seek(size - max_bytes)
        chunk = fh.read()
    if truncated:
        nl = chunk.find(b"\n")
        if nl != -1:
            chunk = chunk[nl + 1 :]
    return chunk.decode("utf-8", errors="ignore")


def get_latest_client_character(custom_path: str = "") -> DetectedClientCharacter | None:
    """Read the tail of Client.txt (512 KB, expanding up to 2 MB) to detect the active character."""
    path = find_poe2_client_log(custom_path)
    if path is None:
        return None
    try:
        size = path.stat().st_size
        text = _read_tail_text(path, _TAIL_BYTES)
        found = parse_latest_character_from_text(text, log_path=str(path))
        if found is not None or size <= _TAIL_BYTES:
            return found
        expanded_text = _read_tail_text(path, _CHAR_TAIL_MAX_BYTES)
        return parse_latest_character_from_text(expanded_text, log_path=str(path))
    except Exception:
        return None

