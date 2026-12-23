use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use poe2_telemetry::{
    detect_client_log_paths, get_current_zone_status, is_hideout_area, is_town_area, load_snapshot,
    parse_log_line, parse_log_line_with_fallback, parse_zone_status_from_text, run_watcher,
    save_snapshot, ClientLogTailer, LogEvent, LogEventKind, SessionTracker, MAX_RECENT_ZONES,
};
use serde::Deserialize;
use tempfile::tempdir;
use tokio::sync::watch;

#[derive(Deserialize)]
struct GoldenFixture {
    lines: Vec<String>,
    events: Vec<Option<LogEvent>>,
}

fn load_golden_fixture() -> GoldenFixture {
    let fixture_path =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/golden/telemetry_golden.json");
    let raw = fs::read_to_string(&fixture_path)
        .unwrap_or_else(|e| panic!("failed to read {}: {e}", fixture_path.display()));
    serde_json::from_str(&raw).expect("valid telemetry_golden.json")
}

fn approx_eq(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

fn shared_clock(initial: f64) -> (Arc<Mutex<f64>>, impl Fn() -> f64 + Send + Sync + 'static) {
    let clock = Arc::new(Mutex::new(initial));
    let reader = Arc::clone(&clock);
    (clock, move || *reader.lock().unwrap())
}

#[test]
fn golden_fixture_all_6_lines_exact_parity() {
    let fixture = load_golden_fixture();
    assert_eq!(fixture.lines.len(), 6);
    assert_eq!(fixture.events.len(), 6);

    for (idx, (line, expected)) in fixture.lines.iter().zip(fixture.events.iter()).enumerate() {
        let actual = parse_log_line(line);
        assert_eq!(&actual, expected, "mismatch on golden line {idx}: {line:?}");

        let actual_json = serde_json::to_value(&actual).unwrap();
        let expected_json = serde_json::to_value(expected).unwrap();
        assert_eq!(
            actual_json, expected_json,
            "JSON mismatch on golden line {idx}: {line:?}"
        );
    }

    assert!(parse_log_line(&fixture.lines[2]).is_none());
    assert!(parse_log_line(&fixture.lines[5]).is_none());
}

#[test]
fn parse_log_line_en_tr_death_level_whisper_and_generating() {
    let ev_gen = parse_log_line(
        r#"2026/12/19 12:00:00 100 [INFO Client 1234] Generating level 79 area "MapCemetery" with seed 98765"#,
    )
    .unwrap();
    assert_eq!(ev_gen.kind, LogEventKind::AreaGenerated);
    assert_eq!(ev_gen.area_id, "MapCemetery");
    assert_eq!(ev_gen.area_level, Some(79));
    assert_eq!(ev_gen.instance_key, "mapcemetery#98765");
    assert_eq!(ev_gen.area_name, "");

    let ev_gen_no_seed = parse_log_line(
        r#"2026/12/19 12:00:00 100 [INFO Client 1234] Generating level 60 area "G5_town""#,
    )
    .unwrap();
    assert_eq!(ev_gen_no_seed.kind, LogEventKind::AreaGenerated);
    assert_eq!(ev_gen_no_seed.area_name, "The Hideaway");
    assert_eq!(ev_gen_no_seed.instance_key, "g5_town");

    let ev_gen_ho = parse_log_line(
        r#"2026/12/19 12:00:00 100 [INFO Client 1234] Generating level 65 area "HideoutShrine" with seed 5"#,
    )
    .unwrap();
    assert_eq!(ev_gen_ho.area_name, "HideoutShrine");
    assert_eq!(ev_gen_ho.instance_key, "hideoutshrine#5");

    // EN / TR deaths
    for line in [
        "2026/12/19 12:01:00 101 [INFO Client 1234] : ExileHero has been slain.",
        "2026/12/19 12:01:05 102 [INFO Client 1234] : Kahraman katledildi.",
        "2026/12/19 12:01:10 103 [INFO Client 1234] : Kahraman öldü.",
    ] {
        let ev = parse_log_line(line).unwrap();
        assert_eq!(ev.kind, LogEventKind::Death);
    }

    // EN / TR level-ups
    for (line, expected_lvl) in [
        (
            "2026/12/19 12:02:00 104 [INFO Client 1234] : ExileHero is now level 88.",
            88,
        ),
        (
            "2026/12/19 12:02:10 105 [INFO Client 1234] : Kahraman artık 89. seviyede.",
            89,
        ),
        (
            "2026/12/19 12:02:20 106 [INFO Client 1234] : Kahraman 90. seviyeye ulaştı.",
            90,
        ),
        (
            "2026/12/19 12:02:30 107 [INFO Client 1234] : Kahraman seviye 91 oldu.",
            91,
        ),
    ] {
        let ev = parse_log_line(line).unwrap();
        assert_eq!(ev.kind, LogEventKind::LevelUp);
        assert_eq!(ev.area_level, Some(expected_lvl));
    }

    // Whispers must take precedence over death/entered text inside chat messages
    for line in [
        "2026/12/19 12:03:00 107 [INFO Client 1234] @From Trader: ExileHero has been slain. You have entered Doom.",
        "2026/12/19 12:03:05 108 [INFO Client 1234] @To Trader: ty ss",
        "2026/12/19 12:03:10 109 [INFO Client 1234] @Gelen Oyuncu: merhaba",
        "2026/12/19 12:03:15 110 [INFO Client 1234] @Giden Oyuncu: teşekkürler",
    ] {
        let ev = parse_log_line(line).unwrap();
        assert_eq!(ev.kind, LogEventKind::Whisper);
    }

    // TR entered lines
    let tr_zone = parse_log_line(
        "2026/12/19 11:00:05 101 [INFO Client 1234] : Clearfell Encampment bölgesine girdiniz.",
    )
    .unwrap();
    assert_eq!(tr_zone.kind, LogEventKind::AreaEntered);
    assert_eq!(tr_zone.area_name, "Clearfell Encampment");

    let tr_ho =
        parse_log_line("2026/12/19 11:06:00 103 [INFO Client 1234] : Sığınağa girdiniz.").unwrap();
    assert_eq!(tr_ho.kind, LogEventKind::AreaEntered);
    assert_eq!(tr_ho.area_name, "Sığınağa");

    let tr_ho_named = parse_log_line(
        "2026/12/19 11:06:00 103 [INFO Client 1234] : Shoreline Sığınağına girdiniz.",
    )
    .unwrap();
    assert_eq!(tr_ho_named.kind, LogEventKind::AreaEntered);
    assert_eq!(tr_ho_named.area_name, "Shoreline Sığınağına");

    // Fallback timestamp when line lacks prefix date
    let no_ts =
        parse_log_line_with_fallback("[INFO Client 1234] : You have entered Crypt.", Some(4242.5))
            .unwrap();
    assert_eq!(no_ts.timestamp, 4242.5);
    assert!(parse_log_line("").is_none());
}

#[test]
fn hideout_and_town_en_tr_detection() {
    assert!(is_hideout_area("SIĞINAK"));
    assert!(is_hideout_area("Sığınağa"));
    assert!(is_hideout_area("Shoreline Hideout"));
    assert!(is_hideout_area("Shoreline Sığınağına"));
    assert!(is_hideout_area("HideoutShrine"));
    assert!(!is_hideout_area("Clearfell Encampment"));
    assert!(!is_hideout_area("The Hideaway"));
    assert!(!is_hideout_area("All That Remains"));
    assert!(!is_hideout_area("   "));

    for town in [
        "G1_town",
        "G2_town",
        "G3_town",
        "G4_town",
        "G5_town",
        "G6_town",
        "endgame_town",
        "act1_town_1",
        "Clearfell Encampment",
        "The Ardura Caravan",
        "Ziggurat Encampment",
        "Kingsmarch",
        "The Hideaway",
        "Gizli Yer",
        "All That Remains",
        "The Ziggurat Refuge (G1_town)",
    ] {
        assert!(is_town_area(town), "expected town: {town}");
    }

    for non_town in [
        "",
        "map_sunken_town_01",
        "maps_ghost_town",
        "HideoutShoreline",
        "SIĞINAK",
        "Crypt",
        "Dunes",
    ] {
        assert!(!is_town_area(non_town), "expected non-town: {non_town}");
    }

    #[cfg(not(windows))]
    assert!(detect_client_log_paths().is_empty());
}

#[test]
fn zone_status_parsing_and_tail_window() {
    let log_text = r#"
2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 60 area "G5_town" with seed 10
2026/12/19 11:00:02 101 [INFO Client 1234] : You have entered The Hideaway.
2026/12/19 11:05:00 102 [INFO Client 1234] Generating level 79 area "map_sunken_town_01" with seed 2
2026/12/19 11:06:00 103 [INFO Client 1234] : Shoreline Sığınağına girdiniz.
"#;
    let status = parse_zone_status_from_text(log_text, "Client.txt");
    assert!(status.in_hideout);
    assert_eq!(status.last_town, "The Hideaway");
    assert_eq!(status.current_area, "Shoreline Sığınağına");
    assert_eq!(status.log_path, "Client.txt");

    let tr_g5 = "2026/12/19 11:00:02 101 [INFO Client 1234] : Gizli Yer bölgesine girdiniz.";
    assert_eq!(
        parse_zone_status_from_text(tr_g5, "").last_town,
        "Gizli Yer"
    );

    let tmp = tempdir().unwrap();
    let log_file = tmp.path().join("Client.txt");
    fs::write(
        &log_file,
        "2026/12/19 11:10:00 100 [INFO Client 1234] Generating level 35 area \"G2_town\" with seed 4\n\
         2026/12/19 11:12:00 101 [INFO Client 1234] Generating level 65 area \"HideoutShrine\" with seed 5\n",
    )
    .unwrap();
    let from_file = get_current_zone_status(log_file.to_str().unwrap());
    assert!(from_file.in_hideout);
    assert_eq!(from_file.last_town, "The Ardura Caravan");

    let missing = get_current_zone_status(tmp.path().join("missing.txt").to_str().unwrap());
    assert!(!missing.in_hideout);
    assert_eq!(missing.current_area, "");
}

#[test]
fn tailer_incremental_partial_truncation_and_rotation() {
    let tmp = tempdir().unwrap();
    let log_file = tmp.path().join("Client.txt");
    fs::write(
        &log_file,
        "2026/12/19 11:00:00 100 [INFO Client 1234] Generating level 79 area \"MapOld\" with seed 1\n",
    )
    .unwrap();

    // Default start_at_end=true skips pre-existing history
    let mut tailer = ClientLogTailer::new(Some(log_file.clone()), true);
    assert_eq!(tailer.resolved_path().as_deref(), Some(log_file.as_path()));
    assert!(tailer.poll().is_empty());

    // Append generating + entered + partial trailing line (with CRLF)
    {
        let mut fh = OpenOptions::new().append(true).open(&log_file).unwrap();
        fh.write_all(
            b"2026/12/19 12:00:00 200 [INFO Client 1234] Generating level 80 area \"MapDunes\" with seed 42\r\n",
        )
        .unwrap();
        fh.write_all(b"2026/12/19 12:00:01 201 [INFO Client 1234] : You have entered Dunes.\r\n")
            .unwrap();
        fh.write_all(b"2026/12/19 12:00:05 202 [INFO Client 1234] : ExileHero has been")
            .unwrap();
    }

    let events = tailer.poll();
    assert_eq!(events.len(), 2);
    assert_eq!(events[0].kind, LogEventKind::AreaGenerated);
    assert_eq!(events[1].kind, LogEventKind::AreaEntered);
    assert_eq!(events[1].area_name, "Dunes");
    assert_eq!(events[1].area_id, "MapDunes");
    assert_eq!(events[1].area_level, Some(80));
    assert_eq!(events[1].instance_key, "mapdunes#42");

    assert!(tailer.poll().is_empty());

    // Complete partial trailing line
    {
        let mut fh = OpenOptions::new().append(true).open(&log_file).unwrap();
        fh.write_all(b" slain.\r\n").unwrap();
    }
    let events2 = tailer.poll();
    assert_eq!(events2.len(), 1);
    assert_eq!(events2[0].kind, LogEventKind::Death);

    // Truncate to smaller size -> offset resets to 0
    fs::write(
        &log_file,
        "2026/12/19 12:10:00 300 [INFO Client 1234] : ExileHero is now level 91.\n",
    )
    .unwrap();
    let events3 = tailer.poll();
    assert_eq!(events3.len(), 1);
    assert_eq!(events3[0].kind, LogEventKind::LevelUp);
    assert_eq!(events3[0].area_level, Some(91));

    // Rotation via atomic rename with LARGER content (inode change detection on Unix)
    #[cfg(unix)]
    {
        let rotated = tmp.path().join("Client.txt.new");
        let padding = "2026/12/19 12:11:00 301 [INFO Client 1234] : connecting...\n".repeat(4);
        fs::write(
            &rotated,
            format!(
                "{padding}2026/12/19 12:12:00 302 [INFO Client 1234] : ExileHero is now level 92.\n"
            ),
        )
        .unwrap();
        fs::rename(&rotated, &log_file).unwrap();
        let events_rot = tailer.poll();
        assert_eq!(events_rot.len(), 1);
        assert_eq!(events_rot[0].kind, LogEventKind::LevelUp);
        assert_eq!(events_rot[0].area_level, Some(92));
    }

    // Missing explicit path appears later -> reads from byte 0
    let deferred = tmp.path().join("deferred_Client.txt");
    tailer.set_path(Some(deferred.clone()), None);
    assert!(tailer.resolved_path().is_none());
    assert!(tailer.poll().is_empty());
    fs::write(
        &deferred,
        "2026/12/19 12:20:00 400 [INFO Client 1234] : ExileHero has been slain.\n",
    )
    .unwrap();
    let events_def = tailer.poll();
    assert_eq!(events_def.len(), 1);
    assert_eq!(events_def[0].kind, LogEventKind::Death);

    // Switch back with seek_end=Some(false)
    tailer.set_path(Some(log_file), Some(false));
    let events_replay = tailer.poll();
    assert_eq!(events_replay.len(), 1);
    assert_eq!(events_replay[0].kind, LogEventKind::LevelUp);
}

#[tokio::test]
async fn notify_watcher_delivers_appended_events_and_shuts_down() {
    let tmp = tempdir().unwrap();
    let log_file = tmp.path().join("Client.txt");
    fs::write(&log_file, "").unwrap();

    let tailer = Arc::new(Mutex::new(ClientLogTailer::new(
        Some(log_file.clone()),
        true,
    )));
    let received: Arc<Mutex<Vec<LogEvent>>> = Arc::new(Mutex::new(Vec::new()));
    let sink = Arc::clone(&received);
    let (shutdown_tx, shutdown_rx) = watch::channel(false);

    let handle = tokio::spawn(run_watcher(
        Arc::clone(&tailer),
        Duration::from_millis(50),
        shutdown_rx,
        move |events| {
            sink.lock().unwrap().extend(events);
        },
    ));

    tokio::time::sleep(Duration::from_millis(30)).await;
    {
        let mut fh = OpenOptions::new().append(true).open(&log_file).unwrap();
        fh.write_all(
            b"2026/12/22 18:03:00 123456 1234 [INFO Client 111] : Player has been slain.\n",
        )
        .unwrap();
    }

    let deadline = tokio::time::Instant::now() + Duration::from_secs(2);
    loop {
        if !received.lock().unwrap().is_empty() {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "timed out waiting for watcher event"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }

    shutdown_tx.send(true).unwrap();
    handle.await.unwrap().unwrap();

    let events = received.lock().unwrap();
    assert_eq!(events.len(), 1);
    assert_eq!(events[0].kind, LogEventKind::Death);
}

#[test]
fn session_portal_reentry_guard_and_rate_math() {
    let (clock, now_fn) = shared_clock(1000.0);
    let mut tracker = SessionTracker::with_clock(now_fn);
    tracker.set_divine_rate(100.0);
    tracker.set_divine_rate(f64::NAN); // ignored
    tracker.set_divine_rate(-5.0); // ignored
    tracker.start();

    // Enter town first to verify last_town tracking
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::AreaGenerated,
        timestamp: 1000.0,
        area_name: "Clearfell Encampment".into(),
        area_id: "G1_town".into(),
        area_level: Some(1),
        instance_key: "g1_town#1".into(),
        raw_line: String::new(),
    });
    assert_eq!(tracker.last_town(), "Clearfell Encampment");
    assert!(!tracker.in_hideout());

    // Enter Map A (Dunes, seed 1) at t=1000
    tracker.ingest_events(&[
        LogEvent {
            kind: LogEventKind::AreaGenerated,
            timestamp: 1000.0,
            area_name: String::new(),
            area_id: "MapDunes".into(),
            area_level: Some(79),
            instance_key: "mapdunes#1".into(),
            raw_line: String::new(),
        },
        LogEvent {
            kind: LogEventKind::AreaEntered,
            timestamp: 1001.0,
            area_name: "Dunes".into(),
            area_id: "MapDunes".into(),
            area_level: Some(79),
            instance_key: "mapdunes#1".into(),
            raw_line: String::new(),
        },
    ]);

    // Run 120s in Dunes, portal back to hideout at t=1120
    *clock.lock().unwrap() = 1120.0;
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::AreaEntered,
        timestamp: 1120.0,
        area_name: "Shoreline Hideout".into(),
        area_id: String::new(),
        area_level: None,
        instance_key: String::new(),
        raw_line: String::new(),
    });
    assert!(tracker.in_hideout());

    // Stay 60s in hideout, re-enter same Dunes instance via portal (no seed on entered line)
    *clock.lock().unwrap() = 1180.0;
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::AreaEntered,
        timestamp: 1180.0,
        area_name: "Dunes".into(),
        area_id: String::new(),
        area_level: None,
        instance_key: String::new(),
        raw_line: String::new(),
    });
    assert!(!tracker.in_hideout());

    // Die once and run 60s more, finish at t=1240
    *clock.lock().unwrap() = 1200.0;
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::Death,
        timestamp: 1200.0,
        area_name: String::new(),
        area_id: String::new(),
        area_level: None,
        instance_key: String::new(),
        raw_line: String::new(),
    });
    *clock.lock().unwrap() = 1240.0;
    tracker.add_realized_profit(250.0); // 2.5 Div in 240s => 37.5 Div/hr
    tracker.add_realized_profit(f64::INFINITY); // ignored

    let snap = tracker.snapshot();
    assert!(snap.is_running);
    assert_eq!(snap.maps_completed, 1);
    assert!(approx_eq(snap.elapsed_s, 240.0));
    assert!(approx_eq(snap.hideout_s, 60.0));
    assert!(approx_eq(snap.hideout_pct, 25.0));
    assert_eq!(snap.active_map_name, "Dunes");
    assert!(approx_eq(snap.active_map_elapsed_s, 180.0));
    assert!(approx_eq(snap.maps_per_hour, 15.0));
    assert!(approx_eq(snap.div_per_hour, 37.5));
    assert_eq!(snap.deaths, 1);
    assert_eq!(snap.last_town, "Clearfell Encampment");
    assert!(!snap.in_hideout());
    assert_eq!(snap.recent_zones.len(), 3); // G1_town + Dunes + Shoreline Hideout
    assert_eq!(snap.recent_zones[1].deaths, 1);

    // Re-enter with matching explicit seed -> still NOT double-counted
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::AreaGenerated,
        timestamp: 1240.0,
        area_name: String::new(),
        area_id: "MapDunes".into(),
        area_level: Some(79),
        instance_key: "mapdunes#1".into(),
        raw_line: String::new(),
    });
    assert_eq!(tracker.snapshot().maps_completed, 1);

    // Brand-new Dunes instance with different seed -> MUST count as map #2
    tracker.ingest_events(&[
        LogEvent {
            kind: LogEventKind::AreaGenerated,
            timestamp: 1240.0,
            area_name: String::new(),
            area_id: "MapDunes".into(),
            area_level: Some(80),
            instance_key: "mapdunes#2".into(),
            raw_line: String::new(),
        },
        LogEvent {
            kind: LogEventKind::AreaEntered,
            timestamp: 1241.0,
            area_name: "Dunes".into(),
            area_id: "MapDunes".into(),
            area_level: Some(80),
            instance_key: "mapdunes#2".into(),
            raw_line: String::new(),
        },
    ]);
    let snap2 = tracker.snapshot();
    assert_eq!(snap2.maps_completed, 2);
    assert_eq!(snap2.active_map_level, Some(80));
    assert!(snap2.recent_zones[1].completed);
}

