"""Path of Exile 2 (1.0) eşya analizi, craft adımı ve canlı currency maliyet öneri motoru."""

from __future__ import annotations

import math
import re
from typing import Iterable

from .economy_client import EconomyClient, _norm_key
from .models import (
    CraftItemAnalysis,
    CraftPlanResult,
    CraftRecommendation,
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ModOrigin,
    ParsedItem,
)

_MARTIAL_WEAPON_CLASSES = {
    "Two Hand Swords",
    "One Hand Swords",
    "Two Hand Axes",
    "One Hand Axes",
    "Two Hand Maces",
    "One Hand Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Spears",
    "Claws",
    "Daggers",
    "Flails",
    "Talismans",
}

_CASTER_WEAPON_CLASSES = {"Wands", "Staves", "Sceptres"}
_ARMOUR_CLASSES = {"Body Armours", "Helmets", "Gloves", "Boots"}
_SHIELD_CLASSES = {"Shields", "Tower Shields", "Crest Shields", "Targes", "Bucklers", "Foci"}
_JEWELLERY_CLASSES = {"Rings", "Amulets", "Belts"}
_FLASK_CHARM_CLASSES = {"Life Flasks", "Mana Flasks", "Charms"}

_TWO_SOCKET_CLASSES = {
    "Two Hand Swords",
    "Two Hand Axes",
    "Two Hand Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Staves",
    "Talismans",
    "Body Armours",
}

_ONE_SOCKET_CLASSES = {
    "One Hand Swords",
    "One Hand Axes",
    "One Hand Maces",
    "Spears",
    "Claws",
    "Daggers",
    "Flails",
    "Wands",
    "Sceptres",
    "Helmets",
    "Gloves",
    "Boots",
    "Shields",
    "Tower Shields",
    "Crest Shields",
    "Targes",
    "Bucklers",
    "Foci",
}

_AFFIX_ORIGINS = {
    ModOrigin.EXPLICIT,
    ModOrigin.FRACTURED,
    ModOrigin.DESECRATED,
    ModOrigin.CRAFTED,
}

_PHYS_PCT_RE = re.compile(r"^\+?(\d+(?:\.\d+)?)%\s+increased\s+physical\s+damage$", re.IGNORECASE)
_ACC_RE = re.compile(r"^\+?\d+(?:\.\d+)?\s+to\s+accuracy\s+rating$", re.IGNORECASE)
_DEF_PCT_RE = re.compile(
    r"^\+?(\d+(?:\.\d+)?)%\s+increased\s+(?:armour|evasion|energy\s+shield|armour\s+and\s+evasion|armour\s+and\s+energy\s+shield|evasion\s+and\s+energy\s+shield)",
    re.IGNORECASE,
)
_STUN_RECOV_RE = re.compile(r"stun\s+and\s+ailment\s+threshold|block\s+and\s+stun\s+recovery", re.IGNORECASE)


def _classify_item_category(item: ParsedItem) -> str:
    cls = (item.item_class or "").strip()
    if cls in _MARTIAL_WEAPON_CLASSES:
        return "martial_weapon"
    if cls in _CASTER_WEAPON_CLASSES:
        return "caster_weapon"
    if cls in _ARMOUR_CLASSES:
        return "armour"
    if cls in _SHIELD_CLASSES:
        return "shield"
    if cls in _JEWELLERY_CLASSES:
        return "jewellery"
    if cls == "Quivers":
        return "quiver"
    if cls == "Jewels":
        return "jewel"
    if cls == "Waystones" or item.waystone_tier is not None:
        return "waystone"
    if cls in _FLASK_CHARM_CLASSES:
        return "flask"

    bt = (item.base_type or "").lower()
    if any(k in bt for k in ("sword", "axe", "mace", "bow", "crossbow", "quarterstaff", "spear", "claw", "dagger", "flail")):
        return "martial_weapon"
    if any(k in bt for k in ("wand", "sceptre", " staff")):
        return "caster_weapon"
    if any(k in bt for k in ("greaves", "boots", "gloves", "gauntlets", "helm", "hood", "crown", "coat", "robe", "plate", "armour", "cuirass", "brigandine")):
        return "armour"
    if any(k in bt for k in ("shield", "buckler", "targe", "focus")):
        return "shield"
    if any(k in bt for k in ("ring", "amulet", "belt", "sash")):
        return "jewellery"
    if "quiver" in bt:
        return "quiver"
    if "jewel" in bt:
        return "jewel"
    if "waystone" in bt:
        return "waystone"
    if "flask" in bt:
        return "flask"
    return "other"


def _max_sockets_for_item(item: ParsedItem, category: str) -> int:
    cls = (item.item_class or "").strip()
    if cls in _TWO_SOCKET_CLASSES:
        return 2
    if cls in _ONE_SOCKET_CLASSES:
        return 1
    if category == "martial_weapon":
        bt = (item.base_type or "").lower()
        if any(k in bt for k in ("longsword", "greatsword", "greataxe", "maul", "bow", "crossbow", "quarterstaff", "two hand")):
            return 2
        return 1
    if category == "caster_weapon":
        return 2 if "staff" in (item.base_type or "").lower() else 1
    if category == "shield":
        return 1
    if category == "armour":
        return 2 if "body" in cls.lower() or "robe" in (item.base_type or "").lower() or "plate" in (item.base_type or "").lower() else 1
    return 0


def _max_quality_for_item(item: ParsedItem, category: str) -> int:
    cls = (item.item_class or "").strip()
    if category in ("martial_weapon", "caster_weapon", "armour", "shield"):
        return 20
    if cls in ("Rings", "Amulets"):
        return 20
    if cls in ("Life Flasks", "Mana Flasks") or "flask" in (item.base_type or "").lower():
        return 20
    return 0


def _infer_affix_side(clean_text: str, category: str) -> str:
    low = clean_text.strip().lower()
    if not low:
        return "unknown"

    # Açık Suffix kalıpları
    if any(
        k in low
        for k in (
            "attack speed",
            "cast speed",
            "critical hit",
            "critical strike",
            "critical damage",
            "level of all",
            "to strength",
            "to dexterity",
            "to intelligence",
            "to all attributes",
            "resistance",
            "to accuracy rating",
            "life per enemy killed",
            "mana per enemy killed",
            "leeches ",
            "life regeneration",
            "mana regeneration",
            "rarity of items found",
            "reduced attribute requirements",
            "light radius",
            "stun threshold",
            "elemental ailment threshold",
            "charge recovery",
            "charges gained",
            "projectile speed",
            "arrow speed",
            "skill effect duration",
            "cooldown recovery",
            "minion damage",  # çoğunlukla prefix olsa da bazı bağlamlarda değişebilir; aşağıda prefix kontrolü var
        )
    ):
        # istisnalar: "minion damage" / "minion life" prefix olabilir, diğer tüm suffix desenleri net
        if "minion" not in low:
            return "suffix"

    if "causes bleeding" in low or "chance to poison" in low or "chance to blind" in low or "chance to maim" in low:
        return "suffix"

    # Açık Prefix kalıpları
    if any(
        k in low
        for k in (
            "increased physical damage",
            "increased elemental damage with attacks",
            "increased spell damage",
            "increased fire damage",
            "increased cold damage",
            "increased lightning damage",
            "increased chaos damage",
            "adds ",
            "to maximum life",
            "to maximum mana",
            "to maximum energy shield",
            "increased energy shield",
            "to armour",
            "increased armour",
            "to evasion rating",
            "increased evasion",
            "movement speed",
            "to spirit",
            "increased elemental damage",
            "gain ",
            "minion",
        )
    ):
        return "prefix"

    if category == "waystone":
        if any(k in low for k in ("pack size", "rare monsters", "magic monsters", "item rarity", "waystones found")):
            return "prefix"
        return "suffix"

    return "unknown"


