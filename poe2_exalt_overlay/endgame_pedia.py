"""PoE 2 1.0 Oyun Sonu (Endgame) mekanik ansiklopedisi, özel eşya tabloları ve Usta karşılaşma yükleyicisi.

Saf Python modülü — Qt (PySide6 / shiboken6) bağımlılığı yoktur.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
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

SHARED_BOSS_IMAGE_IDS: frozenset[str] = frozenset({
    "boss_arbiter_of_ash",
    "boss_citadel_guardians",
    "boss_abyss_lich",
    "boss_tasgul",
    "boss_vandroth",
    "boss_xesht",
    "boss_kosis_omniphobia",
    "boss_olroth",
    "boss_king_in_the_mists",
    "boss_atziri",
    "boss_conquerors_castle",
})

SHARED_ATLAS_MAP_IMAGE_IDS: frozenset[str] = frozenset({
    "atlas_map_core",
    "atlas_map_abyss",
    "atlas_map_breach",
    "atlas_map_delirium",
    "atlas_map_expedition",
    "atlas_map_ritual",
    "atlas_map_temple",
    "atlas_map_conquerors",
})

_BOSS_IMAGE_ID_ALIASES: dict[str, str] = {
    "boss_kulemak": "boss_abyss_lich",
}

_BUNDLED_PEDIA_PATH = Path(__file__).resolve().parent / "data" / "endgame_mechanics_pedia.json"


def resolve_boss_image_path(image_id: str) -> Path | None:
    """``assets/endgame_bosses/<image_id>.png`` yolunu PyInstaller ``_MEIPASS`` ve paket kaynağından çözer."""
    slug = str(image_id or "").strip()
    if not slug:
        return None
    if slug.endswith(".png"):
        slug = slug[:-4]
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None
    slug = _BOSS_IMAGE_ID_ALIASES.get(slug, slug)

    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "endgame_bosses" / f"{slug}.png")
        candidates.append(Path(meipass) / "assets" / "endgame_bosses" / f"{slug}.png")
    pkg_root = Path(__file__).resolve().parent
    candidates.append(pkg_root / "assets" / "endgame_bosses" / f"{slug}.png")

    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def resolve_atlas_map_image_path(image_id: str) -> Path | None:
    """``assets/endgame_atlas_maps/<image_id>.png`` yolunu PyInstaller ``_MEIPASS`` ve paket kaynağından çözer."""
    slug = str(image_id or "").strip()
    if not slug:
        return None
    if slug.endswith(".png"):
        slug = slug[:-4]
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None

    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "endgame_atlas_maps" / f"{slug}.png")
        candidates.append(Path(meipass) / "assets" / "endgame_atlas_maps" / f"{slug}.png")
    pkg_root = Path(__file__).resolve().parent
    candidates.append(pkg_root / "assets" / "endgame_atlas_maps" / f"{slug}.png")

    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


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
    if isinstance(raw, list):
        joined = " · ".join(str(x).strip() for x in raw if x is not None and str(x).strip())
        if joined:
            return {"tr": joined, "en": joined, "zh": joined}
        return {}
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
class PediaMechanicDeepDive:
    title: dict[str, str]
    body: dict[str, str]
    tag: dict[str, str]


@dataclass(frozen=True)
class PediaAtlasAccessNode:
    step: int
    node_type: str
    color: str
    icon_id: str
    map_symbol: str
    label: dict[str, str]
    sublabel: dict[str, str]
    visual_clue: dict[str, str]
    action: dict[str, str]


@dataclass(frozen=True)
class PediaBossAbility:
    name: dict[str, str]
    phase: dict[str, str]
    danger: str  # "oneshot" | "high" | "hazard"
    telegraph: dict[str, str]
    counterplay: dict[str, str]


@dataclass(frozen=True)
class PediaBossDrop:
    icon_id: str
    name: dict[str, str]
    market_query: str


@dataclass(frozen=True)
class PediaBossEntry:
    id: str
    image_id: str
    name: dict[str, str]
    epithet: dict[str, str]
    arena: dict[str, str]
    entry_key_icon_id: str
    entry_requirement: dict[str, str]
    difficulty_tiers: dict[str, str]
    damage_types: tuple[str, ...]
    defenses_tip: dict[str, str]
    lore: dict[str, str]
    arena_layout_note: dict[str, str]
    abilities: tuple[PediaBossAbility, ...]
    signature_drops: tuple[PediaBossDrop, ...]
    video_url: str = ""


@dataclass(frozen=True)
class PediaMasterBenefit:
    category: str
    badge: dict[str, str]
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
    lore_quote: dict[str, str] = field(default_factory=dict)
    lore_story: dict[str, str] = field(default_factory=dict)
    mechanic_deep_dive: tuple[PediaMechanicDeepDive, ...] = ()
    atlas_access_nodes: tuple[PediaAtlasAccessNode, ...] = ()
    bosses: tuple[PediaBossEntry, ...] = ()
    atlas_map_image_id: str = ""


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
    lore_quote: dict[str, str] = field(default_factory=dict)
    lore_story: dict[str, str] = field(default_factory=dict)
    atlas_location_nodes: tuple[PediaAtlasAccessNode, ...] = ()
    player_benefits: tuple[PediaMasterBenefit, ...] = ()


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


def _parse_atlas_nodes(raw_nodes: Any) -> tuple[PediaAtlasAccessNode, ...]:
    nodes: list[PediaAtlasAccessNode] = []
    for idx, nd in enumerate(raw_nodes or (), start=1):
        if not isinstance(nd, dict):
            continue
        raw_step = nd.get("step", idx)
        try:
            step_num = int(raw_step)
        except (TypeError, ValueError):
            step_num = idx
        nodes.append(
            PediaAtlasAccessNode(
                step=step_num,
                node_type=str(nd.get("node_type") or "biome").strip().lower(),
                color=str(nd.get("color") or "#F3CA63").strip(),
                icon_id=str(nd.get("icon_id") or "").strip(),
                map_symbol=str(nd.get("map_symbol") or "").strip(),
                label=_clean_i18n_dict(nd.get("label")),
                sublabel=_clean_i18n_dict(nd.get("sublabel")),
                visual_clue=_clean_i18n_dict(nd.get("visual_clue")),
                action=_clean_i18n_dict(nd.get("action")),
            )
        )
    return tuple(nodes)


def _parse_boss_entry(raw_boss: dict[str, Any]) -> PediaBossEntry:
    raw_img = str(raw_boss.get("image_id") or "").strip()
    norm_img = _BOSS_IMAGE_ID_ALIASES.get(raw_img, raw_img)

    damage_types: list[str] = []
    for dt in raw_boss.get("damage_types") or ():
        dt_str = str(dt or "").strip().lower()
        if dt_str:
            damage_types.append(dt_str)

    abilities: list[PediaBossAbility] = []
    for ab in raw_boss.get("abilities") or ():
        if not isinstance(ab, dict):
            continue
        danger = str(ab.get("danger") or "high").strip().lower()
        if danger not in ("oneshot", "high", "hazard"):
            danger = "high"
        abilities.append(
            PediaBossAbility(
                name=_clean_i18n_dict(ab.get("name")),
                phase=_clean_i18n_dict(ab.get("phase")),
                danger=danger,
                telegraph=_clean_i18n_dict(ab.get("telegraph")),
                counterplay=_clean_i18n_dict(ab.get("counterplay")),
            )
        )

    signature_drops: list[PediaBossDrop] = []
    for sd in raw_boss.get("signature_drops") or ():
        if not isinstance(sd, dict):
            continue
        signature_drops.append(
            PediaBossDrop(
                icon_id=str(sd.get("icon_id") or "").strip(),
                name=_clean_i18n_dict(sd.get("name")),
                market_query=str(sd.get("market_query") or "").strip(),
            )
        )

    return PediaBossEntry(
        id=str(raw_boss.get("id") or "").strip(),
        image_id=norm_img,
        name=_clean_i18n_dict(raw_boss.get("name")),
        epithet=_clean_i18n_dict(raw_boss.get("epithet")),
        arena=_clean_i18n_dict(raw_boss.get("arena")),
        entry_key_icon_id=str(raw_boss.get("entry_key_icon_id") or "").strip(),
        entry_requirement=_clean_i18n_dict(raw_boss.get("entry_requirement")),
        difficulty_tiers=_clean_i18n_dict(raw_boss.get("difficulty_tiers")),
        damage_types=tuple(damage_types),
        defenses_tip=_clean_i18n_dict(raw_boss.get("defenses_tip")),
        lore=_clean_i18n_dict(raw_boss.get("lore")),
        arena_layout_note=_clean_i18n_dict(raw_boss.get("arena_layout_note")),
        abilities=tuple(abilities),
        signature_drops=tuple(signature_drops),
        video_url=str(raw_boss.get("video_url") or "").strip(),
    )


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

    deep_dives: list[PediaMechanicDeepDive] = []
    for dd in doc.get("mechanic_deep_dive") or ():
        if not isinstance(dd, dict):
            continue
        deep_dives.append(
            PediaMechanicDeepDive(
                title=_clean_i18n_dict(dd.get("title")),
                body=_clean_i18n_dict(dd.get("body")),
                tag=_clean_i18n_dict(dd.get("tag")),
            )
        )

    bosses: list[PediaBossEntry] = []
    for b in doc.get("bosses") or ():
        if not isinstance(b, dict):
            continue
        bosses.append(_parse_boss_entry(b))

    return PediaMechanicEntry(
        id=entry_id,
        banner_icon_id=str(doc.get("banner_icon_id") or "").strip(),
        boss_icon_id=str(doc.get("boss_icon_id") or "").strip(),
        how_it_spawns=_clean_i18n_dict(doc.get("how_it_spawns")),
        boss_unlock=_clean_i18n_dict(doc.get("boss_unlock")),
        dna_synergy=_clean_i18n_dict(doc.get("dna_synergy")),
        steps=tuple(steps),
        items=tuple(items),
        lore_quote=_clean_i18n_dict(doc.get("lore_quote")),
        lore_story=_clean_i18n_dict(doc.get("lore_story")),
        mechanic_deep_dive=tuple(deep_dives),
        atlas_access_nodes=_parse_atlas_nodes(doc.get("atlas_access_nodes")),
        bosses=tuple(bosses),
        atlas_map_image_id=str(doc.get("atlas_map_image_id") or "").strip(),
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

    benefits: list[PediaMasterBenefit] = []
    for bf in doc.get("player_benefits") or ():
        if not isinstance(bf, dict):
            continue
        benefits.append(
            PediaMasterBenefit(
                category=str(bf.get("category") or "progression").strip().lower(),
                badge=_clean_i18n_dict(bf.get("badge")),
                title=_clean_i18n_dict(bf.get("title")),
                desc=_clean_i18n_dict(bf.get("desc")),
            )
        )

    return PediaMasterEncounter(
        id=master_id,
        first_meeting=_clean_i18n_dict(doc.get("first_meeting")),
        where_found=_clean_i18n_dict(doc.get("where_found")),
        map_activation=_clean_i18n_dict(doc.get("map_activation")),
        exclusive_mechanic=_clean_i18n_dict(doc.get("exclusive_mechanic")),
        rewards=tuple(rewards),
        lore_quote=_clean_i18n_dict(doc.get("lore_quote")),
        lore_story=_clean_i18n_dict(doc.get("lore_story")),
        atlas_location_nodes=_parse_atlas_nodes(doc.get("atlas_location_nodes")),
        player_benefits=tuple(benefits),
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
