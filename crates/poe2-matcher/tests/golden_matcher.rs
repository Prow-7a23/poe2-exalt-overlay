//! Exact parity tests against every section in `tests/golden/matcher_golden.json`.

use percent_encoding::percent_decode_str;
use poe2_core::i18n::set_language;
use poe2_core::models::{
    EconomyQuote, ItemMod, ModOrigin, ParsedItem, TradeListing, UniqueStatOption,
};
use poe2_matcher::{
    apply_extra_filters_to_payload, build_live_search_payload, build_seller_trade_url,
    build_trade_site_url, compute_comparison_bounds, extract_unique_stat_options,
    format_payload_conditions, get_smart_presets, load_core_stats,
    load_default_item_catalog_suggester, strip_suggestion_suffix, to_live_trade_url,
    ExtraStatFilter, ItemSuggestion, LiveSearchFilterSpec, StatMatcher, TradeQueryOptions,
};
use poe2_parser::parse_item_text;
use serde_json::Value;
use std::path::PathBuf;

fn load_golden(filename: &str) -> Value {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/golden")
        .join(filename);
    let raw = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("failed to read {}: {e}", path.display()));
    serde_json::from_str(&raw).expect("valid golden json")
}

fn load_rare_bow_item() -> ParsedItem {
    let parser_golden = load_golden("parser_golden.json");
    let raw_bow = parser_golden["cases"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["id"] == "rare_bow")
        .expect("rare_bow case in parser_golden.json")["raw_text"]
        .as_str()
        .unwrap();
    parse_item_text(raw_bow).expect("parse rare_bow")
}

fn decode_trade_url_query(url: &str) -> (&str, Value) {
    let (prefix, encoded_q) = url.split_once("?q=").expect("trade url must contain ?q=");
    let decoded = percent_decode_str(encoded_q)
        .decode_utf8()
        .expect("valid utf-8 query");
    let json_val: Value = serde_json::from_str(&decoded).expect("valid json query");
    (prefix, json_val)
}

#[test]
fn golden_match_cases() {
    let golden = load_golden("matcher_golden.json");
    let matcher = StatMatcher::new();

    let cases = golden["match_cases"].as_array().unwrap();
    assert!(!cases.is_empty());
    for (idx, case) in cases.iter().enumerate() {
        let item_class = case["item_class"].as_str().unwrap();
        let item_mod: ItemMod = serde_json::from_value(case["mod"].clone()).unwrap();
        let (stat_id, is_inv, fixed_val) = matcher.match_mod(&item_mod, item_class);
        assert_eq!(
            stat_id.as_deref(),
            case["stat_id"].as_str(),
            "match_cases[{idx}] stat_id mismatch for {}",
            item_mod.clean_text
        );
        assert_eq!(
            is_inv,
            case["is_inverted"].as_bool().unwrap(),
            "match_cases[{idx}] is_inverted mismatch for {}",
            item_mod.clean_text
        );
        assert_eq!(
            fixed_val,
            case["fixed_val"].as_f64(),
            "match_cases[{idx}] fixed_val mismatch for {}",
            item_mod.clean_text
        );
    }
}

#[test]
fn golden_market_queries() {
    let golden = load_golden("matcher_golden.json");
    let matcher = StatMatcher::new();

    let q_rm = EconomyQuote {
        name: "Agnar".to_string(),
        base_type: "Runemastered Vampiric Longsword".to_string(),
        category: "UniqueWeapons".to_string(),
        exalted_value: 325.8,
        divine_value: 1.09,
        chaos_value: 30.0,
        ..Default::default()
    };

    let mq = &golden["market_queries"];
    assert_eq!(
        matcher.build_market_trade_query("agnar", Some(&q_rm), false),
        mq["agnar_runemastered"]
    );
    assert_eq!(
        matcher.build_market_trade_query("Agnar Runemastered Vampiric Longsword", None, false),
        mq["agnar_free_text"]
    );
    assert_eq!(
        matcher.build_market_trade_query("Runemastered Vampiric Longsword", None, false),
        mq["runemastered_base"]
    );
    assert_eq!(
        apply_extra_filters_to_payload(
            &matcher.build_market_trade_query("agnar", Some(&q_rm), false),
            &[ExtraStatFilter {
                stat_id: "explicit.stat_518292764".to_string(),
                min: Some(6.4),
                max: Some(7.0),
            }],
            "true",
            3,
        ),
        mq["agnor_filtered"]
    );
}

