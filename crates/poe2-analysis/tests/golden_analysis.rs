//! Golden-fixture parity tests verifying 100% alignment with v1.47.0 `tests/golden/analysis_golden.json`.

use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use base64::Engine;
use chrono::{TimeZone, Utc};
use flate2::write::ZlibEncoder;
use flate2::Compression;
use poe2_analysis::{
    analyze_waystone_mods, assess_trial_item, build_ascendancy_trade_query, build_craft_plan,
    build_filter_patch_block, build_reprice_ladder, build_stash_regex, compute_profit_ledger,
    custom_candidate_from_listing, evaluate_item_against_build, format_est_price, grade_item,
    grade_waystone_or_tablet, import_pob2_code, item_content_fingerprint, merge_2h_parry_listings,
    should_use_2h_parry_multi, sort_candidates, strip_patch_block, summarize_triage,
    triage_dump_items, triage_map_by_cell, AscendancySearchOptions, BuildProfile, SoldShopEvent,
    TriageTier,
};
use poe2_core::i18n::set_language;
use poe2_core::models::{
    CurrencyRates, EconomyQuote, ItemMod, ModOrigin, ParsedItem, ShopItemAudit,
    SoldShopEvent as BaseSoldShopEvent, TradeFilterRow, TradeListing, UpgradeSearchOptions,
    WeaponStats,
};
use poe2_matcher::StatMatcher;
use poe2_parser::parse_item_text;
use serde_json::Value;
use std::collections::HashMap;
use std::io::Write;
use std::path::PathBuf;

fn load_golden_json(name: &str) -> Value {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/golden")
        .join(name);
    let raw = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("failed to read golden fixture {}: {e}", path.display()));
    serde_json::from_str(&raw).expect("valid golden json")
}

fn load_parser_case_raw(id: &str) -> String {
    let parser_golden = load_golden_json("parser_golden.json");
    parser_golden["cases"]
        .as_array()
        .expect("cases array")
        .iter()
        .find(|c| c["id"].as_str() == Some(id))
        .unwrap_or_else(|| panic!("missing parser_golden case {id}"))["raw_text"]
        .as_str()
        .expect("raw_text")
        .to_string()
}

fn standard_rates() -> CurrencyRates {
    let mut currency_to_exalted = HashMap::new();
    currency_to_exalted.insert("exalted".to_string(), 1.0);
    currency_to_exalted.insert("divine".to_string(), 300.0);
    currency_to_exalted.insert("chaos".to_string(), 10.0);
    CurrencyRates {
        league: "Standard".to_string(),
        exalted_per_divine: 300.0,
        exalted_per_chaos: 10.0,
        currency_to_exalted,
        ..Default::default()
    }
}