#[test]
fn session_level_up_pause_reset_cap_and_atomic_persistence() {
    let (clock, now_fn) = shared_clock(5000.0);
    let mut tracker = SessionTracker::with_clock(now_fn);
    tracker.start();

    for i in 0..60 {
        *clock.lock().unwrap() += 10.0;
        let ts = *clock.lock().unwrap();
        tracker.on_log_event(&LogEvent {
            kind: LogEventKind::AreaGenerated,
            timestamp: ts,
            area_name: String::new(),
            area_id: format!("MapZone{i}"),
            area_level: Some(75),
            instance_key: format!("mapzone{i}#{i}"),
            raw_line: String::new(),
        });
    }

    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::LevelUp,
        timestamp: 5600.0,
        area_name: String::new(),
        area_id: String::new(),
        area_level: Some(85),
        instance_key: String::new(),
        raw_line: String::new(),
    });
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::LevelUp,
        timestamp: 5605.0,
        area_name: String::new(),
        area_id: String::new(),
        area_level: Some(87),
        instance_key: String::new(),
        raw_line: String::new(),
    });
    tracker.set_divine_rate(84.0);
    tracker.add_realized_profit(168.0);

    let snap = tracker.snapshot();
    assert_eq!(snap.maps_completed, 60);
    assert_eq!(snap.recent_zones.len(), MAX_RECENT_ZONES);
    assert_eq!(snap.recent_zones[0].area_id, "MapZone10");
    assert_eq!(snap.recent_zones[49].area_id, "MapZone59");
    assert_eq!(snap.levels_gained, 3);

    // Atomic save & reload round-trip
    let tmp = tempdir().unwrap();
    let out = tmp.path().join("nested").join("session.json");
    save_snapshot(&snap, &out).unwrap();
    let loaded = load_snapshot(&out).unwrap();
    assert_eq!(loaded.maps_completed, 60);
    assert_eq!(loaded.levels_gained, 3);
    assert!(approx_eq(loaded.exalted_earned, 168.0));
    assert!(approx_eq(loaded.divine_rate, 84.0));
    assert_eq!(loaded.recent_zones.len(), MAX_RECENT_ZONES);

    // Legacy v1.47.0 JSON without `last_town` loads cleanly via serde defaults
    let legacy = tmp.path().join("legacy.json");
    fs::write(
        &legacy,
        r#"{"is_running":false,"elapsed_s":120.0,"maps_completed":2,"recent_zones":[]}"#,
    )
    .unwrap();
    let legacy_snap = load_snapshot(&legacy).unwrap();
    assert_eq!(legacy_snap.maps_completed, 2);
    assert_eq!(legacy_snap.last_town, "");

    // Malformed & missing files return None
    let bad = tmp.path().join("bad.json");
    fs::write(&bad, "{not valid json").unwrap();
    assert!(load_snapshot(&bad).is_none());
    assert!(load_snapshot(tmp.path().join("missing.json")).is_none());

    // Pause ignores subsequent time and events
    tracker.pause();
    *clock.lock().unwrap() += 500.0;
    tracker.on_log_event(&LogEvent {
        kind: LogEventKind::Death,
        timestamp: *clock.lock().unwrap(),
        area_name: String::new(),
        area_id: String::new(),
        area_level: None,
        instance_key: String::new(),
        raw_line: String::new(),
    });
    let paused = tracker.snapshot();
    assert!(!paused.is_running);
    assert_eq!(paused.deaths, 0);
    assert!(approx_eq(paused.elapsed_s, snap.elapsed_s));

    // Reset zeroes everything
    tracker.reset();
    let reset = tracker.snapshot();
    assert_eq!(reset.maps_completed, 0);
    assert_eq!(reset.elapsed_s, 0.0);
    assert_eq!(reset.levels_gained, 0);
    assert_eq!(reset.last_town, "");
    assert!(reset.recent_zones.is_empty());
}
