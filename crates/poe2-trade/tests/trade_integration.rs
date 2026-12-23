//! Integration tests for `poe2-trade` using `wiremock` and a real local
//! `tokio-tungstenite` WebSocket server.

use futures_util::{SinkExt, StreamExt};
use poe2_core::i18n::set_language;
use poe2_core::models::{CurrencyRates, TradeListing};
use poe2_core::APP_VERSION;
use poe2_trade::{
    ListingSource, LiveWatchSpec, LiveWsEvent, LiveWsManager, RateLimitManager, Trade2Client,
    WatchStatus,
};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::net::TcpListener;
use tokio::sync::oneshot;
use tokio_tungstenite::tungstenite::handshake::server::{
    Request as WsRequest, Response as WsResponse,
};
use tokio_tungstenite::tungstenite::Message;
use wiremock::matchers::{body_json, header, method, path, path_regex, query_param};
use wiremock::{Mock, MockServer, ResponseTemplate};

fn test_rates() -> CurrencyRates {
    let mut currency_to_exalted = HashMap::new();
    currency_to_exalted.insert("chaos".to_string(), 1.5);
    currency_to_exalted.insert("divine".to_string(), 100.0);
    CurrencyRates {
        league: "Standard".to_string(),
        exalted_per_divine: 100.0,
        exalted_per_chaos: 1.5,
        currency_to_exalted,
        ..Default::default()
    }
}

fn mock_entry(id: &str, seller: &str, amount: f64, currency: &str, name: &str) -> Value {
    json!({
        "id": id,
        "listing": {
            "indexed": "2026-12-22T12:00:00Z",
            "method": "securable",
            "fee": 500,
            "price": {
                "type": "~price",
                "amount": amount,
                "currency": currency
            },
            "account": {
                "name": seller
            },
            "hideout_token": format!("htok-{id}"),
            "whisper": format!("@seller Hi, buy {name}")
        },
        "item": {
            "name": name,
            "typeLine": "Gold Ring",
            "frameType": 2,
            "ilvl": 82,
            "corrupted": false,
            "icon": "//web.poecdn.com/gen/image/ring.png",
            "explicitMods": ["+80 to maximum Life"]
        }
    })
}

fn fast_client(server: &MockServer, poesessid: &str) -> Trade2Client {
    Trade2Client::with_base_urls(poesessid, server.uri(), server.uri()).with_limiter(
        RateLimitManager::with_min_interval(Duration::from_millis(5)),
    )
}