#[test]
fn golden_analysis_all_sections_match_exactly() {
    set_language("tr");
    let golden = load_golden_json("analysis_golden.json");
    let matcher = StatMatcher::new();
    let rates = standard_rates();

    let bow = parse_item_text(&load_parser_case_raw("rare_bow")).expect("parse rare_bow");
    let armour =
        parse_item_text(&load_parser_case_raw("tr_magic_armour")).expect("parse tr_magic_armour");
    let barya = parse_item_text(&load_parser_case_raw("djinn_barya")).expect("parse djinn_barya");
    let waystone =
        parse_item_text(&load_parser_case_raw("magic_waystone")).expect("parse magic_waystone");

    // 1. grade_bow
    let bow_rows = matcher.build_filter_rows(&bow, 0.85);
    let graded = grade_item(&bow, &bow_rows, Some(&rates), None, None, "");
    let graded_json = serde_json::to_value(&graded).expect("serialize grade_bow");
    assert_eq!(graded_json, golden["grade_bow"], "grade_bow mismatch");

    // 2. SHA-256 fingerprints
    let fp_bow = item_content_fingerprint(&bow);
    let fp_armour = item_content_fingerprint(&armour);
    assert_eq!(
        fp_bow,
        golden["fingerprints"]["bow"].as_str().unwrap(),
        "bow fingerprint mismatch"
    );
    assert_eq!(
        fp_armour,
        golden["fingerprints"]["tr_magic_armour"].as_str().unwrap(),
        "tr_magic_armour fingerprint mismatch"
    );

    // 3. profit_ledger
    let fixed_now = Utc.with_ymd_and_hms(2026, 12, 22, 21, 0, 0).unwrap();
    let sold_ev = SoldShopEvent::from(BaseSoldShopEvent {
        listing_id: "s1".to_string(),
        title: "Grim Edge (Broad Sword)".to_string(),
        tab_name: "Sell 1".to_string(),
        listed_exalted: 120.0,
        listed_raw: "120 exalted".to_string(),
        first_seen: "2026-12-22T16:30:00Z".to_string(),
        sold_detected_at: "2026-12-22T20:00:00Z".to_string(),
        duration_hours: Some(3.5),
        duration_text: "3.5h".to_string(),
        speed_hint: "normal".to_string(),
    });
    let ledger = compute_profit_ledger(&[sold_ev], Some(&rates), Some(fixed_now));
    assert_eq!(
        serde_json::to_value(&ledger).unwrap(),
        golden["profit_ledger"],
        "profit_ledger mismatch"
    );

    // 4. reprice_ladder
    let audit = ShopItemAudit {
        listing_id: "a1".to_string(),
        tab_name: "Sell 1".to_string(),
        item: bow.clone(),
        listed_amount: 200.0,
        listed_currency: "exalted".to_string(),
        listed_exalted: 200.0,
        stash_x: Some(0),
        stash_y: Some(0),
        indexed: "2026-12-20T16:00:00Z".to_string(),
        age_hours: Some(52.0),
        age_text: "52h".to_string(),
        sale_type: "securable".to_string(),
        gold_fee: None,
        market_exalted: Some(120.0),
        market_source: "pending".to_string(),
        market_sample_size: 0,
        diff_pct: Some(66.7),
        verdict: "overpriced".to_string(),
        verdict_label: "Pahalı".to_string(),
        suggested_exalted: Some(120.0),
        trade_url: String::new(),
        stale: true,
        note: String::new(),
    };
    let reprice = build_reprice_ladder(&[audit]);
    assert_eq!(
        serde_json::to_value(&reprice).unwrap(),
        golden["reprice_ladder"],
        "reprice_ladder mismatch"
    );

    // 5. ascendancy (query + barya_assess)
    let asc_opts = AscendancySearchOptions {
        kind: "barya".to_string(),
        min_area_level: Some(60),
        max_area_level: Some(75),
        min_trials: Some(3),
        max_budget: 20.0,
        budget_currency: "exalted".to_string(),
        ..Default::default()
    };
    let asc_query = build_ascendancy_trade_query(&matcher, &asc_opts);
    assert_eq!(
        asc_query, golden["ascendancy"]["query"],
        "ascendancy query mismatch"
    );
    let barya_assess = assess_trial_item(&barya, None, &[]);
    assert_eq!(
        serde_json::to_value(&barya_assess).unwrap(),
        golden["ascendancy"]["barya_assess"],
        "barya_assess mismatch"
    );

    // 6. build_profile_eval
    let bp = BuildProfile {
        name: "Deadeye Test".to_string(),
        char_class: "Ranger".to_string(),
        level: 80,
        fire_res: 55,
        cold_res: 75,
        lightning_res: 80,
        chaos_res: 10,
        ..Default::default()
    };
    let bp_eval = evaluate_item_against_build(&armour, &bp, None);
    assert_eq!(
        serde_json::to_value(&bp_eval).unwrap(),
        golden["build_profile_eval"],
        "build_profile_eval mismatch"
    );

    // 7. regex (en, tr, waystone_badges)
    let rx_en = build_stash_regex(&["quant", "rarity"], "en", &[], 250);
    let rx_tr = build_stash_regex(&["quant", "rarity"], "tr", &[], 250);
    let ws_badges = analyze_waystone_mods(&waystone);
    assert_eq!(
        serde_json::to_value(&rx_en).unwrap(),
        golden["regex"]["en"],
        "regex.en mismatch"
    );
    assert_eq!(
        serde_json::to_value(&rx_tr).unwrap(),
        golden["regex"]["tr"],
        "regex.tr mismatch"
    );
    assert_eq!(
        serde_json::to_value(&ws_badges).unwrap(),
        golden["regex"]["waystone_badges"],
        "regex.waystone_badges mismatch"
    );

    // 8. filter_patch_block + filter_stripped
    let sample_quotes = vec![
        EconomyQuote {
            name: "Divine Orb".to_string(),
            base_type: "Divine Orb".to_string(),
            category: "Currency".to_string(),
            exalted_value: 300.0,
            divine_value: 1.0,
            chaos_value: 30.0,
            ..Default::default()
        },
        EconomyQuote {
            name: "Adept Rune".to_string(),
            base_type: "Adept Rune".to_string(),
            category: "Runes".to_string(),
            exalted_value: 15.0,
            divine_value: 0.05,
            chaos_value: 1.5,
            ..Default::default()
        },
    ];
    let block = build_filter_patch_block(
        &sample_quotes,
        Some(&rates),
        "deadeye_lightning",
        1.0,
        20.0,
        true,
    );
    assert_eq!(
        block,
        golden["filter_patch_block"].as_str().unwrap(),
        "filter_patch_block mismatch"
    );
    let stripped = strip_patch_block(&format!("Show\n  BaseType \"Gold\"\n\n{block}\n"));
    assert_eq!(
        stripped,
        golden["filter_stripped"].as_str().unwrap(),
        "filter_stripped mismatch"
    );
}