#[test]
fn golden_live_search() {
    set_language("tr");
    let golden = load_golden("matcher_golden.json");
    let matcher = StatMatcher::new();

    let ls = &golden["live_search"];
    let spec: LiveSearchFilterSpec = serde_json::from_value(ls["spec"].clone()).unwrap();
    let payload = build_live_search_payload(&spec, Some(&matcher));
    assert_eq!(payload, ls["payload"]);

    let conditions = format_payload_conditions(Some(&payload), None, 3);
    let expected_conditions: Vec<String> =
        serde_json::from_value(ls["conditions"].clone()).unwrap();
    assert_eq!(conditions, expected_conditions);
}

#[test]
fn golden_comparison_bounds() {
    let golden = load_golden("matcher_golden.json");
    let cases = golden["comparison_bounds"].as_array().unwrap();
    assert_eq!(cases.len(), 12);
    for (idx, c) in cases.iter().enumerate() {
        let (lo, hi, prefix) = compute_comparison_bounds(
            c["val"].as_f64().unwrap(),
            c["lt"].as_bool().unwrap(),
            c["eq"].as_bool().unwrap(),
            c["gt"].as_bool().unwrap(),
            c["is_float"].as_bool().unwrap(),
        );
        assert_eq!(lo, c["min"].as_f64(), "cmp[{idx}] min");
        assert_eq!(hi, c["max"].as_f64(), "cmp[{idx}] max");
        assert_eq!(prefix, c["prefix"].as_str().unwrap(), "cmp[{idx}] prefix");
    }
}

#[test]
fn golden_strip_suffix_and_typo_agnor() {
    let golden = load_golden("matcher_golden.json");
    for pair in golden["strip_suffix_cases"].as_array().unwrap() {
        let input = pair[0].as_str().unwrap();
        let expected = pair[1].as_str().unwrap();
        assert_eq!(strip_suggestion_suffix(input), expected);
    }

    let suggester = load_default_item_catalog_suggester();
    assert_eq!(suggester.unique_count(), 525);
    assert_eq!(suggester.base_count(), 2516);
    let typo = suggester
        .best_typo_match("agnor", "", "unique")
        .expect("agnor should match Agnar");
    let expected_typo: ItemSuggestion =
        serde_json::from_value(golden["typo_agnor"].clone()).unwrap();
    assert_eq!(typo, expected_typo);

    // Ensure prefix/token suggest works smoothly.
    let suggestions = suggester.suggest("agn", "", "unique", 5);
    assert!(suggestions.iter().any(|s| s.name == "Agnar"));
}

#[test]
fn golden_smart_presets() {
    let golden = load_golden("matcher_golden.json");
    let sp = &golden["smart_presets"];

    let keys = |cls: &str, rar: &str, u: &str| -> Vec<String> {
        get_smart_presets(cls, rar, u)
            .into_iter()
            .map(|c| c.key.to_string())
            .collect()
    };
    let expected = |k: &str| -> Vec<String> { serde_json::from_value(sp[k].clone()).unwrap() };

    assert_eq!(
        keys("Two Hand Swords", "unique", "Agnar"),
        expected("agnar")
    );
    assert_eq!(keys("Life Flasks", "rare", ""), expected("life_flask"));
    assert_eq!(keys("Charms", "rare", ""), expected("charm"));
    assert_eq!(keys("Boots", "magic", ""), expected("magic_boots"));

    // Verify real Agnar flat crit / leech IDs are present in the preset chips.
    let agnar_chips = get_smart_presets("Two Hand Swords", "unique", "Agnar");
    assert_eq!(agnar_chips[0].stat_id, "explicit.stat_518292764");
    assert_eq!(agnar_chips[1].stat_id, "explicit.stat_2694482655");
    assert_eq!(agnar_chips[2].stat_id, "implicit.stat_55876295");
}