#[tokio::test]
async fn search_batches_12_ids_into_two_fetch_requests_with_self_exclusion_and_median() {
    set_language("en");
    let server = MockServer::start().await;

    let ids: Vec<String> = (1..=12).map(|i| format!("id{i:02}")).collect();
    let chunk1_path = format!("/api/trade/fetch/{}", ids[..10].join(","));
    let chunk2_path = format!("/api/trade/fetch/{}", ids[10..].join(","));

    Mock::given(method("POST"))
        .and(path("/api/trade/search/poe2/Standard"))
        .and(header("cookie", "POESESSID=test-sess-abc"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "id": "QBATCH",
            "total": 12,
            "result": ids
        })))
        .expect(1)
        .mount(&server)
        .await;

    // 10 entries in chunk 1: includes self listing (cheap 1ex), duplicate SellerA (10ex & 12ex),
    // and unique sellers priced at 10, 20, 30, 40, 50, 1000 (whale outlier!), etc.
    let chunk1_entries = vec![
        mock_entry("id01", "MyAccount#1", 1.0, "exalted", "OwnCheap"),
        mock_entry("id02", "SellerA", 10.0, "exalted", "RingA1"),
        mock_entry("id03", "SellerA", 12.0, "exalted", "RingA2"),
        mock_entry("id04", "SellerB", 20.0, "exalted", "RingB"),
        mock_entry("id05", "SellerC", 30.0, "exalted", "RingC"),
        mock_entry("id06", "SellerD", 40.0, "exalted", "RingD"),
        mock_entry("id07", "SellerE", 50.0, "exalted", "RingE"),
        mock_entry("id08", "SellerF", 1000.0, "exalted", "RingF"),
        mock_entry("id09", "SellerG", 1500.0, "exalted", "RingG"),
        mock_entry("id10", "SellerH", 2000.0, "exalted", "RingH"),
    ];
    Mock::given(method("GET"))
        .and(path(chunk1_path.as_str()))
        .and(query_param("query", "QBATCH"))
        .and(query_param("realm", "poe2"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "result": chunk1_entries
        })))
        .expect(1)
        .mount(&server)
        .await;

    let chunk2_entries = vec![
        mock_entry("id11", "SellerI", 2.0, "divine", "RingI"), // 200 ex
        mock_entry("id12", "SellerJ", 4.0, "chaos", "RingJ"),  // 6 ex
    ];
    Mock::given(method("GET"))
        .and(path(chunk2_path.as_str()))
        .and(query_param("query", "QBATCH"))
        .and(query_param("realm", "poe2"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "result": chunk2_entries
        })))
        .expect(1)
        .mount(&server)
        .await;

    let client = fast_client(&server, "test-sess-abc");
    let query = json!({"query": {"status": {"option": "securable"}}, "sort": {"price": "asc"}});
    let res = client
        .search_and_fetch("Standard", &query, &test_rates(), 20, "myaccount#1", true)
        .await;

    assert!(res.error.is_none(), "unexpected error: {:?}", res.error);
    assert_eq!(res.query_id, "QBATCH");
    assert_eq!(res.total, 12);
    // 12 minus 1 self listing = 11 listings.
    assert_eq!(res.listings.len(), 11);
    assert!(res.listings.iter().all(|l| l.seller != "MyAccount#1"));
    // 10 unique sellers: SellerJ(6), SellerA(10), SellerB(20), SellerC(30), SellerD(40),
    // SellerE(50), SellerI(200), SellerF(1000), SellerG(1500), SellerH(2000).
    assert_eq!(res.unique_seller_count, 10);
    assert_eq!(res.min_exalted, Some(6.0));
    assert_eq!(res.max_exalted, Some(2000.0));
    // Outlier-resistant median uses first 5 cheapest unique sellers: [6, 10, 20, 30, 40] -> 20.0
    assert_eq!(res.median_exalted, Some(20.0));
    assert_eq!(res.suggested_exalted, Some(20.0));
    assert_eq!(res.listings[0].listing_id, "id12");
    assert_eq!(res.listings[0].sale_type, "securable");
    assert_eq!(res.listings[0].gold_fee, Some(500));
    assert_eq!(
        res.listings[0].icon_url,
        "https://web.poecdn.com/gen/image/ring.png"
    );
    assert_eq!(
        res.trade_url,
        format!("{}/trade/search/poe2/Standard/QBATCH", server.uri())
    );

    // Verify wiremock saw exactly 1 search + 2 batched fetch requests.
    server.verify().await;
}

#[tokio::test]
async fn handles_429_retry_after_and_fetch_diagnostics() {
    set_language("en");
    let server = MockServer::start().await;

    Mock::given(method("POST"))
        .and(path("/api/trade/search/poe2/Standard"))
        .respond_with(
            ResponseTemplate::new(429)
                .insert_header("Retry-After", "9")
                .set_body_json(json!({"error": {"message": "Rate limit exceeded"}})),
        )
        .expect(1)
        .mount(&server)
        .await;

    Mock::given(method("GET"))
        .and(path("/api/trade/fetch/bad1"))
        .respond_with(ResponseTemplate::new(403))
        .expect(1)
        .mount(&server)
        .await;

    let client = Trade2Client::with_base_urls("sess-xyz", server.uri(), server.uri());
    let res = client
        .search_and_fetch(
            "Standard",
            &json!({"query": {}}),
            &test_rates(),
            10,
            "",
            true,
        )
        .await;

    assert!(res.error.is_some());
    assert!(res.error.as_deref().unwrap().contains("429"));
    let remaining = client.limiter().wait_remaining("search").await;
    assert!(
        remaining >= Duration::from_secs(8),
        "expected ~9s Retry-After backoff, got {remaining:?}"
    );
    assert!(client.limiter().check("search").await.is_err());

    let fetch_res = client
        .fetch_listings_by_ids_detailed(
            "Standard",
            "Q1",
            &["bad1".to_string()],
            &test_rates(),
            None,
            "",
        )
        .await;
    assert!(fetch_res.listings.is_empty());
    assert_eq!(fetch_res.http_status, Some(403));
    assert!(fetch_res.error.contains("403"));
    server.verify().await;
}

