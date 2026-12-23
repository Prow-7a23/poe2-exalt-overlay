//! Golden fixture parity tests and hermetic `wiremock` integration tests for `poe2-economy`.

use poe2_core::models::{CurrencyRates, EconomyQuote, ParsedItem};
use poe2_economy::{
    best_conversion_route, compute_flip_radar, compute_manual_ange_flip, parse_poe2db_economy_html,
    reconstruct_price_history, ConversionRoute, EconomyClient, FlipOpportunity, ManualFlipResult,
    ALL_EXCHANGE_CATEGORIES, CORE_EXCHANGE_CATEGORIES, CORE_STASH_CATEGORIES,
    POE2DB_CATEGORY_SLUGS,
};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;
use wiremock::matchers::{header, method, path, query_param};
use wiremock::{Mock, MockServer, Request, Respond, ResponseTemplate};

fn load_golden() -> Value {
    let p =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/golden/economy_golden.json");
    let raw = std::fs::read_to_string(&p).expect("read economy_golden.json");
    serde_json::from_str(&raw).expect("parse economy_golden.json")
}

fn assert_f64_close(actual: f64, expected: f64, tol: f64, label: &str) {
    assert!(
        (actual - expected).abs() <= tol,
        "{label}: actual={actual:?} expected={expected:?} diff={}",
        (actual - expected).abs()
    );
}

#[test]
fn golden_poe2db_html_parse_and_rates() {
    let golden = load_golden();
    let cur_html = golden["poe2db_currency_html"].as_str().unwrap();
    let runes_html = golden["poe2db_runes_html"].as_str().unwrap();

    let mut rates_acc = HashMap::new();
    let (cur_quotes, ex_per_div, ex_per_chaos) =
        parse_poe2db_economy_html(cur_html, "Currency", &mut rates_acc, 0.0, 0.0);

    let expected_cur = &golden["poe2db_currency_quotes"];
    let expected_cur_quotes: Vec<EconomyQuote> =
        serde_json::from_value(expected_cur[0].clone()).unwrap();
    assert_eq!(cur_quotes, expected_cur_quotes);
    assert_f64_close(
        ex_per_div,
        expected_cur[1].as_f64().unwrap(),
        1e-12,
        "currency ex_per_div",
    );
    assert_f64_close(
        ex_per_chaos,
        expected_cur[2].as_f64().unwrap(),
        1e-12,
        "currency ex_per_chaos",
    );

    let chaos_rate = *rates_acc.get("chaos").expect("chaos rate indexed");
    let (rune_quotes, rune_ex_div, rune_ex_chaos) =
        parse_poe2db_economy_html(runes_html, "Runes", &mut rates_acc, ex_per_div, chaos_rate);

    let expected_rune = &golden["poe2db_rune_quotes"];
    let expected_rune_quotes: Vec<EconomyQuote> =
        serde_json::from_value(expected_rune[0].clone()).unwrap();
    assert_eq!(rune_quotes, expected_rune_quotes);
    assert_f64_close(
        rune_ex_div,
        expected_rune[1].as_f64().unwrap(),
        1e-12,
        "rune ex_per_div",
    );
    assert_f64_close(
        rune_ex_chaos,
        expected_rune[2].as_f64().unwrap(),
        1e-12,
        "rune ex_per_chaos",
    );

    let expected_rates: HashMap<String, f64> =
        serde_json::from_value(golden["poe2db_rates"].clone()).unwrap();
    assert_eq!(rates_acc, expected_rates);
}

#[test]
fn golden_sparkline_reconstruct() {
    let golden = load_golden();
    let expected: Vec<f64> =
        serde_json::from_value(golden["sparkline_reconstruct"].clone()).unwrap();
    let sparkline = vec![
        Some(0.0),
        Some(-6.2),
        Some(1.5),
        Some(5.8),
        Some(12.4),
        Some(15.1),
        Some(18.5),
    ];
    let actual = reconstruct_price_history(&sparkline, 145.0, Some(18.5));
    assert_eq!(actual.len(), expected.len());
    for (i, (a, e)) in actual.iter().zip(expected.iter()).enumerate() {
        assert_f64_close(*a, *e, 1e-12, &format!("sparkline[{i}]"));
    }
}

