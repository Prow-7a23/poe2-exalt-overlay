"""Resmi PoE 2 Conquerors of Wraeclast canlı kale savaşı API istemcisi.

Kaynak (GGG News #13210):
https://web.poecdn.com/api/endgame-castles/Conquerors%20of%20Wraeclast

Saf Python modülü — Qt bağımlılığı yoktur.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from . import __version__

CONQUERORS_DEFAULT_LEAGUE = "Conquerors of Wraeclast"
CONQUERORS_POE2DB_URL = "https://poe2db.tw/Conquerors_of_Wraeclast"
CONQUERORS_NEWS_API_URL = "https://pathofexile2.com/news/13210"
ATLAS_POE2DB_URL = "https://poe2db.tw/atlas-skill-tree/"

FACTION_ORDER: tuple[str, ...] = ("Maraketh", "Ezomyte", "Karui")
FACTION_COLORS: dict[str, str] = {
    "Maraketh": "#E8B84B",
    "Ezomyte": "#5FA8FF",
    "Karui": "#F0645C",
}


def resolve_conquerors_league(league: str) -> str:
    """Aktif lig Conquerors of Wraeclast varyantıysa korur, değilse ana ligi döner."""
    raw = (league or "").strip()
    if raw and "conquerors of wraeclast" in raw.lower():
        return raw
    return CONQUERORS_DEFAULT_LEAGUE


def build_castles_api_url(league: str) -> str:
    resolved = resolve_conquerors_league(league)
    return f"https://web.poecdn.com/api/endgame-castles/{quote(resolved, safe='')}"


@dataclass(frozen=True)
class CastleRecord:
    index: int
    block_x: int
    block_y: int
    faction: str
    account: str | None
    captured: str
    relative_strength: float
    commanders: int
    adjacent_indices: tuple[int, ...]
    under_attack: bool = False
    destroyed: bool = False
    blood_moon: bool = False
    raw_flags: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConquerorsSnapshot:
    league: str
    last_update: str
    fetched_at: str
    castles: tuple[CastleRecord, ...] = ()
    faction_counts: dict[str, int] = field(default_factory=dict)
    faction_commanders: dict[str, int] = field(default_factory=dict)
    under_attack_count: int = 0
    destroyed_count: int = 0
    blood_moon_count: int = 0
    error: str | None = None

    def by_index(self) -> dict[int, CastleRecord]:
        return {c.index: c for c in self.castles}


def is_frontline_castle(castle: CastleRecord, by_index: dict[int, CastleRecord]) -> bool:
    """Komşu kalelerden en az biri farklı bir fraksiyondaysa cephe hattı kalesidir."""
    for adj_idx in castle.adjacent_indices:
        other = by_index.get(adj_idx)
        if other is not None and other.faction != castle.faction:
            return True
    return False


def _flag_truthy(flags: dict[str, Any], *keys: str) -> bool:
    low_map = {str(k).lower(): v for k, v in flags.items()}
    for k in keys:
        if bool(low_map.get(k.lower())):
            return True
    return False


def parse_castles_payload(
    raw: Any,
    *,
    league: str,
    fetched_at: str = "",
) -> ConquerorsSnapshot:
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), list):
        return ConquerorsSnapshot(
            league=resolve_conquerors_league(league),
            last_update="",
            fetched_at=fetched_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            error="Invalid castles API payload",
        )

    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    last_update = str(meta.get("last_update") or "").strip()
    castles: list[CastleRecord] = []
    faction_counts: dict[str, int] = {f: 0 for f in FACTION_ORDER}
    faction_commanders: dict[str, int] = {f: 0 for f in FACTION_ORDER}
    under_attack_count = 0
    destroyed_count = 0
    blood_moon_count = 0

    for entry in raw["data"]:
        if not isinstance(entry, dict):
            continue
        try:
            idx = int(entry["index"])
            bx = int(entry["block_x"])
            by = int(entry["block_y"])
        except (KeyError, TypeError, ValueError):
            continue
        faction = str(entry.get("faction") or "Unknown").strip()
        raw_acc = entry.get("account")
        account = str(raw_acc).strip() if raw_acc is not None and str(raw_acc).strip() else None
        captured = str(entry.get("captured") or "").strip()
        try:
            rel_str = max(0.0, min(1.0, float(entry.get("relative_strength") or 0.0)))
        except (TypeError, ValueError):
            rel_str = 0.0
        try:
            commanders = max(0, int(entry.get("commanders") or 0))
        except (TypeError, ValueError):
            commanders = 0
        adj_raw = entry.get("adjacent_castle_indices")
        adj_list: list[int] = []
        if isinstance(adj_raw, list):
            for a in adj_raw:
                try:
                    adj_list.append(int(a))
                except (TypeError, ValueError):
                    continue
        flags = entry.get("flags") if isinstance(entry.get("flags"), dict) else {}
        under_attack = _flag_truthy(flags, "UnderAttack", "under_attack")
        destroyed = _flag_truthy(flags, "Destroyed", "destroyed")
        blood_moon = _flag_truthy(flags, "BloodMoon", "blood_moon")

        faction_counts[faction] = faction_counts.get(faction, 0) + 1
        faction_commanders[faction] = faction_commanders.get(faction, 0) + commanders
        if under_attack:
            under_attack_count += 1
        if destroyed:
            destroyed_count += 1
        if blood_moon:
            blood_moon_count += 1

        castles.append(
            CastleRecord(
                index=idx,
                block_x=bx,
                block_y=by,
                faction=faction,
                account=account,
                captured=captured,
                relative_strength=rel_str,
                commanders=commanders,
                adjacent_indices=tuple(adj_list),
                under_attack=under_attack,
                destroyed=destroyed,
                blood_moon=blood_moon,
                raw_flags=dict(flags),
            )
        )

    castles.sort(key=lambda c: c.index)
    return ConquerorsSnapshot(
        league=resolve_conquerors_league(league),
        last_update=last_update,
        fetched_at=fetched_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        castles=tuple(castles),
        faction_counts=faction_counts,
        faction_commanders=faction_commanders,
        under_attack_count=under_attack_count,
        destroyed_count=destroyed_count,
        blood_moon_count=blood_moon_count,
    )


def filter_castles(
    snapshot: ConquerorsSnapshot | None,
    *,
    faction: str = "all",
    status: str = "all",
    search: str = "",
) -> list[CastleRecord]:
    if snapshot is None:
        return []
    fac_norm = (faction or "all").strip().lower()
    st_norm = (status or "all").strip().lower()
    q = (search or "").strip().lower().lstrip("#")
    by_idx = snapshot.by_index() if st_norm == "frontline" else {}

    out: list[CastleRecord] = []
    for c in snapshot.castles:
        if fac_norm != "all" and c.faction.lower() != fac_norm:
            continue
        if st_norm == "under_attack" and not c.under_attack:
            continue
        if st_norm == "blood_moon" and not c.blood_moon:
            continue
        if st_norm == "destroyed" and not c.destroyed:
            continue
        if st_norm == "frontline" and not is_frontline_castle(c, by_idx):
            continue
        if q:
            hay_idx = str(c.index)
            hay_acc = (c.account or "").lower()
            hay_fac = c.faction.lower()
            if q not in hay_idx and q not in hay_acc and q not in hay_fac:
                continue
        out.append(c)
    return out


class ConquerorsClient:
    """GGG Conquerors of Wraeclast 100-kale canlı API istemcisi (60s önbellek, 10s force guard)."""

    CACHE_TTL_S = 60.0
    MIN_FORCE_GAP_S = 10.0

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._lock = threading.RLock()
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(
            timeout=12.0,
            headers={
                "User-Agent": f"PoE2-Exalt-Overlay/{__version__} (conquerors-castles)",
                "Accept": "application/json",
            },
            follow_redirects=True,
        )
        self._cache: dict[str, tuple[float, ConquerorsSnapshot]] = {}

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def fetch_castles(self, league: str = CONQUERORS_DEFAULT_LEAGUE, *, force: bool = False) -> ConquerorsSnapshot:
        resolved = resolve_conquerors_league(league)
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(resolved)
            if cached is not None:
                ts, snap = cached
                age = now - ts
                if not force and age < self.CACHE_TTL_S and not snap.error:
                    return snap
                if force and age < self.MIN_FORCE_GAP_S and not snap.error:
                    return snap

        url = build_castles_api_url(resolved)
        try:
            resp = self.http.get(url)
            if resp.status_code != 200:
                err_msg = f"HTTP {resp.status_code}"
                if cached is not None and not cached[1].error:
                    return ConquerorsSnapshot(
                        **{**cached[1].__dict__, "error": err_msg},
                    )
                return ConquerorsSnapshot(
                    league=resolved,
                    last_update="",
                    fetched_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    error=err_msg,
                )
            snap = parse_castles_payload(resp.json(), league=resolved)
        except Exception as exc:
            err_msg = str(exc) or exc.__class__.__name__
            if cached is not None and not cached[1].error:
                return ConquerorsSnapshot(
                    **{**cached[1].__dict__, "error": err_msg},
                )
            return ConquerorsSnapshot(
                league=resolved,
                last_update="",
                fetched_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                error=err_msg,
            )

        with self._lock:
            if not snap.error:
                self._cache[resolved] = (time.monotonic(), snap)
        return snap