def _count_affix_slots(item: ParsedItem, category: str) -> tuple[int, int, int, int, bool]:
    """(occupied, prefix_count, suffix_count, unknown_side_count, exact) döndürür."""
    relevant: list[ItemMod] = [
        m
        for m in item.mods
        if m.origin in _AFFIX_ORIGINS and not m.clean_text.strip().lower().startswith("grants skill:")
    ]

    if relevant and all(m.affix_type in ("prefix", "suffix") for m in relevant):
        seen_keys: set[tuple[str, str, int | None]] = set()
        prefixes = 0
        suffixes = 0
        for idx, mod in enumerate(relevant):
            side = (mod.affix_type or "").lower()
            if mod.mod_name:
                key = (side, mod.mod_name.lower(), mod.tier)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
            else:
                # aynı tipten adsız satırları ayrı say
                _ = idx
            if side == "prefix":
                prefixes += 1
            elif side == "suffix":
                suffixes += 1
        unk = 1 if item.unrevealed_desecrated and not any(m.origin == ModOrigin.DESECRATED for m in relevant) else 0
        total = prefixes + suffixes + unk
        exact = unk == 0
        return total, prefixes, suffixes, unk, exact

    # Standart Ctrl+C metni: sezgisel yan çıkarımı + bariz hybrid birleştirme
    entries: list[tuple[str, str]] = [
        (_infer_affix_side(m.clean_text, category), m.clean_text.strip()) for m in relevant
    ]

    # Silah/Quiver için %Phys + Accuracy hybrid çiftini tek prefix olarak birleştir (en az 2 %Phys varsa)
    if category in ("martial_weapon", "quiver"):
        phys_pct_count = sum(1 for _s, t in entries if _PHYS_PCT_RE.match(t))
        if phys_pct_count >= 2:
            acc_idx = next((i for i, (_s, t) in enumerate(entries) if _ACC_RE.match(t)), None)
            if acc_idx is not None:
                entries.pop(acc_idx)

    # Zırh için çift %Def + Stun Recovery hybrid birleştirme
    if category in ("armour", "shield"):
        def_pct_count = sum(1 for _s, t in entries if _DEF_PCT_RE.match(t))
        if def_pct_count >= 2:
            rec_idx = next((i for i, (_s, t) in enumerate(entries) if _STUN_RECOV_RE.search(t)), None)
            if rec_idx is not None:
                entries.pop(rec_idx)

    prefixes = sum(1 for s, _t in entries if s == "prefix")
    suffixes = sum(1 for s, _t in entries if s == "suffix")
    unk = sum(1 for s, _t in entries if s == "unknown")
    if item.unrevealed_desecrated and not any(m.origin == ModOrigin.DESECRATED for m in relevant):
        unk += 1

    total = prefixes + suffixes + unk
    return total, prefixes, suffixes, unk, False


def _detect_damage_profile(item: ParsedItem, category: str) -> str:
    if category == "caster_weapon":
        return "caster"
    if category == "martial_weapon":
        if item.weapon:
            if item.weapon.phys_dps >= item.weapon.ele_dps * 1.15 and item.weapon.phys_dps > 0:
                return "physical"
            if item.weapon.ele_dps > item.weapon.phys_dps * 1.25:
                return "elemental"
            return "physical" if item.weapon.phys_dps > 0 else "elemental"
        # Modlardan çıkar
        low_mods = " ".join(m.clean_text.lower() for m in item.mods)
        if "physical damage" in low_mods:
            return "physical"
        if any(k in low_mods for k in ("fire damage", "cold damage", "lightning damage", "elemental damage")):
            return "elemental"
        return "physical"
    if category in ("armour", "shield"):
        return "defence"
    if category in ("jewellery", "quiver", "jewel"):
        low_mods = " ".join(m.clean_text.lower() for m in item.mods)
        if "spell" in low_mods or "cast speed" in low_mods:
            return "caster"
        if "adds " in low_mods or "attack" in low_mods:
            return "physical"
        return "defence"
    if category == "waystone":
        return "utility"
    return "unknown"


def _effective_item_level(item: ParsedItem) -> int:
    if item.item_level and item.item_level > 0:
        return int(item.item_level)
    if item.req_level and item.req_level > 0:
        return int(item.req_level)
    return 0


