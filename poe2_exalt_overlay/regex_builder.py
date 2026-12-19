"""Pure PoE 2 1.0 Waystone danger analyzer and stash/vendor RegEx builder.

Zero Qt imports so core modules and tests can reuse it without a GUI event loop.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from .models import ModOrigin, ParsedItem

BadgeLevel = Literal["critical", "danger", "warn", "good"]
RegexGroup = Literal["waystone", "tablet", "gear"]

STASH_REGEX_LIMIT = 250

BADGE_COLORS: dict[BadgeLevel, str] = {
    "critical": "#F46060",
    "danger": "#F39C4F",
    "warn": "#F3CA63",
    "good": "#3DDC84",
}

_SEVERITY_ORDER: dict[BadgeLevel, int] = {
    "critical": 0,
    "danger": 1,
    "warn": 2,
    "good": 3,
}


@dataclass(frozen=True)
class WaystoneBadge:
    level: BadgeLevel
    code: str
    label: str
    detail: str


@dataclass(frozen=True)
class RegexChip:
    key: str
    group: RegexGroup
    pattern_en: str
    pattern_tr: str
    negate: bool


@dataclass
class RegexResult:
    pattern: str
    length: int
    limit: int = STASH_REGEX_LIMIT
    exceeds_limit: bool = False
    active_keys: list[str] = field(default_factory=list)


# PoE 2 1.0 accurate stash search chips.
# Negated chips are combined into one "!p1|p2|..." NOR exclusion group.
# Tablet positive chips are OR-combined ("breach|ritual").
# Waystone and Gear positive chips are AND-combined ("term1" "term2").
REGEX_CHIPS: tuple[RegexChip, ...] = (
    # --- Waystone / Maps (12) ---
    RegexChip(
        key="no_max_res",
        group="waystone",
        pattern_en=r"max.*res",
        pattern_tr=r"maks.*dir",
        negate=True,
    ),
    RegexChip(
        key="no_ele_pen",
        group="waystone",
        pattern_en=r"penetrat",
        pattern_tr=r"deler",
        negate=True,
    ),
    RegexChip(
        key="no_ele_weak",
        group="waystone",
        pattern_en=r"weakn",
        pattern_tr=r"zayıflı",
        negate=True,
    ),
    RegexChip(
        key="no_temp_chains",
        group="waystone",
        pattern_en=r"temporal",
        pattern_tr=r"zaman zinc",
        negate=True,
    ),
    RegexChip(
        key="no_less_recovery",
        group="waystone",
        pattern_en=r"less rec|red.*rec|no rec|cannot reg",
        pattern_tr=r"geri kazan.*az|yenilenemez",
        negate=True,
    ),
    RegexChip(
        key="no_crit",
        group="waystone",
        pattern_en=r"crit",
        pattern_tr=r"kritik",
        negate=True,
    ),
    RegexChip(
        key="no_ground_dmg",
        group="waystone",
        pattern_en=r"ground",
        pattern_tr=r"zemin",
        negate=True,
    ),
    RegexChip(
        key="t15_16",
        group="waystone",
        pattern_en=r"tier 1[56]",
        pattern_tr=r"kademe 1[56]",
        negate=False,
    ),
    RegexChip(
        key="rare_only",
        group="waystone",
        pattern_en=r"rarity: r",
        pattern_tr=r"nadirlik: nadir",
        negate=False,
    ),
    RegexChip(
        key="high_rarity",
        group="waystone",
        pattern_en=r"rity: \+([6-9]\d|\d{3})%",
        pattern_tr=r"nadir.*: \+([6-9]\d|\d{3})%",
        negate=False,
    ),
    RegexChip(
        key="high_packsize",
        group="waystone",
        pattern_en=r"size: \+([2-9]\d|\d{3})%",
        pattern_tr=r"boyut.*: \+([2-9]\d|\d{3})%",
        negate=False,
    ),
    RegexChip(
        key="nexus_4mod",
        group="waystone",
        pattern_en=r"revives.*: [0-2]",
        pattern_tr=r"diril.*: [0-2]",
        negate=False,
    ),
    # --- Precursor Tablet (8) ---
    RegexChip(
        key="breach",
        group="tablet",
        pattern_en=r"breach",
        pattern_tr=r"yarık",
        negate=False,
    ),
    RegexChip(
        key="ritual",
        group="tablet",
        pattern_en=r"ritual",
        pattern_tr=r"ritüel",
        negate=False,
    ),
    RegexChip(
        key="delirium",
        group="tablet",
        pattern_en=r"delirium",
        pattern_tr=r"hezeyan",
        negate=False,
    ),
    RegexChip(
        key="expedition",
        group="tablet",
        pattern_en=r"expedition",
        pattern_tr=r"keşif",
        negate=False,
    ),
    RegexChip(
        key="abyss",
        group="tablet",
        pattern_en=r"abyss",
        pattern_tr=r"uçurum",
        negate=False,
    ),
    RegexChip(
        key="overseer",
        group="tablet",
        pattern_en=r"overseer",
        pattern_tr=r"gözetmen",
        negate=False,
    ),
    RegexChip(
        key="irradiated",
        group="tablet",
        pattern_en=r"irradiated",
        pattern_tr=r"ışın almış",
        negate=False,
    ),
    RegexChip(
        key="temple",
        group="tablet",
        pattern_en=r"temple",
        pattern_tr=r"tapınak",
        negate=False,
    ),
    # --- Gear / Vendor (8) ---
    RegexChip(
        key="ms_25",
        group="gear",
        pattern_en=r"(2[5-9]|3[0-5])%.*move",
        pattern_tr=r"%(2[5-9]|3[0-5]).*hareket",
        negate=False,
    ),
    RegexChip(
        key="life_70",
        group="gear",
        pattern_en=r"\+([7-9]\d|\d{3}).*max.*life",
        pattern_tr=r"\+([7-9]\d|\d{3}).*maks.*can",
        negate=False,
    ),
    RegexChip(
        key="dual_res",
        group="gear",
        pattern_en=r'"(fire|cold) res" "(fire|light) res" "(cold|light) res"',
        pattern_tr=r'"(ateş|soğuk) dir" "(ateş|yıldırım) dir" "(soğuk|yıldırım) dir"',
        negate=False,
    ),
    RegexChip(
        key="spirit",
        group="gear",
        pattern_en=r"to spirit",
        pattern_tr=r"ruha \+",
        negate=False,
    ),
    RegexChip(
        key="plus_skill",
        group="gear",
        pattern_en=r"\+\d+ to level of all",
        pattern_tr=r"seviyesine \+",
        negate=False,
    ),
    RegexChip(
        key="rarity",
        group="gear",
        pattern_en=r"ity of items",
        pattern_tr=r"eşya nadirliği",
        negate=False,
    ),
    RegexChip(
        key="open_socket",
        group="gear",
        pattern_en=r"socket",
        pattern_tr=r"yuva",
        negate=False,
    ),
    RegexChip(
        key="magic_rare",
        group="gear",
        pattern_en=r"rarity: (m|r)",
        pattern_tr=r"nadirlik: (s|n)",
        negate=False,
    ),
)

REGEX_CHIPS_BY_KEY: dict[str, RegexChip] = {chip.key: chip for chip in REGEX_CHIPS}


# Waystone / Precursor Tablet mod analysis rules (PoE 2 1.0 accurate).
# Intentionally omits PoE 1 instant physical/elemental reflect by default.
_MAX_RES_RE = re.compile(
    r"(?:-\s*(\d+)\s*%\s*(?:to\s+)?(?:all\s+)?maximum\s+(?:player\s+|elemental\s+)?resistances?"
    r"|(\d+)\s*%\s*(?:less|reduced)\s+maximum\s+(?:player\s+|elemental\s+)?resistances?"
    r"|maksimum\s+(?:oyuncu\s+|elemental\s+)?direnç.*-\s*%?\s*(\d+))",
    re.IGNORECASE,
)
_ELE_PEN_RE = re.compile(
    r"(?:monsters?\s+(?:hits?\s+)?penetrate\s+(\d+)\s*%\s*(?:elemental|fire|cold|lightning|chaos)?\s*resistances?"
    r"|canavar.*direnç.*%?\s*(\d+)\s*deler)",
    re.IGNORECASE,
)
_ELE_WEAK_RE = re.compile(r"(?:elemental weakness|elemental zayıflı)", re.IGNORECASE)
_TEMP_CHAINS_RE = re.compile(r"(?:temporal chains|zaman zincir)", re.IGNORECASE)
_ENFEEBLE_RE = re.compile(r"(?:enfeeble|zayıflatma)", re.IGNORECASE)
_RECOVERY_RE = re.compile(
    r"(?:cannot\s+regenerate\s+(?:life|mana|energy shield)"
    r"|no\s+(?:life|mana|energy shield)(?:\s+(?:or|and)\s+(?:life|mana|energy shield))*\s+recovery"
    r"|(\d+)\s*%\s*(?:less|reduced)\s+(?:recovery\s+rate|(?:life|mana|energy shield)(?:\s+(?:and|or)\s+(?:life|mana|energy shield))*\s+recovery)"
    r"|geri kazanım hız.*daha az"
    r"|yenilenemez)",
    re.IGNORECASE,
)
_CRIT_RE = re.compile(
    r"(?:monsters?\s+have\s+(\d+)\s*%\s*increased\s+critical\s+(?:hit\s+)?chance"
    r"|\+?\s*(\d+)\s*%\s*to\s+monster\s+critical\s+(?:damage\s+bonus|multiplier)"
    r"|canavar.*kritik)",
    re.IGNORECASE,
)
_EXTRA_DMG_RE = re.compile(
    r"(?:gain(?:s)?\s+(\d+)\s*%\s*of\s+(?:physical\s+)?damage\s+as\s+extra\s+(fire|cold|lightning|chaos)\s+damage"
    r"|extra\s+(fire|cold|lightning|chaos)\s+damage"
    r"|ekstra\s+(ateş|soğuk|yıldırım|kaos)\s+hasar)",
    re.IGNORECASE,
)
_FLASK_CHARGES_RE = re.compile(
    r"(?:(\d+)\s*%\s*(?:reduced|less)\s+flask\s+charges"
    r"|şişe\s+şarj.*azaltılmış)",
    re.IGNORECASE,
)
_GROUND_DMG_RE = re.compile(
    r"\b(chilled|ignited|shocked|burning|desecrated)\s+ground\b"
    r"|(soğutulmuş|tutuşmuş|şoklu|yanan|lanetli)\s+zemin",
    re.IGNORECASE,
)

_HIGH_RARITY_THRESHOLD = 60
_HIGH_PACK_SIZE_THRESHOLD = 25
_HIGH_DROP_THRESHOLD = 100


def _is_waystone_or_tablet(item: ParsedItem) -> tuple[bool, bool]:
    """Return (is_waystone, is_tablet)."""
    cls_l = (item.item_class or "").lower()
    base_l = (item.base_type or "").lower()
    is_waystone = (
        "waystone" in cls_l
        or "waystone" in base_l
        or item.waystone_tier is not None
    )
    is_tablet = (
        "tablet" in cls_l
        or "precursor tablet" in base_l
        or base_l.endswith(" tablet")
    )
    return is_waystone, is_tablet


def _first_match_number(match: re.Match[str]) -> str | None:
    for grp in match.groups():
        if grp and grp.isdigit():
            return grp
    return None


def analyze_waystone_mods(item: ParsedItem) -> list[WaystoneBadge]:
    """Analyze PoE 2 1.0 Waystone / Precursor Tablet modifiers into severity badges.

    Returns an empty list for normal gear, weapons, jewellery, flasks, etc.
    Does not emit PoE 1 instant physical/elemental reflect warnings by default.
    """
    is_waystone, is_tablet = _is_waystone_or_tablet(item)
    if not (is_waystone or is_tablet):
        return []

    badges_by_code: dict[str, WaystoneBadge] = {}

    def _add(level: BadgeLevel, code: str, label: str, detail: str) -> None:
        existing = badges_by_code.get(code)
        if existing is None or _SEVERITY_ORDER[level] < _SEVERITY_ORDER[existing.level]:
            badges_by_code[code] = WaystoneBadge(
                level=level,
                code=code,
                label=label,
                detail=detail,
            )

    explicit_count = 0
    for mod in item.mods:
        if mod.origin in (ModOrigin.EXPLICIT, ModOrigin.FRACTURED, ModOrigin.DESECRATED):
            explicit_count += 1
        text = (mod.clean_text or mod.raw_text or "").strip()
        if not text:
            continue

        # --- Critical (#F46060): overcap does NOT save you ---
        m = _MAX_RES_RE.search(text)
        if m:
            val = _first_match_number(m)
            lbl = f"-{val}% Max Res" if val else "-Max Res"
            _add(
                "critical",
                "max_res",
                lbl,
                "Overcapping resistances does NOT mitigate -Max Player Resistances.",
            )

        m = _ELE_PEN_RE.search(text)
        if m:
            val = _first_match_number(m)
            lbl = f"{val}% Ele Pen" if val else "Ele Pen"
            _add(
                "critical",
                "ele_pen",
                lbl,
                "Overcapping resistances does NOT mitigate Monster Elemental Penetration.",
            )

        # --- Danger (#F39C4F) ---
        if _ELE_WEAK_RE.search(text):
            _add(
                "danger",
                "ele_weak",
                "Ele Weakness",
                "Curse lowers elemental resistances; sufficient overcap mitigates this.",
            )

        if _TEMP_CHAINS_RE.search(text):
            _add(
                "danger",
                "temp_chains",
                "Temp Chains",
                "Slows action speed and extends debuff durations.",
            )

        if _ENFEEBLE_RE.search(text):
            _add(
                "danger",
                "enfeeble",
                "Enfeeble",
                "Reduces player damage, critical chance, and accuracy.",
            )

        m = _RECOVERY_RE.search(text)
        if m:
            val = _first_match_number(m)
            lbl = f"-{val}% Recovery" if val else "No/Less Recovery"
            _add(
                "danger",
                "less_recovery",
                lbl,
                "Severely reduces Life, Mana, or Energy Shield recovery.",
            )

        # --- Warn (#F3CA63) ---
        m = _CRIT_RE.search(text)
        if m:
            _add(
                "warn",
                "crit",
                "Monster Crit",
                "Increased monster critical hit chance or critical damage bonus.",
            )

        m = _EXTRA_DMG_RE.search(text)
        if m:
            elem = (m.group(2) or m.group(3) or m.group(4) or "").title()
            val = m.group(1)
            lbl = f"Extra {elem} {val}%" if (elem and val) else (f"Extra {elem}" if elem else "Extra Elem Dmg")
            code = f"extra_{elem.lower()}" if elem else "extra_dmg"
            _add(
                "warn",
                code,
                lbl,
                "Monsters deal bonus elemental or chaos damage on hit.",
            )

        m = _FLASK_CHARGES_RE.search(text)
        if m:
            val = _first_match_number(m)
            lbl = f"-{val}% Flask Chg" if val else "Reduced Flasks"
            _add(
                "warn",
                "flask_charges",
                lbl,
                "Players gain reduced flask charges.",
            )

        m = _GROUND_DMG_RE.search(text)
        if m:
            gtype = (m.group(1) or m.group(2) or "").title()
            lbl = f"{gtype} Ground" if gtype else "Ground Effect"
            _add(
                "warn",
                "ground_dmg",
                lbl,
                "Hazardous ground patches present throughout the area.",
            )

    # --- Good (#3DDC84) ---
    if is_waystone and explicit_count >= 4:
        _add(
            "good",
            "nexus_ready",
            "Nexus Ready (4+)",
            f"{explicit_count} explicit mods — eligible for Corrupted Nexus progression.",
        )

    if item.waystone_rarity is not None and item.waystone_rarity >= _HIGH_RARITY_THRESHOLD:
        _add(
            "good",
            "high_rarity",
            f"Rarity +{item.waystone_rarity}%",
            "High item rarity bonus on this Waystone.",
        )

    if item.waystone_pack_size is not None and item.waystone_pack_size >= _HIGH_PACK_SIZE_THRESHOLD:
        _add(
            "good",
            "high_packsize",
            f"Pack +{item.waystone_pack_size}%",
            "High monster pack size bonus.",
        )

    if item.waystone_drop_chance is not None and item.waystone_drop_chance >= _HIGH_DROP_THRESHOLD:
        _add(
            "good",
            "high_drop",
            f"Drop +{item.waystone_drop_chance}%",
            "High Waystone drop chance bonus.",
        )

    result = list(badges_by_code.values())
    result.sort(key=lambda b: (_SEVERITY_ORDER[b.level], b.code))
    return result


def build_stash_regex(
    selected_keys: list[str],
    *,
    lang: str = "en",
    custom_terms: list[str] | None = None,
    limit: int = STASH_REGEX_LIMIT,
) -> RegexResult:
    """Build a PoE 2 stash/vendor search RegEx from selected chip keys and custom terms.

    Format:
      - Positive terms: quoted AND groups (``"term1" "term2"``).
      - Tablet family chips: OR-combined inside one quoted group (``"breach|ritual"``).
      - Negated exclusion chips (and ``!term`` custom terms): single NOR group (``"!p1|p2"``).
    """
    use_tr = str(lang or "en").strip().lower().startswith("tr")
    seen: set[str] = set()
    active_keys: list[str] = []
    neg_terms: list[str] = []
    tablet_terms: list[str] = []
    pos_blocks: list[str] = []

    for raw_key in selected_keys:
        key = str(raw_key or "").strip()
        if not key or key in seen:
            continue
        chip = REGEX_CHIPS_BY_KEY.get(key)
        if chip is None:
            continue
        seen.add(key)
        active_keys.append(key)
        pat = (chip.pattern_tr if use_tr else chip.pattern_en).strip()
        if not pat:
            continue
        if chip.negate:
            neg_terms.append(pat)
        elif chip.group == "tablet":
            tablet_terms.append(pat)
        elif '"' in pat:
            pos_blocks.append(pat)
        else:
            pos_blocks.append(f'"{pat}"')

    for raw_term in (custom_terms or []):
        term = str(raw_term or "").strip()
        if not term:
            continue
        if len(term) >= 2 and term[0] == '"' and term[-1] == '"':
            term = term[1:-1].strip()
        if not term:
            continue
        if term.startswith("!"):
            inner = term[1:].strip()
            if inner:
                neg_terms.append(inner)
        else:
            pos_blocks.append(f'"{term}"')

    parts: list[str] = []
    if tablet_terms:
        parts.append(f'"{"|".join(tablet_terms)}"')
    parts.extend(pos_blocks)
    if neg_terms:
        parts.append(f'"!{"|".join(neg_terms)}"')

    pattern = " ".join(parts)
    length = len(pattern)
    eff_limit = max(1, int(limit))
    return RegexResult(
        pattern=pattern,
        length=length,
        limit=eff_limit,
        exceeds_limit=length > eff_limit,
        active_keys=active_keys,
    )
