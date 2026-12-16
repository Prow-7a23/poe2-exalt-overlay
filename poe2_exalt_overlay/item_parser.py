"""Path of Exile 2 (Ctrl+C / Ctrl+Alt+C) eşya metni ayrıştırıcısı."""

from __future__ import annotations

import re
from typing import Iterable

from .models import ArmourStats, ItemMod, ModOrigin, ParsedItem, WeaponStats

_PROP_NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)")
_RANGE_PAIR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)")
_ELE_PART_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)(?:\s*\((fire|cold|lightning|augmented)\))?",
    re.IGNORECASE,
)
_INLINE_ROLL_RE = re.compile(
    r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)(?:-(-?\d+(?:\.\d+)?))?\)"
)
_ADV_HEADER_RE = re.compile(
    r'^\{\s*(Prefix|Suffix|Implicit|Desecrated|Fractured|Crafted|Unique|Enchant)?\s*Modifier'
    r'(?:\s+"([^"]*)")?'
    r'(?:\s+\(Tier:\s*(\d+)\))?'
    r'.*\}$',
    re.IGNORECASE,
)
_ORIGIN_TAG_RE = re.compile(
    r"\s*\((implicit|rune|augment|enchant|fractured|desecrated|crafted)\)\s*$",
    re.IGNORECASE,
)
_SCALAR_VAL_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")

_SKIP_BLOCK_PREFIXES = (
    "Requirements:",
    "Note:",
    "Place into ",
    "Right click ",
    "Shift click ",
    "Ctrl click ",
    "Can only be socketed",
    "Sockets into ",
    "Hold ",
)

_CURRENCY_ITEM_CLASSES = {
    "Stackable Currency",
    "Socketable",
    "Augment",
    "Runes",
    "Soul Cores",
    "Omen",
    "Omens",
    "Essence",
    "Essences",
    "Catalyst",
    "Catalysts",
    "Delirium Instillation",
    "Delirium Instillations",
    "Map Fragments",
    "Pinnacle Keys",
    "Expedition Currency",
    "Uncut Skill Gems",
    "Uncut Support Gems",
    "Uncut Spirit Gems",
    "Skill Gems",
    "Support Gems",
}

_MOD_KEYWORD_PREFIXES = (
    "+",
    "-",
    "Grants ",
    "Allocates ",
    "Cannot ",
    "Can ",
    "Always ",
    "Never ",
    "Gain ",
    "Skills ",
    "Attacks ",
    "Spells ",
    "Your ",
    "Enemies ",
    "All ",
    "Has ",
    "Deal ",
    "Take ",
    "Adds ",
    "Trigger ",
    "Unaffected ",
    "Socketed ",
    "Modifiers ",
    "Projectiles ",
    "Minions ",
    "Hits ",
    "Critical ",
    "Recover ",
    "Regenerate ",
    "Leech ",
)


def _strip_roll_ranges(line: str) -> tuple[str, float | None, float | None]:
    """Ctrl+Alt+C içindeki 155(155-169) aralıklarını temizler."""
    mins: list[float] = []
    maxs: list[float] = []

    def _repl(match: re.Match[str]) -> str:
        val_str = match.group(1)
        lo_str = match.group(2)
        hi_str = match.group(3) or lo_str
        try:
            mins.append(float(lo_str))
            maxs.append(float(hi_str))
        except ValueError:
            pass
        return val_str

    cleaned = _INLINE_ROLL_RE.sub(_repl, line)
    if len(mins) == 1:
        return cleaned, mins[0], maxs[0]
    return cleaned, None, None


def _detect_origin(line: str, header_affix: str | None) -> tuple[str, ModOrigin]:
    m = _ORIGIN_TAG_RE.search(line)
    if m:
        tag = m.group(1).lower()
        stripped = line[: m.start()].strip()
        if tag == "implicit":
            return stripped, ModOrigin.IMPLICIT
        if tag in ("rune", "augment"):
            return stripped, ModOrigin.RUNE
        if tag == "enchant":
            return stripped, ModOrigin.ENCHANT
        if tag == "fractured":
            return stripped, ModOrigin.FRACTURED
        if tag == "desecrated":
            return stripped, ModOrigin.DESECRATED
        if tag == "crafted":
            return stripped, ModOrigin.CRAFTED
    if header_affix:
        ha = header_affix.lower()
        if ha == "implicit":
            return line, ModOrigin.IMPLICIT
        if ha == "enchant":
            return line, ModOrigin.ENCHANT
        if ha == "fractured":
            return line, ModOrigin.FRACTURED
        if ha == "desecrated":
            return line, ModOrigin.DESECRATED
        if ha == "crafted":
            return line, ModOrigin.CRAFTED
    return line, ModOrigin.EXPLICIT