#[test]
fn golden_exchange_route_flip_and_manual_calc() {
    let golden = load_golden();
    let ex_golden = &golden["exchange"];

    let rates = CurrencyRates {
        league: "Standard".to_string(),
        exalted_per_divine: 300.0,
        exalted_per_chaos: 10.0,
        currency_to_exalted: [
            ("exalted".to_string(), 1.0),
            ("divine".to_string(), 300.0),
            ("chaos".to_string(), 10.0),
        ]
        .into_iter()
        .collect(),
        fetched_at: 0.0,
        source: "poe.ninja".to_string(),
    };
    let actual_routes = best_conversion_route(2.0, "divine", "chaos", &rates, None);
    let expected_routes: Vec<ConversionRoute> =
        serde_json::from_value(ex_golden["route_div_to_chaos"].clone()).unwrap();
    assert_eq!(actual_routes, expected_routes);

    let quotes = vec![
        EconomyQuote {
            name: "Divine Orb".to_string(),
            base_type: "Divine Orb".to_string(),
            category: "Currency".to_string(),
            exalted_value: 300.0,
            divine_value: 1.0,
            chaos_value: 30.0,
            change_7d: Some(12.5),
            volume_exalted: Some(50000.0),
            ..Default::default()
        },
        EconomyQuote {
            name: "Chaos Orb".to_string(),
            base_type: "Chaos Orb".to_string(),
            category: "Currency".to_string(),
            exalted_value: 10.0,
            divine_value: 1.0 / 30.0,
            chaos_value: 1.0,
            change_7d: Some(-4.0),
            volume_exalted: Some(80000.0),
            ..Default::default()
        },
        EconomyQuote {
            name: "Adept Rune".to_string(),
            base_type: "Adept Rune".to_string(),
            category: "Runes".to_string(),
            exalted_value: 15.0,
            divine_value: 0.05,
            chaos_value: 1.5,
            change_7d: Some(48.0),
            volume_exalted: Some(4200.0),
            ..Default::default()
        },
    ];
    let actual_radar = compute_flip_radar(&quotes, Some(&rates), 15);
    let expected_radar: Vec<FlipOpportunity> =
        serde_json::from_value(ex_golden["flip_radar"].clone()).unwrap();
    assert_eq!(actual_radar.len(), expected_radar.len());
    for (i, (a, e)) in actual_radar.iter().zip(expected_radar.iter()).enumerate() {
        assert_eq!(a.name, e.name, "flip_radar[{i}].name");
        assert_eq!(a.category, e.category, "flip_radar[{i}].category");
        assert_f64_close(a.exalted_value, e.exalted_value, 1e-12, "exalted_value");
        assert_f64_close(a.change_7d, e.change_7d, 1e-12, "change_7d");
        assert_f64_close(a.volume_exalted, e.volume_exalted, 1e-12, "volume_exalted");
        assert_f64_close(a.score, e.score, 1e-11, "score");
        assert_eq!(a.estimated, e.estimated);
    }

    let actual_manual = compute_manual_ange_flip(100.0, 120.0, 5.0, 1000);
    let expected_manual: ManualFlipResult =
        serde_json::from_value(ex_golden["manual_flip"].clone()).unwrap();
    assert_eq!(actual_manual, expected_manual);
}