#[test]
fn golden_unique_extract_agnar() {
    let golden = load_golden("matcher_golden.json");
    let matcher = StatMatcher::new();

    let l1 = TradeListing {
        listing_id: "ag1".to_string(),
        seller: "S1#1".to_string(),
        indexed: "2026-12-22T20:00:00Z".to_string(),
        age_text: "5dk".to_string(),
        original_amount: 10.0,
        original_currency: "chaos".to_string(),
        exalted_value: 108.1,
        divine_value: 0.35,
        sale_type: "securable".to_string(),
        gold_fee: None,
        item_name: String::new(),
        item_level: None,
        corrupted: false,
        seller_url: String::new(),
        parsed_item: Some(ParsedItem {
            item_class: "Two Hand Swords".to_string(),
            rarity: "Unique".to_string(),
            name: "Agnar".to_string(),
            base_type: "Runemastered Vampiric Longsword".to_string(),
            mods: vec![
                ItemMod {
                    raw_text: "Adds 15 to 25 Chaos damage".to_string(),
                    clean_text: "Adds 15 to 25 Chaos damage".to_string(),
                    values: vec![15.0, 25.0],
                    origin: ModOrigin::Rune,
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "Leeches 9.58% of Physical Damage as Life".to_string(),
                    clean_text: "Leeches 9.58% of Physical Damage as Life".to_string(),
                    values: vec![9.58],
                    origin: ModOrigin::Implicit,
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "+6.5% to Critical Hit Chance".to_string(),
                    clean_text: "+6.5% to Critical Hit Chance".to_string(),
                    values: vec![6.5],
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "+14% to Critical Damage Bonus".to_string(),
                    clean_text: "+14% to Critical Damage Bonus".to_string(),
                    values: vec![14.0],
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
            ],
            ..Default::default()
        }),
        hideout_token: String::new(),
        whisper_token: String::new(),
        whisper_text: String::new(),
        continue_token: String::new(),
        note: String::new(),
        icon_url: String::new(),
    };

    let l2 = TradeListing {
        listing_id: "ag2".to_string(),
        seller: "S2#2".to_string(),
        indexed: "2026-12-22T20:05:00Z".to_string(),
        age_text: "2dk".to_string(),
        original_amount: 1.0,
        original_currency: "divine".to_string(),
        exalted_value: 306.4,
        divine_value: 1.0,
        sale_type: "securable".to_string(),
        gold_fee: None,
        item_name: String::new(),
        item_level: None,
        corrupted: false,
        seller_url: String::new(),
        parsed_item: Some(ParsedItem {
            item_class: "Two Hand Swords".to_string(),
            rarity: "Unique".to_string(),
            name: "Agnar".to_string(),
            base_type: "Runemastered Vampiric Longsword".to_string(),
            mods: vec![
                ItemMod {
                    raw_text: "Leeches 8.90% of Physical Damage as Life".to_string(),
                    clean_text: "Leeches 8.90% of Physical Damage as Life".to_string(),
                    values: vec![8.9],
                    origin: ModOrigin::Implicit,
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "+6.24% to Critical Hit Chance".to_string(),
                    clean_text: "+6.24% to Critical Hit Chance".to_string(),
                    values: vec![6.24],
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "+12% to Critical Damage Bonus".to_string(),
                    clean_text: "+12% to Critical Damage Bonus".to_string(),
                    values: vec![12.0],
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
            ],
            ..Default::default()
        }),
        hideout_token: String::new(),
        whisper_token: String::new(),
        whisper_text: String::new(),
        continue_token: String::new(),
        note: String::new(),
        icon_url: String::new(),
    };

    let extracted = extract_unique_stat_options("Agnar", &[l1, l2], &matcher, None, false);
    let expected: Vec<UniqueStatOption> =
        serde_json::from_value(golden["unique_extract_agnar"].clone()).unwrap();
    assert_eq!(extracted, expected);
}

#[test]
fn golden_bow_filter_rows_query_and_trade_urls() {
    set_language("tr");
    let golden = load_golden("matcher_golden.json");
    let matcher = StatMatcher::new();
    let bow = load_rare_bow_item();

    let rows = matcher.build_filter_rows(&bow, 0.85);
    let rows_json = serde_json::to_value(&rows).unwrap();
    assert_eq!(rows_json, golden["bow_filter_rows"]);

    let bow_query = matcher.build_trade_query(&bow, &rows, &TradeQueryOptions::default());
    assert_eq!(bow_query, golden["bow_trade_query"]);

    let urls = &golden["trade_urls"];
    let site_url = build_trade_site_url("Standard", &bow_query);
    let (site_prefix, site_decoded) = decode_trade_url_query(&site_url);
    let (exp_site_prefix, exp_site_decoded) =
        decode_trade_url_query(urls["site"].as_str().unwrap());
    assert_eq!(site_prefix, exp_site_prefix);
    assert_eq!(site_decoded, exp_site_decoded);

    let seller_url = build_seller_trade_url("Standard", &bow_query, "Exile#1");
    let (seller_prefix, seller_decoded) = decode_trade_url_query(&seller_url);
    let (exp_seller_prefix, exp_seller_decoded) =
        decode_trade_url_query(urls["seller"].as_str().unwrap());
    assert_eq!(seller_prefix, exp_seller_prefix);
    assert_eq!(seller_decoded, exp_seller_decoded);
    assert!(seller_url.contains("Exile%231"));

    assert_eq!(
        to_live_trade_url("https://www.pathofexile.com/trade2/search/poe2/Standard/Q123"),
        urls["live"].as_str().unwrap()
    );
}

#[test]
fn core_stats_contains_at_least_210_skill_entries() {
    let entries = load_core_stats(None).expect("load core_stats.json");
    let skill_count = entries
        .iter()
        .filter(|e| e.ids.iter().any(|(k, _)| k == "skill"))
        .count();
    assert!(
        skill_count >= 210,
        "expected >=210 skill.* entries, got {skill_count}"
    );
}
