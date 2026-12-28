"""PoE 2 1.0 Oyun Sonu (Endgame), Atlas Ağaçları, Abyss Fraksiyon ve Usta öneri motoru.

Saf Python modülü — Qt bağımlılığı yoktur.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from .build_profile import BUILD_PRESETS, BuildProfile
from .config import get_config_dir
from .data_updater import resolve_data_file
from .i18n import get_language

ENDGAME_GOALS: tuple[str, ...] = (
    "build_auto",
    "currency_fast",
    "boss_rush",
    "craft_desecrate",
    "xp_safe",
)

_BUNDLED_ENDGAME_PATH = Path(__file__).resolve().parent / "data" / "endgame_guide.json"
_BUNDLED_ATLAS_GUIDES_PATH = Path(__file__).resolve().parent / "data" / "atlas_tree_guides.json"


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


def loc_list(value: Any, lang: str | None = None) -> list[str]:
    """Çok dilli listeleri aktif dile göre çözer."""
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if not isinstance(value, dict):
        return []
    target = (lang or get_language() or "tr").strip().lower().replace("_", "-")
    chain = (target, "zh", "en", "tr") if target == "zh-tw" else (target, "en", "tr", "zh")
    for key in chain:
        items = value.get(key)
        if isinstance(items, list) and items:
            return [str(x) for x in items if str(x).strip()]
    return []


@dataclass(frozen=True)
class AtlasStageNode:
    name: str
    desc: dict[str, str]


@dataclass(frozen=True)
class AtlasStage:
    range_label: str
    title: dict[str, str]
    nodes: tuple[AtlasStageNode, ...]


@dataclass(frozen=True)
class AtlasTreeGuide:
    id: str
    order: int
    accent: str
    cap: str
    market_query: str
    regex_chips: tuple[str, ...]
    tags: tuple[str, ...]
    name: dict[str, str]
    short_name: dict[str, str]
    hub: dict[str, str]
    boss: dict[str, str]
    summary: dict[str, str]
    how_to_earn: dict[str, str]
    rules_note: dict[str, str]
    stages: tuple[AtlasStage, ...]
    traps: dict[str, list[str]]
    start_label: str = ""


@dataclass(frozen=True)
class AbyssFactionGuide:
    id: str
    slot_num: int
    accent: str
    market_query: str
    dna_tags: tuple[str, ...]
    name: dict[str, str]
    title_short: dict[str, str]
    role_badge: dict[str, str]
    monsters: dict[str, str]
    lichborn: dict[str, str]
    chest: dict[str, str]
    omen: dict[str, str]
    mod_pool: dict[str, str]
    verdict: dict[str, str]


@dataclass(frozen=True)
class MasterGlyph:
    row: int
    col: int
    id: str
    recommended: bool
    name: str
    effect: dict[str, str]
    tip: dict[str, str]
    name_i18n: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MasterLoadout:
    title: dict[str, str]
    glyphs: tuple[str, ...]
    glyph_ids: tuple[str, ...] = ()
    id: str = ""
    summary: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MasterUnlockStep:
    pt: str
    text: dict[str, str]


@dataclass(frozen=True)
class AtlasMasterGuide:
    id: str
    accent: str
    name: dict[str, str]
    role: dict[str, str]
    shop_note: dict[str, str]
    priority_badge: dict[str, str]
    unlock_steps: tuple[MasterUnlockStep, ...]
    loadouts: tuple[MasterLoadout, ...]
    glyphs: tuple[MasterGlyph, ...]


@dataclass(frozen=True)
class EndgameNpcGuide:
    id: str
    category: str
    jump: str
    name: str
    role: dict[str, str]
    location: dict[str, str]
    bullets: dict[str, list[str]]


@dataclass(frozen=True)
class WaystoneRow:
    mods: str
    base_revives: str
    doryani_revives: str
    tablet_slots: str


@dataclass(frozen=True)
class PinnacleBossEntry:
    name: str
    hub: str
    key: str
    pts: str


@dataclass(frozen=True)
class QuickRuleCard:
    id: str
    title: dict[str, str]
    bullets: dict[str, list[str]]


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    group: str
    text: dict[str, str]


@dataclass(frozen=True)
class WellOfSoulsStep:
    num: str
    title: dict[str, str]
    desc: dict[str, str]


@dataclass(frozen=True)
class TempleRoomGuide:
    name: str
    tier: dict[str, str]
    accent: str
    desc: dict[str, str]


@dataclass(frozen=True)
class TempleGuide:
    title: dict[str, str]
    cost_badge: dict[str, str]
    bullets: dict[str, list[str]]
    hotfix_note: dict[str, str]
    unlock_steps: tuple[WellOfSoulsStep, ...] = ()
    rooms: tuple[TempleRoomGuide, ...] = ()
    key_notables: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConquerorFactionGuide:
    id: str
    name: str
    accent: str
    stronghold: dict[str, str]
    style_badge: dict[str, str]
    scaling: dict[str, str]
    signature_troops: dict[str, str]
    counter_tip: dict[str, str]


@dataclass(frozen=True)
class ConquerorsGuide:
    title: dict[str, str] = field(default_factory=dict)
    subtitle: dict[str, str] = field(default_factory=dict)
    api_note: dict[str, str] = field(default_factory=dict)
    factions: tuple[ConquerorFactionGuide, ...] = ()
    loop_steps: tuple[WellOfSoulsStep, ...] = ()
    tips: dict[str, list[str]] = field(default_factory=dict)
    market_queries: tuple[str, ...] = ()


@dataclass(frozen=True)
class EndgameGuideData:
    schema_version: int
    game_version: str
    atlas_trees: tuple[AtlasTreeGuide, ...]
    abyss_factions: tuple[AbyssFactionGuide, ...]
    well_of_souls_steps: tuple[WellOfSoulsStep, ...]
    temple_guide: TempleGuide
    atlas_masters: tuple[AtlasMasterGuide, ...]
    endgame_npcs: tuple[EndgameNpcGuide, ...]
    waystone_table: tuple[WaystoneRow, ...]
    pinnacle_bosses: tuple[PinnacleBossEntry, ...]
    fail_on_death_maps: tuple[str, ...]
    quick_rules: tuple[QuickRuleCard, ...]
    checklist_items: tuple[ChecklistItem, ...]
    conquerors_guide: ConquerorsGuide = field(default_factory=ConquerorsGuide)


@dataclass(frozen=True)
class EndgameRecommendation:
    goal: str
    dna_tags: tuple[str, ...]
    has_build_dna: bool
    recommended_trees: tuple[str, ...]
    tree_reasons: dict[str, dict[str, str]]
    mapping_abyss_faction: str
    crafting_abyss_faction: str
    abyss_reason: dict[str, str]
    recommended_master: str
    master_reason: dict[str, str]
    readiness_checks: tuple[dict[str, Any], ...] = field(default_factory=tuple)


def _load_raw_endgame_data() -> dict[str, Any]:
    candidates: list[Path] = []
    try:
        resolved = resolve_data_file("endgame_guide.json")
        if resolved is not None:
            candidates.append(resolved)
    except (OSError, PermissionError):
        pass
    if _BUNDLED_ENDGAME_PATH not in candidates:
        candidates.append(_BUNDLED_ENDGAME_PATH)
    for path in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except (OSError, PermissionError, json.JSONDecodeError, ValueError):
            continue
    return {}


@lru_cache(maxsize=1)
def load_endgame_guide() -> EndgameGuideData:
    raw = _load_raw_endgame_data()

    trees: list[AtlasTreeGuide] = []
    for item in raw.get("atlas_trees") or []:
        if not isinstance(item, dict):
            continue
        stages: list[AtlasStage] = []
        for st in item.get("stages") or []:
            if not isinstance(st, dict):
                continue
            nodes = tuple(
                AtlasStageNode(
                    name=str(nd.get("name") or ""),
                    desc=dict(nd.get("desc") or {}),
                )
                for nd in (st.get("nodes") or [])
                if isinstance(nd, dict)
            )
            stages.append(
                AtlasStage(
                    range_label=str(st.get("range") or ""),
                    title=dict(st.get("title") or {}),
                    nodes=nodes,
                )
            )
        trees.append(
            AtlasTreeGuide(
                id=str(item.get("id") or ""),
                order=int(item.get("order") or 0),
                accent=str(item.get("accent") or "#F3CA63"),
                cap=str(item.get("cap") or ""),
                market_query=str(item.get("market_query") or ""),
                regex_chips=tuple(str(c) for c in (item.get("regex_chips") or [])),
                tags=tuple(str(t) for t in (item.get("tags") or [])),
                name=dict(item.get("name") or {}),
                short_name=dict(item.get("short_name") or {}),
                hub=dict(item.get("hub") or {}),
                boss=dict(item.get("boss") or {}),
                summary=dict(item.get("summary") or {}),
                how_to_earn=dict(item.get("how_to_earn") or {}),
                rules_note=dict(item.get("rules_note") or {}),
                stages=tuple(stages),
                traps=dict(item.get("traps") or {}),
                start_label=str(item.get("start_label") or ""),
            )
        )
    trees.sort(key=lambda t: t.order)

    factions = tuple(
        AbyssFactionGuide(
            id=str(f.get("id") or ""),
            slot_num=int(f.get("slot_num") or 0),
            accent=str(f.get("accent") or "#5CE09A"),
            market_query=str(f.get("market_query") or ""),
            dna_tags=tuple(str(t) for t in (f.get("dna_tags") or [])),
            name=dict(f.get("name") or {}),
            title_short=dict(f.get("title_short") or {}),
            role_badge=dict(f.get("role_badge") or {}),
            monsters=dict(f.get("monsters") or {}),
            lichborn=dict(f.get("lichborn") or {}),
            chest=dict(f.get("chest") or {}),
            omen=dict(f.get("omen") or {}),
            mod_pool=dict(f.get("mod_pool") or {}),
            verdict=dict(f.get("verdict") or {}),
        )
        for f in (raw.get("abyss_factions") or [])
        if isinstance(f, dict)
    )

    well_steps = tuple(
        WellOfSoulsStep(
            num=str(s.get("num") or ""),
            title=dict(s.get("title") or {}),
            desc=dict(s.get("desc") or {}),
        )
        for s in (raw.get("well_of_souls_steps") or [])
        if isinstance(s, dict)
    )

    raw_temple = raw.get("temple_guide") or {}
    temple_steps = tuple(
        WellOfSoulsStep(
            num=str(s.get("num") or ""),
            title=dict(s.get("title") or {}),
            desc=dict(s.get("desc") or {}),
        )
        for s in (raw_temple.get("unlock_steps") or [])
        if isinstance(s, dict)
    )
    temple_rooms = tuple(
        TempleRoomGuide(
            name=str(rm.get("name") or ""),
            tier=dict(rm.get("tier") or {}),
            accent=str(rm.get("accent") or "#E8A84C"),
            desc=dict(rm.get("desc") or {}),
        )
        for rm in (raw_temple.get("rooms") or [])
        if isinstance(rm, dict)
    )
    temple_notables = tuple(str(x) for x in (raw_temple.get("key_notables") or []) if str(x).strip())
    temple = TempleGuide(
        title=dict(raw_temple.get("title") or {}),
        cost_badge=dict(raw_temple.get("cost_badge") or {}),
        bullets=dict(raw_temple.get("bullets") or {}),
        hotfix_note=dict(raw_temple.get("hotfix_note") or {}),
        unlock_steps=temple_steps,
        rooms=temple_rooms,
        key_notables=temple_notables,
    )

    raw_conq = raw.get("conquerors_guide") or {}
    conq_factions = tuple(
        ConquerorFactionGuide(
            id=str(cf.get("id") or ""),
            name=str(cf.get("name") or ""),
            accent=str(cf.get("accent") or "#E8B84B"),
            stronghold=dict(cf.get("stronghold") or {}),
            style_badge=dict(cf.get("style_badge") or {}),
            scaling=dict(cf.get("scaling") or {}),
            signature_troops=dict(cf.get("signature_troops") or {}),
            counter_tip=dict(cf.get("counter_tip") or {}),
        )
        for cf in (raw_conq.get("factions") or [])
        if isinstance(cf, dict)
    )
    conq_steps = tuple(
        WellOfSoulsStep(
            num=str(s.get("num") or ""),
            title=dict(s.get("title") or {}),
            desc=dict(s.get("desc") or {}),
        )
        for s in (raw_conq.get("loop_steps") or [])
        if isinstance(s, dict)
    )
    conquerors = ConquerorsGuide(
        title=dict(raw_conq.get("title") or {}),
        subtitle=dict(raw_conq.get("subtitle") or {}),
        api_note=dict(raw_conq.get("api_note") or {}),
        factions=conq_factions,
        loop_steps=conq_steps,
        tips=dict(raw_conq.get("tips") or {}),
        market_queries=tuple(str(q) for q in (raw_conq.get("market_queries") or []) if str(q).strip()),
    )

    masters: list[AtlasMasterGuide] = []
    for m in raw.get("atlas_masters") or []:
        if not isinstance(m, dict):
            continue
        unlock_steps = tuple(
            MasterUnlockStep(pt=str(st.get("pt") or ""), text=dict(st.get("text") or {}))
            for st in (m.get("unlock_steps") or [])
            if isinstance(st, dict)
        )
        loadouts = tuple(
            MasterLoadout(
                title=dict(lo.get("title") or {}),
                glyphs=tuple(str(g) for g in (lo.get("glyphs") or [])),
                glyph_ids=tuple(str(x) for x in (lo.get("glyph_ids") or [])),
                id=str(lo.get("id") or ""),
                summary=dict(lo.get("summary") or {}),
            )
            for lo in (m.get("loadouts") or [])
            if isinstance(lo, dict)
        )
        glyphs = tuple(
            MasterGlyph(
                row=int(g.get("row") or 1),
                col=int(g.get("col") or 1),
                id=str(g.get("id") or ""),
                recommended=bool(g.get("recommended", False)),
                name=str(g.get("name") or ""),
                effect=dict(g.get("effect") or {}),
                tip=dict(g.get("tip") or {}),
                name_i18n=dict(g.get("name_i18n") or {}),
            )
            for g in (m.get("glyphs") or [])
            if isinstance(g, dict)
        )
        masters.append(
            AtlasMasterGuide(
                id=str(m.get("id") or ""),
                accent=str(m.get("accent") or "#F3CA63"),
                name=dict(m.get("name") or {}),
                role=dict(m.get("role") or {}),
                shop_note=dict(m.get("shop_note") or {}),
                priority_badge=dict(m.get("priority_badge") or {}),
                unlock_steps=unlock_steps,
                loadouts=loadouts,
                glyphs=glyphs,
            )
        )

    npcs = tuple(
        EndgameNpcGuide(
            id=str(n.get("id") or ""),
            category=str(n.get("category") or "league"),
            jump=str(n.get("jump") or ""),
            name=str(n.get("name") or ""),
            role=dict(n.get("role") or {}),
            location=dict(n.get("location") or {}),
            bullets=dict(n.get("bullets") or {}),
        )
        for n in (raw.get("endgame_npcs") or [])
        if isinstance(n, dict)
    )

    ws_rows = tuple(
        WaystoneRow(
            mods=str(r.get("mods") or ""),
            base_revives=str(r.get("base_revives") or ""),
            doryani_revives=str(r.get("doryani_revives") or ""),
            tablet_slots=str(r.get("tablet_slots") or ""),
        )
        for r in (raw.get("waystone_table") or [])
        if isinstance(r, dict)
    )

    bosses = tuple(
        PinnacleBossEntry(
            name=str(b.get("name") or ""),
            hub=str(b.get("hub") or ""),
            key=str(b.get("key") or ""),
            pts=str(b.get("pts") or ""),
        )
        for b in (raw.get("pinnacle_bosses") or [])
        if isinstance(b, dict)
    )

    fail_maps = tuple(str(x) for x in (raw.get("fail_on_death_maps") or []))

    quick_rules = tuple(
        QuickRuleCard(
            id=str(q.get("id") or ""),
            title=dict(q.get("title") or {}),
            bullets=dict(q.get("bullets") or {}),
        )
        for q in (raw.get("quick_rules") or [])
        if isinstance(q, dict)
    )

    checklist = tuple(
        ChecklistItem(
            id=str(c.get("id") or ""),
            group=str(c.get("group") or "basics"),
            text=dict(c.get("text") or {}),
        )
        for c in (raw.get("checklist_items") or [])
        if isinstance(c, dict)
    )

    return EndgameGuideData(
        schema_version=int(raw.get("schema_version") or 1),
        game_version=str(raw.get("game_version") or "PoE 2 1.0.1"),
        atlas_trees=tuple(trees),
        abyss_factions=factions,
        well_of_souls_steps=well_steps,
        temple_guide=temple,
        atlas_masters=tuple(masters),
        endgame_npcs=npcs,
        waystone_table=ws_rows,
        pinnacle_bosses=bosses,
        fail_on_death_maps=fail_maps,
        quick_rules=quick_rules,
        checklist_items=checklist,
        conquerors_guide=conquerors,
    )


def clear_endgame_cache() -> None:
    from .endgame_pedia import clear_endgame_pedia_cache

    load_endgame_guide.cache_clear()
    load_atlas_tree_guides.cache_clear()
    clear_endgame_pedia_cache()


def _resolve_dna_tags(profile: BuildProfile | None) -> tuple[tuple[str, ...], bool]:
    if profile is None:
        return (), False
    dmg = [t.strip().lower() for t in (profile.damage_types or []) if t.strip()]
    styles = [t.strip().lower() for t in (profile.playstyle_tags or []) if t.strip() and t != "shaman_bonded"]
    defs = [t.strip().lower() for t in (profile.defence_layers or []) if t.strip()]
    has_real = bool(dmg or styles or defs)
    if not has_real and profile.preset_key in BUILD_PRESETS:
        preset = BUILD_PRESETS[profile.preset_key]
        dmg = [t.strip().lower() for t in preset.damage_types]
        styles = [t.strip().lower() for t in preset.playstyle_tags if t != "shaman_bonded"]
        defs = [t.strip().lower() for t in preset.defence_layers]
        has_real = bool(dmg or styles or defs)
    merged: list[str] = []
    for tok in (*dmg, *styles, *defs):
        if tok not in merged:
            merged.append(tok)
    return tuple(merged), has_real


def _build_readiness_checks(profile: BuildProfile | None) -> tuple[dict[str, Any], ...]:
    if profile is None:
        return ()
    checks: list[dict[str, Any]] = []
    deficits = profile.res_deficits()
    ele_missing = {k: v for k, v in deficits.items() if k in ("fire", "cold", "lightning")}
    if ele_missing:
        detail = ", ".join(f"{k.title()} -{v}%" for k, v in ele_missing.items())
        checks.append({
            "id": "ele_res",
            "status": "fail",
            "label": {
                "tr": f"Elemental Dirençler (-%60 ceza): Eksik ({detail})",
                "en": f"Elemental Resists (-60% penalty): Missing ({detail})",
                "zh": f"元素抗性（-60%惩罚）：缺口（{detail}）",
            },
        })
    else:
        checks.append({
            "id": "ele_res",
            "status": "ok",
            "label": {
                "tr": f"Elemental Dirençler: Hazır ({profile.fire_res}% / {profile.cold_res}% / {profile.lightning_res}%)",
                "en": f"Elemental Resists: Ready ({profile.fire_res}% / {profile.cold_res}% / {profile.lightning_res}%)",
                "zh": f"元素抗性：已达标（{profile.fire_res}% / {profile.cold_res}% / {profile.lightning_res}%）",
            },
        })

    if profile.chaos_res >= 40:
        checks.append({
            "id": "chaos_res",
            "status": "ok",
            "label": {
                "tr": f"Chaos Direnci: İyi ({profile.chaos_res}%)",
                "en": f"Chaos Resistance: Good ({profile.chaos_res}%)",
                "zh": f"混沌抗性：良好（{profile.chaos_res}%）",
            },
        })
    else:
        checks.append({
            "id": "chaos_res",
            "status": "warn",
            "label": {
                "tr": f"Chaos Direnci: {profile.chaos_res}% (T11+ için 40–75% hedefle)",
                "en": f"Chaos Resistance: {profile.chaos_res}% (aim for 40–75% in T11+)",
                "zh": f"混沌抗性：{profile.chaos_res}%（T11+ 建议40–75%）",
            },
        })

    s_def = profile.spirit_deficit()
    if s_def > 0:
        checks.append({
            "id": "spirit",
            "status": "fail",
            "label": {
                "tr": f"Spirit Yetersiz: -{s_def} (Toplam {profile.spirit_total} / Ayrılan {profile.spirit_reserved})",
                "en": f"Spirit Deficit: -{s_def} (Total {profile.spirit_total} / Reserved {profile.spirit_reserved})",
                "zh": f"精魂不足：-{s_def}（总计 {profile.spirit_total} / 保留 {profile.spirit_reserved}）",
            },
        })
    else:
        checks.append({
            "id": "spirit",
            "status": "ok",
            "label": {
                "tr": f"Spirit Dengesi: Uygun ({profile.spirit_reserved} / {profile.spirit_total})",
                "en": f"Spirit Balance: OK ({profile.spirit_reserved} / {profile.spirit_total})",
                "zh": f"精魂平衡：正常（{profile.spirit_reserved} / {profile.spirit_total}）",
            },
        })

    lv = int(profile.level or 1)
    if lv >= 90:
        lv_status, lv_tr, lv_en, lv_zh = (
            "ok",
            f"Seviye {lv}: Tüm Uncut Gem (Lv90) & T15–T16 hazır",
            f"Level {lv}: Ready for Lv90 Gems & T15–T16",
            f"等级 {lv}：已达90级宝石与 T15–T16",
        )
    elif lv >= 84:
        lv_status, lv_tr, lv_en, lv_zh = (
            "ok",
            f"Seviye {lv}: Lv84 eşya tabanları açık (hedef 90)",
            f"Level {lv}: Lv84 bases unlocked (next breakpoint: 90)",
            f"等级 {lv}：已解锁84级底材（下一节点90）",
        )
    elif lv >= 75:
        lv_status, lv_tr, lv_en, lv_zh = (
            "warn",
            f"Seviye {lv}: T11+ ve Architect hazır (sonraki eşik 84)",
            f"Level {lv}: Ready for T11+ & Architect (next breakpoint: 84)",
            f"等级 {lv}：可打 T11+ 与建筑师（下一节点84）",
        )
    else:
        lv_status, lv_tr, lv_en, lv_zh = (
            "warn",
            f"Seviye {lv}: T1–T10 tırmanışı (hedef 75 → T11 / Lv84)",
            f"Level {lv}: Climb T1–T10 (next breakpoints: 75 → 84)",
            f"等级 {lv}：T1–T10 冲层期（目标75→84）",
        )
    checks.append({
        "id": "level",
        "status": lv_status,
        "label": {"tr": lv_tr, "en": lv_en, "zh": lv_zh},
    })
    return tuple(checks)


def recommend_endgame_for_build(
    profile: BuildProfile | None,
    goal: str = "build_auto",
) -> EndgameRecommendation:
    """Aktif Build DNA ve seçilen hedefe göre Atlas ağacı, Abyss fraksiyonu ve Usta önerir."""
    eff_goal = goal if goal in ENDGAME_GOALS else "build_auto"
    tags, has_dna = _resolve_dna_tags(profile)
    tag_set = set(tags)

    # 1. Crafting / Well of Souls Abyss Faction (strict Build DNA match)
    amanamu_score = 0
    kurgal_score = 0
    ulaman_score = 0
    for tk in tag_set:
        if tk in ("fire", "ignite", "chaos", "minion", "armour", "spirit", "slam", "grenade", "companion", "curse"):
            amanamu_score += 2
        if tk in ("cold", "freeze", "es", "mana", "spell", "crit", "bow", "crossbow", "warcry", "channel", "dagger"):
            kurgal_score += 2
        if tk in ("lightning", "shock", "phys", "attack", "melee", "evasion", "deflection", "life", "dot", "bleed", "poison", "totem", "trap", "projectile", "crit_dmg"):
            ulaman_score += 2
    if "minion" in tag_set or "chaos" in tag_set:
        amanamu_score += 3
    if "es" in tag_set and "spell" in tag_set:
        kurgal_score += 3
    if "cold" in tag_set:
        kurgal_score += 2
    if "fire" in tag_set:
        amanamu_score += 2
    if "lightning" in tag_set or "bleed" in tag_set or "poison" in tag_set:
        ulaman_score += 3

    best_craft_pair = max(
        (("ulaman", ulaman_score), ("amanamu", amanamu_score), ("kurgal", kurgal_score)),
        key=lambda kv: kv[1],
    )
    crafting_faction = best_craft_pair[0] if best_craft_pair[1] > 0 else "ulaman"

    # 2. Mapping Balance of Power Faction
    if eff_goal == "currency_fast":
        mapping_faction = "amanamu"
    elif eff_goal == "xp_safe":
        mapping_faction = "ulaman"
    elif eff_goal == "craft_desecrate":
        mapping_faction = crafting_faction
    elif eff_goal == "boss_rush":
        mapping_faction = "ulaman"
    else:
        # build_auto: Amanamu if minion/chaos/fire high score, else Ulaman for smooth raw currency
        if crafting_faction == "amanamu" and amanamu_score >= 4:
            mapping_faction = "amanamu"
        else:
            mapping_faction = "ulaman"

    # 3. Recommended Atlas Trees (always keep Core + 2 top league trees)
    if eff_goal == "currency_fast":
        rec_trees = ("core", "abyss", "expedition")
        tree_reasons = {
            "core": {"tr": "Önce Waystone & Rare Tablet temelini kur.", "en": "Build Waystone & Rare Tablet sustain first.", "zh": "先搭好引路石与稀有碑基础。"},
            "abyss": {"tr": "Amanamu + Vile Treasures: Omens tavan kârı.", "en": "Amanamu + Vile Treasures: Omens top profit.", "zh": "Amanamu + 预兆收益天花板。"},
            "expedition": {"tr": "Düşük bütçeyle Grand Expedition sarı para sandıkları.", "en": "Low-budget Grand Expedition currency chests.", "zh": "低成本大型远征黄色通货箱。"},
        }
    elif eff_goal == "boss_rush":
        rec_trees = ("core", "abyss", "temple")
        tree_reasons = {
            "core": {"tr": "Arbiter & Citadel + Matriarch/Patriarch güçlendirmesi.", "en": "Arbiter, Citadel & Fortress boss scaling.", "zh": "仲裁者、堡垒与首领增益。"},
            "abyss": {"tr": "Abyssal Ire + Kulemak Invitation & Unique'ler.", "en": "Abyssal Ire + Kulemak & Unique drops.", "zh": "深渊首领与 Kulemak 掉落。"},
            "temple": {"tr": "Xipocado (Lv75+) → Atziri & Thesis ödülleri.", "en": "Xipocado (Lv75+) → Atziri & Thesis jackpots.", "zh": "建筑师→阿兹里与论文大奖。"},
        }
    elif eff_goal == "craft_desecrate":
        rec_trees = ("abyss", "ritual", "expedition")
        tree_reasons = {
            "abyss": {"tr": "Desecration kemikleri ve fraksiyon Omen'ları.", "en": "Desecration Bones & faction Omens.", "zh": "亵渎骨头与阵营预兆。"},
            "ritual": {"tr": "Sanctification / Whittling / Annulment Omen'ları.", "en": "Sanctification / Whittling / Annul Omens.", "zh": "圣化/削切/剥离预兆。"},
            "expedition": {"tr": "Farrow Runeforging için Verisium / Alloy.", "en": "Verisium/Alloys for Farrow Runeforging.", "zh": "真银/合金用于符文锻造。"},
        }
    elif eff_goal == "xp_safe":
        rec_trees = ("core", "expedition", "breach")
        tree_reasons = {
            "core": {"tr": "Shrine'lar ve güvenli Pack Size/Rarity seçimi.", "en": "Shrines & safe Pack Size/Rarity choices.", "zh": "神殿与安全的怪群/稀有度选项。"},
            "expedition": {"tr": "'Impact' (-%20 HP) + 'Nothing' çok güvenli sandık farmı.", "en": "'Impact' (-20% HP) + 'Nothing' safe chests.", "zh": "残骸开箱极其安全稳健。"},
            "breach": {"tr": "Reality Wound (+10 sn) ile yüksek yoğunluklu XP.", "en": "Reality Wound (+10s) for dense safe XP.", "zh": "延长10秒稳定刷高密度经验。"},
        }
    else:
        # build_auto
        if tag_set & {"projectile", "lightning", "attack"} and "minion" not in tag_set:
            rec_trees = ("core", "breach", "abyss")
            tree_reasons = {
                "core": {"tr": "Önce Waystone & Rare Tablet temelini tamamla.", "en": "Complete Waystone & Tablet foundation first.", "zh": "优先补齐引路石与碑基础。"},
                "breach": {"tr": "Hızlı alan temizleme (clear) için Unstable Breach + Hiveblood ideal!", "en": "Fast clear builds crush Unstable Breaches & Hiveblood!", "zh": "高清图流派最适合不稳定裂痕与蜂血！"},
                "abyss": {"tr": "Ulaman Currency sandığı + +1 All Skills Amulet craft'ı.", "en": "Ulaman Currency chests + +1 All Skills Amulet craft.", "zh": "Ulaman 通货箱与 +1 全技能项链。"},
            }
        elif tag_set & {"minion", "chaos", "fire", "ignite"}:
            rec_trees = ("core", "abyss", "ritual")
            tree_reasons = {
                "core": {"tr": "Önce Waystone & Rare Tablet temelini tamamla.", "en": "Complete Waystone & Tablet foundation first.", "zh": "优先补齐引路石与碑基础。"},
                "abyss": {"tr": "Amanamu havuzu (+1 Minion, Extra Chaos, Spirit, Fire Pen) Build DNA'na tam uyumlu!", "en": "Amanamu pool (+1 Minion, Extra Chaos, Spirit, Fire Pen) matches your DNA!", "zh": "Amanamu 词缀池（召唤/混沌/精魂/火穿）高度契合！"},
                "ritual": {"tr": "Tanky / steady build'lerle yüksek değerli Omen avı.", "en": "Great high-value Omen farming for steady builds.", "zh": "稳健流派极佳的高价预兆来源。"},
            }
        elif tag_set & {"cold", "es", "mana", "spell", "crit"}:
            rec_trees = ("core", "abyss", "delirium")
            tree_reasons = {
                "core": {"tr": "Önce Waystone & Rare Tablet temelini tamamla.", "en": "Complete Waystone & Tablet foundation first.", "zh": "优先补齐引路石与碑基础。"},
                "abyss": {"tr": "Kurgal craft havuzu (ES, Mana, Invocated, Cold Pen, Skill Quality) uyumlu.", "en": "Kurgal crafting pool (ES/Mana/Cold/Skill Quality) fits your DNA.", "zh": "Kurgal 制作池（ES/魔力/冰穿/品质）高度契合。"},
                "delirium": {"tr": "Güçlü spell/crit DPS ile Fog Bank & Emotion çarpanı.", "en": "Strong spell/crit DPS scales Fog Banks & Emotions.", "zh": "高法术/暴击DPS适合迷雾带与情感药剂。"},
            }
        else:
            rec_trees = ("core", "expedition", "abyss")
            tree_reasons = {
                "core": {"tr": "Önce 75 puanlık Ana Atlas temelini bitir.", "en": "Finish the 75-pt Core Atlas foundation first.", "zh": "优先完成75点核心异界基础。"},
                "expedition": {"tr": "Tablet gerektirmeyen en güvenli ve kârlı 1.0 başlangıç mekaniği.", "en": "Safest, zero-tablet raw currency starter in 1.0.", "zh": "1.0 最稳且无需先驱碑的开荒机制。"},
                "abyss": {"tr": "Ulaman ham Currency sandığı veya Amanamu Omen kârı.", "en": "Ulaman raw Currency chests or Amanamu Omen ceiling.", "zh": "Ulaman 裸通货箱或 Amanamu 预兆上限。"},
            }

    # 4. Atlas Master Recommendation
    if eff_goal == "boss_rush":
        rec_master = "hilda"
        master_reason = {
            "tr": "Hilda's Hunting: Mighty Prey (+%25 Powerful Boss) & Patient Battue (Rare → Boss) ile tier tırmanışı ve boss loot'u zirve yapar.",
            "en": "Hilda's Hunting: Mighty Prey & Patient Battue maximize tier climbing and boss spawns.",
            "zh": "希尔达：Mighty Prey 与 Patient Battue 大幅加速冲阶与首领掉落。",
        }
    elif eff_goal == "currency_fast":
        rec_master = "jado"
        master_reason = {
            "tr": "Jado's Spycraft: Strongbox + Keen Appraisal (+%50 Exceptional) ve 3× AYNI lig Tabletinde Partial Translations (+%0–40) en yüksek getiriyi sağlar.",
            "en": "Jado's Spycraft: Strongboxes, Keen Appraisal (+50% Exceptional), and Partial Translations (+0–40% for 3× identical Tablets).",
            "zh": "Jado：保险箱、卓越+50%以及3张同种碑时的 Partial Translations 收益最高。",
        }
    elif eff_goal in ("xp_safe", "craft_desecrate"):
        rec_master = "doryani"
        master_reason = {
            "tr": "Doryani's Science: Stitch the Flesh (+1 Revive, 6-mod Waystone'u 0→1 yapar!) ve Disengaged Safeties (otomatik Irradiated).",
            "en": "Doryani's Science: Stitch the Flesh (+1 Revive — 0→1 on 6-mod Waystones!) and Disengaged Safeties (auto-Irradiated).",
            "zh": "多里亚尼：缝合血肉（+1复活，6词缀0→1！）与自动辐照。",
        }
    else:
        rec_master = "doryani" if not has_dna else "hilda" if (profile and profile.level < 84) else "doryani"
        if rec_master == "hilda":
            master_reason = {
                "tr": "Lv84 altında Hilda's Hunting (Mighty Prey) Waystone tier tırmanışını hızlandırır. Zor haritalarda Doryani'ye (Stitch the Flesh) geç!",
                "en": "Below Lv84, Hilda's Mighty Prey accelerates Waystone climbing. Swap to Doryani (Stitch the Flesh) for rippy maps!",
                "zh": "84级前希尔达最利冲阶；高危图随时免费切多里亚尼拿+1复活！",
            }
        else:
            master_reason = {
                "tr": "Doryani's Science: Stitch the Flesh (+1 revive) ve otomatik Irradiated günlük farm için en güvenli seçenektir. 3× aynı Tablet kullanıyorsan Jado'ya geç.",
                "en": "Doryani's Stitch the Flesh (+1 revive) + auto-Irradiated is the safest daily driver. Swap to Jado for 3× same-type Tablets.",
                "zh": "多里亚尼的+1复活与自动辐照是日常最稳选择；3同种碑切 Jado。",
            }

    faction_labels = {
        "amanamu": "Amanamu",
        "kurgal": "Kurgal",
        "ulaman": "Ulaman",
    }
    map_name = faction_labels[mapping_faction]
    craft_name = faction_labels[crafting_faction]
    abyss_reason = {
        "tr": (
            f"Haritada (Balance of Power): {map_name} · Craft/Omen Havuzu: {craft_name}. "
            + (
                "Amanamu seçiliyse kara dumanlı Void rare'leri DUMANIN DIŞINDA öldür (Omen of Light!)."
                if mapping_faction == "amanamu"
                else "Ulaman dertsiz ham Currency sandıkları verir; Kurgal yalnızca Silah/Jawbone veya Cold/ES craft için."
            )
        ),
        "en": (
            f"In-map (Balance of Power): {map_name} · Craft/Omen Pool: {craft_name}. "
            + (
                "For Amanamu, pull Void rares OUTSIDE the black cloud before killing (Omen of Light!)."
                if mapping_faction == "amanamu"
                else "Ulaman drops effortless raw Currency chests; save Kurgal for Weapons/Jawbones or Cold/ES crafting."
            )
        ),
        "zh": (
            f"局内（力量平衡）：{map_name} · 制作/预兆池：{craft_name}。"
            + (
                "若选 Amanamu，务必把黑雾稀有怪拉出雾外击杀（光之预兆！）。"
                if mapping_faction == "amanamu"
                else "Ulaman 省心开裸通货箱；Kurgal 仅适合武器/颚骨或冰冷/护盾制作。"
            )
        ),
    }

    return EndgameRecommendation(
        goal=eff_goal,
        dna_tags=tags,
        has_build_dna=has_dna,
        recommended_trees=rec_trees,
        tree_reasons=tree_reasons,
        mapping_abyss_faction=mapping_faction,
        crafting_abyss_faction=crafting_faction,
        abyss_reason=abyss_reason,
        recommended_master=rec_master,
        master_reason=master_reason,
        readiness_checks=_build_readiness_checks(profile),
    )


def checklist_store_path(path: Path | None = None) -> Path:
    return path if path is not None else (get_config_dir() / "endgame_checklist.json")


def load_endgame_checklist(path: Path | None = None) -> set[str]:
    target = checklist_store_path(path)
    try:
        if not target.exists():
            return set()
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("checked"), list):
            return {str(x) for x in raw["checked"] if str(x).strip()}
        if isinstance(raw, list):
            return {str(x) for x in raw if str(x).strip()}
    except (OSError, PermissionError, json.JSONDecodeError, ValueError):
        return set()
    return set()


def save_endgame_checklist(checked_ids: set[str] | list[str], path: Path | None = None) -> None:
    target = checklist_store_path(path)
    payload = {"schema_version": 1, "checked": sorted({str(x) for x in checked_ids if str(x).strip()})}
    tmp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".endgame_chk_", suffix=".tmp", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
        os.replace(tmp_path, target)
    except (OSError, PermissionError):
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


MAX_MASTER_POINTS = 4


def master_allocations_store_path(checklist_path: Path | None = None) -> Path:
    if checklist_path is None:
        return get_config_dir() / "endgame_masters.json"
    chk = Path(checklist_path)
    return chk.with_name(f"{chk.stem}_masters.json")


def _resolve_master_glyph_id(master: AtlasMasterGuide, token: Any) -> str | None:
    key = str(token or "").strip()
    if not key:
        return None
    for g in master.glyphs:
        if g.id == key:
            return g.id
    low = key.lower()
    for g in master.glyphs:
        if g.name.strip().lower() == low:
            return g.id
    return None


def default_master_allocations(data: EndgameGuideData | None = None) -> dict[str, list[str]]:
    """Returns the default 4-point recommended loadout per Master for first-time uninitialized state."""
    guide = data if data is not None else load_endgame_guide()
    defaults: dict[str, list[str]] = {}
    for master in guide.atlas_masters:
        if not master.id:
            continue
        picked: list[str] = []
        if master.loadouts:
            first_lo = master.loadouts[0]
            raw_tokens = first_lo.glyph_ids or first_lo.glyphs
            for tok in raw_tokens:
                gid = _resolve_master_glyph_id(master, tok)
                if gid and gid not in picked:
                    picked.append(gid)
                if len(picked) >= MAX_MASTER_POINTS:
                    break
        if len(picked) < MAX_MASTER_POINTS:
            for g in master.glyphs:
                if g.recommended and g.id and g.id not in picked:
                    picked.append(g.id)
                if len(picked) >= MAX_MASTER_POINTS:
                    break
        defaults[master.id] = picked[:MAX_MASTER_POINTS]
    return defaults


def _sanitize_master_allocations(
    raw_active: Any,
    raw_allocations: Any,
    guide: EndgameGuideData,
) -> tuple[str, dict[str, list[str]]]:
    master_order = tuple(m.id for m in guide.atlas_masters if m.id)
    valid_by_master = {
        m.id: {g.id for g in m.glyphs if g.id}
        for m in guide.atlas_masters
        if m.id
    }
    default_active = "doryani" if "doryani" in valid_by_master else (master_order[0] if master_order else "doryani")
    active = str(raw_active or "").strip()
    if active not in valid_by_master:
        active = default_active

    cleaned: dict[str, list[str]] = {mid: [] for mid in master_order}
    if isinstance(raw_allocations, dict):
        for mid in master_order:
            items = raw_allocations.get(mid)
            if not isinstance(items, Iterable) or isinstance(items, (str, bytes)):
                continue
            valid_gids = valid_by_master[mid]
            out_list = cleaned[mid]
            for item in items:
                gid = str(item or "").strip()
                if gid in valid_gids and gid not in out_list:
                    out_list.append(gid)
                    if len(out_list) >= MAX_MASTER_POINTS:
                        break
    return active, cleaned


def load_master_allocations(
    checklist_path: Path | None = None,
    *,
    seed_defaults_if_missing: bool = True,
) -> tuple[str, dict[str, list[str]]]:
    """
    Loads (active_master_id, {master_id: [glyph_id, ...]}) validated against load_endgame_guide().
    - Filters out unknown master_ids or unknown glyph_ids.
    - Deduplicates while preserving order and caps each master at MAX_MASTER_POINTS (4).
    - If the store file does not exist yet:
      * Returns ("doryani", default_master_allocations()) when seed_defaults_if_missing=True.
      * Returns ("doryani", {m.id: [] for m in data.atlas_masters}) when seed_defaults_if_missing=False.
    - Once saved on disk (including an explicit empty [] Reset), returns the exact saved lists.
    """
    guide = load_endgame_guide()
    master_order = tuple(m.id for m in guide.atlas_masters if m.id)
    default_active = "doryani" if "doryani" in master_order else (master_order[0] if master_order else "doryani")
    target = master_allocations_store_path(checklist_path)
    try:
        if not target.exists():
            if seed_defaults_if_missing:
                return default_active, default_master_allocations(guide)
            return default_active, {mid: [] for mid in master_order}
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw_allocs = raw.get("allocations") if "allocations" in raw else raw
            return _sanitize_master_allocations(raw.get("active_master"), raw_allocs, guide)
    except (OSError, PermissionError, json.JSONDecodeError, ValueError):
        pass
    if seed_defaults_if_missing:
        return default_active, default_master_allocations(guide)
    return default_active, {mid: [] for mid in master_order}


def save_master_allocations(
    allocations: dict[str, Iterable[str]],
    *,
    active_master: str = "doryani",
    checklist_path: Path | None = None,
) -> None:
    """Atomic write via tempfile.mkstemp + os.replace (identical resilience pattern to save_endgame_checklist)."""
    guide = load_endgame_guide()
    clean_active, clean_allocs = _sanitize_master_allocations(active_master, allocations, guide)
    target = master_allocations_store_path(checklist_path)
    payload = {
        "schema_version": 1,
        "active_master": clean_active,
        "allocations": clean_allocs,
    }
    tmp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".endgame_masters_", suffix=".tmp", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
        os.replace(tmp_path, target)
    except (OSError, PermissionError):
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Per-Node Decision Guides, Choice Sub-Options & Connected Meta Presets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AtlasNodeChoiceGuide:
    index: int
    name: dict[str, str]
    stat: dict[str, str]
    effect: dict[str, str]
    when_to_pick: dict[str, str]


@dataclass(frozen=True)
class AtlasNodeDecisionGuide:
    node_id: int
    name: str
    kind: str  # "keystone" | "notable"
    tier: str  # "S" | "A" | "B" | "Trap"
    what_it_does: dict[str, str]
    decision_guide: dict[str, str]
    is_choice: bool = False
    choice_context: str = "atlas_choice"
    default_choice: int = 0
    goal_choices: dict[str, int] = field(default_factory=dict)
    options: tuple[AtlasNodeChoiceGuide, ...] = ()


@dataclass(frozen=True)
class AtlasTreePreset:
    id: str
    name: dict[str, str]
    summary: dict[str, str]
    goal_tags: tuple[str, ...]
    points: int
    cap: int
    allocated_node_ids: tuple[int, ...]
    selected_choices: dict[int, int]
    source_credit: str
    source_url: str
    secondary_url: str = ""


@dataclass(frozen=True)
class AtlasTreeDetailedGuide:
    tree_id: str
    cap: int
    signature_node_id: int
    nodes: dict[int, AtlasNodeDecisionGuide]
    presets: tuple[AtlasTreePreset, ...]


def _load_raw_atlas_tree_guides() -> dict[str, Any]:
    candidates: list[Path] = []
    try:
        resolved = resolve_data_file("atlas_tree_guides.json")
        if resolved is not None:
            candidates.append(resolved)
    except (OSError, PermissionError):
        pass
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        mp_cand = Path(meipass) / "poe2_exalt_overlay" / "data" / "atlas_tree_guides.json"
        if mp_cand.exists() and mp_cand not in candidates:
            candidates.append(mp_cand)
    if _BUNDLED_ATLAS_GUIDES_PATH not in candidates:
        candidates.append(_BUNDLED_ATLAS_GUIDES_PATH)
    for path in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("trees"), dict):
                return raw
        except (OSError, PermissionError, json.JSONDecodeError, ValueError):
            continue
    return {}


@lru_cache(maxsize=1)
def load_atlas_tree_guides() -> dict[str, AtlasTreeDetailedGuide]:
    raw = _load_raw_atlas_tree_guides()
    raw_trees = raw.get("trees") or {}
    out: dict[str, AtlasTreeDetailedGuide] = {}
    if not isinstance(raw_trees, dict):
        return out

    for tid, tdoc in raw_trees.items():
        if not isinstance(tdoc, dict):
            continue
        nodes_map: dict[int, AtlasNodeDecisionGuide] = {}
        for raw_nid, nd in (tdoc.get("nodes") or {}).items():
            if not isinstance(nd, dict):
                continue
            try:
                nid = int(nd.get("node_id") or raw_nid)
            except (TypeError, ValueError):
                continue
            opts = tuple(
                AtlasNodeChoiceGuide(
                    index=int(opt.get("index") or idx),
                    name=dict(opt.get("name") or {}),
                    stat=dict(opt.get("stat") or {}),
                    effect=dict(opt.get("effect") or {}),
                    when_to_pick=dict(opt.get("when_to_pick") or {}),
                )
                for idx, opt in enumerate(nd.get("options") or (), start=1)
                if isinstance(opt, dict)
            )
            g_choices: dict[str, int] = {}
            for gk, gv in (nd.get("goal_choices") or {}).items():
                try:
                    g_choices[str(gk)] = int(gv)
                except (TypeError, ValueError):
                    continue
            is_ch = bool(nd.get("is_choice", False))
            ctx = str(nd.get("choice_context") or ("atlas_choice" if is_ch else ""))
            nodes_map[nid] = AtlasNodeDecisionGuide(
                node_id=nid,
                name=str(nd.get("name") or ""),
                kind=str(nd.get("kind") or "notable"),
                tier=str(nd.get("tier") or "A"),
                what_it_does=dict(nd.get("what_it_does") or {}),
                decision_guide=dict(nd.get("decision_guide") or {}),
                is_choice=is_ch,
                choice_context=ctx,
                default_choice=int(nd.get("default_choice") or (1 if opts else 0)),
                goal_choices=g_choices,
                options=opts,
            )

        presets: list[AtlasTreePreset] = []
        for pr in tdoc.get("presets") or ():
            if not isinstance(pr, dict):
                continue
            alloc: list[int] = []
            for raw_id in pr.get("allocated_node_ids") or ():
                try:
                    alloc.append(int(raw_id))
                except (TypeError, ValueError):
                    continue
            sel_ch: dict[int, int] = {}
            for ck, cv in (pr.get("selected_choices") or {}).items():
                try:
                    sel_ch[int(ck)] = int(cv)
                except (TypeError, ValueError):
                    continue
            presets.append(
                AtlasTreePreset(
                    id=str(pr.get("id") or ""),
                    name=dict(pr.get("name") or {}),
                    summary=dict(pr.get("summary") or {}),
                    goal_tags=tuple(str(t) for t in (pr.get("goal_tags") or ())),
                    points=int(pr.get("points") or 0),
                    cap=int(pr.get("cap") or tdoc.get("cap") or 35),
                    allocated_node_ids=tuple(alloc),
                    selected_choices=sel_ch,
                    source_credit=str(pr.get("source_credit") or ""),
                    source_url=str(pr.get("source_url") or ""),
                    secondary_url=str(pr.get("secondary_url") or ""),
                )
            )

        out[str(tid)] = AtlasTreeDetailedGuide(
            tree_id=str(tid),
            cap=int(tdoc.get("cap") or 35),
            signature_node_id=int(tdoc.get("signature_node_id") or 0),
            nodes=nodes_map,
            presets=tuple(presets),
        )
    return out


def recommend_choice_option(
    tree_id: str,
    node_id: int,
    profile: BuildProfile | None = None,
    goal: str = "build_auto",
    preset: AtlasTreePreset | None = None,
) -> int:
    """Aktif preset, hedef (Goal) ve Build DNA'ya göre en uygun 1-tabanlı Choice seçeneğini döndürür."""
    guides = load_atlas_tree_guides()
    t_guide = guides.get(tree_id)
    nd_guide = t_guide.nodes.get(node_id) if t_guide else None
    max_opts = len(nd_guide.options) if nd_guide else 0

    if preset is not None and node_id in preset.selected_choices:
        val = int(preset.selected_choices[node_id])
        if max_opts == 0 or 1 <= val <= max_opts:
            return val

    if nd_guide is None or not nd_guide.options:
        return 1

    eff_goal = goal if goal in ENDGAME_GOALS else "build_auto"
    tags, has_dna = _resolve_dna_tags(profile)
    tag_set = set(tags)

    # Abyss Balance of Power (965): Build DNA & Goal faction engine ile birebir eşitle
    if tree_id == "abyss" and node_id == 965:
        rec = recommend_endgame_for_build(profile, eff_goal)
        fac_to_idx = {"amanamu": 1, "kurgal": 2, "ulaman": 3}
        return fac_to_idx.get(rec.mapping_abyss_faction, 1)

    # Core 1.0.1 Attribute-biased Choice Keystones (1242 Well-equipped Opponents, 8652 Craftsman's Creed):
    # Build DNA savunma/hasar katmanına uyarla (8652 xp_safe/boss_rush [4] hariç; 0.5 15634/41868 geri uyumlu)
    if (
        tree_id == "core"
        and node_id in (1242, 8652, 15634, 41868)
        and has_dna
        and not (node_id == 8652 and eff_goal in ("xp_safe", "boss_rush"))
    ):
        if tag_set & {"es", "mana", "spell", "minion"}:
            return 3  # Intelligence
        if tag_set & {"evasion", "deflection", "bow", "crossbow", "projectile"}:
            return 2  # Dexterity
        if tag_set & {"armour", "slam", "warcry"}:
            return 1  # Strength

    # Karakter seviyesi < 80 iken yüksek riskli Monster Effectiveness seçeneklerinden koru ve erken soketleme öner
    if profile is not None and int(profile.level or 1) < 80:
        if (tree_id, node_id) == ("core", 16758):
            return 1  # The Journey Ahead: +10% Pack Size instead of +25% Monster Effectiveness
        if (tree_id, node_id) == ("abyss", 35469):
            return 3  # Lord of the Pit: %20 extra Abyss instead of +100% monster effectiveness
        if (tree_id, node_id) == ("abyss", 59874) and eff_goal in ("build_auto", "xp_safe"):
            return 3  # Armaments of Evil (1.0.1): Guarantee maximum Sockets for <80 gearing
        if (tree_id, node_id) == ("expedition", 42673):
            return 2  # Double or Nothing: Safe 0 Runic Mods
        if (tree_id, node_id) == ("ritual", 20223):
            return 1  # Invigorated Sacrifices: Safe 0 extra altar damage

    # Abyss 1.0.1 Armaments of Evil (59874) & Vile Treasures (25524) Lv90+ Build DNA optimizasyonu
    if (tree_id, node_id) == ("abyss", 59874) and eff_goal == "build_auto" and has_dna:
        if profile is not None and int(profile.level or 1) >= 90:
            return 2  # 10% chance to add 2 Desecrated Modifiers
        return 1  # Add a Desecrated Modifier
    if (tree_id, node_id) == ("abyss", 25524) and eff_goal == "build_auto" and ("abyssal_eye" in tag_set):
        return 1  # Abyssal Eyes

    if eff_goal != "build_auto" and eff_goal in nd_guide.goal_choices:
        cand = nd_guide.goal_choices[eff_goal]
        if 1 <= cand <= max_opts:
            return cand

    default_idx = nd_guide.default_choice or 1
    return default_idx if 1 <= default_idx <= max_opts else 1


def recommend_preset_for_tree(
    tree_id: str,
    profile: BuildProfile | None = None,
    goal: str = "build_auto",
) -> str:
    """Seçili ağaç için aktif hedef (Goal) ve Build DNA'ya en uygun meta preset ID'sini döndürür."""
    guides = load_atlas_tree_guides()
    t_guide = guides.get(tree_id)
    if t_guide is None or not t_guide.presets:
        return ""
    eff_goal = goal if goal in ENDGAME_GOALS else "build_auto"

    if tree_id == "abyss" and eff_goal == "build_auto":
        rec = recommend_endgame_for_build(profile, eff_goal)
        if rec.mapping_abyss_faction == "ulaman" and rec.has_build_dna:
            for pr in t_guide.presets:
                if "ulaman" in pr.id:
                    return pr.id

    for pr in t_guide.presets:
        if eff_goal in pr.goal_tags:
            return pr.id
    return t_guide.presets[0].id

