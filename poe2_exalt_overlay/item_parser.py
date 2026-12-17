"""Path of Exile 2 (Ctrl+C / Ctrl+Alt+C) eşya metni ayrıştırıcısı."""

from __future__ import annotations

import re
from typing import Any, Iterable

from .i18n import t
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
    r'^\{\s*((?:(?:Fractured|Desecrated|Crafted|Implicit|Enchant|Rune|Unique|Mastercrafted|Prefix|Suffix)\s+)*)Modifier'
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
_PRICE_NOTE_RE = re.compile(
    r"^(?:Note:\s*)?~(price|b/o|exact)\s+(\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?)\s+(.+?)\s*$",
    re.IGNORECASE,
)
_TRADE_MARKUP_RE = re.compile(r"\[(?:[^|\]]+\|)?([^\]]+)\]")
_TEMPLATE_ARG_RE = re.compile(r"\{(\d+)\}")

_CURRENCY_ALIASES: dict[str, str] = {
    "ex": "exalted",
    "exa": "exalted",
    "exalt": "exalted",
    "exalted": "exalted",
    "exalted orb": "exalted",
    "exalted orbs": "exalted",
    "exalted-orb": "exalted",
    "div": "divine",
    "divine": "divine",
    "divine orb": "divine",
    "divine orbs": "divine",
    "divine-orb": "divine",
    "c": "chaos",
    "chaos": "chaos",
    "chaos orb": "chaos",
    "chaos orbs": "chaos",
    "chaos-orb": "chaos",
    "alch": "alch",
    "alchemy": "alch",
    "orb of alchemy": "alch",
    "orb-of-alchemy": "alch",
    "annul": "annul",
    "annulment": "annul",
    "orb of annulment": "annul",
    "orb-of-annulment": "annul",
    "vaal": "vaal",
    "vaal orb": "vaal",
    "vaal-orb": "vaal",
    "regal": "regal",
    "regal orb": "regal",
    "regal-orb": "regal",
    "chance": "chance",
    "orb of chance": "chance",
    "orb-of-chance": "chance",
    "mirror": "mirror",
    "mirror of kalandra": "mirror",
    "mirror-of-kalandra": "mirror",
    "gcp": "gcp",
    "gemcutters-prism": "gcp",
    "gemcutter's prism": "gcp",
    "artificer": "artificer",
    "artificers-orb": "artificer",
    "artificer's orb": "artificer",
    "aug": "aug",
    "orb-of-augmentation": "aug",
    "transmute": "transmute",
    "orb-of-transmutation": "transmute",
    "bauble": "bauble",
    "scrap": "scrap",
    "whetstone": "whetstone",
}

_FRAME_TYPE_RARITY: dict[int, str] = {
    0: "Normal",
    1: "Magic",
    2: "Rare",
    3: "Unique",
    4: "Gem",
    5: "Currency",
}

_API_CLASS_MAP: dict[str, str] = {
    "bow": "Bows",
    "bows": "Bows",
    "crossbow": "Crossbows",
    "crossbows": "Crossbows",
    "wand": "Wands",
    "wands": "Wands",
    "sceptre": "Sceptres",
    "sceptres": "Sceptres",
    "staff": "Staves",
    "staves": "Staves",
    "quarterstaff": "Quarterstaves",
    "quarterstaves": "Quarterstaves",
    "warstaff": "Quarterstaves",
    "claw": "Claws",
    "claws": "Claws",
    "dagger": "Daggers",
    "daggers": "Daggers",
    "one hand sword": "One Hand Swords",
    "one hand swords": "One Hand Swords",
    "one hand axe": "One Hand Axes",
    "one hand axes": "One Hand Axes",
    "one hand mace": "One Hand Maces",
    "one hand maces": "One Hand Maces",
    "spear": "Spears",
    "spears": "Spears",
    "flail": "Flails",
    "flails": "Flails",
    "two hand sword": "Two Hand Swords",
    "two hand swords": "Two Hand Swords",
    "two hand axe": "Two Hand Axes",
    "two hand axes": "Two Hand Axes",
    "two hand mace": "Two Hand Maces",
    "two hand maces": "Two Hand Maces",
    "talisman": "Talismans",
    "talismans": "Talismans",
    "gloves": "Gloves",
    "boots": "Boots",
    "helmet": "Helmets",
    "helmets": "Helmets",
    "body armour": "Body Armours",
    "body armours": "Body Armours",
    "shield": "Shields",
    "shields": "Shields",
    "focus": "Foci",
    "foci": "Foci",
    "buckler": "Bucklers",
    "bucklers": "Bucklers",
    "quiver": "Quivers",
    "quivers": "Quivers",
    "ring": "Rings",
    "rings": "Rings",
    "amulet": "Amulets",
    "amulets": "Amulets",
    "belt": "Belts",
    "belts": "Belts",
    "jewel": "Jewels",
    "jewels": "Jewels",
    "life flask": "Life Flasks",
    "life flasks": "Life Flasks",
    "mana flask": "Mana Flasks",
    "mana flasks": "Mana Flasks",
    "charm": "Charms",
    "charms": "Charms",
    "waystone": "Waystones",
    "waystones": "Waystones",
    "tablet": "Precursor Tablets",
    "precursor tablet": "Precursor Tablets",
    "precursor tablets": "Precursor Tablets",
    "rune": "Runes",
    "runes": "Runes",
    "soul core": "Soul Cores",
    "soul cores": "Soul Cores",
    "socketable": "Socketable",
    "stackable currency": "Stackable Currency",
    "currency": "Stackable Currency",
}

