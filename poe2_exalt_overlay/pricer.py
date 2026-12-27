"""Hibrit fiyat yönlendiricisi (Ekonomi API + Resmi Trade2)."""

from __future__ import annotations

from .config import AppConfig
from .economy_client import EconomyClient
from .i18n import t
from .item_parser import _CURRENCY_ITEM_CLASSES, parse_item_text
from .models import (
    EconomyQuote,
    ParsedItem,
    PriceCheckContext,
    TradeFilterRow,
    TradeSearchResult,
)
from .stat_matcher import StatMatcher, build_trade_site_url
from .trade_client import Trade2Client


class PriceChecker:
    """Eşya türüne göre poe.ninja veya Trade2 aramasına yönlendiren ana motor."""

    def __init__(
        self,
        config: AppConfig,
        economy: EconomyClient,
        matcher: StatMatcher,
        trade: Trade2Client,
    ) -> None:
        self.config = config
        self.economy = economy
        self.matcher = matcher
        self.trade = trade

    def _is_exchange_item(self, item_class: str, rarity: str, base_type: str) -> bool:
        if rarity in ("Currency", "Gem"):
            return True
        if item_class in _CURRENCY_ITEM_CLASSES and "Uncut" in base_type:
            return True
        if item_class in (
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
            "Support Gems",
            "Skill Gems",
            "Spirit Gems",
            "Uncut Skill Gems",
            "Uncut Support Gems",
            "Uncut Spirit Gems",
        ):
            return True
        if item_class in ("Precursor Tablets", "Waystones") and rarity in ("", "Normal"):
            return True
        if rarity == "Normal" and ("Rune" in base_type or "Soul Core" in base_type):
            return True
        return False

    def prepare_check(self, raw_text: str) -> PriceCheckContext:
        item = parse_item_text(raw_text)
        return self.prepare_check_item(item)

    def prepare_check_item(self, item: ParsedItem) -> PriceCheckContext:
        league = self.economy.resolve_league(self.config.league)
        rates = self.economy.get_rates(league)

        economy_quote: EconomyQuote | None = None
        unid_candidates: list[EconomyQuote] = []
        filter_rows: list[TradeFilterRow] = []

        is_upgraded_cut_gem = (
            (item.rarity == "Gem" or item.item_class in ("Skill Gems", "Spirit Gems", "Active Skill Gems", "Meta Gems"))
            and "uncut" not in (item.base_type or "").lower()
            and "uncut" not in (item.item_class or "").lower()
            and (item.rune_sockets >= 3 or item.quality >= 15 or (item.gem_level or 0) >= 20)
        )

        if item.unidentified and item.rarity == "Unique":
            mode = "unidentified_unique"
            unid_candidates = self.economy.lookup_unidentified_unique(league, item.base_type)
            filter_rows = self.matcher.build_filter_rows(item, min_roll_ratio=1.0)
        elif not is_upgraded_cut_gem and self._is_exchange_item(item.item_class, item.rarity, item.base_type):
            economy_quote = self.economy.lookup_item(league, item)
            if economy_quote is not None:
                mode = "economy"
            else:
                mode = "trade_rare"
                filter_rows = self.matcher.build_filter_rows(item, min_roll_ratio=self.config.min_roll_ratio)
        elif item.rarity == "Unique" and item.name:
            mode = "unique"
            economy_quote = self.economy.lookup_item(league, item)
            filter_rows = self.matcher.build_filter_rows(item, min_roll_ratio=1.0)
        else:
            mode = "trade_rare"
            filter_rows = self.matcher.build_filter_rows(item, min_roll_ratio=self.config.min_roll_ratio)

        use_base = mode in ("unique", "unidentified_unique", "economy")
        payload = self.matcher.build_trade_query(
            item,
            filter_rows,
            use_base_type=use_base,
            match_all=False,
            instant_only=self.config.instant_buyout_only,
        )
        trade_url = build_trade_site_url(league, payload)

        return PriceCheckContext(
            item=item,
            league=league,
            rates=rates,
            economy_quote=economy_quote,
            unidentified_candidates=unid_candidates,
            filter_rows=filter_rows,
            trade_url=trade_url,
            mode=mode,
        )

    def build_trade_url(
        self,
        ctx: PriceCheckContext,
        filter_rows: list[TradeFilterRow],
        use_base_type: bool = False,
        match_all: bool = False,
        instant_only: bool = True,
    ) -> str:
        payload = self.matcher.build_trade_query(
            ctx.item,
            filter_rows,
            use_base_type=use_base_type,
            match_all=match_all,
            instant_only=instant_only,
        )
        return build_trade_site_url(ctx.league, payload)

    def run_trade_search(
        self,
        ctx: PriceCheckContext,
        filter_rows: list[TradeFilterRow],
        use_base_type: bool = False,
        match_all: bool = False,
        instant_only: bool = True,
    ) -> TradeSearchResult:
        self.trade.set_poesessid(self.config.poesessid)
        payload = self.matcher.build_trade_query(
            ctx.item,
            filter_rows,
            use_base_type=use_base_type,
            match_all=match_all,
            instant_only=instant_only,
        )
        res = self.trade.search_and_fetch(
            ctx.league,
            payload,
            ctx.rates,
            exclude_account=self.config.account_name,
        )
        is_lineage_or_support = (
            ctx.item.item_class == "Support Gems"
            or (ctx.economy_quote is not None and ctx.economy_quote.category == "LineageSupportGems")
        )
        if not res.error and not res.listings and is_lineage_or_support:
            res.warning = t("trade.no_listings_lineage_gem")
        return res