fn currency_payload() -> Value {
    json!({
        "core": {
            "items": [
                {"id": "divine", "name": "Divine Orb", "image": "", "category": "Currency", "detailsId": "divine-orb"},
                {"id": "exalted", "name": "Exalted Orb", "image": "", "category": "Currency", "detailsId": "exalted-orb"},
                {"id": "chaos", "name": "Chaos Orb", "image": "", "category": "Currency", "detailsId": "chaos-orb"}
            ],
            "rates": {"exalted": 200.0, "chaos": 25.0},
            "primary": "divine",
            "secondary": "chaos"
        },
        "lines": [
            {"id": "vaal-orb", "primaryValue": 0.015, "volumePrimaryValue": 100.0, "sparkline": {"totalChange": 5.0, "data": [1, 2, 3]}}
        ],
        "items": [
            {"id": "vaal-orb", "name": "Vaal Orb", "image": "", "category": "Currency", "detailsId": "vaal-orb"}
        ]
    })
}

fn runes_payload() -> Value {
    json!({
        "core": {
            "items": [
                {"id": "divine", "name": "Divine Orb"},
                {"id": "exalted", "name": "Exalted Orb"},
                {"id": "chaos", "name": "Chaos Orb"}
            ],
            "rates": {"exalted": 200.0, "chaos": 25.0},
            "primary": "divine"
        },
        "lines": [
            {"id": "adept-rune", "primaryValue": 0.03, "volumePrimaryValue": 12.0, "sparkline": {"totalChange": 42.5, "data": [1, 1.2, 1.5, 2.0]}}
        ],
        "items": [
            {"id": "adept-rune", "name": "Adept Rune", "category": "Runes", "detailsId": "adept-rune"}
        ]
    })
}

fn unique_armours_payload() -> Value {
    json!({
        "core": {"rates": {"exalted": 200.0, "chaos": 25.0}, "primary": "divine"},
        "lines": [
            {"name": "Alpha's Howl", "baseType": "Expert Hexer's Robe", "primaryValue": 1.5, "listingCount": 14, "corrupted": false},
            {"name": "Budget Robe", "baseType": "Expert Hexer's Robe", "primaryValue": 0.05, "listingCount": 80, "corrupted": false},
            {"name": "Alpha's Howl", "baseType": "Expert Hexer's Robe", "primaryValue": 2.0, "listingCount": 5, "corrupted": true}
        ]
    })
}

async fn mount_ninja_happy_path(server: &MockServer) {
    Mock::given(method("GET"))
        .and(path("/leagues"))
        .respond_with(
            ResponseTemplate::new(200)
                .insert_header("ETag", "\"leagues-v1\"")
                .set_body_json(json!([
                    {"id": "Test League", "name": "Test League"},
                    {"id": "Standard", "name": "Standard"}
                ])),
        )
        .mount(server)
        .await;

    for &cat in ALL_EXCHANGE_CATEGORIES {
        let body = match cat {
            "Currency" => currency_payload(),
            "Runes" => runes_payload(),
            "Idols" => json!({
                "core": {"rates": {"exalted": 200.0, "chaos": 25.0}, "primary": "divine"},
                "lines": [{"id": "war-idol", "primaryValue": 0.25, "volumePrimaryValue": 4.0}],
                "items": [{"id": "war-idol", "name": "War Idol", "category": "Idols", "detailsId": "war-idol"}]
            }),
            _ => {
                json!({"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": [], "items": []})
            }
        };
        Mock::given(method("GET"))
            .and(path("/exchange/current/overview"))
            .and(query_param("type", cat))
            .respond_with(ResponseTemplate::new(200).set_body_json(body))
            .mount(server)
            .await;
    }

    for &cat in CORE_STASH_CATEGORIES {
        let body = if cat == "UniqueArmours" {
            unique_armours_payload()
        } else {
            json!({"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": []})
        };
        Mock::given(method("GET"))
            .and(path("/stash/current/item/overview"))
            .and(query_param("type", cat))
            .respond_with(ResponseTemplate::new(200).set_body_json(body))
            .mount(server)
            .await;
    }
    // Mount remaining stash categories for secondary lookups.
    for cat in ["UniqueSanctumRelics", "UniqueTablets", "PrecursorTablets"] {
        Mock::given(method("GET"))
            .and(path("/stash/current/item/overview"))
            .and(query_param("type", cat))
            .respond_with(ResponseTemplate::new(200).set_body_json(
                json!({"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": []}),
            ))
            .mount(server)
            .await;
    }
}