_ICON_SEGMENT_CLASS_MAP: tuple[tuple[str, str], ...] = (
    ("/armours/bodyarmours/", "Body Armours"),
    ("/armours/boots/", "Boots"),
    ("/armours/gloves/", "Gloves"),
    ("/armours/helmets/", "Helmets"),
    ("/armours/shields/", "Shields"),
    ("/armours/bucklers/", "Bucklers"),
    ("/armours/foci/", "Foci"),
    ("/quivers/", "Quivers"),
    ("/rings/", "Rings"),
    ("/amulets/", "Amulets"),
    ("/belts/", "Belts"),
    ("/weapons/twohandweapons/bows/", "Bows"),
    ("/weapons/twohandweapons/crossbows/", "Crossbows"),
    ("/weapons/twohandweapons/quarterstaves/", "Quarterstaves"),
    ("/weapons/twohandweapons/warstaves/", "Quarterstaves"),
    ("/weapons/twohandweapons/twohandswords/", "Two Hand Swords"),
    ("/weapons/twohandweapons/twohandaxes/", "Two Hand Axes"),
    ("/weapons/twohandweapons/twohandmaces/", "Two Hand Maces"),
    ("/weapons/twohandweapons/staves/", "Staves"),
    ("/weapons/onehandweapons/onehandswords/", "One Hand Swords"),
    ("/weapons/onehandweapons/onehandaxes/", "One Hand Axes"),
    ("/weapons/onehandweapons/onehandmaces/", "One Hand Maces"),
    ("/weapons/onehandweapons/spears/", "Spears"),
    ("/weapons/onehandweapons/wands/", "Wands"),
    ("/weapons/onehandweapons/sceptres/", "Sceptres"),
    ("/weapons/onehandweapons/daggers/", "Daggers"),
    ("/weapons/onehandweapons/claws/", "Claws"),
    ("/weapons/onehandweapons/flails/", "Flails"),
    ("/weapons/twohandweapons/talismans/", "Talismans"),
    ("/bows/", "Bows"),
    ("/crossbows/", "Crossbows"),
    ("/quarterstaves/", "Quarterstaves"),
    ("/spears/", "Spears"),
    ("/wands/", "Wands"),
    ("/sceptres/", "Sceptres"),
    ("/staves/", "Staves"),
    ("/jewels/", "Jewels"),
    ("/charms/", "Charms"),
    ("/runes/", "Runes"),
    ("/soulcores/", "Soul Cores"),
    ("/tablets/", "Precursor Tablets"),
    ("/waystones/", "Waystones"),
    ("/maps/", "Waystones"),
    ("/currency/", "Stackable Currency"),
)


def normalize_currency_alias(raw: str) -> str:
    cleaned = " ".join(str(raw or "").strip().lower().replace("_", " ").split())
    if cleaned in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[cleaned]
    hyphened = cleaned.replace(" ", "-")
    return _CURRENCY_ALIASES.get(hyphened, cleaned)


def clean_trade_markup(text: str) -> str:
    """Trade2 API yanıtındaki [Key|Görünür Metin] etiketlerini temizler."""
    return _TRADE_MARKUP_RE.sub(r"\1", str(text or "")).strip()


def _parse_price_note(line: str) -> tuple[float, str, str] | None:
    """'Note: ~price 25 exalted' / 'Note: ~b/o 1.5 divine' satırını ayrıştırır."""
    m = _PRICE_NOTE_RE.match(line.strip())
    if not m:
        return None
    note_kind = m.group(1).lower()
    note_type = "b/o" if note_kind == "b/o" else "price"
    amt_str = m.group(2).strip()
    try:
        if "/" in amt_str:
            num_s, den_s = amt_str.split("/", 1)
            den = float(den_s)
            if den <= 0:
                return None
            amount = round(float(num_s) / den, 4)
        else:
            amount = float(amt_str)
    except ValueError:
        return None
    if amount <= 0:
        return None
    cur = normalize_currency_alias(m.group(3))
    if not cur:
        return None
    return amount, cur, note_type

_SKIP_BLOCK_PREFIXES = (
    "Requirements:",
    "Requires:",
    "Note:",
    "Place into ",
    "Right click ",
    "Shift click ",
    "Ctrl click ",
    "Can only be socketed",
    "Sockets into ",
    "Hold ",
    "Can be used in a Map Device",
    "Take this item to the Well of Souls",
)

