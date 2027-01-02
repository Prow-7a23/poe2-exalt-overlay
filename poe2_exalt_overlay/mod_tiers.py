"""PoE 2 1.0 eşya sınıfı ve Item Level (iLvl) bazlı mod Tier (T1..Tn) motoru.

Saf Python modülü — Qt bağımlılığı yoktur.
PoE 2 1.0'da T1 en yüksek (en iyi) kademedir; daha büyük T numaraları (T7, T9, T12)
daha düşük seviye aralıklarını temsil eder.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sys
import threading
from typing import Any

from .data_updater import resolve_data_file
from .i18n import t

# Trade2 kategori kodu -> kanonik PoE 2 item_class eşlemesi
_TRADE_CATEGORY_TO_CLASS: dict[str, str] = {
    "armour.gloves": "Gloves",
    "armour.boots": "Boots",
    "armour.helmet": "Helmets",
    "armour.chest": "Body Armours",
    "armour.shield": "Shields",
    "armour.focus": "Foci",
    "armour.buckler": "Bucklers",
    "armour.quiver": "Quivers",
    "accessory.ring": "Rings",
    "accessory.amulet": "Amulets",
    "accessory.belt": "Belts",
    "jewel": "Jewels",
    "weapon.bow": "Bows",
    "weapon.crossbow": "Crossbows",
    "weapon.wand": "Wands",
    "weapon.sceptre": "Sceptres",
    "weapon.staff": "Staves",
    "weapon.warstaff": "Quarterstaves",
    "weapon.claw": "Claws",
    "weapon.dagger": "Daggers",
    "weapon.onesword": "One Hand Swords",
    "weapon.oneaxe": "One Hand Axes",
    "weapon.onemace": "One Hand Maces",
    "weapon.spear": "Spears",
    "weapon.flail": "Flails",
    "weapon.twosword": "Two Hand Swords",
    "weapon.twoaxe": "Two Hand Axes",
    "weapon.twomace": "Two Hand Maces",
    "weapon.talisman": "Talismans",
    "weapon.trap": "Traps",
    "flask.life": "Life Flasks",
    "flask.mana": "Mana Flasks",
    "flask": "Flasks",
    "flask.charm": "Charms",
    "weapon": "All Weapons",
    "weapon.one": "One Hand Weapons",
    "weapon.onemelee": "One Hand Melee",
    "weapon.twomelee": "Two Hand Melee",
    "armour": "All Armour",
    "accessory": "All Accessories",
}

_MACRO_CLASS_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "Two Hand Melee": (
        "Two Hand Swords",
        "Two Hand Axes",
        "Two Hand Maces",
        "Quarterstaves",
        "Talismans",
    ),
    "One Hand Melee": (
        "One Hand Swords",
        "One Hand Axes",
        "One Hand Maces",
        "Spears",
        "Flails",
        "Claws",
        "Daggers",
    ),
    "One Hand Weapons": (
        "One Hand Swords",
        "One Hand Axes",
        "One Hand Maces",
        "Spears",
        "Flails",
        "Claws",
        "Daggers",
        "Wands",
        "Sceptres",
    ),
    "All Weapons": (
        "Two Hand Swords",
        "Two Hand Axes",
        "Two Hand Maces",
        "Bows",
        "Crossbows",
        "Quarterstaves",
        "Staves",
        "Talismans",
        "One Hand Swords",
        "One Hand Axes",
        "One Hand Maces",
        "Spears",
        "Flails",
        "Claws",
        "Daggers",
        "Wands",
        "Sceptres",
        "Traps",
    ),
    "All Armour": (
        "Body Armours",
        "Helmets",
        "Gloves",
        "Boots",
        "Shields",
        "Foci",
        "Bucklers",
        "Quivers",
    ),
    "All Accessories": ("Amulets", "Rings", "Belts"),
    "Flasks": ("Life Flasks", "Mana Flasks"),
}

# Tekil stat karşılığı olan Pseudo / Weighted stat kimlikleri -> explicit.stat_* adayları
_PSEUDO_TO_EXPLICIT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "pseudo.pseudo_total_life": ("explicit.stat_3299347043",),
    "pseudo.pseudo_total_mana": ("explicit.stat_1050105434",),
    "pseudo.pseudo_total_energy_shield": ("explicit.stat_4052037485", "explicit.stat_3489782002"),
    "pseudo.pseudo_increased_energy_shield": ("explicit.stat_4015621042", "explicit.stat_2482852589"),
    "pseudo.pseudo_total_fire_resistance": ("explicit.stat_3372524247",),
    "pseudo.pseudo_total_cold_resistance": ("explicit.stat_4220027924",),
    "pseudo.pseudo_total_lightning_resistance": ("explicit.stat_1671376347",),
    "pseudo.pseudo_total_chaos_resistance": ("explicit.stat_2923486259",),
    "pseudo.pseudo_total_all_elemental_resistances": ("explicit.stat_2901986750",),
    "pseudo.pseudo_total_strength": ("explicit.stat_4080418644",),
    "pseudo.pseudo_total_dexterity": ("explicit.stat_3261801346",),
    "pseudo.pseudo_total_intelligence": ("explicit.stat_328541901",),
    "pseudo.pseudo_total_all_attributes": ("explicit.stat_1379411836", "explicit.stat_2897413282"),
    "pseudo.pseudo_increased_movement_speed": ("explicit.stat_2250533757",),
    "pseudo.pseudo_increased_attack_speed": ("explicit.stat_210067635", "explicit.stat_681332047"),
    "pseudo.pseudo_increased_cast_speed": ("explicit.stat_2891184298",),
    "pseudo.pseudo_increased_rarity": ("explicit.stat_3917489142",),
    "weighted:spirit_total": ("explicit.stat_3981240776", "explicit.stat_2704225257"),
}


@dataclass(frozen=True)
class ModTierBracket:
    """Tek bir PoE 2 1.0 mod kademesinin (örn. T7 Fire Resistance) tam tanımı."""

    tier: int
    req_ilvl: int
    trade_min: float
    trade_max: float
    raw_range: str
    side: str  # "prefix" | "suffix"
    mod_name: str
    is_averaged: bool = False
    native_invert: bool = False

    def bounds_for_row(self, *, row_invert: bool = False) -> tuple[float, float]:
        """UI satırının invert bayrağına göre (min_val, max_val) sınırlarını döndürür."""
        if bool(row_invert) == bool(self.native_invert):
            return (float(self.trade_min), float(self.trade_max))
        lo = -float(self.trade_max)
        hi = -float(self.trade_min)
        return (min(lo, hi), max(lo, hi))


@dataclass(frozen=True)
class TierPresetOption:
    """Tier açılır kutusundaki tek bir seçilebilir önayar satırı."""

    mode: str  # "manual" | "ceil_plus" | "min_plus" | "exact"
    tier: int
    req_ilvl: int
    min_val: float | None
    max_val: float | None
    label: str
    tooltip: str
    locked_by_ilvl: bool = False


_LOCK = threading.RLock()
_LOADED = False
_DB_BY_CLASS: dict[str, dict[str, tuple[ModTierBracket, ...]]] = {}
_CLASS_LOWER_MAP: dict[str, str] = {}


def _bundled_data_path(filename: str) -> Path:
    try:
        hot = resolve_data_file(filename)
        if hot is not None:
            return hot
    except OSError:
        pass
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cand = Path(meipass) / "poe2_exalt_overlay" / "data" / filename
        try:
            if cand.exists():
                return cand
        except OSError:
            pass
    return Path(__file__).resolve().parent / "data" / filename


def _fmt_num_str(val: float) -> str:
    rounded = round(float(val), 2)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    if abs(rounded * 10 - round(rounded * 10)) < 1e-9:
        return f"{rounded:.1f}"
    return f"{rounded:.2f}"


def load_mod_tiers_db() -> dict[str, dict[str, tuple[ModTierBracket, ...]]]:
    """``data/mod_tiers.json`` veritabanını yükler ve önbellekler."""
    global _LOADED, _DB_BY_CLASS, _CLASS_LOWER_MAP
    with _LOCK:
        if _LOADED:
            return _DB_BY_CLASS
        _LOADED = True
        parsed: dict[str, dict[str, tuple[ModTierBracket, ...]]] = {}
        lower_map: dict[str, str] = {}
        try:
            path = _bundled_data_path("mod_tiers.json")
            if path.is_file():
                doc = json.loads(path.read_text(encoding="utf-8"))
                classes_raw = doc.get("classes") if isinstance(doc, dict) else {}
                if isinstance(classes_raw, dict):
                    for cls_name, stats_map in classes_raw.items():
                        if not isinstance(stats_map, dict):
                            continue
                        cls_clean = str(cls_name).strip()
                        lower_map[cls_clean.lower()] = cls_clean
                        cls_dict: dict[str, tuple[ModTierBracket, ...]] = {}
                        for sid, raw_list in stats_map.items():
                            if not isinstance(raw_list, list) or not raw_list:
                                continue
                            brackets: list[ModTierBracket] = []
                            for entry in raw_list:
                                if not isinstance(entry, dict):
                                    continue
                                side_code = str(entry.get("s") or "P").upper()
                                brackets.append(
                                    ModTierBracket(
                                        tier=int(entry.get("t") or (len(brackets) + 1)),
                                        req_ilvl=int(entry.get("ilvl") or 1),
                                        trade_min=float(entry.get("min") or 0.0),
                                        trade_max=float(entry.get("max") or 0.0),
                                        raw_range=str(entry.get("rng") or ""),
                                        side="suffix" if side_code == "S" else "prefix",
                                        mod_name=str(entry.get("nm") or ""),
                                        is_averaged=bool(entry.get("avg", False)),
                                        native_invert=bool(entry.get("inv", False)),
                                    )
                                )
                            if brackets:
                                cls_dict[str(sid)] = tuple(brackets)
                        if cls_dict:
                            parsed[cls_clean] = cls_dict
        except (OSError, ValueError, TypeError):
            parsed = {}
            lower_map = {}
        _DB_BY_CLASS = parsed
        _CLASS_LOWER_MAP = lower_map
        return _DB_BY_CLASS


def reset_mod_tiers_cache() -> None:
    """Hot-data güncellemesinden sonra Tier önbelleğini temizler."""
    global _LOADED, _DB_BY_CLASS, _CLASS_LOWER_MAP
    with _LOCK:
        _LOADED = False
        _DB_BY_CLASS = {}
        _CLASS_LOWER_MAP = {}


def normalize_item_class(item_class_or_category: str) -> str:
    """Trade2 kategori kodunu (örn. ``accessory.ring``) veya eşya sınıfını kanonik ada çevirir."""
    raw = (item_class_or_category or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    if low in _TRADE_CATEGORY_TO_CLASS:
        return _TRADE_CATEGORY_TO_CLASS[low]
    load_mod_tiers_db()
    if low in _CLASS_LOWER_MAP:
        return _CLASS_LOWER_MAP[low]
    for macro_k in _MACRO_CLASS_EXPANSIONS:
        if macro_k.lower() == low:
            return macro_k
    if low == "jewel":
        return "Jewels"
    return raw


def _candidate_explicit_stat_ids(stat_id: str) -> tuple[str, ...]:
    sid = (stat_id or "").strip()
    if not sid:
        return ()
    if sid in _PSEUDO_TO_EXPLICIT_CANDIDATES:
        return _PSEUDO_TO_EXPLICIT_CANDIDATES[sid]
    if sid.startswith("explicit."):
        return (sid,)
    if "." in sid:
        prefix, rest = sid.split(".", 1)
        if prefix in ("fractured", "desecrated", "crafted") and rest.startswith("stat_"):
            return (f"explicit.{rest}",)
    return ()


def _pick_best_ladder(candidates: list[tuple[ModTierBracket, ...]]) -> list[ModTierBracket]:
    if not candidates:
        return []
    best = max(
        candidates,
        key=lambda tup: (
            len(tup),
            max((abs(b.trade_max) for b in tup), default=0.0),
            max((b.req_ilvl for b in tup), default=0),
        ),
    )
    return list(best)


def get_stat_tiers(stat_id: str, item_class: str = "") -> list[ModTierBracket]:
    """Verilen ``stat_id`` ve ``item_class`` için PoE 2 1.0 Tier (T1..Tn) basamaklarını döndürür."""
    cand_sids = _candidate_explicit_stat_ids(stat_id)
    if not cand_sids:
        return []

    db = load_mod_tiers_db()
    if not db:
        return []

    cls = normalize_item_class(item_class)

    if cls and cls in db:
        cls_map = db[cls]
        for c_sid in cand_sids:
            tup = cls_map.get(c_sid)
            if tup:
                return list(tup)
        return []

    if cls in _MACRO_CLASS_EXPANSIONS:
        sub_classes = _MACRO_CLASS_EXPANSIONS[cls]
        found: list[tuple[ModTierBracket, ...]] = []
        for sub_cls in sub_classes:
            cls_map = db.get(sub_cls)
            if not cls_map:
                continue
            for c_sid in cand_sids:
                tup = cls_map.get(c_sid)
                if tup:
                    found.append(tup)
                    break
        return _pick_best_ladder(found)

    # Sınıf belirtilmemişse ("Tümü" / boş): veritabanındaki tüm sınıflardan en kapsamlı merdiveni seç
    if not cls:
        found_all: list[tuple[ModTierBracket, ...]] = []
        for cls_map in db.values():
            for c_sid in cand_sids:
                tup = cls_map.get(c_sid)
                if tup:
                    found_all.append(tup)
                    break
        return _pick_best_ladder(found_all)

    return []


def best_tier_for_ilvl(tiers: list[ModTierBracket], max_ilvl: int) -> ModTierBracket | None:
    """Verilen maksimum Item Level (``max_ilvl``) değerinde düşebilecek en iyi (en küçük T) kademeyi bulur."""
    if not tiers:
        return None
    if max_ilvl is None or int(max_ilvl) <= 0:
        return tiers[0]
    cap = int(max_ilvl)
    for bracket in tiers:
        if bracket.req_ilvl <= cap:
            return bracket
    return None


def detect_tier_for_value(
    tiers: list[ModTierBracket],
    value: float | None,
    *,
    row_invert: bool = False,
) -> ModTierBracket | None:
    """Eşya üzerindeki mevcut sayısal değere karşılık gelen PoE 2 Tier basamağını tahmin eder."""
    if not tiers or value is None:
        return None
    v = float(value)
    for bracket in tiers:
        lo, hi = bracket.bounds_for_row(row_invert=row_invert)
        if (lo - 1e-6) <= v <= (hi + 1e-6):
            return bracket
    return None


def build_tier_preset_options(
    tiers: list[ModTierBracket],
    *,
    max_ilvl: int = 0,
    row_invert: bool = False,
    compact: bool = False,
) -> list[TierPresetOption]:
    """UI açılır kutusu (QComboBox) için yerelleştirilmiş Tier önayar listesini üretir."""
    if not tiers:
        return []

    cap_ilvl = int(max_ilvl) if max_ilvl and int(max_ilvl) > 0 else 0
    ceil_bracket = best_tier_for_ilvl(tiers, cap_ilvl) if cap_ilvl > 0 else None

    manual_lbl = t("tier.manual")
    if cap_ilvl > 0:
        if ceil_bracket is not None:
            manual_tip = t(
                "tier.combo_tip_ilvl",
                ilvl=cap_ilvl,
                tier=f"T{ceil_bracket.tier}",
                rng=ceil_bracket.raw_range,
            )
        else:
            manual_tip = t("tier.combo_tip_none_at_ilvl", ilvl=cap_ilvl, min_ilvl=tiers[-1].req_ilvl)
    else:
        manual_tip = t("tier.combo_tip")

    options: list[TierPresetOption] = [
        TierPresetOption(
            mode="manual",
            tier=0,
            req_ilvl=0,
            min_val=None,
            max_val=None,
            label=manual_lbl,
            tooltip=manual_tip,
            locked_by_ilvl=False,
        )
    ]

    def _short_rng(rng: str) -> str:
        return rng.replace(" to ", "/")

    # Maks. iLvl seçiliyse en üste tek tıkla "Bu iLvl'in Tavan Kademesi" kısayolu ekle
    if cap_ilvl > 0 and ceil_bracket is not None:
        c_lo, _c_hi = ceil_bracket.bounds_for_row(row_invert=row_invert)
        ceil_lbl = (
            f"★ T{ceil_bracket.tier}+"
            if compact
            else t("tier.ceil_opt", ilvl=cap_ilvl, tier=ceil_bracket.tier, rng=_short_rng(ceil_bracket.raw_range))
        )
        ceil_tip = t(
            "tier.ceil_tip",
            ilvl=cap_ilvl,
            tier=ceil_bracket.tier,
            rng=ceil_bracket.raw_range,
            min_val=_fmt_num_str(c_lo),
        )
        options.append(
            TierPresetOption(
                mode="ceil_plus",
                tier=ceil_bracket.tier,
                req_ilvl=ceil_bracket.req_ilvl,
                min_val=c_lo,
                max_val=None,
                label=ceil_lbl,
                tooltip=ceil_tip,
                locked_by_ilvl=False,
            )
        )

    def _bracket_tooltip(b: ModTierBracket, *, exact: bool, locked: bool) -> str:
        lo, hi = b.bounds_for_row(row_invert=row_invert)
        side_txt = t("tier.side_suffix") if b.side == "suffix" else t("tier.side_prefix")
        mode_txt = (
            t("tier.mode_exact_desc", min_val=_fmt_num_str(lo), max_val=_fmt_num_str(hi))
            if exact
            else t("tier.mode_plus_desc", min_val=_fmt_num_str(lo))
        )
        lines = [
            f"T{b.tier} · {b.mod_name} ({side_txt})" if b.mod_name else f"T{b.tier} ({side_txt})",
            t("tier.range_line", rng=b.raw_range, ilvl=b.req_ilvl),
            mode_txt,
        ]
        if b.is_averaged:
            lines.append(t("tier.avg_note", min_val=_fmt_num_str(lo), max_val=_fmt_num_str(hi)))
        if locked and cap_ilvl > 0:
            ceil_txt = f"T{ceil_bracket.tier} ({ceil_bracket.raw_range})" if ceil_bracket else "—"
            lines.append(t("tier.locked_note", req_ilvl=b.req_ilvl, max_ilvl=cap_ilvl, ceil=ceil_txt))
        return "\n".join(lines)

    # 1) T1+, T2+, ... ("En az bu Tier ve daha iyisi" -> Min = lo, Max = boş)
    for b in tiers:
        lo, _hi = b.bounds_for_row(row_invert=row_invert)
        locked = cap_ilvl > 0 and b.req_ilvl > cap_ilvl
        lock_pfx = "🔒 " if locked else ""
        sr = _short_rng(b.raw_range)
        if compact:
            lbl = f"{lock_pfx}T{b.tier}+ ({sr})"
        else:
            lbl = f"{lock_pfx}T{b.tier}+ ({sr})" if len(sr) > 9 else f"{lock_pfx}T{b.tier}+ ({sr} · iLv{b.req_ilvl})"
        options.append(
            TierPresetOption(
                mode="min_plus",
                tier=b.tier,
                req_ilvl=b.req_ilvl,
                min_val=lo,
                max_val=None,
                label=lbl,
                tooltip=_bracket_tooltip(b, exact=False, locked=locked),
                locked_by_ilvl=locked,
            )
        )

    # 2) =T1, =T2, ... ("Sadece bu Tier aralığı" -> Min = lo, Max = hi)
    for b in tiers:
        lo, hi = b.bounds_for_row(row_invert=row_invert)
        locked = cap_ilvl > 0 and b.req_ilvl > cap_ilvl
        lock_pfx = "🔒 " if locked else ""
        sr = _short_rng(b.raw_range)
        if compact:
            lbl = f"{lock_pfx}=T{b.tier} ({sr})"
        else:
            lbl = f"{lock_pfx}=T{b.tier} ({sr})" if len(sr) > 9 else f"{lock_pfx}=T{b.tier} ({sr} · iLv{b.req_ilvl})"
        options.append(
            TierPresetOption(
                mode="exact",
                tier=b.tier,
                req_ilvl=b.req_ilvl,
                min_val=lo,
                max_val=hi,
                label=lbl,
                tooltip=_bracket_tooltip(b, exact=True, locked=locked),
                locked_by_ilvl=locked,
            )
        )

    return options