async fn mount_poe2db_fallback(server: &MockServer) {
    let cur_html = r#"
<table><tbody>
  <tr>
    <td><div class="d-flex"><a href="Economy_mirror"><img class="size32" src="https://web.poecdn.com/mirror.png"/>Mirror of Kalandra</a></div></td>
    <td>847 <a href="Economy_divine"><img/></a> 1 <a href="Economy_mirror"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 30 11 L 60 1"/></svg> <span>+12%</span></td>
    <td><div class="text-end">168</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_divine"><img src="https://web.poecdn.com/divine.png"/>Divine Orb</a></div></td>
    <td>31.3 <a href="Economy_chaos"><img/></a> 1 <a href="Economy_divine"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 11 L 60 11"/></svg> <span>0%</span></td>
    <td><div class="text-end">12,345</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_exalted"><img src="https://web.poecdn.com/exalt.png"/>Exalted Orb</a></div></td>
    <td>1 <a href="Economy_divine"><img/></a> 211 <a href="Economy_exalted"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 1 L 60 21"/></svg> <span>-79%</span></td>
    <td><div class="text-end">74,762,729</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_chaos"><img src="https://web.poecdn.com/chaos.png"/>Chaos Orb</a></div></td>
    <td>1 <a href="Economy_divine"><img/></a> 31.3 <a href="Economy_chaos"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 10 L 60 12"/></svg> <span>-5%</span></td>
    <td><div class="text-end">56,439,319</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_vaal"><img/>Vaal Orb</a></div></td>
    <td>1 <a href="Economy_chaos"><img/></a> 3.86 <a href="Economy_vaal"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 60 5"/></svg> <span>+29%</span></td>
    <td><div class="text-end">579,518</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_artificers"><img/>Artificer&#039;s Orb</a></div></td>
    <td>1.19 <a href="Economy_exalted"><img/></a> 1 <a href="Economy_artificers"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 18 L 60 10"/></svg> <span>+15%</span></td>
    <td><div class="text-end">500,000</div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_whetstone"><img/>Blacksmith&#039;s Whetstone</a></div></td>
    <td>1.38 <a href="Economy_exalted"><img/></a> 1 <a href="Economy_whetstone"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 60 1"/></svg> <span>+196%</span></td>
    <td><div class="text-end">714,367</div></td>
  </tr>
</tbody></table>
"#;
    let runes_html = r#"
<table><tbody>
  <tr>
    <td><div class="d-flex"><a href="Economy_adept-rune"><img src="https://web.poecdn.com/adept.png"/>Adept Rune</a></div></td>
    <td>1.5 <a href="Economy_chaos"><img/></a> 1 <a href="Economy_adept-rune"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 30 14 L 60 3"/></svg> <span>+48%</span></td>
    <td><div class="text-end">4,200</div></td>
  </tr>
</tbody></table>
"#;

    for &(cat, slug) in POE2DB_CATEGORY_SLUGS {
        let html = match cat {
            "Currency" => cur_html,
            "Runes" => runes_html,
            _ => "<table><tbody></tbody></table>",
        };
        Mock::given(method("GET"))
            .and(path(format!("/{slug}")))
            .respond_with(ResponseTemplate::new(200).set_body_string(html))
            .mount(server)
            .await;
    }
}

