"""Veri modelleri ve tip tanımları."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class ModOrigin(str, Enum):
    EXPLICIT = "explicit"
    IMPLICIT = "implicit"
    RUNE = "rune"
    ENCHANT = "enchant"
    FRACTURED = "fractured"
    DESECRATED = "desecrated"
    CRAFTED = "crafted"


@dataclass
class ItemMod:
    raw_text: str
    clean_text: str
    values: list[float] = field(default_factory=list)
    origin: ModOrigin = ModOrigin.EXPLICIT
    affix_type: str | None = None  # "prefix", "suffix", "implicit", "desecrated", etc.
    tier: int | None = None
    mod_name: str | None = None
    roll_min: float | None = None
    roll_max: float | None = None


@dataclass
class WeaponStats:
    phys_dps: float = 0.0
    ele_dps: float = 0.0
    fire_dps: float = 0.0
    cold_dps: float = 0.0
    lightning_dps: float = 0.0
    chaos_dps: float = 0.0
    total_dps: float = 0.0
    pdps_q20: float = 0.0
    total_dps_q20: float = 0.0
    aps: float = 0.0
    crit_chance: float = 0.0


@dataclass
class ArmourStats:
    armour: float = 0.0
    evasion: float = 0.0
    energy_shield: float = 0.0
    block_chance: float = 0.0
    spirit: float = 0.0


@dataclass
class ParsedItem:
    raw_text: str
    item_class: str = ""
    rarity: str = ""  # Normal, Magic, Rare, Unique, Currency, Gem
    name: str = ""
    base_type: str = ""
    item_level: int | None = None
    quality: int = 0
    corrupted: bool = False
    unidentified: bool = False
    mirrored: bool = False
    stack_size: int = 1
    max_stack: int = 1
    gem_level: int | None = None
    rune_sockets: int = 0
    weapon: WeaponStats | None = None
    armour: ArmourStats | None = None
    mods: list[ItemMod] = field(default_factory=list)
    pseudo_totals: dict[str, float] = field(default_factory=dict)

    @property
    def display_title(self) -> str:
        if self.name and self.base_type and self.name != self.base_type:
            return f"{self.name} ({self.base_type})"
        return self.name or self.base_type or self.item_class or "Bilinmeyen Eşya"


@dataclass
class CurrencyRates:
    league: str
    exalted_per_divine: float = 0.0
    exalted_per_chaos: float = 0.0
    currency_to_exalted: dict[str, float] = field(default_factory=dict)
    fetched_at: float = 0.0


@dataclass
class EconomyQuote:
    name: str
    base_type: str
    category: str
    exalted_value: float
    divine_value: float
    chaos_value: float
    change_7d: float | None = None
    sparkline: list[float | None] = field(default_factory=list)
    volume_exalted: float | None = None
    listing_count: int | None = None
    corrupted: bool = False
    icon_url: str = ""
    source: str = "poe.ninja"
    variant: str = ""


@dataclass
class TradeFilterRow:
    label: str
    stat_id: str | None = None
    filter_kind: str | None = None  # dps, pdps, edps, crit, aps, ar, ev, es, block, spirit, ilvl, quality, sockets, gem_level, corrupted
    value: float | None = None
    min_val: float | None = None
    max_val: float | None = None
    invert: bool = False
    enabled: bool = False
    origin_tag: str = "EXP"
    tier_tag: str = ""
    note: str = ""
    is_key_mod: bool = False
    is_low_value: bool = False


@dataclass
class TradeListing:
    listing_id: str
    seller: str
    indexed: str
    age_text: str
    original_amount: float
    original_currency: str
    exalted_value: float
    divine_value: float
    sale_type: Literal["securable", "whisper"] = "securable"
    gold_fee: int | None = None
    item_name: str = ""
    item_level: int | None = None
    corrupted: bool = False
    seller_url: str = ""


@dataclass
class TradeSearchResult:
    query_id: str
    total: int
    trade_url: str
    listings: list[TradeListing] = field(default_factory=list)
    unique_seller_count: int = 0
    min_exalted: float | None = None
    median_exalted: float | None = None
    max_exalted: float | None = None
    suggested_exalted: float | None = None
    warning: str | None = None
    error: str | None = None


@dataclass
class PriceCheckContext:
    item: ParsedItem
    league: str
    rates: CurrencyRates
    economy_quote: EconomyQuote | None = None
    unidentified_candidates: list[EconomyQuote] = field(default_factory=list)
    filter_rows: list[TradeFilterRow] = field(default_factory=list)
    trade_url: str = ""
    mode: Literal["economy", "unique", "trade_rare", "unidentified_unique"] = "trade_rare"