#[test]
fn craft_advisor_waystone_nexus_forgemark_and_odds_markers() {
    let ws = ParsedItem {
        item_class: "Waystones".to_string(),
        rarity: "Rare".to_string(),
        base_type: "Waystone (Tier 15)".to_string(),
        waystone_tier: Some(15),
        mods: vec![
            ItemMod {
                clean_text: "20% increased Monster Pack Size".to_string(),
                origin: ModOrigin::Explicit,
                ..Default::default()
            },
            ItemMod {
                clean_text: "45% increased Item Rarity".to_string(),
                origin: ModOrigin::Explicit,
                ..Default::default()
            },
        ],
        ..Default::default()
    };
    let plan = build_craft_plan(&ws, "Standard", "auto", "auto", None, None, None);
    assert!(!plan.waystone_grade.as_ref().unwrap().nexus_ready);
    assert_eq!(plan.waystone_grade.as_ref().unwrap().action, "Exalt");
    assert!(plan
        .plan
        .warnings
        .iter()
        .any(|w| w.contains("NOT ready for a Corrupted Nexus")));

    let mut ws4 = ws;
    ws4.mods.push(ItemMod {
        clean_text: "15% increased Rare Monsters".to_string(),
        origin: ModOrigin::Explicit,
        ..Default::default()
    });
    ws4.mods.push(ItemMod {
        clean_text: "Monsters deal 20% extra Cold Damage".to_string(),
        origin: ModOrigin::Explicit,
        ..Default::default()
    });
    assert!(grade_waystone_or_tablet(&ws4).unwrap().nexus_ready);

    let low = ParsedItem {
        item_class: "Two Hand Maces".to_string(),
        rarity: "Magic".to_string(),
        base_type: "Oak Greathammer".to_string(),
        item_level: Some(30),
        ..Default::default()
    };
    let low_plan = build_craft_plan(&low, "Standard", "auto", "auto", None, None, None);
    assert!(low_plan
        .plan
        .warnings
        .iter()
        .any(|w| w.contains("Forgemark warning (iLv ≤ 35)")));
    assert_eq!(format_est_price(Some(25.0), true, "Est."), "Est. 25.0 Ex");
    assert_eq!(format_est_price(None, true, "?"), "?");
}

#[test]
fn pob2_security_guards_zip_bomb_and_poe1_rejection() {
    let mut enc = ZlibEncoder::new(Vec::new(), Compression::best());
    let chunk = vec![b'X'; 64 * 1024];
    for _ in 0..85 {
        enc.write_all(&chunk).unwrap();
    }
    let bomb = URL_SAFE_NO_PAD.encode(enc.finish().unwrap());
    let err = import_pob2_code(&bomb).unwrap_err();
    assert!(err.contains("exceeds maximum allowed size"), "{err}");

    let poe1_samples = [
        r#"<PathOfBuilding targetVersion="3_25"><Build className="Witch"/></PathOfBuilding>"#,
        r#"<PathOfBuilding game="poe1"><Build className="Ranger"/></PathOfBuilding>"#,
        r#"<PathOfBuilding2><Build className="Shadow" ascendClassName="Trickster"/></PathOfBuilding2>"#,
    ];
    for xml in poe1_samples {
        let mut e = ZlibEncoder::new(Vec::new(), Compression::default());
        e.write_all(xml.as_bytes()).unwrap();
        let code = URL_SAFE_NO_PAD.encode(e.finish().unwrap());
        assert!(
            import_pob2_code(&code).is_err(),
            "expected PoE 1 rejection for {xml}"
        );
    }
}