#[tokio::test]
async fn wiremock_ninja_exchange_stash_lookups_and_disk_cache() {
    let ninja = MockServer::start().await;
    let poe2db = MockServer::start().await;
    mount_ninja_happy_path(&ninja).await;

    let tmp = tempfile::tempdir().unwrap();
    let econ =
        EconomyClient::with_base_urls(tmp.path().to_path_buf(), ninja.uri(), poe2db.uri()).unwrap();

    let league = econ.resolve_league("auto").await;
    assert_eq!(league, "Test League");

    let rates = econ.get_rates(&league).await;
    assert_eq!(rates.source, "poe.ninja");
    assert_f64_close(rates.exalted_per_divine, 200.0, 1e-6, "ex_per_div");
    assert_f64_close(rates.exalted_per_chaos, 8.0, 1e-6, "ex_per_chaos");
    assert_eq!(rates.currency_to_exalted.get("exalted"), Some(&1.0));
    assert_eq!(rates.currency_to_exalted.get("div"), Some(&200.0));
    assert_f64_close(rates.currency_to_exalted["vaal"], 3.0, 1e-6, "vaal rate");

    let rune_item = ParsedItem {
        rarity: "Currency".into(),
        name: "Adept Rune".into(),
        base_type: "Adept Rune".into(),
        ..Default::default()
    };
    let rune_q = econ
        .lookup_item(&league, &rune_item)
        .await
        .expect("rune found");
    assert_eq!(rune_q.source, "poe.ninja");
    assert_f64_close(rune_q.exalted_value, 6.0, 1e-6, "rune ex value");
    assert_f64_close(rune_q.change_7d.unwrap(), 42.5, 1e-6, "rune change_7d");

    // Corrupted unique lookup prefers corrupted match.
    let corr_unique = ParsedItem {
        rarity: "Unique".into(),
        name: "Alpha's Howl".into(),
        base_type: "Expert Hexer's Robe".into(),
        corrupted: true,
        ..Default::default()
    };
    let uq = econ
        .lookup_item(&league, &corr_unique)
        .await
        .expect("unique found");
    assert!(uq.corrupted);
    assert_f64_close(uq.exalted_value, 400.0, 1e-6, "corrupted unique value");

    // Unidentified unique prefers uncorrupted variant per unique name, sorted high-to-low.
    let cands = econ
        .lookup_unidentified_unique(&league, "Expert Hexer's Robe")
        .await;
    assert_eq!(cands.len(), 2);
    assert_eq!(cands[0].name, "Alpha's Howl");
    assert!(!cands[0].corrupted);
    assert_f64_close(cands[0].exalted_value, 300.0, 1e-6, "unid alpha");
    assert_eq!(cands[1].name, "Budget Robe");
    assert_f64_close(cands[1].exalted_value, 10.0, 1e-6, "unid budget");

    // Market search 4-tier matching + secondary category auto-load (Idols).
    let idol_hits = econ
        .search_market(&league, "war", Some("Idols"), false)
        .await;
    assert_eq!(idol_hits.len(), 1);
    assert_eq!(idol_hits[0].name, "War Idol");
    assert_f64_close(idol_hits[0].exalted_value, 50.0, 1e-6, "idol ex value");

    let all_quotes = econ.get_all_quotes(&league, false).await;
    assert!(all_quotes.len() >= 6);

    // Second client reusing disk cache must make zero requests to an offline server.
    let dead_ninja = MockServer::start().await;
    let econ_cached =
        EconomyClient::with_base_urls(tmp.path().to_path_buf(), dead_ninja.uri(), poe2db.uri())
            .unwrap();
    let cached_rates = econ_cached.get_rates("Test League").await;
    assert_eq!(cached_rates.source, "poe.ninja");
    assert_f64_close(
        cached_rates.exalted_per_divine,
        200.0,
        1e-6,
        "cached ex_per_div",
    );
    let received = dead_ninja.received_requests().await.unwrap();
    assert!(
        received.is_empty(),
        "expected disk cache hit with 0 HTTP requests"
    );

    // ETag 304 Not Modified refresh path on leagues.
    let etag_server = MockServer::start().await;
    Mock::given(method("GET"))
        .and(path("/leagues"))
        .and(header("If-None-Match", "\"leagues-v1\""))
        .respond_with(ResponseTemplate::new(304))
        .mount(&etag_server)
        .await;
    let econ_etag =
        EconomyClient::with_base_urls(tmp.path().to_path_buf(), etag_server.uri(), poe2db.uri())
            .unwrap();
    let leagues_304 = econ_etag.get_leagues(true).await;
    assert_eq!(leagues_304[0].id, "Test League");
}

