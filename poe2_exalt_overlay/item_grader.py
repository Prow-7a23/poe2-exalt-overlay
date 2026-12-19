"""Eşya kalite notu (S/A/B/C/TRASH), Hero Mod tespiti, Divine ROI ve D4-tarzı kıyas motoru.

Bu modül tamamen saftır (Qt bağımlılığı yoktur).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .craft_advisor import _classify_item_category, _infer_affix_side
from .i18n import t
from .models import (
    CurrencyRates,
    ItemMod,
    ModOrigin,
    ParsedItem,
    TradeFilterRow,
)
from .upgrade_finder import _composite_power_score, extract_item_metrics

GradeLevel = Literal["S", "A", "B", "C", "TRASH"]
VerdictKind = Literal["keep", "sell", "craft", "disenchant"]

_AFFIX_ORIGINS = {
    ModOrigin.EXPLICIT,
    ModOrigin.FRACTURED,
    ModOrigin.DESECRATED,
    ModOrigin.CRAFTED,
}

_JEWELLERY_CLASSES = {"Rings", "Amulets", "Belts"}

GRADE_COLORS: dict[GradeLevel, str] = {
    "S": "#F8D476",
    "A": "#6EE7A8",
    "B": "#7CC4FF",
    "C": "#B8C0D2",
    "TRASH": "#8C97B0",
}

VERDICT_COLORS: dict[VerdictKind, str] = {
    "keep": "#3DDC84",
    "sell": "#F3CA63",
    "craft": "#6EA8FE",
    "disenchant": "#9DA7BE",
}


@dataclass
class ItemGradeResult:
    score: int = 0
    grade: GradeLevel = "C"
    verdict: VerdictKind = "sell"
    hero_mods: list[str] = field(default_factory=list)
    divine_roi_note: str = ""
    divine_percentile: float | None = None
    equipped_slot: str = ""
    equipped_title: str = ""
    equipped_deltas: list[tuple[str, str, str]] = field(default_factory=list)


def grade_color(grade: GradeLevel) -> str:
    return GRADE_COLORS.get(grade, "#B8C0D2")


def grade_badge_text(grade: GradeLevel) -> str:
    key_map: dict[GradeLevel, str] = {
        "S": "overlay.grade.s_tier",
        "A": "overlay.grade.a_tier",
        "B": "overlay.grade.b_tier",
        "C": "overlay.grade.c_tier",
        "TRASH": "overlay.grade.trash",
    }
    return t(key_map.get(grade, "overlay.grade.c_tier"))


def verdict_color(verdict: VerdictKind) -> str:
    return VERDICT_COLORS.get(verdict, "#9DA7BE")


def verdict_badge_text(verdict: VerdictKind) -> str:
    return t(f"overlay.grade.verdict.{verdict}")


def _tier_quality(tier: int | None, *, is_low_value: bool, is_key_mod: bool) -> float:
    if is_low_value:
        return 0.08
    if tier is None:
        return 0.72 if is_key_mod else 0.45
    if tier <= 1:
        return 1.0
    if tier == 2:
        return 0.86
    if tier == 3:
        return 0.68
    if tier == 4:
        return 0.48
    if tier == 5:
        return 0.28
    return 0.12


def _mod_roll_percentile(mod: ItemMod) -> float | None:
    if (
        mod.roll_min is None
        or mod.roll_max is None
        or mod.roll_max <= mod.roll_min
        or not mod.values
    ):
        return None
    val = float(mod.values[0])
    pct = (val - float(mod.roll_min)) / (float(mod.roll_max) - float(mod.roll_min))
    return max(0.0, min(1.0, pct)) * 100.0


def _match_filter_row(mod: ItemMod, filter_rows: list[TradeFilterRow]) -> TradeFilterRow | None:
    clean_low = mod.clean_text.strip().lower()
    if not clean_low:
        return None
    for row in filter_rows:
        if row.origin_tag in ("DPS", "DEF", "META", "SOCK", "CORR", "PSD", "MAP"):
            continue
        if row.label.strip().lower() == clean_low:
            return row
    return None


def _count_open_affixes(item: ParsedItem, affix_mods: list[ItemMod]) -> int:
    rarity = (item.rarity or "").strip()
    if rarity == "Rare":
        max_affixes = 6
        max_side = 3
    elif rarity == "Magic":
        max_affixes = 2
        max_side = 1
    else:
        return 0

    category = _classify_item_category(item)
    prefixes = 0
    suffixes = 0
    unknown = 0
    for mod in affix_mods:
        side = (mod.affix_type or "").lower()
        if side not in ("prefix", "suffix"):
            side = _infer_affix_side(mod.clean_text, category)
        if side == "prefix":
            prefixes += 1
        elif side == "suffix":
            suffixes += 1
        else:
            unknown += 1

    if item.unrevealed_desecrated:
        unknown += 1

    occupied = min(max_affixes, prefixes + suffixes + unknown)
    if unknown == 0:
        return max(0, max_side - min(max_side, prefixes)) + max(0, max_side - min(max_side, suffixes))
    return max(0, max_affixes - occupied)


def _format_hero_mod(mod: ItemMod, row: TradeFilterRow | None) -> str:
    txt = mod.clean_text.strip()
    if len(txt) > 46:
        txt = txt[:43].rstrip() + "…"
    tier_prefix = ""
    if mod.tier is not None and mod.tier > 0:
        tier_prefix = f"T{mod.tier} "
    elif row is not None and row.tier_tag:
        tier_prefix = f"{row.tier_tag} "
    return f"{tier_prefix}{txt}".strip()


def _select_hero_mods(
    affix_mods: list[ItemMod],
    filter_rows: list[TradeFilterRow],
    item: ParsedItem,
) -> list[str]:
    candidates: list[tuple[float, str]] = []
    seen: set[str] = set()

    for mod in affix_mods:
        row = _match_filter_row(mod, filter_rows)
        is_low = bool(row.is_low_value) if row else False
        is_key = bool(row.is_key_mod) if row else False
        if is_low:
            continue

        priority = 0.0
        if mod.tier == 1:
            priority += 50.0
        elif mod.tier == 2:
            priority += 32.0
        elif mod.tier == 3:
            priority += 10.0

        if is_key:
            priority += 35.0
        if mod.origin == ModOrigin.FRACTURED:
            priority += 12.0
        elif mod.origin == ModOrigin.DESECRATED:
            priority += 8.0

        pct = _mod_roll_percentile(mod)
        if pct is not None:
            priority += pct * 0.12

        if priority >= 32.0:
            label = _format_hero_mod(mod, row)
            key = label.lower()
            if key not in seen:
                seen.add(key)
                candidates.append((priority, label))

    # Implicit / Grants Skill jackpot satırları (örn: +1 Arrow, Grants Skill)
    for mod in item.mods:
        if mod.origin != ModOrigin.IMPLICIT:
            continue
        row = _match_filter_row(mod, filter_rows)
        if row is not None and (row.is_key_mod or row.origin_tag == "SKILL"):
            txt = mod.clean_text.strip()
            if len(txt) > 46:
                txt = txt[:43].rstrip() + "…"
            key = txt.lower()
            if key not in seen:
                seen.add(key)
                candidates.append((42.0, txt))

    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return [label for _, label in candidates[:3]]


def _build_divine_analysis(
    item: ParsedItem,
    affix_mods: list[ItemMod],
) -> tuple[float | None, str]:
    if item.corrupted or item.sanctified:
        return None, ""

    pcts: list[float] = []
    for mod in affix_mods:
        # Fractured modlar Divine Orb ile değiştirilemez
        if mod.origin == ModOrigin.FRACTURED:
            continue
        pct = _mod_roll_percentile(mod)
        if pct is not None:
            pcts.append(pct)

    if not pcts:
        return None, ""

    avg_pct = round(sum(pcts) / len(pcts), 1)
    note = ""
    if avg_pct < 40.0:
        note = t("overlay.grade.divine_low", pct=avg_pct)
    elif avg_pct >= 80.0:
        note = t("overlay.grade.divine_high", pct=avg_pct)

    if item.item_class in _JEWELLERY_CLASSES and (item.quality > 0 or note):
        cat_note = t("overlay.grade.divine_cat_note")
        note = (note + cat_note) if note else cat_note.strip()

    return avg_pct, note


def _fmt_delta_val(delta: float, unit: str = "", dec: int = 0) -> str:
    sign = "+" if delta > 0 else "-"
    mag = abs(delta)
    if dec > 0:
        return f"{sign}{mag:.{dec}f}{unit}"
    return f"{sign}{int(round(mag))}{unit}"


def _build_equipped_deltas(
    item: ParsedItem,
    equipped_item: ParsedItem | None,
) -> tuple[list[tuple[str, str, str]], bool]:
    """D4 tarzı ▲/▼/● kıyas çipleri ve 'kesin yükseltme' bayrağı üretir."""
    if equipped_item is None:
        return [], False

    m_cur = extract_item_metrics(equipped_item)
    m_new = extract_item_metrics(item)

    score_cur = _composite_power_score(m_cur)
    score_new = _composite_power_score(m_new)

    is_weapon = m_cur["dps"] > 0 or m_new["dps"] > 0
    is_armour = (not is_weapon) and (m_cur["total_def"] > 0 or m_new["total_def"] > 0)

    specs: list[tuple[str, str, str, int, float]] = []
    if is_weapon:
        specs.append(("dps", "DPS", "", 1, 0.5))
    elif is_armour:
        if m_cur["energy_shield"] > 0 and m_cur["armour"] == 0 and m_cur["evasion"] == 0 and m_new["armour"] == 0 and m_new["evasion"] == 0:
            specs.append(("energy_shield", "ES", "", 0, 0.5))
        elif m_cur["armour"] > 0 and m_cur["evasion"] == 0 and m_cur["energy_shield"] == 0 and m_new["evasion"] == 0 and m_new["energy_shield"] == 0:
            specs.append(("armour", "AR", "", 0, 0.5))
        elif m_cur["evasion"] > 0 and m_cur["armour"] == 0 and m_cur["energy_shield"] == 0 and m_new["armour"] == 0 and m_new["energy_shield"] == 0:
            specs.append(("evasion", "EV", "", 0, 0.5))
        else:
            specs.append(("total_def", "Def", "", 0, 0.5))

    specs.extend([
        ("life", "Life", "", 0, 0.5),
        ("move_speed", "MS", "%", 0, 0.5),
        ("ele_res", "Res", "%", 0, 0.5),
        ("chaos_res", "Chaos", "%", 0, 0.5),
        ("spirit", "Spirit", "", 0, 0.5),
        ("skill_levels", "Skills", "", 0, 0.5),
    ])

    chips: list[tuple[str, str, str]] = []
    gains = 0
    losses = 0

    for key, label, unit, dec, thresh in specs:
        c0 = m_cur[key]
        c1 = m_new[key]
        if c0 == 0 and c1 == 0:
            continue
        delta = c1 - c0
        if delta > thresh:
            gains += 1
            chips.append(("▲", f"{label} {_fmt_delta_val(delta, unit, dec)}", "#3DDC84"))
        elif delta < -thresh:
            losses += 1
            chips.append(("▼", f"{label} {_fmt_delta_val(delta, unit, dec)}", "#F46060"))
        else:
            chips.append(("●", f"{label} =", "#8C97B0"))

    score_delta = round(score_new - score_cur, 1)
    if score_delta > 0.5:
        chips.append(("▲", f"Score +{score_delta:.0f}", "#3DDC84"))
    elif score_delta < -0.5:
        chips.append(("▼", f"Score {score_delta:.0f}", "#F46060"))
    elif score_cur > 0 or score_new > 0:
        chips.append(("●", "Score =", "#8C97B0"))

    strict_upgrade = gains >= 1 and losses == 0 and score_delta >= 0.0
    # İlk 5 çipi göster (en önemli sinyaller + Score sonlarda kalsın)
    if len(chips) > 5:
        chips = chips[:4] + [chips[-1]]
    return chips, strict_upgrade


def grade_item(
    item: ParsedItem,
    filter_rows: list[TradeFilterRow],
    rates: CurrencyRates | None = None,
    *,
    median_exalted: float | None = None,
    equipped_item: ParsedItem | None = None,
    equipped_slot: str = "",
) -> ItemGradeResult:
    """Eşyanın tier/roll/fiyat/ekipman bağlamına göre kalite notu ve aksiyon üretir."""
    affix_mods = [
        m
        for m in item.mods
        if m.origin in _AFFIX_ORIGINS and not m.clean_text.strip().lower().startswith("grants skill:")
    ]

    mod_scores: list[float] = []
    roll_pcts: list[float] = []
    key_count = 0
    low_count = 0

    for mod in affix_mods:
        row = _match_filter_row(mod, filter_rows)
        is_low = bool(row.is_low_value) if row else False
        is_key = bool(row.is_key_mod) if row else False
        if is_low:
            low_count += 1
        elif is_key:
            key_count += 1
        ms = _tier_quality(mod.tier, is_low_value=is_low, is_key_mod=is_key)
        if is_key and not is_low:
            ms *= 1.25
        mod_scores.append(ms)
        pct = _mod_roll_percentile(mod)
        if pct is not None:
            roll_pcts.append(pct / 100.0)

    # Ek implicit / skill anahtar modları
    for mod in item.mods:
        if mod.origin == ModOrigin.IMPLICIT:
            row = _match_filter_row(mod, filter_rows)
            if row is not None and (row.is_key_mod or row.origin_tag == "SKILL"):
                key_count += 1

    open_affixes = _count_open_affixes(item, affix_mods)
    rarity = (item.rarity or "").strip()

    if rarity == "Unique":
        avg_pct = (sum(roll_pcts) / len(roll_pcts)) if roll_pcts else 0.55
        raw_score = 52.0 + ((avg_pct - 0.5) * 32.0) + min(22.0, key_count * 6.0)
    elif rarity == "Normal":
        ilvl = item.item_level or 0
        raw_score = 18.0 + (12.0 if ilvl >= 82 else (6.0 if ilvl >= 75 else 0.0))
        if item.rune_sockets >= 2:
            raw_score += 8.0
    else:
        max_affixes = 2 if rarity == "Magic" else 6
        if mod_scores:
            tier_avg = sum(mod_scores) / len(mod_scores)
            tier_pts = min(56.0, tier_avg * 48.0)
        else:
            tier_avg = 0.0
            tier_pts = 0.0
        key_pts = min(22.0, key_count * 7.5)
        roll_pts = (sum(roll_pcts) / len(roll_pcts) * 14.0) if roll_pcts else (7.0 if mod_scores else 0.0)
        fill_pts = min(10.0, (len(affix_mods) / max_affixes) * 10.0) if max_affixes > 0 else 0.0
        craft_bonus = 6.0 if (open_affixes >= 1 and tier_avg >= 0.72 and not item.corrupted and not item.sanctified) else 0.0
        raw_score = tier_pts + key_pts + roll_pts + fill_pts + craft_bonus - (low_count * 2.5)
        if rarity == "Magic":
            raw_score = min(raw_score, 78.0)

    one_div_ex: float | None = None
    if rates is not None and rates.exalted_per_divine > 0:
        one_div_ex = float(rates.exalted_per_divine)

    # Piyasa fiyatı skoru yukarı destekler (özellikle niche/unique eşyalar için)
    if median_exalted is not None and median_exalted > 0:
        if one_div_ex is not None and median_exalted >= one_div_ex:
            raw_score = max(raw_score, 90.0)
        elif median_exalted >= 50.0:
            raw_score = max(raw_score, 80.0)
        elif median_exalted >= 25.0:
            raw_score = max(raw_score, 72.0)
        elif median_exalted >= 5.0:
            raw_score = max(raw_score, 54.0)
        elif median_exalted >= 1.0:
            raw_score = max(raw_score, 32.0)

    score = int(round(max(0.0, min(100.0, raw_score))))

    # Grade bucket kuralları
    is_div_plus = one_div_ex is not None and median_exalted is not None and median_exalted >= one_div_ex
    if score >= 85 or is_div_plus:
        grade: GradeLevel = "S"
    elif score >= 70 or (median_exalted is not None and median_exalted >= 25.0):
        grade = "A"
    elif score >= 50 or (median_exalted is not None and median_exalted >= 5.0):
        grade = "B"
    elif score >= 30 or (median_exalted is not None and median_exalted >= 1.0):
        grade = "C"
    else:
        grade = "TRASH"

    equipped_deltas, strict_upgrade = _build_equipped_deltas(item, equipped_item)

    # Aksiyon / Verdict
    can_craft = (not item.corrupted) and (not item.sanctified) and rarity in ("Rare", "Magic") and open_affixes > 0
    high_value = is_div_plus or (median_exalted is not None and median_exalted >= 25.0)
    listed_ready = bool(item.listed_price and item.listed_price > 0)

    if strict_upgrade:
        verdict: VerdictKind = "keep"
    elif grade == "TRASH":
        verdict = "disenchant"
    elif high_value or listed_ready:
        verdict = "sell"
    elif can_craft and grade in ("S", "A", "B") and (median_exalted is None or median_exalted < 25.0):
        verdict = "craft"
    elif grade in ("S", "A"):
        verdict = "sell"
    elif grade == "B" and can_craft:
        verdict = "craft"
    elif grade == "B":
        verdict = "sell"
    else:
        if median_exalted is not None and median_exalted < 2.0:
            verdict = "disenchant"
        elif can_craft:
            verdict = "craft"
        else:
            verdict = "sell"

    hero_mods = _select_hero_mods(affix_mods, filter_rows, item)
    divine_pct, divine_note = _build_divine_analysis(item, affix_mods)

    return ItemGradeResult(
        score=score,
        grade=grade,
        verdict=verdict,
        hero_mods=hero_mods,
        divine_roi_note=divine_note,
        divine_percentile=divine_pct,
        equipped_slot=equipped_slot if equipped_item is not None else "",
        equipped_title=equipped_item.display_title if equipped_item is not None else "",
        equipped_deltas=equipped_deltas,
    )
