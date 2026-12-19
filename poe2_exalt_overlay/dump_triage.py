"""Zero-API Quad/Dump-Tab item triage engine (Gold / Blue / Dim).

Pure module (zero Qt imports) that classifies already-fetched ``ShopItemAudit``
entries without issuing any extra Trade2 requests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .models import ItemMod, ModOrigin, ParsedItem, ShopItemAudit

TriageTier = Literal["gold", "blue", "dim"]

_AFFIX_ORIGINS: frozenset[ModOrigin] = frozenset({
    ModOrigin.EXPLICIT,
    ModOrigin.FRACTURED,
    ModOrigin.DESECRATED,
    ModOrigin.CRAFTED,
})

_KEY_MOD_RE = re.compile(
    r"(?:"
    r"to maximum life|"
    r"to all elemental resistances|"
    r"to (?:fire|cold|lightning|chaos) resistance|"
    r"increased movement speed|"
    r"to level of all .*skills|"
    r"to spirit|"
    r"increased physical damage|"
    r"adds \d+.*(?:physical|fire|cold|lightning|chaos) damage|"
    r"increased (?:attack|cast) speed|"
    r"increased critical (?:hit chance|damage bonus)|"
    r"increased rarity of items found|"
    r"increased (?:armour|evasion rating|energy shield)|"
    r"to maximum energy shield|"
    r"to maximum mana|"
    r"minions deal .*increased damage|"
    r"increased spell damage|"
    r"increased elemental damage with attacks"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TriageResult:
    """Single item classification produced by ``triage_items``."""

    listing_id: str
    tab_name: str
    stash_x: int | None
    stash_y: int | None
    tier: TriageTier
    est_exalted: float | None
    reason: str


def _effective_exalted(audit: ShopItemAudit) -> float | None:
    if audit.market_exalted is not None and audit.market_exalted > 0:
        return float(audit.market_exalted)
    if audit.listed_exalted > 0:
        return float(audit.listed_exalted)
    return None


def _mod_roll_pct(mod: ItemMod) -> float | None:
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


def _is_key_mod(mod: ItemMod) -> bool:
    txt = (mod.clean_text or mod.raw_text or "").strip()
    if not txt:
        return False
    return bool(_KEY_MOD_RE.search(txt))


def _has_high_roll_unique(item: ParsedItem) -> bool:
    if (item.rarity or "").strip().lower() != "unique":
        return False
    for mod in item.mods:
        pct = _mod_roll_pct(mod)
        if pct is not None and pct >= 75.0:
            return True
    return False


def _classify_audit(
    audit: ShopItemAudit,
    *,
    gold_min_ex: float,
    blue_min_ex: float,
) -> TriageResult:
    item = audit.item
    est_ex = _effective_exalted(audit)

    has_fractured = any(m.origin == ModOrigin.FRACTURED for m in item.mods)
    has_desecrated = bool(item.unrevealed_desecrated) or any(
        m.origin == ModOrigin.DESECRATED for m in item.mods
    )
    high_roll_unique = _has_high_roll_unique(item)
    t1_count = sum(
        1 for m in item.mods if m.origin in _AFFIX_ORIGINS and m.tier is not None and m.tier <= 1
    )
    key_mod_count = sum(
        1 for m in item.mods if m.origin in _AFFIX_ORIGINS and _is_key_mod(m)
    )
    ilvl = int(item.item_level or 0)

    tier: TriageTier
    reason: str

    # Gold: inspect / price-check / keep
    if has_fractured:
        tier, reason = "gold", "fractured"
    elif has_desecrated:
        tier, reason = "gold", "desecrated"
    elif high_roll_unique:
        tier, reason = "gold", "unique_high_roll"
    elif est_ex is not None and est_ex >= gold_min_ex:
        tier, reason = "gold", "value_gold"
    elif t1_count >= 2:
        tier, reason = "gold", "multi_t1"
    elif ilvl >= 80 and key_mod_count >= 1:
        tier, reason = "gold", "high_ilvl_key_mod"
    # Blue: quick-sell
    elif est_ex is not None and est_ex >= blue_min_ex:
        tier, reason = "blue", "value_blue"
    elif t1_count == 1 or key_mod_count >= 2:
        tier, reason = "blue", "synergy_blue"
    elif ilvl >= 75 and key_mod_count >= 1:
        tier, reason = "blue", "ilvl_key_blue"
    # Dim: vendor / disenchant
    else:
        tier, reason = "dim", "vendor"

    return TriageResult(
        listing_id=audit.listing_id,
        tab_name=audit.tab_name,
        stash_x=audit.stash_x,
        stash_y=audit.stash_y,
        tier=tier,
        est_exalted=est_ex,
        reason=reason,
    )


def triage_items(
    audits: list[ShopItemAudit],
    *,
    gold_min_ex: float = 50.0,
    blue_min_ex: float = 10.0,
) -> list[TriageResult]:
    """Classify ``ShopItemAudit`` items into Gold / Blue / Dim with zero API calls."""
    safe_gold = max(0.0, float(gold_min_ex))
    safe_blue = max(0.0, min(safe_gold, float(blue_min_ex)))
    return [
        _classify_audit(audit, gold_min_ex=safe_gold, blue_min_ex=safe_blue)
        for audit in audits
    ]


def summarize_triage(results: list[TriageResult]) -> dict[str, int]:
    """Return tier counts (``gold``, ``blue``, ``dim``, ``total``)."""
    counts = {"gold": 0, "blue": 0, "dim": 0, "total": len(results)}
    for res in results:
        if res.tier in ("gold", "blue", "dim"):
            counts[res.tier] += 1
    return counts


def triage_map_by_id(results: list[TriageResult]) -> dict[str, TriageTier]:
    """Build a ``listing_id -> tier`` mapping for ``StashHighlightOverlay``."""
    return {res.listing_id: res.tier for res in results if res.listing_id}