_WAYSTONE_TIER_RE = re.compile(r"\(Tier\s+(\d+)\)", re.IGNORECASE)
_MAGIC_SUFFIX_RE = re.compile(r"\s+of\s+.+$")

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
    if first in ("Corrupted", "Unidentified", "Mirrored", "Sanctified"):
        return True
    # İpucu/açıklama blokları (örn. Skill/Rune/Currency açıklama metinleri)
    joined = " ".join(lines)
    if (
        "Socket into" in joined
        or "Place into an empty" in joined
        or "Right click this item" in joined
        or "Ctrl+Alt+Click" in joined
        or "Can be used in a Map Device" in joined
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
        "Monster Level:",
        "Revives Available:",
        "Pack Size:",
        "Monster Pack Size:",
        "Waystone Drop Chance:",
        "Magic Monsters:",
        "Rare Monsters:",
        "Item Rarity:",
        "Item Quantity:",
        "Number of Uses:",
        "Uses Remaining:",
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
        raise ValueError(t("parser.empty_text"))

    raw_blocks = [
        [ln.strip() for ln in block.split("\n") if ln.strip()]
        for block in normalized.split("--------")
    ]
    blocks = [b for b in raw_blocks if b]
    if not blocks:
        raise ValueError(t("parser.no_valid_block"))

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

    # Durum bayraklarını, gereksinimleri ve satış fiyatı notunu önceden tara
    for block in blocks[1:]:
        if block and block[0].startswith(("Requirements:", "Requires:")):
            for line in block:
                m_lvl = re.search(r"\bLevel:?\s*(\d+)", line, re.IGNORECASE)
                if m_lvl:
                    item.req_level = int(m_lvl.group(1))
                m_str = re.search(r"(?:\bStr(?:ength)?:\s*(\d+)|(\d+)\s+Str\b)", line, re.IGNORECASE)
                if m_str:
                    item.req_str = int(m_str.group(1) or m_str.group(2))
                m_dex = re.search(r"(?:\bDex(?:terity)?:\s*(\d+)|(\d+)\s+Dex\b)", line, re.IGNORECASE)
                if m_dex:
                    item.req_dex = int(m_dex.group(1) or m_dex.group(2))
                m_int = re.search(r"(?:\bInt(?:elligence)?:\s*(\d+)|(\d+)\s+Int\b)", line, re.IGNORECASE)
                if m_int:
                    item.req_int = int(m_int.group(1) or m_int.group(2))
            continue

        for line in block:
            low = line.lower()
            if line == "Corrupted":
                item.corrupted = True
            elif line == "Unidentified":
                item.unidentified = True
            elif line == "Mirrored":
                item.mirrored = True
            elif line == "Sanctified":
                item.sanctified = True
            elif (
                "well of souls" in low
                or "reveal the desecrated" in low
                or low in (
                    "desecrated modifier",
                    "unrevealed desecrated modifier",
                    "desecrated prefix",
                    "desecrated suffix",
                )
            ):
                item.unrevealed_desecrated = True
            elif line.startswith("Note:"):
                parsed_note = _parse_price_note(line)
                if parsed_note:
                    item.listed_price, item.listed_currency, item.listed_note_type = parsed_note

    if item.rarity in ("Rare", "Unique"):
        if len(header_lines) >= 2 and not item.unidentified:
            item.name = header_lines[0]
            item.base_type = header_lines[1]
        elif header_lines:
            item.base_type = header_lines[0]
            item.name = "" if item.unidentified else header_lines[0]
        if "Waystone" in item.item_class or "waystone" in item.base_type.lower():
            m_tier = _WAYSTONE_TIER_RE.search(item.base_type)
            if m_tier:
                item.waystone_tier = int(m_tier.group(1))
    elif item.rarity == "Magic":
        if header_lines:
            raw_title = header_lines[0]
            item.name = "" if item.unidentified else raw_title
            if "Waystone" in item.item_class or "waystone" in raw_title.lower():
                m_tier = _WAYSTONE_TIER_RE.search(raw_title)
                if m_tier:
                    tier = int(m_tier.group(1))
                    item.waystone_tier = tier
                    item.base_type = f"Waystone (Tier {tier})"
                else:
                    item.base_type = _MAGIC_SUFFIX_RE.sub("", raw_title).strip() or raw_title
            else:
                item.base_type = _MAGIC_SUFFIX_RE.sub("", raw_title).strip() or raw_title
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
            if "Waystone" in item.item_class or "waystone" in item.base_type.lower():
                m_tier = _WAYSTONE_TIER_RE.search(item.base_type)
                if m_tier:
                    item.waystone_tier = int(m_tier.group(1))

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
            if line.startswith("Note:"):
                continue
            elif line.startswith("Quality:"):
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
            elif line.startswith("Waystone Tier:"):
                item.waystone_tier = int(round(_first_float(line)))
            elif line.startswith("Monster Level:"):
                item.monster_level = int(round(_first_float(line)))
            elif line.startswith("Revives Available:"):
                item.waystone_revives = int(round(_first_float(line)))
            elif line.startswith(("Pack Size:", "Monster Pack Size:")):
                item.waystone_pack_size = int(round(_first_float(line)))
            elif line.startswith("Waystone Drop Chance:"):
                item.waystone_drop_chance = int(round(_first_float(line)))
            elif line.startswith("Magic Monsters:"):
                item.waystone_magic_monsters = int(round(_first_float(line)))
            elif line.startswith("Rare Monsters:"):
                item.waystone_rare_monsters = int(round(_first_float(line)))
            elif line.startswith("Item Rarity:"):
                item.waystone_rarity = int(round(_first_float(line)))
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
        active_origin_hint: str | None = None
        active_tier: int | None = None
        active_mod_name: str | None = None
        block_added_mod = False

        for line in non_prop_lines:
            m_hdr = _ADV_HEADER_RE.match(line)
            if m_hdr:
                tokens = [t.lower() for t in (m_hdr.group(1) or "").split()]
                active_affix = (
                    "prefix"
                    if "prefix" in tokens
                    else ("suffix" if "suffix" in tokens else (tokens[0] if tokens else None))
                )
                active_origin_hint = None
                for tok in tokens:
                    if tok in ("fractured", "desecrated", "crafted", "implicit", "enchant", "rune"):
                        active_origin_hint = tok
                        break
                    if tok == "mastercrafted":
                        active_origin_hint = "crafted"
                        break
                active_mod_name = m_hdr.group(2) or None
                active_tier = int(m_hdr.group(3)) if m_hdr.group(3) else None
                continue

            low_line = line.strip().lower()
            if (
                "well of souls" in low_line
                or "reveal the desecrated" in low_line
                or "unrevealed desecrated" in low_line
                or low_line in ("desecrated modifier", "desecrated prefix", "desecrated suffix")
            ):
                item.unrevealed_desecrated = True
                continue

            # Sadece metin satırıysa ve başlık altında değilse (flavour text vb.) atla
            if (
                item.rarity == "Unique"
                and active_affix is None
                and not _ORIGIN_TAG_RE.search(line)
                and not _looks_like_mod(line)
            ):
                continue

            stripped_tag_line, origin = _detect_origin(line, active_origin_hint or active_affix)
            clean_text, roll_min, roll_max = _strip_roll_ranges(stripped_tag_line)

            if not any(ch.isalnum() for ch in clean_text):
                if origin == ModOrigin.DESECRATED or active_origin_hint == "desecrated":
                    item.unrevealed_desecrated = True
                continue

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


def _infer_api_item_class(item_obj: dict[str, Any], base_type: str, rarity: str) -> str:
    """Trade2 /fetch item JSON'ından canonical item_class tahmin eder."""
    # 1. Boş values içeren properties başlığı (ör. Bow, One Hand Sword, Body Armour)
    for prop in item_obj.get("properties") or []:
        if not isinstance(prop, dict):
            continue
        if prop.get("values"):
            continue
        pname = clean_trade_markup(prop.get("name") or "").lower().rstrip(":")
        if pname in _API_CLASS_MAP:
            return _API_CLASS_MAP[pname]

    # 2. İkon URL segmenti
    icon = str(item_obj.get("icon") or "").lower()
    if icon:
        for seg, cls_name in _ICON_SEGMENT_CLASS_MAP:
            if seg in icon:
                return cls_name
        if "/flasks/" in icon:
            return "Mana Flasks" if "mana" in base_type.lower() else "Life Flasks"

    # 3. Taban isim sezgisi
    bt = base_type.lower()
    if "soul core" in bt:
        return "Soul Cores"
    if "rune" in bt:
        return "Runes"
    if "waystone" in bt:
        return "Waystones"
    if "tablet" in bt:
        return "Precursor Tablets"
    if "quiver" in bt:
        return "Quivers"
    if bt.endswith(" ring") or bt == "ring":
        return "Rings"
    if bt.endswith(" amulet") or bt == "amulet":
        return "Amulets"
    if bt.endswith(" belt") or bt.endswith(" sash") or bt == "belt":
        return "Belts"
    if "charm" in bt:
        return "Charms"
    if "life flask" in bt:
        return "Life Flasks"
    if "mana flask" in bt:
        return "Mana Flasks"
    if "jewel" in bt or bt in ("emerald", "ruby", "sapphire", "diamond"):
        return "Jewels"
    if "buckler" in bt:
        return "Bucklers"
    if bt.endswith(" focus") or bt == "focus":
        return "Foci"
    if bt.endswith(" shield"):
        return "Shields"
    if "crossbow" in bt:
        return "Crossbows"
    if bt.endswith(" bow"):
        return "Bows"
    if "quarterstaff" in bt:
        return "Quarterstaves"
    if "spear" in bt:
        return "Spears"
    if "wand" in bt:
        return "Wands"
    if "sceptre" in bt:
        return "Sceptres"
    if bt.endswith(" staff") or bt == "staff":
        return "Staves"
    if rarity == "Currency":
        return "Stackable Currency"
    if rarity == "Gem":
        return "Skill Gems"
    return ""


def parse_trade_api_item(
    item_obj: dict[str, Any],
    listing_obj: dict[str, Any] | None = None,
) -> ParsedItem:
    """Resmi GGG /api/trade2/fetch yanıtındaki 'item' (+ 'listing') JSON'ını ParsedItem'e çevirir."""
    raw_rarity = item_obj.get("rarity")
    if isinstance(raw_rarity, str) and raw_rarity.strip():
        rarity = raw_rarity.strip().title()
    else:
        rarity = _FRAME_TYPE_RARITY.get(int(item_obj.get("frameType") or 0), "Rare")

    name = clean_trade_markup(item_obj.get("name") or "")
    base_type = clean_trade_markup(item_obj.get("baseType") or item_obj.get("typeLine") or "")
    if not name and rarity in ("Currency", "Gem"):
        name = base_type

    item_class = _infer_api_item_class(item_obj, base_type, rarity)

    def _normalize_cdn_url(raw: Any) -> str:
        u = str(raw or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return f"https:{u}"
        if u.startswith("/"):
            return f"https://web.poecdn.com{u}"
        return u

    socket_icons = [
        _normalize_cdn_url(s.get("icon"))
        for s in (item_obj.get("socketedItems") or [])
        if isinstance(s, dict) and s.get("icon")
    ]
    note_str = str(
        item_obj.get("note")
        or (listing_obj.get("note") if isinstance(listing_obj, dict) else "")
        or ""
    ).strip()
    item = ParsedItem(
        raw_text="",
        item_class=item_class,
        rarity=rarity,
        name=name,
        base_type=base_type,
        item_level=int(item_obj["ilvl"]) if item_obj.get("ilvl") is not None else None,
        corrupted=bool(item_obj.get("corrupted", False)),
        unidentified=(item_obj.get("identified") is False),
        mirrored=bool(item_obj.get("duplicated", False)),
        sanctified=bool(item_obj.get("sanctified", False)),
        unrevealed_desecrated=bool(item_obj.get("desecrated") and not item_obj.get("desecratedMods")),
        stack_size=int(item_obj.get("stackSize") or 1),
        max_stack=int(item_obj.get("maxStackSize") or 1),
        rune_sockets=len(item_obj.get("sockets") or []),
        icon_url=_normalize_cdn_url(item_obj.get("icon")),
        socket_icons=socket_icons,
        note=note_str,
    )

    if listing_obj and isinstance(listing_obj.get("price"), dict):
        p_obj = listing_obj["price"]
        try:
            amt = float(p_obj.get("amount") or 0.0)
        except (TypeError, ValueError):
            amt = 0.0
        if amt > 0:
            item.listed_price = amt
            item.listed_currency = normalize_currency_alias(str(p_obj.get("currency") or "exalted"))
            item.listed_note_type = "price" if p_obj.get("type") == "~price" else "b/o"

    # Gereksinimler (Requirements)
    for req in item_obj.get("requirements") or []:
        if not isinstance(req, dict):
            continue
        rname = clean_trade_markup(req.get("name") or "").rstrip(":").strip().lower()
        rvals = req.get("values") or []
        if not rvals or not isinstance(rvals[0], (list, tuple)) or rvals[0][0] is None:
            continue
        val_num = int(round(_first_float(clean_trade_markup(str(rvals[0][0])))))
        if rname in ("level", "lvl"):
            item.req_level = val_num
        elif rname in ("str", "strength"):
            item.req_str = val_num
        elif rname in ("dex", "dexterity"):
            item.req_dex = val_num
        elif rname in ("int", "intelligence"):
            item.req_int = val_num

    # Özellikler (Properties)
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
    prop_lines: list[str] = []

    for prop in item_obj.get("properties") or []:
        if not isinstance(prop, dict):
            continue
        pname = clean_trade_markup(prop.get("name") or "").rstrip(":").strip()
        raw_vals = prop.get("values") or []
        val_pairs: list[tuple[str, int]] = []
        val_strs: list[str] = []
        for v in raw_vals:
            if isinstance(v, (list, tuple)) and len(v) >= 1 and v[0] is not None:
                v_str = clean_trade_markup(v[0])
                v_type = int(v[1]) if len(v) > 1 and isinstance(v[1], (int, float)) else 0
                val_pairs.append((v_str, v_type))
                val_strs.append(v_str)
        if pname:
            item.display_properties.append((pname, val_pairs))
        if not pname or not val_strs:
            continue

        if _TEMPLATE_ARG_RE.search(pname):
            formatted = _TEMPLATE_ARG_RE.sub(
                lambda m: val_strs[int(m.group(1))] if int(m.group(1)) < len(val_strs) else "",
                pname,
            )
            prop_lines.append(formatted)
        else:
            prop_lines.append(f"{pname}: {', '.join(val_strs)}")

        nl = pname.lower()
        first_val = val_strs[0]
        if nl == "quality":
            item.quality = int(round(_first_float(first_val)))
        elif nl == "level" and (rarity == "Gem" or "Gem" in item_class):
            item.gem_level = int(round(_first_float(first_val)))
        elif nl == "physical damage":
            phys_avg = _avg_range(first_val)
        elif nl == "elemental damage":
            for v_entry in raw_vals:
                if not isinstance(v_entry, (list, tuple)) or not v_entry:
                    continue
                s = clean_trade_markup(v_entry[0])
                avg = _avg_range(s)
                if avg <= 0:
                    continue
                ele_avg += avg
                vtype = int(v_entry[1]) if len(v_entry) > 1 and isinstance(v_entry[1], (int, float)) else 0
                if vtype == 4:
                    fire_avg += avg
                elif vtype == 5:
                    cold_avg += avg
                elif vtype == 6:
                    light_avg += avg
        elif nl == "fire damage":
            avg = _avg_range(first_val)
            fire_avg += avg
            ele_avg += avg
        elif nl == "cold damage":
            avg = _avg_range(first_val)
            cold_avg += avg
            ele_avg += avg
        elif nl == "lightning damage":
            avg = _avg_range(first_val)
            light_avg += avg
            ele_avg += avg
        elif nl == "chaos damage":
            chaos_avg += _avg_range(first_val)
        elif nl in ("critical hit chance", "critical strike chance"):
            crit = _first_float(first_val)
        elif nl == "attacks per second":
            aps = _first_float(first_val)
        elif nl == "armour":
            armour_val = _first_float(first_val)
            has_armour_stats = True
        elif nl in ("evasion rating", "evasion"):
            evasion_val = _first_float(first_val)
            has_armour_stats = True
        elif nl == "energy shield":
            es_val = _first_float(first_val)
            has_armour_stats = True
        elif nl in ("chance to block", "block chance"):
            block_val = _first_float(first_val)
            has_armour_stats = True
        elif nl == "spirit":
            spirit_val = _first_float(first_val)
            has_armour_stats = True
        elif nl == "waystone tier":
            item.waystone_tier = int(round(_first_float(first_val)))
        elif nl == "monster level":
            item.monster_level = int(round(_first_float(first_val)))
        elif nl == "revives available":
            item.waystone_revives = int(round(_first_float(first_val)))
        elif nl in ("pack size", "monster pack size"):
            item.waystone_pack_size = int(round(_first_float(first_val)))
        elif nl == "waystone drop chance":
            item.waystone_drop_chance = int(round(_first_float(first_val)))
        elif nl == "magic monsters":
            item.waystone_magic_monsters = int(round(_first_float(first_val)))
        elif nl == "rare monsters":
            item.waystone_rare_monsters = int(round(_first_float(first_val)))
        elif nl == "item rarity":
            item.waystone_rarity = int(round(_first_float(first_val)))

    if item.waystone_tier is None and (
        "Waystone" in item.item_class or "waystone" in item.base_type.lower()
    ):
        m_tier = _WAYSTONE_TIER_RE.search(item.base_type)
        if m_tier:
            item.waystone_tier = int(m_tier.group(1))

    extended = item_obj.get("extended") if isinstance(item_obj.get("extended"), dict) else {}

    # Silah DPS
    if aps > 0 and (phys_avg > 0 or ele_avg > 0 or chaos_avg > 0):
        phys_dps = round(phys_avg * aps, 1)
        ele_dps = round(ele_avg * aps, 1)
        fire_dps = round(fire_avg * aps, 1)
        cold_dps = round(cold_avg * aps, 1)
        light_dps = round(light_avg * aps, 1)
        chaos_dps = round(chaos_avg * aps, 1)
        total_dps = round(phys_dps + ele_dps + chaos_dps, 1)
    elif extended and float(extended.get("dps") or 0.0) > 0:
        phys_dps = round(float(extended.get("pdps") or 0.0), 1)
        ele_dps = round(float(extended.get("edps") or 0.0), 1)
        chaos_dps = 0.0
        total_dps = round(float(extended.get("dps") or (phys_dps + ele_dps)), 1)
        fire_dps = cold_dps = light_dps = 0.0
    else:
        total_dps = 0.0
        phys_dps = ele_dps = fire_dps = cold_dps = light_dps = chaos_dps = 0.0

    if total_dps > 0:
        if item.quality < 20 and phys_dps > 0:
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

    # Zırh / Savunma (extended fallback dahil)
    if extended:
        if armour_val <= 0 and float(extended.get("ar") or 0.0) > 0:
            armour_val = float(extended["ar"])
            has_armour_stats = True
        if evasion_val <= 0 and float(extended.get("ev") or 0.0) > 0:
            evasion_val = float(extended["ev"])
            has_armour_stats = True
        if es_val <= 0 and float(extended.get("es") or 0.0) > 0:
            es_val = float(extended["es"])
            has_armour_stats = True

    if has_armour_stats:
        item.armour = ArmourStats(
            armour=round(armour_val, 1),
            evasion=round(evasion_val, 1),
            energy_shield=round(es_val, 1),
            block_chance=round(block_val, 1),
            spirit=round(spirit_val, 1),
        )

    # Mod dizileri + extended.mods / extended.hashes üzerinden P#/S# tier bilgisi
    ext_obj = item_obj.get("extended") if isinstance(item_obj.get("extended"), dict) else {}
    ext_mods_map = ext_obj.get("mods") if isinstance(ext_obj.get("mods"), dict) else {}
    ext_hashes_map = ext_obj.get("hashes") if isinstance(ext_obj.get("hashes"), dict) else {}

    category_origin_map: dict[str, ModOrigin] = {
        "enchant": ModOrigin.ENCHANT,
        "rune": ModOrigin.RUNE,
        "implicit": ModOrigin.IMPLICIT,
        "fractured": ModOrigin.FRACTURED,
        "explicit": ModOrigin.EXPLICIT,
        "desecrated": ModOrigin.DESECRATED,
        "crafted": ModOrigin.CRAFTED,
    }

    def _extract_tier_info(
        bucket: str,
        raw_idx: int,
        entry_dict: dict | None = None,
        alt_bucket: str | None = None,
        alt_idx: int | None = None,
    ) -> tuple[int | None, str | None, str | None]:
        meta: dict | None = None
        candidates: list[tuple[str | None, int | None]] = []
        if alt_bucket and alt_bucket != bucket:
            candidates.append((alt_bucket, alt_idx))
        candidates.append((bucket, raw_idx))
        for b_name, b_idx in candidates:
            if not b_name or b_idx is None:
                continue
            h_list = ext_hashes_map.get(b_name)
            m_list = ext_mods_map.get(b_name)
            if isinstance(h_list, list) and isinstance(m_list, list) and 0 <= b_idx < len(h_list):
                pair = h_list[b_idx]
                if isinstance(pair, (list, tuple)) and len(pair) >= 2 and isinstance(pair[1], list) and pair[1]:
                    m_idx = pair[1][0]
                    if isinstance(m_idx, int) and 0 <= m_idx < len(m_list) and isinstance(m_list[m_idx], dict):
                        meta = m_list[m_idx]
                        break
            if meta is None and not h_list and isinstance(m_list, list) and 0 <= b_idx < len(m_list) and isinstance(m_list[b_idx], dict):
                meta = m_list[b_idx]
                break
        src = meta or (entry_dict if isinstance(entry_dict, dict) else {})
        raw_tier = str(src.get("tier") or "").strip().upper()
        affix_type: str | None = None
        tier_num: int | None = None
        if raw_tier:
            if raw_tier.startswith("P"):
                affix_type = "prefix"
            elif raw_tier.startswith("S"):
                affix_type = "suffix"
            digits = "".join(ch for ch in raw_tier if ch.isdigit())
            if digits:
                try:
                    tier_num = int(digits)
                except ValueError:
                    tier_num = None
        if affix_type is None and isinstance(src.get("affix"), str):
            aff = src["affix"].strip().lower()
            if aff in ("prefix", "suffix"):
                affix_type = aff
        mod_name = str(src.get("name") or "").strip() or None
        return tier_num, affix_type, mod_name

    mod_fields: tuple[tuple[str, str, ModOrigin], ...] = (
        ("enchantMods", "enchant", ModOrigin.ENCHANT),
        ("runeMods", "rune", ModOrigin.RUNE),
        ("implicitMods", "implicit", ModOrigin.IMPLICIT),
        ("fracturedMods", "fractured", ModOrigin.FRACTURED),
        ("explicitMods", "explicit", ModOrigin.EXPLICIT),
        ("desecratedMods", "desecrated", ModOrigin.DESECRATED),
        ("craftedMods", "crafted", ModOrigin.CRAFTED),
    )
    raw_mod_lines: list[str] = []
    alt_counters: dict[str, int] = {}
    for field_name, bucket_key, origin in mod_fields:
        entries = item_obj.get(field_name)
        if not isinstance(entries, list):
            continue
        for raw_idx, entry in enumerate(entries):
            entry_dict: dict | None = None
            cat_bucket: str | None = None
            alt_idx: int | None = None
            if isinstance(entry, str):
                txt = clean_trade_markup(entry)
            elif isinstance(entry, dict):
                entry_dict = entry
                txt = clean_trade_markup(str(entry.get("description") or entry.get("text") or ""))
                raw_cat = str(entry.get("category") or "").strip().lower()
                if raw_cat in category_origin_map:
                    cat_bucket = raw_cat
                    alt_idx = alt_counters.get(cat_bucket, 0)
                    alt_counters[cat_bucket] = alt_idx + 1
            else:
                continue
            if not txt:
                continue
            txt_low = txt.lower()
            if "unrevealed" in txt_low or "well of souls" in txt_low or "reveal the desecrated" in txt_low:
                item.unrevealed_desecrated = True
                continue
            stripped, detected_origin = _detect_origin(txt, None)
            if cat_bucket and cat_bucket in category_origin_map:
                final_origin = category_origin_map[cat_bucket]
            elif detected_origin != ModOrigin.EXPLICIT:
                final_origin = detected_origin
            else:
                final_origin = origin
            clean_text, r_min, r_max = _strip_roll_ranges(stripped)
            if not any(ch.isalnum() for ch in clean_text):
                if final_origin == ModOrigin.DESECRATED:
                    item.unrevealed_desecrated = True
                continue
            values = [float(v) for v in _SCALAR_VAL_RE.findall(clean_text)]
            tier_num, affix_type, mod_name = _extract_tier_info(
                bucket_key,
                raw_idx,
                entry_dict=entry_dict,
                alt_bucket=cat_bucket,
                alt_idx=alt_idx,
            )
            item.mods.append(
                ItemMod(
                    raw_text=txt,
                    clean_text=clean_text,
                    values=values,
                    origin=final_origin,
                    tier=tier_num,
                    affix_type=affix_type,
                    mod_name=mod_name,
                    roll_min=r_min,
                    roll_max=r_max,
                )
            )
            raw_mod_lines.append(clean_text)

    existing_clean = {m.clean_text.lower() for m in item.mods}
    for g_entry in item_obj.get("grantedSkills") or []:
        if isinstance(g_entry, dict):
            gname = clean_trade_markup(g_entry.get("name") or "").strip()
            gvals_raw = g_entry.get("values") or []
            gvals = [
                clean_trade_markup(v[0])
                for v in gvals_raw
                if isinstance(v, (list, tuple)) and v and v[0] is not None
            ]
            if not gname:
                continue
            if _TEMPLATE_ARG_RE.search(gname):
                g_txt = _TEMPLATE_ARG_RE.sub(
                    lambda m: gvals[int(m.group(1))] if int(m.group(1)) < len(gvals) else "",
                    gname,
                ).strip()
            elif gname.lower().startswith("grants skill:"):
                g_txt = gname
            elif gvals and gvals[0].isdigit():
                g_txt = f"Grants Skill: Level {gvals[0]} {gname}"
            else:
                g_txt = f"Grants Skill: {gname}"
        elif isinstance(g_entry, str):
            g_txt = clean_trade_markup(g_entry).strip()
        else:
            continue
        if not g_txt or g_txt.lower() in existing_clean:
            continue
        values = [float(v) for v in _SCALAR_VAL_RE.findall(g_txt)]
        item.mods.append(
            ItemMod(
                raw_text=g_txt,
                clean_text=g_txt,
                values=values,
                origin=ModOrigin.IMPLICIT,
            )
        )
        raw_mod_lines.append(g_txt)
        existing_clean.add(g_txt.lower())

    item.pseudo_totals = _compute_pseudo_totals(item.mods)

    # Pano/Geçmiş uyumlu sentetik raw_text üret
    synth: list[str] = [
        f"Item Class: {item.item_class or 'Unknown'}",
        f"Rarity: {item.rarity}",
    ]
    if item.name and item.name != item.base_type:
        synth.append(item.name)
    if item.base_type:
        synth.append(item.base_type)
    if prop_lines:
        synth.append("--------")
        synth.extend(prop_lines)
    if any(v is not None for v in (item.req_level, item.req_str, item.req_dex, item.req_int)):
        synth.append("--------")
        synth.append("Requirements:")
        if item.req_level is not None:
            synth.append(f"Level: {item.req_level}")
        if item.req_str is not None:
            synth.append(f"Str: {item.req_str}")
        if item.req_dex is not None:
            synth.append(f"Dex: {item.req_dex}")
        if item.req_int is not None:
            synth.append(f"Int: {item.req_int}")
    if item.rune_sockets > 0:
        synth.append("--------")
        synth.append(f"Sockets: {' '.join(['S'] * item.rune_sockets)}")
    if item.item_level is not None:
        synth.append("--------")
        synth.append(f"Item Level: {item.item_level}")
    if raw_mod_lines:
        synth.append("--------")
        synth.extend(raw_mod_lines)
    if item.corrupted:
        synth.append("--------")
        synth.append("Corrupted")
    if item.listed_price is not None and item.listed_currency:
        synth.append("--------")
        amt_fmt = int(item.listed_price) if item.listed_price == int(item.listed_price) else item.listed_price
        synth.append(f"Note: ~{item.listed_note_type or 'price'} {amt_fmt} {item.listed_currency}")

    item.raw_text = "\n".join(synth)
    return item