#[tokio::test]
async fn wiremock_html_block_page_triggers_poe2db_fallback_and_cooldown() {
    let ninja = MockServer::start().await;
    let poe2db = MockServer::start().await;
    mount_poe2db_fallback(&poe2db).await;

    let ninja_calls = Arc::new(AtomicUsize::new(0));
    let calls_ref = ninja_calls.clone();
    let html_block = "<html><head><title>Web Filter Violation</title></head><body>FortiGuard Intrusion Prevention - Access Blocked (Category: Games)</body></html>";

    struct BlockThenRecover {
        calls: Arc<AtomicUsize>,
        block_html: &'static str,
    }
    impl Respond for BlockThenRecover {
        fn respond(&self, req: &Request) -> ResponseTemplate {
            let n = self.calls.fetch_add(1, Ordering::SeqCst);
            if n < 10 {
                let _ = req;
                return ResponseTemplate::new(200)
                    .insert_header("Content-Type", "text/html")
                    .set_body_string(self.block_html);
            }
            if req.url.path() == "/leagues" {
                ResponseTemplate::new(200).set_body_json(json!([
                    {"id": "Test League", "name": "Test League"},
                    {"id": "Standard", "name": "Standard"}
                ]))
            } else if req.url.query().unwrap_or("").contains("type=Currency") {
                ResponseTemplate::new(200).set_body_json(currency_payload())
            } else if req.url.query().unwrap_or("").contains("type=Runes") {
                ResponseTemplate::new(200).set_body_json(runes_payload())
            } else {
                ResponseTemplate::new(200).set_body_json(json!({
                    "core": {"rates": {"exalted": 200.0}, "primary": "divine"},
                    "lines": [],
                    "items": []
                }))
            }
        }
    }

    Mock::given(method("GET"))
        .respond_with(BlockThenRecover {
            calls: calls_ref,
            block_html: html_block,
        })
        .mount(&ninja)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let econ =
        EconomyClient::with_base_urls(tmp.path().to_path_buf(), ninja.uri(), poe2db.uri()).unwrap();

    let league = econ.resolve_league("auto").await;
    let rates = econ.get_rates(&league).await;

    assert_eq!(rates.source, "poe2db.tw");
    assert_f64_close(rates.exalted_per_divine, 211.0, 1e-6, "fallback div");
    assert_f64_close(rates.exalted_per_chaos, 6.74, 1e-2, "fallback chaos");
    assert_eq!(rates.currency_to_exalted.get("div"), Some(&211.0));
    assert_eq!(rates.currency_to_exalted.get("exalted"), Some(&1.0));
    assert_f64_close(
        rates.currency_to_exalted["whetstone"],
        1.38,
        1e-6,
        "whetstone",
    );
    assert_f64_close(
        rates.currency_to_exalted["artificer"],
        1.19,
        1e-6,
        "artificer",
    );
    assert_f64_close(
        rates.currency_to_exalted["artificers"],
        1.19,
        1e-6,
        "artificers",
    );

    assert!(
        econ.is_ninja_blocked(),
        "expected 10-min cooldown after HTML block"
    );
    let rem = econ.ninja_blocked_remaining_secs();
    assert!(
        rem > 550.0 && rem <= 600.5,
        "expected ~600s cooldown, got {rem}"
    );

    // Short-circuit must avoid repeatedly probing blocked poe.ninja endpoints.
    let calls_after_fallback = ninja_calls.load(Ordering::SeqCst);
    assert!(
        calls_after_fallback <= 2,
        "expected <= 2 poe.ninja probes during block, got {calls_after_fallback}"
    );

    // Subsequent lookup hits cached poe2db quotes with zero new poe.ninja probes.
    let rune_q = econ
        .lookup_item(
            &league,
            &ParsedItem {
                name: "Adept Rune".into(),
                base_type: "Adept Rune".into(),
                ..Default::default()
            },
        )
        .await
        .expect("adept rune from poe2db");
    assert_eq!(rune_q.source, "poe2db.tw");
    assert_f64_close(rune_q.exalted_value, 1.5 * 6.7412, 1e-3, "poe2db rune ex");
    assert_eq!(ninja_calls.load(Ordering::SeqCst), calls_after_fallback);

    // Force refresh resets cooldown and recovers back to poe.ninja once unblocked.
    ninja_calls.store(10, Ordering::SeqCst);
    econ.ensure_loaded(&league, false, true).await;
    let recovered = econ.get_rates(&league).await;
    assert_eq!(recovered.source, "poe.ninja");
    assert_f64_close(recovered.exalted_per_divine, 200.0, 1e-6, "recovered div");
    assert!(!econ.is_ninja_blocked());
}

