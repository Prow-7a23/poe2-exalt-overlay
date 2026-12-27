"""PoE 2 1.0 Oyun Sonu (Endgame) mekanik ansiklopedisi, özel eşya tabloları ve Usta karşılaşma yükleyicisi.

Saf Python modülü — Qt (PySide6 / shiboken6) bağımlılığı yoktur.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from .data_updater import resolve_data_file
from .i18n import get_language

PEDIA_MECHANIC_IDS: tuple[str, ...] = (
    "core",
    "abyss",
    "breach",
    "delirium",
    "expedition",
    "ritual",
    "temple",
    "conquerors",
)

PEDIA_MASTER_IDS: tuple[str, ...] = (
    "doryani",
    "hilda",
    "jado",
)

PEDIA_LOOT_CATEGORIES: tuple[str, ...] = (
    "keys",
    "currency",
    "uniques",
)

SHARED_PEDIA_ICON_IDS: frozenset[str] = frozenset({
    # core
    "waystone_t15",
    "precursor_tablet",
    "overseer_precursor_tablet",
    "ancient_crisis_fragment",
    "faded_crisis_fragment",
    "weathered_crisis_fragment",
    "morior_invictus",
    "sacred_flame",
    "prism_of_belief",
    # abyss
    "abyss_precursor_tablet",
    "preserved_jawbone",
    "preserved_rib",
    "preserved_collarbone",
    "preserved_cranium",
    "omen_of_the_liege",
    "omen_of_the_blackblooded",
    "omen_of_the_sovereign",
    "omen_of_light",
    "omen_of_abyssal_echoes",
    "amanamus_gaze",
    "kurgals_gaze",
    "ulamans_gaze",
    # breach
    "breach_precursor_tablet",
    "breach_splinter",
    "breachstone",
    "breach_ring",
    "flesh_catalyst",
    "neural_catalyst",
    "adaptive_catalyst",
    "hand_of_wisdom_and_action",
    "pandemonius",
    "skin_of_the_loyal",
    # delirium
    "delirium_precursor_tablet",
    "simulacrum_splinter",
    "simulacrum",
    "distilled_ire",
    "distilled_greed",
    "distilled_paranoia",
    "distilled_fear",
    "distilled_suffering",
    "distilled_isolation",
    "megalomaniac",
    "melting_maelstrom",
    "assailum",
    # expedition
    "expedition_precursor_tablet",
    "expedition_logbook",
    "exotic_coinage",
    "astragali",
    "scrap_metal",
    "burial_medallion",
    "olroths_resolve",
    "svalinn",
    "heroic_tragedy",
    # ritual
    "ritual_precursor_tablet",
    "an_audience_with_the_king",
    "omen_of_whittling",
    "omen_of_dextral_erasure",
    "omen_of_sinistral_annulment",
    "omen_of_amelioration",
    "omen_of_corruption",
    "ingenuity",
    "from_nothing",
    "pragmatism",
    # temple
    "vaal_orb",
    "greater_jewellers_orb",
    "perfect_jewellers_orb",
    "soul_core_of_azcapa",
    "soul_core_of_citaqualotl",
    "soul_core_of_tacati",
    "atziris_acuity",
    "queens_hunger",
    "zerphis_genesis",
    # conquerors
    "divine_orb",
    "exalted_orb",
    "orb_of_chance",
    "mirror_of_kalandra",
    "headhunter",
    "astramentis",
    "temporalis",
})

_BUNDLED_PEDIA_PATH = Path(__file__).resolve().parent / "data" / "endgame_mechanics_pedia.json"


def loc_text(value: Any, lang: str | None = None) -> str:
    """Çok dilli sözlük veya düz metin değerini aktif dile göre çözer."""
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return str(value or "")
    target = (lang or get_language() or "tr").strip().lower().replace("_", "-")
    chain = (target, "zh", "en", "tr") if target == "zh-tw" else (target, "en", "tr", "zh")
    for key in chain:
        txt = value.get(key)
        if isinstance(txt, str) and txt.strip():
            return txt
    return ""


def _clean_i18n_dict(raw: Any) -> dict[str, str]:
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and v is not None}
    if isinstance(raw, str) and raw.strip():
        return {"tr": raw, "en": raw, "zh": raw}
    return {}


@dataclass(frozen=True)
class PediaLootItem:
    id: str
    icon_id: str
    category: str  # "keys" | "currency" | "uniques"
    market_query: str
    name: dict[str, str]
    badge: dict[str, str]
    source: dict[str, str]
    effect: dict[str, str]
    tip: dict[str, str]


@dataclass(frozen=True)
class PediaMechanicStep:
    num: str
    icon_id: str
    title: dict[str, str]
    desc: dict[str, str]


@dataclass(frozen=True)
class PediaMechanicEntry:
    id: str
    banner_icon_id: str
    boss_icon_id: str
    how_it_spawns: dict[str, str]
    boss_unlock: dict[str, str]
    dna_synergy: dict[str, str]
    steps: tuple[PediaMechanicStep, ...]
    items: tuple[PediaLootItem, ...]


@dataclass(frozen=True)
class PediaMasterReward:
    id: str
    icon_id: str
    market_query: str
    name: dict[str, str]
    badge: dict[str, str]
    desc: dict[str, str]


@dataclass(frozen=True)
class PediaMasterEncounter:
    id: str
    first_meeting: dict[str, str]
    where_found: dict[str, str]
    map_activation: dict[str, str]
    exclusive_mechanic: dict[str, str]
    rewards: tuple[PediaMasterReward, ...]


@dataclass(frozen=True)
class EndgamePediaData:
    mechanics: dict[str, PediaMechanicEntry]
    masters: dict[str, PediaMasterEncounter]


def _load_raw_pedia_data() -> dict[str, Any]:
    candidates: list[Path] = []
    try:
        resolved = resolve_data_file("endgame_mechanics_pedia.json")
        if resolved is not None:
            candidates.append(resolved)
    except (PermissionError, OSError):
        pass
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        mp_cand = Path(meipass) / "poe2_exalt_overlay" / "data" / "endgame_mechanics_pedia.json"
        if mp_cand.exists() and mp_cand not in candidates:
            candidates.append(mp_cand)
    if _BUNDLED_PEDIA_PATH not in candidates:
        candidates.append(_BUNDLED_PEDIA_PATH)

    for path in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and ("mechanics" in raw or "masters" in raw):
                return raw
        except (PermissionError, OSError, json.JSONDecodeError, ValueError):
            continue
    return {}


def _iter_keyed_entries(raw_section: Any) -> list[tuple[str, dict[str, Any]]]:
    entries: list[tuple[str, dict[str, Any]]] = []
    if isinstance(raw_section, dict):
        for key, val in raw_section.items():
            if isinstance(val, dict):
                entry_id = str(val.get("id") or key).strip()
                if entry_id:
                    entries.append((entry_id, val))
    elif isinstance(raw_section, list):
        for val in raw_section:
            if isinstance(val, dict):
                entry_id = str(val.get("id") or "").strip()
                if entry_id:
                    entries.append((entry_id, val))
    return entries


def _parse_mechanic_entry(entry_id: str, doc: dict[str, Any]) -> PediaMechanicEntry:
    steps: list[PediaMechanicStep] = []
    for idx, st in enumerate(doc.get("steps") or (), start=1):
        if not isinstance(st, dict):
            continue
        steps.append(
            PediaMechanicStep(
                num=str(st.get("num") or idx),
                icon_id=str(st.get("icon_id") or "").strip(),
                title=_clean_i18n_dict(st.get("title")),
                desc=_clean_i18n_dict(st.get("desc")),
            )
        )

    items: list[PediaLootItem] = []
    for it in doc.get("items") or ():
        if not isinstance(it, dict):
            continue
        cat = str(it.get("category") or "currency").strip().lower()
        if cat not in PEDIA_LOOT_CATEGORIES:
            cat = "currency"
        items.append(
            PediaLootItem(
                id=str(it.get("id") or "").strip(),
                icon_id=str(it.get("icon_id") or "").strip(),
                category=cat,
                market_query=str(it.get("market_query") or "").strip(),
                name=_clean_i18n_dict(it.get("name")),
                badge=_clean_i18n_dict(it.get("badge")),
                source=_clean_i18n_dict(it.get("source")),
                effect=_clean_i18n_dict(it.get("effect")),
                tip=_clean_i18n_dict(it.get("tip")),
            )
        )

    return PediaMechanicEntry(
        id=entry_id,
        banner_icon_id=str(doc.get("banner_icon_id") or "").strip(),
        boss_icon_id=str(doc.get("boss_icon_id") or "").strip(),
        how_it_spawns=_clean_i18n_dict(doc.get("how_it_spawns")),
        boss_unlock=_clean_i18n_dict(doc.get("boss_unlock")),
        dna_synergy=_clean_i18n_dict(doc.get("dna_synergy")),
        steps=tuple(steps),
        items=tuple(items),
    )


def _parse_master_entry(master_id: str, doc: dict[str, Any]) -> PediaMasterEncounter:
    rewards: list[PediaMasterReward] = []
    for rw in doc.get("rewards") or ():
        if not isinstance(rw, dict):
            continue
        rewards.append(
            PediaMasterReward(
                id=str(rw.get("id") or "").strip(),
                icon_id=str(rw.get("icon_id") or "").strip(),
                market_query=str(rw.get("market_query") or "").strip(),
                name=_clean_i18n_dict(rw.get("name")),
                badge=_clean_i18n_dict(rw.get("badge")),
                desc=_clean_i18n_dict(rw.get("desc")),
            )
        )

    return PediaMasterEncounter(
        id=master_id,
        first_meeting=_clean_i18n_dict(doc.get("first_meeting")),
        where_found=_clean_i18n_dict(doc.get("where_found")),
        map_activation=_clean_i18n_dict(doc.get("map_activation")),
        exclusive_mechanic=_clean_i18n_dict(doc.get("exclusive_mechanic")),
        rewards=tuple(rewards),
    )


@lru_cache(maxsize=1)
def load_endgame_pedia() -> EndgamePediaData:
    """Oyun sonu mekanik ansiklopedisi, ganimet tabloları ve Usta karşılaşma verilerini yükler."""
    raw = _load_raw_pedia_data()

    mechanics: dict[str, PediaMechanicEntry] = {}
    for entry_id, doc in _iter_keyed_entries(raw.get("mechanics")):
        mechanics[entry_id] = _parse_mechanic_entry(entry_id, doc)

    masters: dict[str, PediaMasterEncounter] = {}
    for master_id, doc in _iter_keyed_entries(raw.get("masters")):
        masters[master_id] = _parse_master_entry(master_id, doc)

    return EndgamePediaData(
        mechanics=mechanics,
        masters=masters,
    )


def clear_endgame_pedia_cache() -> None:
    """Önbelleğe alınmış ``EndgamePediaData`` nesnesini temizler (hot-data reload için)."""
    load_endgame_pedia.cache_clear()