#[tokio::test]
async fn whisper_travel_to_hideout_headers_continue_token_and_403_auth_required() {
    let server = MockServer::start().await;

    // 1. Initial call returns continue_token (in_demand).
    Mock::given(method("POST"))
        .and(path("/api/trade/whisper"))
        .and(header("cookie", "POESESSID=my-poe-sess"))
        .and(header("x-requested-with", "XMLHttpRequest"))
        .and(header("origin", "https://pathofexile2.com"))
        .and(header("referer", "https://pathofexile2.com/trade"))
        .and(body_json(json!({"token": "htok-1"})))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "continue": "cont-999"
        })))
        .expect(1)
        .mount(&server)
        .await;

    // 2. Confirmation call includes `"continue": "cont-999"`.
    Mock::given(method("POST"))
        .and(path("/api/trade/whisper"))
        .and(header("cookie", "POESESSID=my-poe-sess"))
        .and(header("x-requested-with", "XMLHttpRequest"))
        .and(header("origin", "https://pathofexile2.com"))
        .and(body_json(
            json!({"token": "htok-1", "continue": "cont-999"}),
        ))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({"success": true})))
        .expect(1)
        .mount(&server)
        .await;

    // 3. 403 -> auth_required.
    Mock::given(method("POST"))
        .and(path("/api/trade/whisper"))
        .and(body_json(json!({"token": "htok-403"})))
        .respond_with(ResponseTemplate::new(403))
        .expect(1)
        .mount(&server)
        .await;

    let client = fast_client(&server, "my-poe-sess");
    let mut listing = TradeListing {
        listing_id: "L1".to_string(),
        seller: "Merchant#1".to_string(),
        indexed: String::new(),
        age_text: String::new(),
        original_amount: 10.0,
        original_currency: "exalted".to_string(),
        exalted_value: 10.0,
        divine_value: 0.1,
        sale_type: "securable".to_string(),
        gold_fee: Some(100),
        item_name: "Ring".to_string(),
        item_level: Some(80),
        corrupted: false,
        seller_url: "https://pathofexile2.com/trade/search/poe2/Standard/Q1".to_string(),
        parsed_item: None,
        hideout_token: "htok-1".to_string(),
        whisper_token: String::new(),
        whisper_text: String::new(),
        continue_token: String::new(),
        note: String::new(),
        icon_url: String::new(),
    };

    let r1 = client.travel_to_hideout(&mut listing).await;
    assert_eq!(r1.status, "in_demand");
    assert_eq!(r1.continue_token, "cont-999");
    assert_eq!(listing.continue_token, "cont-999");

    let r2 = client.whisper(&mut listing).await;
    assert_eq!(r2.status, "success");
    assert_eq!(r2.http_status, 200);
    assert!(listing.continue_token.is_empty());

    listing.hideout_token = "htok-403".to_string();
    let r403 = client.travel_to_hideout(&mut listing).await;
    assert_eq!(r403.status, "auth_required");
    assert_eq!(r403.http_status, 403);

    listing.hideout_token.clear();
    let r_notok = client.travel_to_hideout(&mut listing).await;
    assert_eq!(r_notok.status, "no_token");

    server.verify().await;
}