#[tokio::test]
async fn wiremock_connect_error_triggers_poe2db_fallback_and_cooldown() {
    let poe2db = MockServer::start().await;
    mount_poe2db_fallback(&poe2db).await;

    // Bind and immediately drop a local listener to guarantee a fast connection refused error.
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let dead_port = listener.local_addr().unwrap().port();
    drop(listener);

    let tmp = tempfile::tempdir().unwrap();
    let econ = EconomyClient::with_base_urls(
        tmp.path().to_path_buf(),
        format!("http://127.0.0.1:{dead_port}"),
        poe2db.uri(),
    )
    .unwrap()
    .with_timeout(Duration::from_secs(2))
    .unwrap();

    let rates = econ.get_rates("Standard").await;
    assert_eq!(rates.source, "poe2db.tw");
    assert_f64_close(rates.exalted_per_divine, 211.0, 1e-6, "connect err div");
    assert!(econ.is_ninja_blocked());
    assert!(econ.ninja_blocked_remaining_secs() > 550.0);
}

#[tokio::test]
async fn wiremock_429_transient_retry_and_retry_after_cooldown() {
    // Part 1: transient 429 with Retry-After: 0 succeeds on inline retry without blocking.
    let ninja = MockServer::start().await;
    let poe2db = MockServer::start().await;

    Mock::given(method("GET"))
        .and(path("/leagues"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!([
            {"id": "Test League", "name": "Test League"}
        ])))
        .mount(&ninja)
        .await;

    let currency_attempts = Arc::new(AtomicUsize::new(0));
    let attempts_ref = currency_attempts.clone();
    struct Flaky429(Arc<AtomicUsize>);
    impl Respond for Flaky429 {
        fn respond(&self, _req: &Request) -> ResponseTemplate {
            let n = self.0.fetch_add(1, Ordering::SeqCst);
            if n == 0 {
                ResponseTemplate::new(429).insert_header("Retry-After", "0")
            } else {
                ResponseTemplate::new(200).set_body_json(currency_payload())
            }
        }
    }
    Mock::given(method("GET"))
        .and(path("/exchange/current/overview"))
        .and(query_param("type", "Currency"))
        .respond_with(Flaky429(attempts_ref))
        .mount(&ninja)
        .await;

    for &cat in CORE_EXCHANGE_CATEGORIES {
        if cat == "Currency" {
            continue;
        }
        let body = if cat == "Runes" {
            runes_payload()
        } else {
            json!({"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": [], "items": []})
        };
        Mock::given(method("GET"))
            .and(path("/exchange/current/overview"))
            .and(query_param("type", cat))
            .respond_with(ResponseTemplate::new(200).set_body_json(body))
            .mount(&ninja)
            .await;
    }
    for &cat in CORE_STASH_CATEGORIES {
        Mock::given(method("GET"))
            .and(path("/stash/current/item/overview"))
            .and(query_param("type", cat))
            .respond_with(ResponseTemplate::new(200).set_body_json(
                json!({"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": []}),
            ))
            .mount(&ninja)
            .await;
    }

    let tmp1 = tempfile::tempdir().unwrap();
    let econ1 = EconomyClient::with_base_urls(tmp1.path().to_path_buf(), ninja.uri(), poe2db.uri())
        .unwrap();
    let rates1 = econ1.get_rates("auto").await;
    assert_eq!(rates1.source, "poe.ninja");
    assert_f64_close(rates1.exalted_per_divine, 200.0, 1e-6, "429 recovered div");
    assert_eq!(currency_attempts.load(Ordering::SeqCst), 2);
    assert!(!econ1.is_ninja_blocked());

    // Part 2: 429 with Retry-After: 12 sets short cooldown (not 600s hard block) & falls back.
    let ninja_rl = MockServer::start().await;
    let poe2db_rl = MockServer::start().await;
    mount_poe2db_fallback(&poe2db_rl).await;
    Mock::given(method("GET"))
        .respond_with(ResponseTemplate::new(429).insert_header("Retry-After", "12"))
        .mount(&ninja_rl)
        .await;

    let tmp2 = tempfile::tempdir().unwrap();
    let econ2 =
        EconomyClient::with_base_urls(tmp2.path().to_path_buf(), ninja_rl.uri(), poe2db_rl.uri())
            .unwrap();
    let rates2 = econ2.get_rates("Standard").await;
    assert_eq!(rates2.source, "poe2db.tw");
    assert!(econ2.is_ninja_blocked());
    assert_eq!(econ2.last_retry_after_secs(), Some(12.0));
    let rem = econ2.ninja_blocked_remaining_secs();
    assert!(
        rem > 5.0 && rem <= 12.5,
        "expected ~12s cooldown, got {rem}"
    );
}