#[test]
fn upgrade_finder_custom_and_parry_merge_plus_dump_triage() {
    let opts = UpgradeSearchOptions {
        max_budget: 100.0,
        budget_currency: "exalted_eq".to_string(),
        max_level: Some(82),
        min_gain_pct: 10.0,
        primary_metric: "auto".to_string(),
        sort_mode: "dps_desc".to_string(),
        instant_only: true,
        include_uniques: true,
        same_base_only: false,
        name_query: String::new(),
        search_mode: "custom".to_string(),
        item_class_override: String::new(),
        rarity_filter: "rare".to_string(),
        match_all_mods: false,
    };
    let rows = vec![TradeFilterRow {
        label: "Grants Skill: Parry".to_string(),
        stat_id: None,
        filter_kind: Some("intrinsic_skill".to_string()),
        value: None,
        min_val: None,
        max_val: None,
        invert: false,
        enabled: true,
        origin_tag: "SKILL".to_string(),
        tier_tag: String::new(),
        note: String::new(),
        is_key_mod: true,
        is_low_value: false,
    }];
    assert!(should_use_2h_parry_multi("Two Hand Swords", &rows, &opts));

    let make_listing = |id: &str, dps: f64, ex: f64| TradeListing {
        listing_id: id.to_string(),
        seller: "S#1".to_string(),
        indexed: "2026-12-22T00:00:00Z".to_string(),
        age_text: "1h".to_string(),
        original_amount: ex,
        original_currency: "exalted".to_string(),
        exalted_value: ex,
        divine_value: ex / 300.0,
        sale_type: "securable".to_string(),
        gold_fee: None,
        item_name: format!("Sword {id}"),
        item_level: Some(80),
        corrupted: false,
        seller_url: String::new(),
        parsed_item: Some(ParsedItem {
            item_class: "Two Hand Swords".to_string(),
            rarity: "Rare".to_string(),
            weapon: Some(WeaponStats {
                total_dps: dps,
                ..Default::default()
            }),
            ..Default::default()
        }),
        hideout_token: String::new(),
        whisper_token: String::new(),
        whisper_text: String::new(),
        continue_token: String::new(),
        note: String::new(),
        icon_url: String::new(),
    };
    let merged = merge_2h_parry_listings(&[
        vec![make_listing("a", 410.0, 20.0)],
        vec![
            make_listing("a", 410.0, 20.0),
            make_listing("b", 590.0, 40.0),
        ],
    ]);
    assert_eq!(merged.len(), 2);
    let mut cands: Vec<_> = merged
        .into_iter()
        .map(|l| custom_candidate_from_listing("Two Hand Swords", l, &opts))
        .collect();
    sort_candidates(&mut cands, "dps_desc", true);
    assert_eq!(cands[0].listing.listing_id, "b");
    assert_eq!(cands[0].candidate_primary, 590.0);

    // Dump triage cell buckets
    let make_audit = |id: &str, x: i32, y: i32, market: f64| ShopItemAudit {
        listing_id: id.to_string(),
        tab_name: "Dump".to_string(),
        item: ParsedItem {
            rarity: "Rare".to_string(),
            ..Default::default()
        },
        listed_amount: 0.0,
        listed_currency: "exalted".to_string(),
        listed_exalted: 0.0,
        stash_x: Some(x),
        stash_y: Some(y),
        indexed: String::new(),
        age_hours: None,
        age_text: "?".to_string(),
        sale_type: "securable".to_string(),
        gold_fee: None,
        market_exalted: Some(market),
        market_source: "poe.ninja".to_string(),
        market_sample_size: 0,
        diff_pct: None,
        verdict: "pending".to_string(),
        verdict_label: String::new(),
        suggested_exalted: None,
        trade_url: String::new(),
        stale: false,
        note: String::new(),
    };
    let triaged = triage_dump_items(
        &[
            make_audit("keep1", 1, 2, 100.0),
            make_audit("check1", 3, 4, 25.0),
            make_audit("vendor1", 5, 6, 1.0),
        ],
        50.0,
        10.0,
    );
    let summary = summarize_triage(&triaged);
    assert_eq!((summary.gold, summary.blue, summary.dim), (1, 1, 1));
    let cells = triage_map_by_cell(&triaged);
    assert_eq!(cells.get(&(1, 2)), Some(&TriageTier::Gold));
    assert_eq!(cells.get(&(3, 4)), Some(&TriageTier::Blue));
    assert_eq!(cells.get(&(5, 6)), Some(&TriageTier::Dim));
}