#[tokio::test]
async fn live_ws_real_tcp_handshake_fetch_cap_bounds_gone_and_fallback_poll_dedup() {
    let http_server = MockServer::start().await;

    // 12 IDs will arrive in one WS frame; client MUST cap /fetch to the first 10 IDs!
    let all_12: Vec<String> = (1..=12).map(|i| format!("w{i:02}")).collect();
    let expected_fetch_path = format!("/api/trade/fetch/{}", all_12[..10].join(","));

    let fetch_entries = vec![
        mock_entry("w01", "LowSeller", 5.0, "exalted", "TooCheap"), // below min 10
        mock_entry("w02", "MidSeller", 25.0, "exalted", "Perfect"), // inside [10, 50]
        mock_entry("w03", "EdgeMin", 10.0, "exalted", "ExactMin"),  // inside [10, 50]
        mock_entry("w04", "EdgeMax", 50.0, "exalted", "ExactMax"),  // inside [10, 50]
        mock_entry("w05", "HighSeller", 75.0, "exalted", "TooPricey"), // above cap 50
    ];
    Mock::given(method("GET"))
        .and(path(expected_fetch_path.as_str()))
        .and(query_param("query", "QLIVE"))
        .and(query_param("realm", "poe2"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "result": fetch_entries
        })))
        .expect(1)
        .mount(&http_server)
        .await;

    // Fallback poll mock: first call returns baseline ["b1"], second returns ["b1", "b2"].
    let poll_calls = Arc::new(Mutex::new(0usize));
    let poll_calls_search = Arc::clone(&poll_calls);
    Mock::given(method("POST"))
        .and(path("/api/trade/search/poe2/Standard"))
        .respond_with(move |_req: &wiremock::Request| {
            let mut n = poll_calls_search.lock().unwrap();
            *n += 1;
            let ids = if *n == 1 {
                json!(["b1"])
            } else {
                json!(["b1", "b2"])
            };
            ResponseTemplate::new(200).set_body_json(json!({
                "id": "QLIVE",
                "total": if *n == 1 { 1 } else { 2 },
                "result": ids
            }))
        })
        .mount(&http_server)
        .await;

    Mock::given(method("GET"))
        .and(path("/api/trade/fetch/b1"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "result": [mock_entry("b1", "BaseSeller", 20.0, "exalted", "BaselineItem")]
        })))
        .mount(&http_server)
        .await;

    Mock::given(method("GET"))
        .and(path_regex(r"^/api/trade/fetch/b1,b2$"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "result": [
                mock_entry("b1", "BaseSeller", 20.0, "exalted", "BaselineItem"),
                mock_entry("b2", "NewPollSeller", 35.0, "exalted", "FreshPollItem")
            ]
        })))
        .mount(&http_server)
        .await;

    // Real local WebSocket server via TcpListener + accept_hdr_async.
    #[derive(Debug)]
    struct CapturedHandshake {
        path: String,
        origin: String,
        user_agent: String,
        cookie: String,
    }

    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let ws_base = format!("ws://{addr}");
    let captured_headers: Arc<Mutex<Vec<CapturedHandshake>>> = Arc::new(Mutex::new(Vec::new()));
    let captured_clone = Arc::clone(&captured_headers);
    let (done_tx, done_rx) = oneshot::channel::<()>();
    let all_12_srv = all_12.clone();

    let server_task = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let ws_stream = tokio_tungstenite::accept_hdr_async(
            stream,
            move |req: &WsRequest, resp: WsResponse| {
                let path_s = req.uri().path().to_string();
                let origin = req
                    .headers()
                    .get("origin")
                    .and_then(|v| v.to_str().ok())
                    .unwrap_or("")
                    .to_string();
                let ua = req
                    .headers()
                    .get("user-agent")
                    .and_then(|v| v.to_str().ok())
                    .unwrap_or("")
                    .to_string();
                let cookie = req
                    .headers()
                    .get("cookie")
                    .and_then(|v| v.to_str().ok())
                    .unwrap_or("")
                    .to_string();
                captured_clone.lock().unwrap().push(CapturedHandshake {
                    path: path_s,
                    origin,
                    user_agent: ua,
                    cookie,
                });
                Ok(resp)
            },
        )
        .await
        .unwrap();

        let (mut write, mut read) = ws_stream.split();
        write
            .send(Message::Text(json!({"auth": true}).to_string().into()))
            .await
            .unwrap();
        write
            .send(Message::Text(json!({"new": all_12_srv}).to_string().into()))
            .await
            .unwrap();
        tokio::time::sleep(Duration::from_millis(120)).await;
        write
            .send(Message::Text(json!({"gone": ["w02"]}).to_string().into()))
            .await
            .unwrap();

        let _ = done_rx.await;
        let _ = write.send(Message::Close(None)).await;
        while let Some(Ok(_)) = read.next().await {}
    });

    let secret_sess = "live-ws-session-secret";
    let client = fast_client(&http_server, secret_sess);
    let mgr = LiveWsManager::with_ws_base_url(client, &ws_base, secret_sess, test_rates());
    let mut rx = mgr.subscribe();

    let spec = LiveWatchSpec {
        watch_id: "watch-1".to_string(),
        league: "Standard".to_string(),
        query_id: "QLIVE".to_string(),
        live_url: format!(
            "{}/trade/search/poe2/Standard/QLIVE/live",
            http_server.uri()
        ),
        payload: Some(json!({
            "query": {
                "filters": {
                    "trade_filters": {
                        "filters": {
                            "price": { "min": 10, "max": 50, "option": "exalted" }
                        }
                    }
                }
            }
        })),
        label: "Gold Ring".to_string(),
        min_exalted: 10.0,
        cap_exalted: 50.0,
        hide_above_cap: true,
        exclude_account: String::new(),
    };

    mgr.add_or_update_watch(spec, true).await;

    let mut saw_auth = false;
    let mut saw_new_ids = Vec::new();
    let mut saw_gone = Vec::new();
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    while tokio::time::Instant::now() < deadline
        && (!saw_auth || saw_new_ids.is_empty() || saw_gone.is_empty())
    {
        if let Ok(Ok(ev)) = tokio::time::timeout(Duration::from_millis(500), rx.recv()).await {
            match ev {
                LiveWsEvent::Auth { ok: true, .. } => saw_auth = true,
                LiveWsEvent::NewListings {
                    listings,
                    source: ListingSource::WebSocket,
                    ..
                } => {
                    saw_new_ids = listings.into_iter().map(|l| l.listing_id).collect();
                }
                LiveWsEvent::Gone { gone_ids, .. } => {
                    saw_gone = gone_ids;
                }
                other => {
                    if let LiveWsEvent::FetchError { error, .. } = other {
                        panic!("unexpected FetchError: {error}");
                    }
                }
            }
        }
    }

    assert!(saw_auth, "expected Auth {{ ok: true }}");
    // Only w02(25ex), w03(10ex), w04(50ex) satisfy [10, 50] Exalted bounds.
    assert_eq!(saw_new_ids, vec!["w02", "w03", "w04"]);
    assert_eq!(saw_gone, vec!["w02"]);

    // Verify exact WebSocket handshake headers captured by accept_hdr_async.
    {
        let hdrs = captured_headers.lock().unwrap();
        assert_eq!(hdrs.len(), 1);
        let h = &hdrs[0];
        assert_eq!(h.path, "/api/trade/live/poe2/Standard/QLIVE");
        assert_eq!(h.origin, "https://pathofexile2.com");
        assert_eq!(h.user_agent, format!("poe2-exalt-overlay/{APP_VERSION}"));
        assert_eq!(h.cookie, format!("POESESSID={secret_sess}"));
    }

    let st = mgr.watch_state("watch-1").await.unwrap();
    assert!(st.auth_ok);
    assert_eq!(st.status, WatchStatus::Live);
    // All 10 capped WS IDs counted even though only 3 passed price bounds.
    assert_eq!(st.ws_ids_received, 10);
    assert!(st.sold_ids.contains("w02"));
    assert_eq!(st.unread_count, 2); // 3 added minus 1 gone

    // Verify silent first-poll baseline dedup:
    // 1st automatic fallback poll captures baseline ["b1"] silently (0 emitted).
    let added_poll_1 = mgr.trigger_watch_poll("watch-1", false).await;
    assert_eq!(added_poll_1, 0);
    let st_after_p1 = mgr.watch_state("watch-1").await.unwrap();
    assert!(st_after_p1.poll_initialized);
    assert!(st_after_p1.poll_baseline_ids.contains("b1"));
    assert!(!st_after_p1.listing_ids.contains("b1"));

    // 2nd fallback poll returns ["b1", "b2"] -> only "b2" is emitted!
    let added_poll_2 = mgr.trigger_watch_poll("watch-1", false).await;
    assert_eq!(added_poll_2, 1);
    let st_after_p2 = mgr.watch_state("watch-1").await.unwrap();
    assert!(st_after_p2.listing_ids.contains("b2"));
    assert!(!st_after_p2.listing_ids.contains("b1"));

    let _ = done_tx.send(());
    mgr.stop_all().await;
    server_task.await.unwrap();
    http_server.verify().await;
}