#[tokio::test]
async fn wiremock_single_503_does_not_trip_global_block() {
    let ninja = MockServer::start().await;
    let poe2db = MockServer::start().await;
    mount_poe2db_fallback(&poe2db).await;

    let calls = Arc::new(AtomicUsize::new(0));
    let calls_ref = calls.clone();
    struct Single503(Arc<AtomicUsize>);
    impl Respond for Single503 {
        fn respond(&self, req: &Request) -> ResponseTemplate {
            let n = self.0.fetch_add(1, Ordering::SeqCst);
            if req.url.path() == "/leagues" && n == 0 {
                return ResponseTemplate::new(503);
            }
            if req.url.path() == "/exchange/current/overview"
                && req.url.query().unwrap_or("").contains("type=Currency")
            {
                return ResponseTemplate::new(200).set_body_json(currency_payload());
            }
            ResponseTemplate::new(200).set_body_json(json!({
                "core": {"rates": {"exalted": 200.0}, "primary": "divine"},
                "lines": [],
                "items": []
            }))
        }
    }
    Mock::given(method("GET"))
        .respond_with(Single503(calls_ref))
        .mount(&ninja)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let econ =
        EconomyClient::with_base_urls(tmp.path().to_path_buf(), ninja.uri(), poe2db.uri()).unwrap();
    let _ = econ.get_leagues(false).await;
    assert!(
        !econ.is_ninja_blocked(),
        "single 503 must not trip global cooldown"
    );
    let rates = econ.get_rates("Standard").await;
    assert_eq!(rates.source, "poe.ninja");
    assert_f64_close(rates.exalted_per_divine, 200.0, 1e-6, "after single 503");
}