class CraftAdvisor:
    """Path of Exile 2 (1.0) eşyaları için craft analizi ve canlı fiyatlı currency önerileri üretir."""

    def __init__(self, economy: EconomyClient | None = None) -> None:
        self.economy = economy

    def analyze_item(self, item: ParsedItem) -> CraftItemAnalysis:
        cat = _classify_item_category(item)
        max_q = _max_quality_for_item(item, cat)
        max_sock = _max_sockets_for_item(item, cat)
        cur_q = max(0, int(item.quality or 0))
        cur_sock = max(0, int(item.rune_sockets or 0))
        missing_q = max(0, max_q - cur_q)
        missing_sock = max(0, max_sock - cur_sock)

        filled_rune_mods = sum(1 for m in item.mods if m.origin == ModOrigin.RUNE)
        has_fractured = any(m.origin == ModOrigin.FRACTURED for m in item.mods)
        has_crafted = any(m.origin == ModOrigin.CRAFTED for m in item.mods)
        has_desecrated = bool(
            item.unrevealed_desecrated or any(m.origin == ModOrigin.DESECRATED for m in item.mods)
        )

        # Kilit durumları
        is_locked = False
        lock_reason = ""
        can_modify_affixes = False
        can_quality_socket = False

        if item.mirrored:
            is_locked = True
            lock_reason = "Kopyalanmış (Mirrored) eşyalar hiçbir currency ile değiştirilemez."
        elif item.corrupted:
            is_locked = True
            lock_reason = "Bozulmuş (Corrupted) eşyalara kalite, soket, Rün veya orb uygulanamaz."
        elif item.sanctified:
            is_locked = True
            lock_reason = "Sanctified (Omen of Sanctification) eşyalar kalıcı olarak mühürlenmiştir; daha fazla craft yapılamaz."
        elif item.unidentified:
            can_modify_affixes = False
            can_quality_socket = False
            lock_reason = "Eşya tanımsız (Unidentified); önce Scroll of Wisdom ile açılmalıdır."
        elif item.rarity in ("Currency", "Gem") or cat == "other":
            is_locked = True
            lock_reason = "Bu eşya türü ekipman craft'ı için uygun değildir."
        else:
            can_quality_socket = True
            can_modify_affixes = item.rarity in ("Normal", "Magic", "Rare")

        if item.rarity == "Rare":
            max_affixes = 4 if cat == "jewel" else 6
        elif item.rarity == "Magic":
            max_affixes = 2
        else:
            max_affixes = 0

        if item.rarity in ("Magic", "Rare") and not item.unidentified:
            occ, pre, suf, unk, exact = _count_affix_slots(item, cat)
            if max_affixes > 0:
                occ = min(max_affixes, occ)
            open_aff = max(0, max_affixes - occ)
        else:
            occ = pre = suf = unk = 0
            open_aff = 0
            exact = False

        eff_lvl = _effective_item_level(item)
        if eff_lvl > 0 and eff_lvl < 65:
            tier_hint = "leveling"
        elif eff_lvl >= 78:
            tier_hint = "endgame"
        else:
            tier_hint = "mid"

        profile = _detect_damage_profile(item, cat)

        highlights: list[str] = []
        if item.weapon:
            w = item.weapon
            if missing_q > 0 and w.pdps_q20 > w.phys_dps:
                highlights.append(
                    f"Mevcut DPS: {w.total_dps:.1f} (pDPS {w.phys_dps:.1f}) · %20 Quality ile → {w.total_dps_q20:.1f} DPS (pDPS {w.pdps_q20:.1f})"
                )
            else:
                highlights.append(f"DPS: {w.total_dps:.1f} (pDPS {w.phys_dps:.1f} · eDPS {w.ele_dps:.1f} · APS {w.aps:.2f})")
        elif item.armour:
            arm_parts = []
            if item.armour.armour > 0:
                arm_parts.append(f"Armour {int(item.armour.armour)}")
            if item.armour.evasion > 0:
                arm_parts.append(f"Evasion {int(item.armour.evasion)}")
            if item.armour.energy_shield > 0:
                arm_parts.append(f"ES {int(item.armour.energy_shield)}")
            if item.armour.spirit > 0:
                arm_parts.append(f"Spirit {int(item.armour.spirit)}")
            if arm_parts:
                highlights.append("Savunma: " + " · ".join(arm_parts))

        if item.unrevealed_desecrated:
            highlights.append("Açılmamış Desecrated mod mevcut — Act 2 Well of Souls'ta 3 seçenekten biri seçilecek.")
        elif has_desecrated:
            highlights.append("Açılmış Desecrated mod mevcut (eşyada en fazla 1 Desecrated mod bulunabilir).")
        if has_fractured:
            highlights.append("Fractured (kilitli) mod içeriyor — orblarla bozulmaz.")
        if has_crafted:
            highlights.append("Crafted (Essence) mod mevcut — ikinci Essence eklenemez (önce kaldırılması gerekir).")

        for m in item.mods:
            low = m.clean_text.lower()
            if "level of all" in low or "grants skill:" in low:
                highlights.append(f"Öne çıkan stat: {m.clean_text}")

        return CraftItemAnalysis(
            item=item,
            item_category=cat,
            can_modify_affixes=can_modify_affixes,
            can_quality_socket=can_quality_socket,
            is_locked=is_locked,
            lock_reason=lock_reason,
            max_affixes=max_affixes,
            occupied_affixes=occ,
            open_affixes=open_aff,
            prefix_count=pre,
            suffix_count=suf,
            unknown_side_count=unk,
            affix_counts_exact=exact,
            max_quality=max_q,
            current_quality=cur_q,
            missing_quality=missing_q,
            max_sockets=max_sock,
            current_sockets=cur_sock,
            missing_sockets=missing_sock,
            filled_rune_mods=filled_rune_mods,
            has_desecrated=has_desecrated,
            unrevealed_desecrated=item.unrevealed_desecrated,
            has_fractured=has_fractured,
            has_crafted=has_crafted,
            item_tier_hint=tier_hint,
            damage_profile=profile,
            highlights=highlights,
        )

    def _build_price_index(
        self,
        league: str,
        quotes: Iterable[EconomyQuote] | None,
        rates: CurrencyRates | None,
    ) -> tuple[str, CurrencyRates, dict[str, float]]:
        resolved_league = league or (rates.league if rates else "")
        resolved_rates = rates or CurrencyRates(league=resolved_league)

        if quotes is None and self.economy is not None:
            resolved_league = self.economy.resolve_league(resolved_league or "auto")
            self.economy.ensure_loaded(resolved_league, include_all_categories=True)
            quotes = self.economy.get_all_quotes(resolved_league, include_all=True)
            if rates is None:
                resolved_rates = self.economy.get_rates(resolved_league)

        price_map: dict[str, float] = {}
        if quotes:
            for q in quotes:
                if q.category.startswith("Unique"):
                    continue
                if q.exalted_value and q.exalted_value > 0:
                    price_map[_norm_key(q.name)] = float(q.exalted_value)

        price_map.setdefault("exalted orb", 1.0)
        if resolved_rates.exalted_per_divine > 0:
            price_map.setdefault("divine orb", float(resolved_rates.exalted_per_divine))
        if resolved_rates.exalted_per_chaos > 0:
            price_map.setdefault("chaos orb", float(resolved_rates.exalted_per_chaos))
        price_map.setdefault("well of souls", 0.0)
        return resolved_league, resolved_rates, price_map

    def _lookup_price(self, currency_name: str, price_map: dict[str, float]) -> float | None:
        key = _norm_key(currency_name)
        if key in price_map:
            return round(price_map[key], 2)
        return None

    def _make_rec(
        self,
        *,
        step_order: int,
        phase: str,
        phase_label: str,
        currency_name: str,
        price_map: dict[str, float],
        quantity: int = 1,
        risk: str = "safe",
        budget_tier: str = "budget",
        category_tag: str = "",
        action_title: str = "",
        why: str = "",
        warning: str = "",
        synergy_with: str = "",
    ) -> CraftRecommendation:
        unit_p = 0.0 if _norm_key(currency_name) == "well of souls" else self._lookup_price(currency_name, price_map)
        total_p = round(unit_p * quantity, 2) if unit_p is not None else None
        risk_labels = {"safe": "Güvenli", "medium": "Orta Risk", "high": "Yüksek Risk"}
        budget_labels = {"budget": "Ekonomik", "mid": "Orta Bütçe", "endgame": "Endgame"}
        return CraftRecommendation(
            step_order=step_order,
            phase=phase,  # type: ignore[arg-type]
            phase_label=phase_label,
            currency_name=currency_name,
            quantity=quantity,
            unit_price_ex=unit_p,
            total_cost_ex=total_p,
            risk=risk,  # type: ignore[arg-type]
            risk_label=risk_labels.get(risk, risk),
            budget_tier=budget_tier,  # type: ignore[arg-type]
            budget_label=budget_labels.get(budget_tier, budget_tier),
            category_tag=category_tag,
            action_title=action_title,
            why=why,
            warning=warning,
            synergy_with=synergy_with,
        )

    def _pick_quality_currency(self, analysis: CraftItemAnalysis, effective_goal: str) -> tuple[str, str]:
        cat = analysis.item_category
        cls = (analysis.item.item_class or "").strip()
        if cat == "martial_weapon":
            return "Blacksmith's Whetstone", "Silah kalitesini %20'ye çıkararak çarpımsal taban Fiziksel Hasar artışı sağlar."
        if cat == "caster_weapon":
            return "Arcanist's Etcher", "Asa/Sceptre/Staff kalitesini %20'ye çıkarır (büyü ve baz istatistik verimi artar)."
        if cat in ("armour", "shield"):
            return "Armourer's Scrap", "Zırh/Kalkan kalitesini %20'ye çıkararak Armour/Evasion/ES tabanını güçlendirir."
        if cat == "flask":
            return "Glassblower's Bauble", "Flask kalitesini %20'ye çıkararak dolum miktarını/süresini artırır."
        if cls in ("Rings", "Amulets"):
            cat_map = {
                "phys_dps": ("Reaver Catalyst", "Yüzük/Kolye üzerinde Attack modlarını %20'ye kadar güçlendirir."),
                "ele_dps": ("Xoph's Catalyst", "Elemental/Fire hasar ve direnç modlarını %20'ye kadar güçlendirir (veya Tul's / Esh's)."),
                "caster": ("Sibilant Catalyst", "Caster/Büyü modlarını %20'ye kadar güçlendirir."),
                "defence": ("Carapace Catalyst", "Savunma modlarını %20'ye kadar güçlendirir."),
                "life_res": ("Flesh Catalyst", "Can (Life) modlarını %20'ye kadar güçlendirir (veya dirençler için Elemental/Adaptive Catalyst)."),
            }
            return cat_map.get(effective_goal, ("Flesh Catalyst", "Takı kalitesini %20'ye çıkarır."))
        return "Armourer's Scrap", "Kaliteyi %20'ye çıkarır."

    def _pick_runes_for_item(
        self,
        analysis: CraftItemAnalysis,
        effective_goal: str,
        price_map: dict[str, float],
    ) -> list[tuple[str, str, str, str, str]]:
        """(currency_name, budget_tier, action_title, why, synergy) listesi döndürür."""
        cat = analysis.item_category
        if cat == "martial_weapon":
            if effective_goal == "ele_dps":
                return [
                    (
                        "Greater Storm Rune",
                        "budget",
                        "Silaha Düz Elemental Hasar Rünü Tak",
                        "Silah yuvalarına düz Lightning/Fire/Cold hasarı ekler (alternatif: Greater Desert Rune veya Greater Glacial Rune).",
                        "Soul Core of Quipolatl (Attack Speed)",
                    ),
                    (
                        "Soul Core of Quipolatl",
                        "endgame",
                        "Endgame Saldırı Hızı Soul Core'u",
                        "Yuva başına ek Attack Speed kazandırır; yalnızca yüksek iLv silahlarda fiyatına değer.",
                        "",
                    ),
                ]
            iron_price = self._lookup_price("Iron Rune", price_map)
            g_iron_price = self._lookup_price("Greater Iron Rune", price_map)
            # 1.0 ekonomisinde Greater Iron Rune (+%18 Phys) sıkça normal Iron Rune'dan (+%16) ucuz/daha kârlı olabiliyor
            prefer_name = "Greater Iron Rune"
            alt_note = "Normal Iron Rune (+%16 Phys) veya daha ucuzsa Lesser Iron Rune de takılabilir; hayatta kalma için Greater Body Rune (%7 Life Leech) veya Mind Rune (Mana Leech) seçilebilir."
            if iron_price and g_iron_price and iron_price < g_iron_price * 0.85:
                prefer_name = "Iron Rune"
            tier_budget = "budget" if (g_iron_price is None or g_iron_price <= 20.0) else "mid"
            return [
                (
                    prefer_name,
                    tier_budget,
                    "Yuvalara % Fiziksel Hasar Rünü Tak (Soket başına +%18 Phys)",
                    "Her sokete +18% increased Physical Damage verir. 2 sokette toplam +%36 yerel Fiziksel Hasar ile silah pDPS'ini doğrudan sıçratır.",
                    alt_note,
                ),
                (
                    "Perfect Iron Rune",
                    "endgame",
                    "Endgame Soket Yükseltmesi (Soket başına +%20 Phys)",
                    "Yuva başına +%20 Physical Damage + Bonded Fully Broken Armour etkisi verir; yüksek maliyetli olduğundan yalnızca Lv 79+ üst düzey silahlarda önerilir.",
                    "Alternatif endgame: Soul Core of Quipolatl / Azcapa",
                ),
            ]
        if cat == "caster_weapon":
            return [
                (
                    "Greater Iron Rune",
                    "budget",
                    "Asa/Staff Yuvasına +%50 Spell Damage Rünü",
                    "PoE 2 1.0'da Greater Iron Rune Wand/Staff yuvasına +%50 increased Spell Damage verir (bütçe dostu güçlü yükseltme).",
                    "Perfect Iron Rune (+%60 Spell Damage) veya Storm/Desert/Glacial Rune (+%14 Extra Ele)",
                ),
            ]
        if cat in ("armour", "shield"):
            return [
                (
                    "Iron Rune",
                    "budget",
                    "Zırh/Kalkana Savunma veya Direnç Rünü Tak",
                    "Savunma için Iron Rune (+%16 Armour/Evasion/ES), Can için Body Rune, eksik elemental dirençler için Desert/Glacial/Storm Rune (+%18 Direnç) takın.",
                    "Chaos direnci eksiği için: Soul Core of Tacati",
                ),
            ]
        return []

    def _pick_abyss_bone(self, analysis: CraftItemAnalysis) -> tuple[str, str]:
        cat = analysis.item_category
        eff_lvl = _effective_item_level(analysis.item)
        if cat in ("martial_weapon", "caster_weapon", "quiver"):
            family = "Jawbone"
        elif cat in ("armour", "shield"):
            family = "Rib"
        elif cat == "jewellery":
            family = "Collarbone"
        elif cat == "jewel":
            return "Preserved Cranium", "Nadir Jewel'lara Well of Souls ile açılabilir Desecrated mod ekler."
        elif cat == "waystone":
            return "Preserved Vertebrae", "Nadir Waystone'a 6. Desecrated harita modu ekler."
        else:
            return "", ""

        if 0 < eff_lvl <= 64:
            return (
                f"Preserved {family}",
                f"iLv {eff_lvl} <= 64 olduğu için hem Gnawed {family} hem her seviyede çalışan Preserved {family} uygundur (canlı piyasada Preserved daha ucuz olabilir).",
            )
        return (
            f"Preserved {family}",
            f"Eşyaya gizli bir Desecrated mod ekler; Act 2 Well of Souls'ta 3 seçenekten en iyisini seçersiniz. iLv 81+ kusursuz tabanlar için Ancient {family} (min Lv 40 mod) mevcuttur.",
        )

    def _pick_perfect_essence(self, analysis: CraftItemAnalysis, effective_goal: str) -> list[tuple[str, str, str]]:
        """(essence_name, title, why) listesi."""
        cat = analysis.item_category
        low_mods = " ".join(m.clean_text.lower() for m in analysis.item.mods)
        out: list[tuple[str, str, str]] = []
        if cat == "martial_weapon":
            if "attack speed" not in low_mods:
                out.append((
                    "Perfect Essence of Haste",
                    "Garanti Attack Speed Ekle (Rastgele 1 Modu Silip Değiştirir)",
                    "Nadir silaha garanti yüksek Attack Speed verir; ancak mevcut 1 modu rastgele sildiği için mevcut iyi prefix'leri riske atabilir.",
                ))
            if effective_goal == "phys_dps" and "level of all" not in low_mods:
                out.append((
                    "Perfect Essence of Battle",
                    "Garanti +Attack/+Melee Skill Seviyesi Ekle",
                    "Silahta skill seviyesi yoksa garanti yüksek tier skill seviyesi ekler (silahınızda zaten +2 Melee Skills varsa uygulamayın!).",
                ))
            if effective_goal == "phys_dps" and "adds " not in low_mods:
                out.append((
                    "Perfect Essence of Abrasion",
                    "Garanti Düz Fiziksel Hasar Ekle (1 Modu Değiştirir)",
                    "Yüksek tier Adds Physical Damage verir, fakat rastgele 1 modu sildiği için yüksek bütçede Omen of Crystallisation olmadan risklidir.",
                ))
        elif cat == "caster_weapon":
            out.append((
                "Perfect Essence of Sorcery",
                "Garanti Büyü / Mana Modu Ekle (1 Mod Değiştirir)",
                "Asa/Staff üzerinde belirli bir mod grubunu zorlamak için kullanılır (1 rastgele mod siler).",
            ))
        elif cat in ("armour", "shield"):
            out.append((
                "Perfect Essence of Enhancement",
                "Garanti Savunma Modu Ekle (1 Mod Değiştirir)",
                "Zırh üzerinde hedefli savunma modu ekler; mevcut rastgele 1 modu sildiğini unutmayın.",
            ))
        elif cat == "jewellery":
            out.append((
                "Perfect Essence of the Mind",
                "Garanti Kaynak/Direnç Modu Ekle (1 Mod Değiştirir)",
                "Takıya hedefli mod ekler; önceki bir Crafted mod varsa ikinci Essence kullanılamaz.",
            ))
        return out

    def build_craft_plan(
        self,
        item: ParsedItem,
        league: str = "",
        budget_mode: str = "auto",
        goal: str = "auto",
        quotes: list[EconomyQuote] | None = None,
        rates: CurrencyRates | None = None,
    ) -> CraftPlanResult:
        analysis = self.analyze_item(item)
        resolved_league, resolved_rates, price_map = self._build_price_index(league, quotes, rates)

        eff_budget = analysis.item_tier_hint if budget_mode == "auto" else budget_mode
        if budget_mode == "auto":
            # item_tier_hint: leveling/mid/endgame -> budget/mid/endgame
            eff_budget = {"leveling": "budget", "mid": "mid", "endgame": "endgame"}.get(analysis.item_tier_hint, "mid")

        if goal == "auto":
            eff_goal = {
                "physical": "phys_dps",
                "elemental": "ele_dps",
                "caster": "caster",
                "defence": "defence",
            }.get(analysis.damage_profile, "life_res" if analysis.item_category in ("armour", "shield", "jewellery") else "phys_dps")
        else:
            eff_goal = goal

        warnings: list[str] = []
        recs: list[CraftRecommendation] = []
        step = 1

        # 1. Kilitli eşyalar (Corrupted / Mirrored / Sanctified / Currency / Gem)
        if analysis.is_locked:
            warnings.append(analysis.lock_reason)
            return CraftPlanResult(
                analysis=analysis,
                budget_mode=budget_mode,  # type: ignore[arg-type]
                goal=eff_goal,  # type: ignore[arg-type]
                league=resolved_league,
                rates=resolved_rates,
                verdict_headline="Craft yapılamaz — eşya kilitli.",
                safe_total_ex=0.0,
                warnings=warnings,
                recommendations=[],
            )

        # 2. Tanımsız (Unidentified) eşyalar
        if item.unidentified:
            warnings.append(analysis.lock_reason)
            recs.append(
                self._make_rec(
                    step_order=1,
                    phase="immediate",
                    phase_label="İlk Adım",
                    currency_name="Scroll of Wisdom",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Temel",
                    action_title="Eşyayı Tanımla (Scroll of Wisdom)",
                    why="Tanımsız eşyaların gerçek modları görülmeden hiçbir currency uygulanamaz.",
                )
            )
            return CraftPlanResult(
                analysis=analysis,
                budget_mode=budget_mode,  # type: ignore[arg-type]
                goal=eff_goal,  # type: ignore[arg-type]
                league=resolved_league,
                rates=resolved_rates,
                verdict_headline="Önce Scroll of Wisdom ile eşyayı açın.",
                safe_total_ex=recs[0].total_cost_ex or 0.0,
                warnings=warnings,
                recommendations=recs,
            )

        # Bütçe/seviye uyarısı
        eff_lvl = _effective_item_level(item)
        if analysis.item_tier_hint == "leveling":
            lvl_txt = f"Lv {item.req_level or eff_lvl} / iLv {eff_lvl}"
            warnings.append(
                f"Bu eşya seviye atlama (Leveling: {lvl_txt}) bandında. Omen of Light, Omen of Abyssal Echoes veya Perfect Exalted Orb gibi 50+ Ex değerindeki pahalı currency'leri harcamayın; güvenli/ucuz adımlarla güçlendirip 'Yükseltme Bul' ile hazır ilanları kıyaslayın."
            )

        # --- ADIM A: Açılmamış Desecrated Mod varsa EN ÖNCE Well of Souls ---
        if analysis.unrevealed_desecrated:
            goal_mods_hint = {
                "phys_dps": "% Fiziksel Hasar, Düz Fiziksel Hasar, Attack Speed, Crit veya Amanamu/Ulaman hasar modları",
                "ele_dps": "Düz Elemental Hasar, Attack Speed, Elemental Penetration veya Crit modları",
                "caster": "Spell Damage, Cast Speed, +Skill Seviyesi veya Extra Elemental Damage",
                "defence": "Maximum Life, %/# Savunma veya eksik Elemental/Chaos Direnci",
                "life_res": "Maximum Life, Dirençler veya ana stat",
            }.get(eff_goal, "build'inize en uygun DPS/hayatta kalma modu")
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="immediate",
                    phase_label="1. Öncelik (Ücretsiz)",
                    currency_name="Well of Souls",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Abyss",
                    action_title="Act 2 Well of Souls'ta Gizli Desecrated Modu Aç",
                    why=f"Üzerinde zaten açılmamış bir Desecrated mod var — yeni kemik (Jawbone/Rib) harcamana gerek yok. Act 2 (The Mastodon Badlands → Well of Souls) sunağına koyup çıkacak 3 moddan en iyisini seç ({goal_mods_hint}).",
                    synergy_with="Exalted Orb'ları Well of Souls seçiminden SONRA bas; seçtiğin mod Prefix/Suffix durumunu netleştirir.",
                )
            )
            step += 1

            echo_price = self._lookup_price("Omen of Abyssal Echoes", price_map)
            echo_warn = "Yüksek fiyatlı Ritual/Abyss Omen'i: yalnızca Endgame/çok değerli tabanlarda kullanın!"
            if echo_price and echo_price >= 50:
                echo_warn = f"Canlı piyasa fiyatı ~{echo_price:.0f} Ex! Seviye atlama / orta düzey bir tabanda asla önerilmez."
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="abyss",
                    phase_label="Abyss Yedeği (Opsiyonel)",
                    currency_name="Omen of Abyssal Echoes",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="endgame",
                    category_tag="Abyss Omen",
                    action_title="Well of Souls Seçeneklerini 1 Kez Yenile (3 → 6 Seçenek)",
                    why="Çantada aktifken Well of Souls'ta gelen 3 seçenek kötü çıkarsa tamamını 1 kez yeniden çektirir.",
                    warning=echo_warn,
                )
            )
            step += 1

        # --- ADIM B: Kesin ve Güvenli Temel Güçlendirme (Quality + Soket + Rune) ---
        if analysis.can_quality_socket and analysis.missing_quality > 0:
            q_curr, q_why = self._pick_quality_currency(analysis, eff_goal)
            qty = analysis.missing_quality if (item.item_class or "") in ("Rings", "Amulets") else math.ceil(analysis.missing_quality / 4.0)
            if item.weapon and analysis.item_category == "martial_weapon":
                q_why = (
                    f"{q_why} Mevcut Fiziksel DPS: {item.weapon.phys_dps:.1f} → %20 Quality sonrası: {item.weapon.pdps_q20:.1f} pDPS "
                    f"(Toplam {item.weapon.total_dps_q20:.1f} DPS)."
                )
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="immediate",
                    phase_label="Garanti Güçlendirme",
                    currency_name=q_curr,
                    price_map=price_map,
                    quantity=qty,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Kalite",
                    action_title=f"Kaliteyi %{analysis.current_quality} → %{analysis.max_quality} Yap ({qty}x {q_curr})",
                    why=q_why,
                )
            )
            step += 1

        if analysis.can_quality_socket and analysis.missing_sockets > 0:
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="immediate",
                    phase_label="Garanti Güçlendirme",
                    currency_name="Artificer's Orb",
                    price_map=price_map,
                    quantity=analysis.missing_sockets,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Soket",
                    action_title=f"Eksik {analysis.missing_sockets} Rune Soketini Aç ({analysis.current_sockets}/{analysis.max_sockets})",
                    why=f"Bu eşya {analysis.max_sockets} Rune/Soul Core yuvası taşıyabilir. Soket açmak tamamen risksizdir ve üzerine yeni Rune/Soul Core takılarak değiştirilebilir.",
                )
            )
            step += 1

        empty_or_missing_sockets = max(0, analysis.max_sockets - analysis.filled_rune_mods)
        if analysis.can_quality_socket and analysis.max_sockets > 0 and (analysis.missing_sockets > 0 or empty_or_missing_sockets > 0):
            rune_qty = max(1, empty_or_missing_sockets)
            for r_name, r_tier, r_title, r_why, r_syn in self._pick_runes_for_item(analysis, eff_goal, price_map):
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="immediate",
                        phase_label="Garanti Güçlendirme" if r_tier != "endgame" else "Endgame Soketi",
                        currency_name=r_name,
                        price_map=price_map,
                        quantity=rune_qty,
                        risk="safe",
                        budget_tier=r_tier,
                        category_tag="Rune / Core",
                        action_title=f"{rune_qty}x {r_name} — {r_title}",
                        why=r_why,
                        warning="Yüksek maliyetli Endgame soketi — pahalı bir eşya değilse alt tier Rune tercih edin." if r_tier == "endgame" else "",
                        synergy_with=r_syn,
                    )
                )
                step += 1

        # --- ADIM C: Unique Eşyalar ---
        if item.rarity == "Unique":
            if not analysis.highlights:
                pass
            if eff_budget == "endgame":
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="reroll",
                        phase_label="Stat Roll Yenileme",
                        currency_name="Divine Orb",
                        price_map=price_map,
                        quantity=1,
                        risk="medium",
                        budget_tier="endgame",
                        category_tag="Currency",
                        action_title="Unique Roll Aralıklarını Yeniden Çek (Divine Orb)",
                        why="Mevcut modların sayısal değerlerini (roll) aralık içinde yeniden zarlar. Yalnızca eşya taban değeri Divine Orb fiyatının katlarıysa kullanın.",
                        warning="Düşük roll gelebilir ve eşya değerinden pahalı olabilir!",
                    )
                )
                step += 1
            if analysis.can_quality_socket:
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="finish",
                        phase_label="En Son Adım (Riskli)",
                        currency_name="Vaal Orb",
                        price_map=price_map,
                        quantity=1,
                        risk="high",
                        budget_tier="budget",
                        category_tag="Corrupt",
                        action_title="Son Corrupt Denemesi (Vaal Orb)",
                        why="Ekstra soket veya Corrupted implicit çıkarabilir — AMA Unique üzerindeki roll'ları da bozabilir. Daima kalite ve soketlerden SONRA basın.",
                        warning="Eşyayı Corrupted yapar ve geri döndürülemez!",
                    )
                )
                step += 1

            safe_total = sum(
                r.total_cost_ex or 0.0
                for r in recs
                if r.risk == "safe" and r.budget_tier != "endgame"
            )
            return CraftPlanResult(
                analysis=analysis,
                budget_mode=budget_mode,  # type: ignore[arg-type]
                goal=eff_goal,  # type: ignore[arg-type]
                league=resolved_league,
                rates=resolved_rates,
                verdict_headline="Unique eşya: Exalted/Essence/Bone basılamaz — Kalite, Soket/Rune ve son aşamada Vaal Orb.",
                safe_total_ex=round(safe_total, 2),
                warnings=warnings,
                recommendations=recs,
            )

        # --- ADIM D: Normal (Beyaz) Eşyalar ---
        if item.rarity == "Normal":
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Nadirliğe Çevir",
                    currency_name="Orb of Alchemy",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Currency",
                    action_title="Doğrudan 4 Modlu Rare Yap (Orb of Alchemy)",
                    why="Beyaz tabanı tek tıkla 4 rastgele modlu Sarı (Rare) eşyaya çevirir; yeni başlayan ve hızlı leveling craft'ı için en pratik yoldur.",
                )
            )
            step += 1
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Alternatif Başlangıç",
                    currency_name="Orb of Transmutation",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Currency",
                    action_title="Magic Başlangıç (Transmutation → Augmentation → Regal / Greater Essence)",
                    why="Hedefli craft için önce Transmutation + Augmentation ile 1 iyi prefix/suffix arayın; beğenirseniz Regal Orb veya hedefli Greater Essence ile Rare yapın.",
                    synergy_with="PoE 2 kuralı: Bir eşyada yalnızca 1 Crafted (Essence) mod olabilir. Sonradan Perfect Essence kullanacaksanız Essence yerine Regal Orb basın.",
                )
            )
            step += 1

        # --- ADIM E: Magic (Mavi) Eşyalar ---
        if item.rarity == "Magic":
            if analysis.open_affixes > 0:
                aug_curr = "Greater Orb of Augmentation" if eff_lvl >= 44 and eff_budget != "budget" else "Orb of Augmentation"
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="expand",
                        phase_label="2. Mavi Modu Ekle",
                        currency_name=aug_curr,
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="budget",
                        category_tag="Currency",
                        action_title=f"Boş Magic Slota Mod Ekle ({aug_curr})",
                        why="Magic eşyadaki 2. boş affix yuvasını doldurur." + (" Greater Orb of Augmentation en az Mod Lv 44 garanti eder." if "Greater" in aug_curr else ""),
                    )
                )
                step += 1

            regal_curr = "Greater Regal Orb" if eff_lvl >= 35 and eff_budget != "budget" else "Regal Orb"
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Rare'a Yükselt",
                    currency_name=regal_curr,
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Currency",
                    action_title=f"Magic Eşyayı Rare Yap ({regal_curr})",
                    why="Mevcut mavi modları koruyup 1 rastgele mod ekleyerek Sarı (Rare) eşyaya yükseltir. Ardından Exalted Orb ve Abyssal Bone kullanılabilir.",
                    synergy_with="İpucu: İleride Perfect Essence basmayacaksanız Greater Essence ile garantili bir mod (örn. Greater Essence of Abrasion) basarak da Rare yapabilirsiniz (eşyada en fazla 1 Essence mod bulunur).",
                )
            )
            step += 1

            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="reroll",
                    phase_label="Mevcut Modlar Kötüyse",
                    currency_name="Orb of Alchemy",
                    price_map=price_map,
                    quantity=1,
                    risk="high",
                    budget_tier="budget",
                    category_tag="Currency",
                    action_title="Mavi Modları Sıfırlayıp 4 Modlu Rare Yap (Orb of Alchemy)",
                    why="Mevcut Magic modları zayıfsa tümünü sıfırlayıp tabana yeni 4 modlu Rare şansı verir.",
                    warning="Mevcut mavi modların tamamını silip yenilerini üretir!",
                )
            )
            step += 1

        # --- ADIM F: Rare (Sarı) Eşyalar — Boş Slota Exalted + Synergy Omenleri ---
        if item.rarity == "Rare" and analysis.open_affixes > 0:
            open_cnt = analysis.open_affixes
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Boş Yuvaları Doldur",
                    currency_name="Exalted Orb",
                    price_map=price_map,
                    quantity=open_cnt,
                    risk="safe",
                    budget_tier="budget",
                    category_tag="Currency",
                    action_title=f"Boş {open_cnt} Slota Rastgele Yeni Mod Ekle ({open_cnt}x Exalted Orb)",
                    why=(
                        f"Mevcut {analysis.occupied_affixes}/{analysis.max_affixes} slot dolu, {open_cnt} boş yuva var. Exalted Orb mevcut güçlü modlarınıza DOKUNMADAN yeni rastgele modlar ekler."
                        + (" Önce Well of Souls'ta Desecrated modu açıp sonra basın!" if analysis.unrevealed_desecrated else "")
                    ),
                    synergy_with=f"Mevcut dağılım: {analysis.prefix_count} Prefix · {analysis.suffix_count} Suffix"
                    + (f" (+{analysis.unknown_side_count} açılmamış/belirsiz)" if analysis.unknown_side_count else ""),
                )
            )
            step += 1

            g_qty = min(open_cnt, 2)
            g_note = "En az Mod Lv 35 garanti eder; %Phys/Attack Speed gibi modlarda çöp Tier-8 gelmesini engeller."
            if 0 < eff_lvl < 35:
                g_note += f" (Not: iLv {eff_lvl} < 35 olduğu için mevcut üst sınır iLv ile sınırlıdır; normal Exalted Orb daha ekonomiktir.)"
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Orta Bütçe Exalt",
                    currency_name="Greater Exalted Orb",
                    price_map=price_map,
                    quantity=g_qty,
                    risk="safe",
                    budget_tier="mid",
                    category_tag="Tiered Orb",
                    action_title=f"Daha Yüksek Tier Mod Şansı ({g_qty}x Greater Exalted Orb)",
                    why=g_note,
                    synergy_with="2 boş slot varsa 'Omen of Greater Exaltation' ile tek orb'dan 2 mod alabilirsiniz.",
                )
            )
            step += 1

            p_warn = "Yüksek fiyatlı (~200+ Ex) endgame orb'u — yalnızca iLv 78+ çok güçlü tabanlarda mantıklıdır."
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="expand",
                    phase_label="Endgame Exalt",
                    currency_name="Perfect Exalted Orb",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="endgame",
                    category_tag="Tiered Orb",
                    action_title="En Az Lv 50 Mod Garantisi (Perfect Exalted Orb)",
                    why="Yalnızca Modifier Level 50+ yüksek tier modları çeker.",
                    warning=p_warn,
                )
            )
            step += 1

            if open_cnt >= 2:
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="expand",
                        phase_label="Omen Sinerjisi",
                        currency_name="Omen of Greater Exaltation",
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="mid",
                        category_tag="Ritual Omen",
                        action_title="Tek Exalt ile 2 Mod Çek (Omen of Greater Exaltation)",
                        why="En az 2 boş slot varken sonraki Exalted Orb'un aynı anda 2 mod eklemesini sağlar (Greater veya Perfect Exalted Orb ile büyük tasarruf sağlar; 1 Exalted basarken değmez).",
                    )
                )
                step += 1

            if analysis.prefix_count < 3 and eff_goal in ("phys_dps", "ele_dps", "caster"):
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="expand",
                        phase_label="Omen Yönlendirme",
                        currency_name="Omen of Sinistral Exaltation",
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="mid",
                        category_tag="Ritual Omen",
                        action_title="Sonraki Exalt'ı Sadece PREFIX'e Zorla (Sinistral = Prefix)",
                        why="Silahta %Fiziksel/Elemental/Flat Hasar veya zırhta Can/Savunma modları Prefix'tir. Sonraki Exalted Orb'un kesinlikle Prefix çekmesini sağlar.",
                    )
                )
                step += 1
            elif analysis.suffix_count < 3:
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="expand",
                        phase_label="Omen Yönlendirme",
                        currency_name="Omen of Dextral Exaltation",
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="mid",
                        category_tag="Ritual Omen",
                        action_title="Sonraki Exalt'ı Sadece SUFFIX'e Zorla (Dextral = Suffix)",
                        why="Attack Speed, Crit Chance, +Skill Seviyesi ve Dirençler Suffix yuvasındadır. Sonraki Exalt'ı Suffix'e kilitler.",
                    )
                )
                step += 1

            if (item.item_class or "") in ("Rings", "Amulets"):
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="expand",
                        phase_label="Takı Catalyst Omeni",
                        currency_name="Omen of Catalysing Exaltation",
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="mid",
                        category_tag="Ritual Omen",
                        action_title="Catalyst Kalitesini Tüketip Benzer Mod Çek (Omen of Catalysing Exaltation)",
                        why="Yüzük/Kolyedeki %20 Catalyst kalitesini tüketerek sonraki Exalted Orb'un aynı tür (Life/Attack/Res) mod ekleme ihtimalini çok artırır.",
                    )
                )
                step += 1

        # --- ADIM G: Rare Eşyalarda Abyss / Desecration (Kemikler & Abyss Omenleri) ---
        if item.rarity == "Rare" and not analysis.has_desecrated:
            bone_name, bone_why = self._pick_abyss_bone(analysis)
            if bone_name:
                bone_why_full = bone_why
                if analysis.open_affixes == 0:
                    bone_why_full += " DİKKAT: 6/6 mod doluysa kemik rastgele 1 modu silip yerine Desecrated mod koyar!"
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="abyss",
                        phase_label="Abyss Craft",
                        currency_name=bone_name,
                        price_map=price_map,
                        quantity=1,
                        risk="safe" if analysis.open_affixes > 0 else "medium",
                        budget_tier="budget",
                        category_tag="Abyssal Bone",
                        action_title=f"Desecrated Mod Ekle → Well of Souls'ta Seç ({bone_name})",
                        why=bone_why_full,
                        warning="6/6 doluysa rastgele 1 modu siler! Öncesinde boş slot varken uygulamak en güvenlisidir." if analysis.open_affixes == 0 else "",
                        synergy_with="Amanamu/Ulaman/Kurgal modları için ucuz Omen of the Liege / Sovereign / Blackblooded ile kombine edilebilir.",
                    )
                )
                step += 1

                if analysis.item_category in ("martial_weapon", "caster_weapon", "jewellery"):
                    if eff_goal in ("phys_dps", "ele_dps"):
                        recs.append(
                            self._make_rec(
                                step_order=step,
                                phase="abyss",
                                phase_label="Abyss Faction Omeni",
                                currency_name="Omen of the Liege",
                                price_map=price_map,
                                quantity=1,
                                risk="safe",
                                budget_tier="budget",
                                category_tag="Abyss Omen",
                                action_title="Amanamu Havuzu Garantisi (Omen of the Liege)",
                                why="Çok ucuz maliyetle Well of Souls açılımında saldırı/fiziksel odaklı özel Amanamu Desecrated modunu garanti eder (alternatif: Omen of the Sovereign / Ulaman).",
                            )
                        )
                        step += 1

                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="abyss",
                        phase_label="Abyss Yönlendirme",
                        currency_name="Omen of Sinistral Necromancy",
                        price_map=price_map,
                        quantity=1,
                        risk="safe",
                        budget_tier="endgame",
                        category_tag="Abyss Omen",
                        action_title="Kemiği Kesinlikle Prefix/Suffix'e Zorla (Sinistral / Dextral Necromancy)",
                        why="Sinistral Necromancy Prefix'e (hasar/can), Dextral Necromancy Suffix'e (hız/crit/direnç) kilitler.",
                        warning="Pahalı Omen: yalnızca değerli endgame tabanlarda kullanın.",
                    )
                )
                step += 1

        elif item.rarity == "Rare" and analysis.has_desecrated:
            # Zaten Desecrated mod varsa kurtarma seçeneğini göster (endgame uyarılı)
            light_why = (
                "Eğer Well of Souls açılımındaki 3 seçenek de işinize yaramazsa, Omen of Light aktifken Orb of Annulment SADECE Desecrated modu siler (diğer modlarınıza dokunmaz); böylece tekrar Bone basabilirsiniz."
                if analysis.unrevealed_desecrated
                else "Omen of Light aktifken Orb of Annulment SADECE Desecrated modu siler, diğer modlarınıza dokunmaz; böylece yeniden Bone basabilirsiniz."
            )
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="abyss",
                    phase_label="Desecrated Kurtarma",
                    currency_name="Omen of Light",
                    price_map=price_map,
                    quantity=1,
                    risk="safe",
                    budget_tier="endgame",
                    category_tag="Abyss Omen",
                    action_title="Kötü Çıkan Desecrated Modu Güvenle Sil (Omen of Light + Annul)",
                    why=light_why,
                    warning="Aşırı pahalı (genelde 1000+ Ex / 5-10+ Divine)! Yalnızca mirror/endgame silahlarda değer; leveling eşyada asla kullanmayın.",
                )
            )
            step += 1

        # --- ADIM H: Hedefli Perfect Essence Seçenekleri (Rare, henüz Crafted yoksa) ---
        if item.rarity == "Rare" and not analysis.has_crafted:
            ess_list = self._pick_perfect_essence(analysis, eff_goal)
            for e_name, e_title, e_why in ess_list[:2]:
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="target",
                        phase_label="Hedefli Essence",
                        currency_name=e_name,
                        price_map=price_map,
                        quantity=1,
                        risk="high",
                        budget_tier="endgame" if "Battle" in e_name else "mid",
                        category_tag="Perfect Essence",
                        action_title=f"{e_name} — {e_title}",
                        why=e_why,
                        warning="DİKKAT: Perfect Essence Rare eşyadan RASTGELE 1 modu silip kendi modunu yazar! Değerli bir modu silmemek için Omen of Sinistral/Dextral Crystallisation gerekir.",
                        synergy_with="Prefix silmek için Omen of Sinistral Crystallisation; Suffix silmek için Omen of Dextral Crystallisation.",
                    )
                )
                step += 1

        # --- ADIM I: Yeniden Zarlama / Kurtarma (Chaos / Whittling / Fracturing / Divine) ---
        if item.rarity == "Rare":
            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="reroll",
                    phase_label="Riskli Değişim",
                    currency_name="Chaos Orb",
                    price_map=price_map,
                    quantity=1,
                    risk="high",
                    budget_tier="mid",
                    category_tag="Currency",
                    action_title="Rastgele 1 Modu Başkasıyla Değiştir (Chaos Orb)",
                    why="PoE 2'de Chaos Orb eşyayı tamamen sıfırlamaz; SADECE 1 mevcut modu rastgele silip yerine yeni 1 mod yazar. Çöp modların temizlenmesinde kullanılır.",
                    warning="RİSK: İyi bir modu da (+2 Melee Skills veya yüksek %Phys gibi) silebilir!",
                    synergy_with="Endgame'de en düşük mod seviyesini hedeflemek için Omen of Whittling veya sadece Prefix/Suffix için Sinistral/Dextral Erasure ile birleştirilir.",
                )
            )
            step += 1

            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="reroll",
                    phase_label="Endgame Hedefli Silme",
                    currency_name="Omen of Whittling",
                    price_map=price_map,
                    quantity=1,
                    risk="medium",
                    budget_tier="endgame",
                    category_tag="Ritual Omen",
                    action_title="En Düşük Seviyeli Modu Hedefle (Omen of Whittling + Chaos Orb)",
                    why="Bir sonraki Chaos Orb'un eşyadaki en düşük mod seviyesine sahip (genellikle en zayıf) modu değiştirme olasılığını kontrol altına alır.",
                    warning="Çok pahalı endgame Omen'i (~500+ Ex); düşük/orta eşyalarda kullanmayın.",
                )
            )
            step += 1

            fracturable_cnt = sum(1 for m in item.mods if m.origin in (ModOrigin.EXPLICIT, ModOrigin.CRAFTED))
            if not analysis.has_fractured and fracturable_cnt >= 4:
                recs.append(
                    self._make_rec(
                        step_order=step,
                        phase="reroll",
                        phase_label="Endgame Kilitleme",
                        currency_name="Fracturing Orb",
                        price_map=price_map,
                        quantity=1,
                        risk="high",
                        budget_tier="endgame",
                        category_tag="Currency",
                        action_title="En İyi Modu Kalıcı Kilitle (Fracturing Orb)",
                        why="En az 4 fracturable modu bulunan nadir eşyada rastgele 1 modu kalıcı olarak kilitler (sonraki Chaos/Annul denemelerinde korunur). Desecrated modlar fracture edilemez.",
                        warning="Rastgele 1/4–1/6 şansla kilitler ve maliyeti yüksektir.",
                    )
                )
                step += 1

        # --- ADIM J: Son Aşama (Quality Overcap / Sanctification / Vaal Orb) ---
        if analysis.can_quality_socket and item.rarity == "Rare":
            if eff_budget == "endgame":
                infuser = {
                    "martial_weapon": "Vaal Blacksmith's Infuser",
                    "caster_weapon": "Vaal Arcanist's Infuser",
                    "armour": "Vaal Armourer's Infuser",
                    "shield": "Vaal Armourer's Infuser",
                    "jewellery": "Vaal Catalysing Infuser",
                }.get(analysis.item_category, "")
                if infuser:
                    recs.append(
                        self._make_rec(
                            step_order=step,
                            phase="finish",
                            phase_label="Endgame Son Dokunuş",
                            currency_name=infuser,
                            price_map=price_map,
                            quantity=1,
                            risk="high",
                            budget_tier="endgame",
                            category_tag="Vaal Quality",
                            action_title=f"Kaliteyi %20 Üzerine Zorla ({infuser})",
                            why="Kaliteyi %20 sınırının üzerine (%30-%50 tavanına kadar) itebilir, ancak eşyayı bozma/corrupt riski taşır.",
                            warning="Tüm diğer craft adımları tamamen bittikten SONRA kullanın!",
                        )
                    )
                    step += 1

            recs.append(
                self._make_rec(
                    step_order=step,
                    phase="finish",
                    phase_label="En Son Adım (Riskli)",
                    currency_name="Vaal Orb",
                    price_map=price_map,
                    quantity=1,
                    risk="high",
                    budget_tier="budget",
                    category_tag="Corrupt",
                    action_title="Final Corrupt Denemesi (Vaal Orb)",
                    why="Yalnızca her şey (Well of Souls, Quality %20, tüm Soket & Rune'lar, tüm Exalt yuvaları) bittikten SONRA basılır. +1 ekstra soket veya Corrupted Enchant şansı verir.",
                    warning="RİSK: Modları tamamen bozabilir ve eşyayı Corrupted (kalıcı kilitli) yapar!",
                )
            )
            step += 1

        # Güvenli temel maliyet (mutually-exclusive üst tier alternatifleri çift saymadan)
        if eff_budget == "endgame":
            safe_total = sum(
                r.total_cost_ex or 0.0
                for r in recs
                if r.risk == "safe" and (r.budget_tier != "endgame" or r.currency_name in ("Perfect Exalted Orb", "Perfect Iron Rune"))
            )
        else:
            safe_total = sum(
                r.total_cost_ex or 0.0
                for r in recs
                if r.risk == "safe" and r.budget_tier == "budget"
            )

        # Özet karar cümlesi
        if analysis.unrevealed_desecrated:
            verdict = (
                f"1) Act 2 Well of Souls'ta aç · 2) Kalite & Soket + Rune · 3) {analysis.open_affixes}x Exalted Orb"
                if analysis.open_affixes > 0
                else "1) Act 2 Well of Souls'ta aç · 2) Kalite & Soket + Rune"
            )
        elif item.rarity == "Rare" and analysis.open_affixes > 0:
            verdict = f"Önce Kalite (%20) & Soket/Rune · ardından {analysis.open_affixes} boş yuvaya Exalted" + (" + Abyssal Bone" if not analysis.has_desecrated else "")
        elif item.rarity == "Rare":
            verdict = "Tüm affix yuvaları dolu — önce Kalite (%20) & Soket/Rune tamamlayın; zayıf modları Chaos/Whittling veya Abyssal Bone ile geliştirin."
        elif item.rarity == "Magic":
            verdict = "Önce Kalite & Soket → boşsa Augmentation → Regal Orb (veya Greater Essence) ile Rare yapın."
        elif item.rarity == "Normal":
            verdict = "Önce Kalite (%20) & Soket açın → ardından Orb of Alchemy (veya Transmutation + Regal) ile Rare yapın."
        else:
            verdict = "Güvenli adımları takip edin."

        return CraftPlanResult(
            analysis=analysis,
            budget_mode=budget_mode,  # type: ignore[arg-type]
            goal=eff_goal,  # type: ignore[arg-type]
            league=resolved_league,
            rates=resolved_rates,
            verdict_headline=verdict,
            safe_total_ex=round(safe_total, 2),
            warnings=warnings,
            recommendations=recs,
        )