def _looks_like_mod(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if any(char.isdigit() for char in s) or "%" in s:
        return True
    return s.startswith(_MOD_KEYWORD_PREFIXES)


def _should_skip_block(lines: list[str]) -> bool:
    if not lines:
        return True
    first = lines[0].strip()
    if first.startswith(_SKIP_BLOCK_PREFIXES):
        return True
    if first in ("Corrupted", "Unidentified", "Mirrored"):
        return True
    # İpucu/açıklama blokları (örn. Skill/Rune/Currency açıklama metinleri)
    joined = " ".join(lines)
    if (
        "Socket into" in joined
        or "Place into an empty" in joined
        or "Right click this item" in joined
        or "Ctrl+Alt+Click" in joined
    ):
        return True
    return False


def _is_property_line(line: str) -> bool:
    prefixes = (
        "Quality:",
        "Item Level:",
        "Level:",
        "Stack Size:",
        "Sockets:",
        "Physical Damage:",
        "Elemental Damage:",
        "Fire Damage:",
        "Cold Damage:",
        "Lightning Damage:",
        "Chaos Damage:",
        "Critical Hit Chance:",
        "Critical Strike Chance:",
        "Attacks per Second:",
        "Weapon Range:",
        "Armour:",
        "Evasion Rating:",
        "Energy Shield:",
        "Chance to Block:",
        "Block chance:",
        "Spirit:",
        "Reload Time:",
        "Ward:",
        "Limited to:",
        "Radius:",
        "Area Level:",
        "Waystone Tier:",
        "Monster Pack Size:",
        "Item Rarity:",
        "Item Quantity:",
    )
    return line.startswith(prefixes)


def _avg_range(line: str) -> float:
    m = _RANGE_PAIR_RE.search(line)
    if not m:
        return 0.0
    return (float(m.group(1)) + float(m.group(2))) / 2.0


def _first_float(line: str) -> float:
    m = _PROP_NUM_RE.search(line)
    return float(m.group(1)) if m else 0.0


def _compute_pseudo_totals(mods: Iterable[ItemMod]) -> dict[str, float]:
    total_life = 0.0
    fire_res = 0.0
    cold_res = 0.0
    light_res = 0.0
    chaos_res = 0.0
    all_ele_res = 0.0
    str_val = 0.0
    dex_val = 0.0
    int_val = 0.0
    all_attr = 0.0

    for mod in mods:
        txt = mod.clean_text.strip()
        m_life = re.fullmatch(r"\+?(\d+(?:\.\d+)?)\s+to maximum Life", txt, re.IGNORECASE)
        if m_life:
            total_life += float(m_life.group(1))
            continue

        m_res = re.fullmatch(
            r"\+?(\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+Resistance",
            txt,
            re.IGNORECASE,
        )
        if m_res:
            val = float(m_res.group(1))
            kind = m_res.group(2).lower()
            if kind == "fire":
                fire_res += val
            elif kind == "cold":
                cold_res += val
            elif kind == "lightning":
                light_res += val
            elif kind == "chaos":
                chaos_res += val
            continue

        m_all_ele = re.fullmatch(
            r"\+?(\d+(?:\.\d+)?)%\s+to\s+all\s+Elemental\s+Resistances",
            txt,
            re.IGNORECASE,
        )
        if m_all_ele:
            all_ele_res += float(m_all_ele.group(1))
            continue

        m_attr = re.fullmatch(
            r"\+?(\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence|all Attributes)",
            txt,
            re.IGNORECASE,
        )
        if m_attr:
            val = float(m_attr.group(1))
            kind = m_attr.group(2).lower()
            if kind == "strength":
                str_val += val
            elif kind == "dexterity":
                dex_val += val
            elif kind == "intelligence":
                int_val += val
            else:
                all_attr += val

    ele_sum = fire_res + cold_res + light_res + (all_ele_res * 3.0)
    all_res_sum = ele_sum + chaos_res
    attr_sum = str_val + dex_val + int_val + (all_attr * 3.0)

    totals: dict[str, float] = {}
    if total_life > 0:
        totals["total_life"] = round(total_life, 1)
    if ele_sum > 0:
        totals["total_ele_res"] = round(ele_sum, 1)
    if all_res_sum > 0:
        totals["total_all_res"] = round(all_res_sum, 1)
    if attr_sum > 0:
        totals["total_attributes"] = round(attr_sum, 1)
    return totals


def parse_item_text(raw_text: str) -> ParsedItem:
    """Path of Exile 2 panoya kopyalanan eşya metnini yapılandırılmış ParsedItem'e dönüştürür."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise ValueError("Eşya metni boş.")

    raw_blocks = [
        [ln.strip() for ln in block.split("\n") if ln.strip()]
        for block in normalized.split("--------")
    ]
    blocks = [b for b in raw_blocks if b]
    if not blocks:
        raise ValueError("Geçerli eşya bloğu bulunamadı.")

    item = ParsedItem(raw_text=normalized)

    # 1. Üst başlık bloğu
    header_lines: list[str] = []
    for line in blocks[0]:
        if line.startswith("Item Class:"):
            item.item_class = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            item.rarity = line.split(":", 1)[1].strip()
        else:
            header_lines.append(line)

    # Durum bayraklarını önceden tara
    for block in blocks[1:]:
        for line in block:
            if line == "Corrupted":
                item.corrupted = True
            elif line == "Unidentified":
                item.unidentified = True
            elif line == "Mirrored":
                item.mirrored = True

    if item.rarity in ("Rare", "Unique"):
        if len(header_lines) >= 2 and not item.unidentified:
            item.name = header_lines[0]
            item.base_type = header_lines[1]
        elif header_lines:
            item.base_type = header_lines[0]
            item.name = "" if item.unidentified else header_lines[0]
    else:
        if header_lines:
            item.base_type = header_lines[0]
            if (
                item.rarity in ("Currency", "Gem")
                or item.item_class in _CURRENCY_ITEM_CLASSES
                or "Rune" in item.base_type
                or "Soul Core" in item.base_type
            ):
                item.name = header_lines[0]

    # 2. Özellikler ve mod blokları
    phys_avg = 0.0
    fire_avg = 0.0
    cold_avg = 0.0
    light_avg = 0.0
    ele_avg = 0.0
    chaos_avg = 0.0
    aps = 0.0
    crit = 0.0

    armour_val = 0.0
    evasion_val = 0.0
    es_val = 0.0
    block_val = 0.0
    spirit_val = 0.0
    has_armour_stats = False

    mod_blocks_seen = 0
    for idx, block in enumerate(blocks[1:], start=1):
        if _should_skip_block(block):
            continue

        # Özellik satırlarını işle
        non_prop_lines: list[str] = []
        for line in block:
            if line.startswith("Quality:"):
                item.quality = int(round(_first_float(line)))
            elif line.startswith("Item Level:"):
                item.item_level = int(round(_first_float(line)))
            elif line.startswith("Level:") and (
                item.rarity == "Gem" or "Gem" in item.item_class
            ):
                item.gem_level = int(round(_first_float(line)))
            elif line.startswith("Stack Size:"):
                m_stack = re.search(r"(\d+)\s*/\s*(\d+)", line)
                if m_stack:
                    item.stack_size = int(m_stack.group(1))
                    item.max_stack = int(m_stack.group(2))
            elif line.startswith("Sockets:"):
                tokens = line.split(":", 1)[1].strip()
                item.rune_sockets = len(re.findall(r"\bS\b", tokens)) or tokens.count("S")
            elif line.startswith("Physical Damage:"):
                phys_avg = _avg_range(line)
            elif line.startswith("Elemental Damage:"):
                part_body = line.split(":", 1)[1]
                for part in part_body.split(","):
                    m_ele = _ELE_PART_RE.search(part)
                    if m_ele:
                        avg = (float(m_ele.group(1)) + float(m_ele.group(2))) / 2.0
                        ele_avg += avg
                        tag = (m_ele.group(3) or "").lower()
                        if tag == "fire":
                            fire_avg += avg
                        elif tag == "cold":
                            cold_avg += avg
                        elif tag == "lightning":
                            light_avg += avg
            elif line.startswith("Fire Damage:"):
                avg = _avg_range(line)
                fire_avg += avg
                ele_avg += avg
            elif line.startswith("Cold Damage:"):
                avg = _avg_range(line)
                cold_avg += avg
                ele_avg += avg
            elif line.startswith("Lightning Damage:"):
                avg = _avg_range(line)
                light_avg += avg
                ele_avg += avg
            elif line.startswith("Chaos Damage:"):
                chaos_avg += _avg_range(line)
            elif line.startswith(("Critical Hit Chance:", "Critical Strike Chance:")):
                crit = _first_float(line)
            elif line.startswith("Attacks per Second:"):
                aps = _first_float(line)
            elif line.startswith("Armour:"):
                armour_val = _first_float(line)
                has_armour_stats = True
            elif line.startswith("Evasion Rating:"):
                evasion_val = _first_float(line)
                has_armour_stats = True
            elif line.startswith("Energy Shield:"):
                es_val = _first_float(line)
                has_armour_stats = True
            elif line.startswith(("Block chance:", "Chance to Block:")):
                block_val = _first_float(line)
                has_armour_stats = True
            elif line.startswith("Spirit:"):
                spirit_val = _first_float(line)
                has_armour_stats = True
            elif not _is_property_line(line):
                non_prop_lines.append(line)

        if not non_prop_lines:
            continue

        # İlk blok özelliklerden ibaretse ve mod içermiyorsa devam et
        has_header_or_tag = any(
            _ADV_HEADER_RE.match(ln) or _ORIGIN_TAG_RE.search(ln)
            for ln in non_prop_lines
        )

        # Unique eşyaların son bloğundaki flavour text'i atla
        if (
            item.rarity == "Unique"
            and not has_header_or_tag
            and mod_blocks_seen > 0
            and not any(_looks_like_mod(ln) for ln in non_prop_lines)
        ):
            continue

        # Currency / Socketable açıklama bloğunu atla
        if (
            item.rarity in ("Currency", "Normal")
            and item.item_class in _CURRENCY_ITEM_CLASSES
            and not has_header_or_tag
            and not any(_looks_like_mod(ln) for ln in non_prop_lines)
        ):
            continue

        # Bloktaki mod satırlarını ayrıştır
        active_affix: str | None = None
        active_tier: int | None = None
        active_mod_name: str | None = None
        block_added_mod = False

        for line in non_prop_lines:
            m_hdr = _ADV_HEADER_RE.match(line)
            if m_hdr:
                active_affix = (m_hdr.group(1) or "").lower() or None
                active_mod_name = m_hdr.group(2) or None
                active_tier = int(m_hdr.group(3)) if m_hdr.group(3) else None
                continue

            # Sadece metin satırıysa ve başlık altında değilse (flavour text vb.) atla
            if (
                item.rarity == "Unique"
                and active_affix is None
                and not _ORIGIN_TAG_RE.search(line)
                and not _looks_like_mod(line)
            ):
                continue

            stripped_tag_line, origin = _detect_origin(line, active_affix)
            clean_text, roll_min, roll_max = _strip_roll_ranges(stripped_tag_line)

            # Gereksiz açıklama veya flavour satırlarını filtrele
            if not _looks_like_mod(clean_text) and origin == ModOrigin.EXPLICIT:
                continue

            values = [float(v) for v in _SCALAR_VAL_RE.findall(clean_text)]
            item.mods.append(
                ItemMod(
                    raw_text=line,
                    clean_text=clean_text,
                    values=values,
                    origin=origin,
                    affix_type=active_affix,
                    tier=active_tier,
                    mod_name=active_mod_name,
                    roll_min=roll_min,
                    roll_max=roll_max,
                )
            )
            block_added_mod = True
            # Gelişmiş kopyalamada satır tek mod başlığına bağlıdır (bazı hybrid modlar 2 satır olabilir)

        if block_added_mod:
            mod_blocks_seen += 1

    # 3. Silah DPS hesaplamaları (PoE 2'de Quality çarpımsaldır)
    if aps > 0 and (phys_avg > 0 or ele_avg > 0 or chaos_avg > 0):
        phys_dps = round(phys_avg * aps, 1)
        ele_dps = round(ele_avg * aps, 1)
        fire_dps = round(fire_avg * aps, 1)
        cold_dps = round(cold_avg * aps, 1)
        light_dps = round(light_avg * aps, 1)
        chaos_dps = round(chaos_avg * aps, 1)
        total_dps = round(phys_dps + ele_dps + chaos_dps, 1)

        if item.quality < 20:
            q_scale = 1.20 / (1.0 + (item.quality / 100.0))
            pdps_q20 = round(phys_dps * q_scale, 1)
        else:
            pdps_q20 = phys_dps
        total_dps_q20 = round(pdps_q20 + ele_dps + chaos_dps, 1)

        item.weapon = WeaponStats(
            phys_dps=phys_dps,
            ele_dps=ele_dps,
            fire_dps=fire_dps,
            cold_dps=cold_dps,
            lightning_dps=light_dps,
            chaos_dps=chaos_dps,
            total_dps=total_dps,
            pdps_q20=pdps_q20,
            total_dps_q20=total_dps_q20,
            aps=round(aps, 2),
            crit_chance=round(crit, 2),
        )

    # 4. Zırh / Savunma istatistikleri
    if has_armour_stats:
        item.armour = ArmourStats(
            armour=round(armour_val, 1),
            evasion=round(evasion_val, 1),
            energy_shield=round(es_val, 1),
            block_chance=round(block_val, 1),
            spirit=round(spirit_val, 1),
        )

    # 5. Pseudo toplamlar
    item.pseudo_totals = _compute_pseudo_totals(item.mods)
    return item
