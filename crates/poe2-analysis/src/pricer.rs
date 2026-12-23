//! Hybrid price router (poe.ninja/poe2db Economy API + Official Trade2).
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/pricer.py`.

use poe2_core::config::AppConfig;
use poe2_core::i18n::t;
use poe2_core::models::{
    CurrencyRates, EconomyQuote, ParsedItem, PriceCheckContext, TradeFilterRow, TradeSearchResult,
};
use poe2_economy::EconomyClient;
use poe2_matcher::{build_trade_site_url, StatMatcher, TradeQueryOptions};
use poe2_parser::parse_item_text;
use poe2_trade::Trade2Client;

pub use poe2_core::models::format_exalted;

const CURRENCY_ITEM_CLASSES: &[&str] = &[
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
];

const EXCHANGE_EXTRA_CLASSES: &[&str] = &[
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
];

/// Return `true` if the item belongs on the instant Economy Exchange rather than rare Trade2 search.
pub fn is_exchange_item(item_class: &str, rarity: &str, base_type: &str) -> bool {
    if matches!(rarity, "Currency" | "Gem") {
        return true;
    }
    if CURRENCY_ITEM_CLASSES.contains(&item_class) && base_type.contains("Uncut") {
        return true;
    }
    if EXCHANGE_EXTRA_CLASSES.contains(&item_class) {
        return true;
    }
    if matches!(item_class, "Precursor Tablets" | "Waystones") && matches!(rarity, "" | "Normal") {
        return true;
    }
    if rarity == "Normal" && (base_type.contains("Rune") || base_type.contains("Soul Core")) {
        return true;
    }
    false
}

/// Format an Exalted Orb value with optional Divine equivalent when `rates.exalted_per_divine > 0`.
pub fn format_exalted_with_divine(value: f64, rates: Option<&CurrencyRates>) -> String {
    let base = format_exalted(value);
    if !value.is_finite() {
        return base;
    }
    if let Some(r) = rates {
        if r.exalted_per_divine > 0.0 && value >= r.exalted_per_divine {
            let divs = value / r.exalted_per_divine;
            return format!("{base} ({divs:.2} Div)");
        }
    }
    base
}

/// Assemble a `PriceCheckContext` from pre-resolved economy data and `StatMatcher` filter rows.
///
/// This pure helper enables deterministic testing and reuse by both CLI/Tauri and `PriceChecker`.
#[allow(clippy::too_many_arguments)]
pub fn build_price_check_context(
    item: ParsedItem,
    league: String,
    rates: CurrencyRates,
    economy_quote: Option<EconomyQuote>,
    unidentified_candidates: Vec<EconomyQuote>,
    matcher: &StatMatcher,
    min_roll_ratio: f64,
    instant_only: bool,
) -> PriceCheckContext {
    let (mode, filter_rows) = if item.unidentified && item.rarity == "Unique" {
        (
            "unidentified_unique".to_string(),
            matcher.build_filter_rows(&item, 1.0),
        )
    } else if is_exchange_item(&item.item_class, &item.rarity, &item.base_type) {
        if economy_quote.is_some() {
            ("economy".to_string(), Vec::new())
        } else {
            (
                "trade_rare".to_string(),
                matcher.build_filter_rows(&item, min_roll_ratio),
            )
        }
    } else if item.rarity == "Unique" && !item.name.is_empty() {
        ("unique".to_string(), matcher.build_filter_rows(&item, 1.0))
    } else {
        (
            "trade_rare".to_string(),
            matcher.build_filter_rows(&item, min_roll_ratio),
        )
    };

    let use_base = matches!(mode.as_str(), "unique" | "unidentified_unique" | "economy");
    let opts = TradeQueryOptions {
        use_base_type: use_base,
        match_all: false,
        instant_only,
        ..Default::default()
    };
    let payload = matcher.build_trade_query(&item, &filter_rows, &opts);
    let trade_url = build_trade_site_url(&league, &payload);

    PriceCheckContext {
        item,
        league,
        rates,
        economy_quote,
        unidentified_candidates,
        filter_rows,
        trade_url,
        mode,
    }
}

/// Main hybrid pricing coordinator routing between economy API quotes and official Trade2 search.
pub struct PriceChecker<'a> {
    pub config: &'a AppConfig,
    pub economy: &'a EconomyClient,
    pub matcher: &'a StatMatcher,
    pub trade: &'a Trade2Client,
}

impl<'a> PriceChecker<'a> {
    pub fn new(
        config: &'a AppConfig,
        economy: &'a EconomyClient,
        matcher: &'a StatMatcher,
        trade: &'a Trade2Client,
    ) -> Self {
        Self {
            config,
            economy,
            matcher,
            trade,
        }
    }

    pub async fn prepare_check(&self, raw_text: &str) -> Result<PriceCheckContext, String> {
        let item = parse_item_text(raw_text).map_err(|e| e.to_string())?;
        Ok(self.prepare_check_item(item).await)
    }

    pub async fn prepare_check_item(&self, item: ParsedItem) -> PriceCheckContext {
        let league = self.economy.resolve_league(&self.config.league).await;
        let rates = self.economy.get_rates(&league).await;

        let mut economy_quote = None;
        let mut unid_candidates = Vec::new();

        if item.unidentified && item.rarity == "Unique" {
            unid_candidates = self
                .economy
                .lookup_unidentified_unique(&league, &item.base_type)
                .await;
        } else if is_exchange_item(&item.item_class, &item.rarity, &item.base_type)
            || (item.rarity == "Unique" && !item.name.is_empty())
        {
            economy_quote = self.economy.lookup_item(&league, &item).await;
        }

        build_price_check_context(
            item,
            league,
            rates,
            economy_quote,
            unid_candidates,
            self.matcher,
            self.config.min_roll_ratio,
            self.config.instant_buyout_only,
        )
    }

    pub fn build_trade_url(
        &self,
        ctx: &PriceCheckContext,
        filter_rows: &[TradeFilterRow],
        use_base_type: bool,
        match_all: bool,
        instant_only: bool,
    ) -> String {
        let opts = TradeQueryOptions {
            use_base_type,
            match_all,
            instant_only,
            ..Default::default()
        };
        let payload = self
            .matcher
            .build_trade_query(&ctx.item, filter_rows, &opts);
        build_trade_site_url(&ctx.league, &payload)
    }

    pub async fn run_trade_search(
        &self,
        ctx: &PriceCheckContext,
        filter_rows: &[TradeFilterRow],
        use_base_type: bool,
        match_all: bool,
        instant_only: bool,
    ) -> TradeSearchResult {
        // Apply session token without ever logging or returning it.
        self.trade.set_poesessid(&self.config.poesessid);
        let opts = TradeQueryOptions {
            use_base_type,
            match_all,
            instant_only,
            ..Default::default()
        };
        let payload = self
            .matcher
            .build_trade_query(&ctx.item, filter_rows, &opts);
        let mut res = self
            .trade
            .search_and_fetch(
                &ctx.league,
                &payload,
                &ctx.rates,
                10,
                &self.config.account_name,
                true,
            )
            .await;
        let is_lineage_or_support = ctx.item.item_class == "Support Gems"
            || ctx
                .economy_quote
                .as_ref()
                .is_some_and(|q| q.category == "LineageSupportGems");
        if res.error.is_none() && res.listings.is_empty() && is_lineage_or_support {
            res.warning = Some(t("trade.no_listings_lineage_gem"));
        }
        res
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identifies_exchange_items_and_formats_exalted() {
        assert!(is_exchange_item(
            "Stackable Currency",
            "Currency",
            "Divine Orb"
        ));
        assert!(is_exchange_item(
            "Waystones",
            "Normal",
            "Waystone (Tier 15)"
        ));
        assert!(!is_exchange_item("Waystones", "Rare", "Waystone (Tier 15)"));
        assert!(is_exchange_item("Socketable", "Normal", "Iron Rune"));
        assert!(!is_exchange_item("Bows", "Rare", "Gemini Bow"));

        assert_eq!(format_exalted(150.2), "150 Ex");
        assert_eq!(format_exalted(25.45), "25.4 Ex");
        assert_eq!(format_exalted(2.5), "2.50 Ex");
        assert_eq!(format_exalted(f64::NAN), "—");

        let rates = CurrencyRates {
            exalted_per_divine: 300.0,
            ..Default::default()
        };
        assert_eq!(
            format_exalted_with_divine(450.0, Some(&rates)),
            "450 Ex (1.50 Div)"
        );
        assert_eq!(format_exalted_with_divine(120.0, Some(&rates)), "120 Ex");
    }

    #[test]
    fn builds_unid_unique_and_economy_contexts() {
        let matcher = StatMatcher::new();
        let rates = CurrencyRates {
            league: "Standard".to_string(),
            exalted_per_divine: 300.0,
            exalted_per_chaos: 10.0,
            ..Default::default()
        };

        let unid = ParsedItem {
            item_class: "Two Hand Swords".to_string(),
            rarity: "Unique".to_string(),
            base_type: "Vampiric Longsword".to_string(),
            unidentified: true,
            ..Default::default()
        };
        let cand = EconomyQuote {
            name: "Agnar".to_string(),
            base_type: "Vampiric Longsword".to_string(),
            category: "UniqueWeapons".to_string(),
            exalted_value: 300.0,
            ..Default::default()
        };
        let ctx = build_price_check_context(
            unid,
            "Standard".to_string(),
            rates.clone(),
            None,
            vec![cand],
            &matcher,
            0.85,
            true,
        );
        assert_eq!(ctx.mode, "unidentified_unique");
        assert_eq!(ctx.unidentified_candidates.len(), 1);
        assert!(ctx.trade_url.contains("trade/search/poe2/Standard"));

        let div = ParsedItem {
            item_class: "Stackable Currency".to_string(),
            rarity: "Currency".to_string(),
            name: "Divine Orb".to_string(),
            base_type: "Divine Orb".to_string(),
            ..Default::default()
        };
        let quote = EconomyQuote {
            name: "Divine Orb".to_string(),
            base_type: "Divine Orb".to_string(),
            category: "Currency".to_string(),
            exalted_value: 300.0,
            divine_value: 1.0,
            ..Default::default()
        };
        let ctx_econ = build_price_check_context(
            div,
            "Standard".to_string(),
            rates,
            Some(quote),
            Vec::new(),
            &matcher,
            0.85,
            true,
        );
        assert_eq!(ctx_econ.mode, "economy");
        assert!(ctx_econ.economy_quote.is_some());
    }
}
