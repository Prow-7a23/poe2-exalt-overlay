use poe2_updater::{
    atomic_swap_directory_with_ops, atomic_swap_executable, build_installer_args,
    build_installer_command, build_relaunch_command, cleanup_old_executable, detect_install_mode,
    is_newer_version, parse_sha256sums, parse_version, resolve_hot_data_file, select_best_asset,
    validate_data_entry_path, AppUpdater, AssetKind, CheckStatus, DataUpdateInfo, ExtractionLimits,
    HotDataFileEntry, HotDataStatus, HotDataUpdater, InstallMode, UpdaterError, DATA_BUNDLE_ASSET,
    DATA_MANIFEST_ASSET, MANIFEST_FILENAME,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::{self, Cursor, Write};
use std::path::PathBuf;
use std::sync::atomic::AtomicBool;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use wiremock::matchers::{method, path};
use wiremock::{Mock, MockServer, ResponseTemplate};
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipWriter};

fn sha256_hex(data: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(data);
    hex::encode(h.finalize())
}

fn make_zip(entries: &[(&str, &[u8], Option<u32>)]) -> Vec<u8> {
    let mut buf = Cursor::new(Vec::new());
    {
        let mut zw = ZipWriter::new(&mut buf);
        for &(name, data, mode_opt) in entries {
            if mode_opt.is_some_and(|m| (m & 0o170000) == 0o120000) {
                let target = std::str::from_utf8(data).expect("utf8 symlink target");
                zw.add_symlink(name, target, SimpleFileOptions::default())
                    .expect("add zip symlink");
                continue;
            }
            let mut opts =
                SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
            if let Some(mode) = mode_opt {
                opts = opts.unix_permissions(mode & 0o777);
            }
            zw.start_file(name, opts).expect("start zip entry");
            zw.write_all(data).expect("write zip entry");
        }
        zw.finish().expect("finish zip");
    }
    buf.into_inner()
}

/// Patches `external_file_attributes` (offset +38..+42) in the Central Directory Header
/// to inject arbitrary Unix mode bits (e.g., FIFO `0o010644`) that `ZipWriter::unix_permissions`
/// intentionally masks off.
fn patch_zip_unix_mode(zip_bytes: &mut [u8], unix_mode: u32) {
    let attr = (unix_mode << 16).to_le_bytes();
    let mut patched = 0usize;
    let mut i = 0usize;
    while i + 42 <= zip_bytes.len() {
        if zip_bytes[i..i + 4] == [0x50, 0x4b, 0x01, 0x02] {
            zip_bytes[i + 38..i + 42].copy_from_slice(&attr);
            // Ensure version_made_by upper byte is Unix (3).
            zip_bytes[i + 5] = 3;
            patched += 1;
            i += 42;
            continue;
        }
        i += 1;
    }
    assert!(patched >= 1, "failed to patch central directory mode");
}

/// Forges the 32-bit uncompressed size field in both the Local File Header (offset +22)
/// and Central Directory Header (offset +24) of a single-entry ZIP to simulate a zip bomb
/// that lies about its uncompressed size.
fn forge_zip_uncompressed_size(zip_bytes: &mut [u8], forged_size: u32) {
    let le = forged_size.to_le_bytes();
    let mut patched_local = 0usize;
    let mut patched_cd = 0usize;
    let mut i = 0usize;
    while i + 4 <= zip_bytes.len() {
        let sig = &zip_bytes[i..i + 4];
        if sig == [0x50, 0x4b, 0x03, 0x04] && i + 26 <= zip_bytes.len() {
            zip_bytes[i + 22..i + 26].copy_from_slice(&le);
            patched_local += 1;
            i += 26;
            continue;
        }
        if sig == [0x50, 0x4b, 0x01, 0x02] && i + 28 <= zip_bytes.len() {
            zip_bytes[i + 24..i + 28].copy_from_slice(&le);
            patched_cd += 1;
            i += 28;
            continue;
        }
        i += 1;
    }
    assert!(
        patched_local >= 1 && patched_cd >= 1,
        "failed to patch zip headers"
    );
}

fn manifest_json_for_entries(
    data_version: &str,
    min_app_version: &str,
    bundle_bytes: &[u8],
    files: &[(&str, &[u8])],
) -> Value {
    let mut files_map = serde_json::Map::new();
    for (name, data) in files {
        files_map.insert(
            (*name).to_string(),
            json!({
                "sha256": sha256_hex(data),
                "size": data.len(),
            }),
        );
    }
    json!({
        "schema_version": 1,
        "data_version": data_version,
        "min_app_version": min_app_version,
        "bundle_name": DATA_BUNDLE_ASSET,
        "bundle_size": bundle_bytes.len(),
        "bundle_sha256": sha256_hex(bundle_bytes),
        "file_count": files.len(),
        "files": files_map,
    })
}

fn make_info_for_bundle(
    server_uri: &str,
    bundle_bytes: &[u8],
    data_version: &str,
    files: &[(&str, &[u8])],
) -> DataUpdateInfo {
    let mut map = BTreeMap::new();
    for (name, data) in files {
        map.insert(
            (*name).to_string(),
            HotDataFileEntry {
                sha256: sha256_hex(data),
                size: data.len() as u64,
            },
        );
    }
    DataUpdateInfo {
        data_version: data_version.to_string(),
        bundle_url: format!("{server_uri}/dl/{DATA_BUNDLE_ASSET}"),
        bundle_size: bundle_bytes.len() as u64,
        bundle_sha256: sha256_hex(bundle_bytes),
        manifest_url: format!("{server_uri}/dl/{DATA_MANIFEST_ASSET}"),
        file_count: files.len(),
        release_tag: "v2.0.0".to_string(),
        min_app_version: String::new(),
        files: map,
    }
}

async fn mount_hot_data_release(server: &MockServer, tag: &str, manifest: Value, bundle: Vec<u8>) {
    let base = server.uri();
    let release = json!({
        "tag_name": tag,
        "draft": false,
        "assets": [
            {
                "name": DATA_MANIFEST_ASSET,
                "browser_download_url": format!("{base}/dl/{DATA_MANIFEST_ASSET}"),
                "size": serde_json::to_vec(&manifest).unwrap().len(),
            },
            {
                "name": DATA_BUNDLE_ASSET,
                "browser_download_url": format!("{base}/dl/{DATA_BUNDLE_ASSET}"),
                "size": bundle.len(),
            }
        ]
    });
    Mock::given(method("GET"))
        .and(path("/releases/latest"))
        .respond_with(ResponseTemplate::new(200).set_body_json(release))
        .mount(server)
        .await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_MANIFEST_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_json(manifest))
        .mount(server)
        .await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(bundle))
        .mount(server)
        .await;
}

#[tokio::test]
async fn hot_data_valid_download_verify_atomic_install_and_rollback() {
    let server = MockServer::start().await;
    let core_stats = br#"[{"id":"explicit.stat_1","text":"+# to maximum Life"}]"#;
    let tr_map = br#"{"headers":{"Sinif":"Item Class"}}"#;

    // Test v1.47.0-style `data/`-prefixed entries installing cleanly into root + client_maps/.
    let bundle = make_zip(&[
        ("data/core_stats.json", core_stats, Some(0o100644)),
        ("data/client_maps/tr.json", tr_map, Some(0o100644)),
    ]);
    let manifest = manifest_json_for_entries(
        "2026.12.22",
        "2.0.0",
        &bundle,
        &[
            ("data/core_stats.json", core_stats),
            ("data/client_maps/tr.json", tr_map),
        ],
    );
    mount_hot_data_release(&server, "v2.0.0", manifest, bundle.clone()).await;

    let tmp = tempfile::tempdir().unwrap();
    let cache_dir = tmp.path().join("cache");
    let hot_dir = cache_dir.join("hot_data");
    let updater = HotDataUpdater::new(
        Some(hot_dir.clone()),
        Some(cache_dir.clone()),
        Some(format!("{}/releases/latest", server.uri())),
    )
    .unwrap();

    assert_eq!(updater.local_data_version(), "");
    assert!(updater.resolve_data_file("core_stats.json").is_none());

    // Older app version rejected via min_app_version gate.
    let incompat = updater.check_status("1.47.0", false).await.unwrap();
    assert!(matches!(
        incompat,
        HotDataStatus::IncompatibleAppVersion { .. }
    ));

    let status = updater.check_status("2.0.0", false).await.unwrap();
    let info = match status {
        HotDataStatus::UpdateAvailable { info, .. } => info,
        other => panic!("expected UpdateAvailable, got {other:?}"),
    };
    assert_eq!(info.data_version, "2026.12.22");
    assert_eq!(info.file_count, 2);

    let events = Arc::new(Mutex::new(Vec::<(u64, u64)>::new()));
    let events_cb = Arc::clone(&events);
    let installed = updater
        .download_and_install(
            &info,
            Some(Arc::new(move |d, t| events_cb.lock().unwrap().push((d, t)))),
            None,
        )
        .await
        .unwrap();

    assert_eq!(installed.data_version, "2026.12.22");
    assert_eq!(updater.local_data_version(), "2026.12.22");
    assert_eq!(
        events.lock().unwrap().last().map(|(d, _)| *d),
        Some(bundle.len() as u64)
    );

    // Works with both root-relative paths and legacy `data/`-prefixed lookup paths.
    let p_core = updater.resolve_data_file("core_stats.json").unwrap();
    assert_eq!(p_core, hot_dir.join("core_stats.json"));
    assert_eq!(
        updater.resolve_data_file("data/core_stats.json"),
        Some(p_core.clone())
    );
    assert_eq!(fs::read(&p_core).unwrap(), core_stats);
    let p_tr = resolve_hot_data_file("client_maps/tr.json", &hot_dir).unwrap();
    assert_eq!(fs::read(&p_tr).unwrap(), tr_map);

    // Rejects traversal and unlisted files.
    assert!(updater.resolve_data_file("../core_stats.json").is_none());
    assert!(updater.resolve_data_file("missing.json").is_none());
    assert!(updater.resolve_data_file("notes.txt").is_none());

    // Same version reports UpToDate unless force = true.
    assert!(matches!(
        updater.check_status("2.0.0", false).await.unwrap(),
        HotDataStatus::UpToDate { .. }
    ));
    assert!(updater
        .check_for_data_update("2.0.0", true)
        .await
        .unwrap()
        .is_some());

    // No leftover temp directories or `.part` files.
    let leftovers: Vec<_> = fs::read_dir(&cache_dir)
        .unwrap()
        .flatten()
        .filter(|e| e.file_name().to_string_lossy().starts_with(".hot_data_"))
        .collect();
    assert!(leftovers.is_empty(), "leftovers found: {leftovers:?}");

    // Read-only file cleared properly during rollback.
    let mut perms = fs::metadata(&p_core).unwrap().permissions();
    perms.set_readonly(true);
    fs::set_permissions(&p_core, perms).unwrap();
    updater.rollback_or_clear().unwrap();
    assert!(!hot_dir.exists());
    assert_eq!(updater.local_data_version(), "");
}

#[tokio::test]
async fn hot_data_root_relative_bundle_and_release_list_draft_skip() {
    let server = MockServer::start().await;
    let base = server.uri();
    let payload = br#"{"ok":true}"#;
    let bundle = make_zip(&[
        ("item_names.json", payload, Some(0o100644)),
        ("client_maps/en.json", payload, Some(0o100644)),
    ]);
    let manifest = manifest_json_for_entries(
        "2026.12.23",
        "2.0.0",
        &bundle,
        &[
            ("item_names.json", payload),
            ("client_maps/en.json", payload),
        ],
    );
    let releases = json!([
        {
            "tag_name": "v9.9.9-draft",
            "draft": true,
            "assets": [
                {"name": DATA_MANIFEST_ASSET, "browser_download_url": format!("{base}/dl/{DATA_MANIFEST_ASSET}")},
                {"name": DATA_BUNDLE_ASSET, "browser_download_url": format!("{base}/dl/{DATA_BUNDLE_ASSET}")}
            ]
        },
        { "tag_name": "v2.0.1", "draft": false, "assets": [] },
        {
            "tag_name": "v2.0.0",
            "draft": false,
            "assets": [
                {"name": DATA_MANIFEST_ASSET, "browser_download_url": format!("{base}/dl/{DATA_MANIFEST_ASSET}"), "size": 256},
                {"name": DATA_BUNDLE_ASSET, "browser_download_url": format!("{base}/dl/{DATA_BUNDLE_ASSET}"), "size": bundle.len()}
            ]
        }
    ]);
    Mock::given(method("GET"))
        .and(path("/releases"))
        .respond_with(ResponseTemplate::new(200).set_body_json(releases))
        .mount(&server)
        .await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_MANIFEST_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_json(manifest))
        .mount(&server)
        .await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(bundle))
        .mount(&server)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let updater = HotDataUpdater::new(
        Some(tmp.path().join("hot_data")),
        Some(tmp.path().to_path_buf()),
        Some(format!("{base}/releases")),
    )
    .unwrap();

    let info = updater
        .check_for_data_update("2.0.0", false)
        .await
        .unwrap()
        .expect("should skip draft and empty releases");
    assert_eq!(info.release_tag, "v2.0.0");
    let installed = updater
        .download_and_install(&info, None, None)
        .await
        .unwrap();
    assert_eq!(installed.file_count, 2);
    assert!(updater.resolve_data_file("item_names.json").is_some());
    assert!(updater.resolve_data_file("client_maps/en.json").is_some());
}

#[tokio::test]
async fn hot_data_sha256_mismatch_and_per_file_mismatch_preserve_existing_files() {
    let server = MockServer::start().await;
    let v1_bytes = br#"{"ver":1}"#;
    let v1_bundle = make_zip(&[("core_stats.json", v1_bytes, Some(0o100644))]);
    let v2_bytes = br#"{"ver":2}"#;
    let v2_bundle = make_zip(&[("core_stats.json", v2_bytes, Some(0o100644))]);

    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(v1_bundle.clone()))
        .up_to_n_times(1)
        .mount(&server)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let hot_dir = tmp.path().join("hot_data");
    let updater = HotDataUpdater::new(
        Some(hot_dir.clone()),
        Some(tmp.path().to_path_buf()),
        Some(format!("{}/releases/latest", server.uri())),
    )
    .unwrap();

    let v1_info = make_info_for_bundle(
        &server.uri(),
        &v1_bundle,
        "2026.12.20",
        &[("core_stats.json", v1_bytes)],
    );
    updater
        .download_and_install(&v1_info, None, None)
        .await
        .unwrap();
    assert_eq!(fs::read(hot_dir.join("core_stats.json")).unwrap(), v1_bytes);

    // Mount v2 bundle for subsequent bad-hash attempts.
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(v2_bundle.clone()))
        .mount(&server)
        .await;

    // 1. Whole-bundle SHA-256 mismatch.
    let mut bad_bundle_info = make_info_for_bundle(
        &server.uri(),
        &v2_bundle,
        "2026.12.21",
        &[("core_stats.json", v2_bytes)],
    );
    bad_bundle_info.bundle_sha256 = "0".repeat(64);
    let err = updater
        .download_and_install(&bad_bundle_info, None, None)
        .await
        .unwrap_err();
    assert!(
        matches!(err, UpdaterError::ChecksumMismatch { .. }),
        "got {err:?}"
    );
    assert_eq!(updater.local_data_version(), "2026.12.20");
    assert_eq!(fs::read(hot_dir.join("core_stats.json")).unwrap(), v1_bytes);

    // 2. Valid whole-bundle SHA-256, but per-file SHA-256 mismatch.
    let mut bad_file_info = make_info_for_bundle(
        &server.uri(),
        &v2_bundle,
        "2026.12.22",
        &[("core_stats.json", v2_bytes)],
    );
    bad_file_info
        .files
        .get_mut("core_stats.json")
        .unwrap()
        .sha256 = "f".repeat(64);
    let err = updater
        .download_and_install(&bad_file_info, None, None)
        .await
        .unwrap_err();
    assert!(
        matches!(err, UpdaterError::ChecksumMismatch { .. }),
        "got {err:?}"
    );
    assert_eq!(updater.local_data_version(), "2026.12.20");
    assert_eq!(fs::read(hot_dir.join("core_stats.json")).unwrap(), v1_bytes);

    // 3. Empty manifest files map fails closed.
    let mut empty_files_info = make_info_for_bundle(
        &server.uri(),
        &v2_bundle,
        "2026.12.23",
        &[("core_stats.json", v2_bytes)],
    );
    empty_files_info.files.clear();
    let err = updater
        .download_and_install(&empty_files_info, None, None)
        .await
        .unwrap_err();
    assert!(
        matches!(err, UpdaterError::InvalidManifest(_)),
        "got {err:?}"
    );
    assert_eq!(updater.local_data_version(), "2026.12.20");
}

#[tokio::test]
async fn hot_data_rejects_malicious_zip_entries_and_corrupt_json() {
    let bad_paths = [
        "../evil.json",
        "data/../../evil.json",
        "/etc/passwd.json",
        "C:/evil.json",
        r"C:\evil.json",
        r"data\evil.json",
        r"data\..\..\evil.json",
        r"client_maps\..\evil.json",
        "other/core_stats.json",
        "client_maps/sub/tr.json",
        "data/data/core_stats.json",
        ".manifest.json",
        "CON.json",
    ];
    for bad in bad_paths {
        assert!(
            validate_data_entry_path(bad, false).is_err(),
            "expected rejection for path {bad:?}"
        );
    }

    let tmp = tempfile::tempdir().unwrap();
    let payload = br#"{"evil":true}"#;
    let valid_sha_map = |name: &str, bytes: &[u8]| -> BTreeMap<String, HotDataFileEntry> {
        let mut m = BTreeMap::new();
        m.insert(
            name.to_string(),
            HotDataFileEntry {
                sha256: sha256_hex(bytes),
                size: bytes.len() as u64,
            },
        );
        m
    };

    // Zip-slip, backslash, drive letter, non-JSON, symlink, FIFO, corrupt JSON.
    type MaliciousZipCase<'a> = (
        &'a str,
        Vec<u8>,
        &'a str,
        BTreeMap<String, HotDataFileEntry>,
    );
    let cases: Vec<MaliciousZipCase<'_>> = vec![
        (
            "zip_slip_parent",
            make_zip(&[("../evil.json", payload, Some(0o100644))]),
            "Unsafe",
            valid_sha_map("core_stats.json", payload),
        ),
        (
            "backslash_traversal",
            make_zip(&[(r"data\..\..\evil.json", payload, Some(0o100644))]),
            "Backslash",
            valid_sha_map("core_stats.json", payload),
        ),
        (
            "windows_drive_letter",
            make_zip(&[("C:/evil.json", payload, Some(0o100644))]),
            "Colon",
            valid_sha_map("core_stats.json", payload),
        ),
        (
            "non_json_exe",
            make_zip(&[("evil.exe", b"MZ", Some(0o100755))]),
            "Non-JSON",
            valid_sha_map("core_stats.json", payload),
        ),
        (
            "unix_symlink",
            make_zip(&[("link.json", b"../outside.json", Some(0o120777))]),
            "Symlink",
            valid_sha_map("link.json", b"../outside.json"),
        ),
        (
            "unix_fifo",
            {
                let mut z = make_zip(&[("pipe.json", payload, Some(0o100644))]);
                patch_zip_unix_mode(&mut z, 0o010644);
                z
            },
            "special file",
            valid_sha_map("pipe.json", payload),
        ),
        (
            "corrupt_json",
            make_zip(&[("core_stats.json", b"{broken", Some(0o100644))]),
            "Corrupt JSON",
            valid_sha_map("core_stats.json", b"{broken"),
        ),
        (
            "duplicate_normalized",
            make_zip(&[
                ("core_stats.json", payload, Some(0o100644)),
                ("data/core_stats.json", payload, Some(0o100644)),
            ]),
            "Duplicate",
            valid_sha_map("core_stats.json", payload),
        ),
    ];

    for (label, bundle_bytes, expected_substr, files_map) in cases {
        let server = MockServer::start().await;
        Mock::given(method("GET"))
            .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
            .respond_with(ResponseTemplate::new(200).set_body_bytes(bundle_bytes.clone()))
            .mount(&server)
            .await;

        let hot_dir = tmp.path().join(format!("hot_{label}"));
        let cache_dir = tmp.path().join(format!("cache_{label}"));
        let updater = HotDataUpdater::new(
            Some(hot_dir.clone()),
            Some(cache_dir),
            Some(format!("{}/releases/latest", server.uri())),
        )
        .unwrap();

        let info = DataUpdateInfo {
            data_version: "2026.12.22".to_string(),
            bundle_url: format!("{}/dl/{DATA_BUNDLE_ASSET}", server.uri()),
            bundle_size: bundle_bytes.len() as u64,
            bundle_sha256: sha256_hex(&bundle_bytes),
            manifest_url: format!("{}/dl/{DATA_MANIFEST_ASSET}", server.uri()),
            file_count: 1,
            release_tag: "v2.0.0".to_string(),
            min_app_version: String::new(),
            files: files_map,
        };
        let err = updater
            .download_and_install(&info, None, None)
            .await
            .unwrap_err();
        assert!(
            err.to_string()
                .to_ascii_lowercase()
                .contains(&expected_substr.to_ascii_lowercase()),
            "case {label}: expected error containing {expected_substr:?}, got {err:?}"
        );
        assert!(
            !hot_dir.exists(),
            "case {label}: hot_dir must not be created"
        );
        assert!(
            !tmp.path().join("evil.json").exists(),
            "case {label}: escaped file must not exist"
        );
    }
}

#[tokio::test]
async fn hot_data_stops_forged_header_zip_bomb_and_enforces_limits_and_cancel() {
    // Build a genuine compressible JSON payload (~256 KiB of whitespace inside a JSON string)
    // that compresses down to a few hundred bytes, then forge the ZIP header size to 16 bytes!
    let mut bomb_json = Vec::with_capacity(262_200);
    bomb_json.extend_from_slice(br#"{"pad":""#);
    bomb_json.resize(262_144, b'A');
    bomb_json.extend_from_slice(br#""}"#);

    let mut bomb_zip = make_zip(&[("bomb.json", &bomb_json, Some(0o100644))]);
    assert!(
        bomb_zip.len() < 4096,
        "expected high compression ratio, got {} bytes",
        bomb_zip.len()
    );
    forge_zip_uncompressed_size(&mut bomb_zip, 16);

    let server = MockServer::start().await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(bomb_zip.clone()))
        .mount(&server)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let hot_dir = tmp.path().join("hot_bomb");
    let updater = HotDataUpdater::new(
        Some(hot_dir.clone()),
        Some(tmp.path().join("cache_bomb")),
        Some(format!("{}/releases/latest", server.uri())),
    )
    .unwrap()
    .with_limits(ExtractionLimits {
        max_zip_bytes: 1_000_000,
        max_uncompressed_bytes: 32 * 1024, // 32 KiB streaming cap << 256 KiB real payload
        max_entries: 10,
    });

    let info = make_info_for_bundle(
        &server.uri(),
        &bomb_zip,
        "2026.12.22",
        &[("bomb.json", &bomb_json)],
    );
    let err = updater
        .download_and_install(&info, None, None)
        .await
        .unwrap_err();
    assert!(
        matches!(err, UpdaterError::SizeLimitExceeded { limit: 32768, .. }),
        "expected streaming SizeLimitExceeded, got {err:?}"
    );
    assert!(!hot_dir.exists());

    // Entry count limit test.
    let small = br#"{}"#;
    let three_zip = make_zip(&[
        ("a.json", small, Some(0o100644)),
        ("b.json", small, Some(0o100644)),
        ("c.json", small, Some(0o100644)),
    ]);
    let server2 = MockServer::start().await;
    Mock::given(method("GET"))
        .and(path(format!("/dl/{DATA_BUNDLE_ASSET}")))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(three_zip.clone()))
        .mount(&server2)
        .await;
    let updater_entries = HotDataUpdater::new(
        Some(tmp.path().join("hot_entries")),
        Some(tmp.path().join("cache_entries")),
        Some(format!("{}/releases/latest", server2.uri())),
    )
    .unwrap()
    .with_limits(ExtractionLimits {
        max_zip_bytes: 1_000_000,
        max_uncompressed_bytes: 1_000_000,
        max_entries: 2,
    });
    let three_info = make_info_for_bundle(
        &server2.uri(),
        &three_zip,
        "2026.12.22",
        &[("a.json", small), ("b.json", small), ("c.json", small)],
    );
    let err = updater_entries
        .download_and_install(&three_info, None, None)
        .await
        .unwrap_err();
    assert!(
        matches!(err, UpdaterError::EntryLimitExceeded { limit: 2, .. }),
        "got {err:?}"
    );

    // Download cancel flag stops download cleanly.
    let cancel = Arc::new(AtomicBool::new(true));
    let cancel_err = updater
        .download_and_install(&info, None, Some(cancel))
        .await
        .unwrap_err();
    assert!(matches!(cancel_err, UpdaterError::Cancelled));

    // Compressed zip size limit enforced before downloading when Content-Length exceeds cap.
    let tiny_updater = HotDataUpdater::new(
        Some(tmp.path().join("hot_tiny")),
        Some(tmp.path().join("cache_tiny")),
        Some(format!("{}/releases/latest", server2.uri())),
    )
    .unwrap()
    .with_limits(ExtractionLimits {
        max_zip_bytes: 16,
        max_uncompressed_bytes: 1024,
        max_entries: 5,
    });
    let err = tiny_updater
        .download_and_install(&three_info, None, None)
        .await
        .unwrap_err();
    assert!(matches!(
        err,
        UpdaterError::SizeLimitExceeded { limit: 16, .. }
    ));
}

#[test]
fn atomic_swap_retries_transient_lock_and_falls_back_or_rolls_back() {
    let tmp = tempfile::tempdir().unwrap();
    let hot = tmp.path().join("hot_data");
    fs::create_dir_all(&hot).unwrap();
    fs::write(hot.join("core_stats.json"), br#"{"ver":1}"#).unwrap();

    let stage = tmp.path().join(".hot_data_stage_1");
    fs::create_dir_all(&stage).unwrap();
    fs::write(stage.join("core_stats.json"), br#"{"ver":2}"#).unwrap();
    fs::write(stage.join(MANIFEST_FILENAME), br#"{"data_version":"2.0"}"#).unwrap();

    // 1. Succeeds after 2 transient PermissionDenied errors.
    let mut attempts = 0usize;
    atomic_swap_directory_with_ops(
        &stage,
        &hot,
        tmp.path(),
        |src, dst| {
            attempts += 1;
            if attempts <= 2 {
                return Err(io::Error::new(io::ErrorKind::PermissionDenied, "AV lock"));
            }
            fs::rename(src, dst)
        },
        4,
        Duration::from_millis(0),
    )
    .unwrap();
    assert!(attempts >= 3);
    assert_eq!(
        fs::read_to_string(hot.join("core_stats.json")).unwrap(),
        r#"{"ver":2}"#
    );
    assert!(!stage.exists());

    // 2. Persistent directory lock falls back to in-place atomic sync & cleans stale scratch.
    let stale_old = tmp.path().join(".hot_data_old_deadbeef");
    fs::create_dir_all(&stale_old).unwrap();
    fs::write(stale_old.join("leftover.txt"), b"x").unwrap();
    fs::write(hot.join("obsolete.json"), br#"{"old":true}"#).unwrap();

    let stage2 = tmp.path().join(".hot_data_stage_2");
    fs::create_dir_all(&stage2).unwrap();
    fs::write(stage2.join("core_stats.json"), br#"{"ver":3}"#).unwrap();
    fs::write(stage2.join("new_file.json"), br#"{"fresh":true}"#).unwrap();
    fs::write(stage2.join(MANIFEST_FILENAME), br#"{"data_version":"3.0"}"#).unwrap();

    atomic_swap_directory_with_ops(
        &stage2,
        &hot,
        tmp.path(),
        |_src, _dst| Err(io::Error::new(io::ErrorKind::PermissionDenied, "locked")),
        2,
        Duration::from_millis(0),
    )
    .unwrap();
    assert_eq!(
        fs::read_to_string(hot.join("core_stats.json")).unwrap(),
        r#"{"ver":3}"#
    );
    assert_eq!(
        fs::read_to_string(hot.join("new_file.json")).unwrap(),
        r#"{"fresh":true}"#
    );
    assert!(!hot.join("obsolete.json").exists());
    assert!(!stale_old.exists());
    assert!(!stage2.exists());

    // 3. Failure on second rename rolls back backup directory -> original v3 preserved!
    let stage3 = tmp.path().join(".hot_data_stage_3");
    fs::create_dir_all(&stage3).unwrap();
    fs::write(stage3.join("core_stats.json"), br#"{"ver":4}"#).unwrap();
    let mut call_idx = 0usize;
    let err = atomic_swap_directory_with_ops(
        &stage3,
        &hot,
        tmp.path(),
        |src, dst| {
            call_idx += 1;
            if call_idx == 2 {
                // Fail moving stage -> hot with non-transient error.
                return Err(io::Error::other("injected rename failure"));
            }
            fs::rename(src, dst)
        },
        1,
        Duration::from_millis(0),
    )
    .unwrap_err();
    assert!(matches!(err, UpdaterError::SwapFailed(_)));
    assert_eq!(
        fs::read_to_string(hot.join("core_stats.json")).unwrap(),
        r#"{"ver":3}"#
    );
}

#[test]
fn semver_comparison_and_sha256sums_and_asset_selection() {
    assert_eq!(parse_version("v1.9.0"), vec![1, 9, 0]);
    assert_eq!(parse_version("1.8.1"), vec![1, 8, 1]);
    assert_eq!(parse_version("1.13.0-beta.1"), vec![1, 13, 0]);
    assert!(is_newer_version("v1.9.0", "1.8.1"));
    assert!(is_newer_version("V2.0.0", "1.47.0"));
    assert!(is_newer_version("1.10.0", "1.9.9"));
    assert!(!is_newer_version("1.9.0", "1.9.0"));
    assert!(!is_newer_version("1.8.0", "1.9.0"));
    assert!(!is_newer_version("1.13.0-beta.1", "1.13.0"));
    assert!(is_newer_version("1.13.0", "1.13.0-beta.1"));
    assert!(is_newer_version("1.13.0-beta.2", "1.13.0-beta.1"));
    assert!(is_newer_version("1.13.0-beta.10", "1.13.0-beta.2"));
    assert!(is_newer_version("1.13.0-rc.1", "1.13.0-beta.9"));
    assert!(is_newer_version("1.13.1-alpha.1", "1.13.0"));
    assert!(!is_newer_version("1.13.0+build.5", "1.13.0"));
    assert!(is_newer_version("2026.12.20.1", "2026.12.20"));

    let digest = "A".repeat(64);
    let sums_text = format!(
        "# comment line\n\n{digest} *dist/PoE2-Exalt-Overlay-Setup.exe\n{}  C:\\out\\PoE2-Exalt-Overlay-Portable.zip\n",
        "b".repeat(64)
    );
    let map = parse_sha256sums(&sums_text);
    assert_eq!(
        map.get("PoE2-Exalt-Overlay-Setup.exe"),
        Some(&"a".repeat(64))
    );
    assert_eq!(
        map.get("poe2-exalt-overlay-setup.exe"),
        Some(&"a".repeat(64))
    );
    assert_eq!(
        map.get("poe2-exalt-overlay-portable.zip"),
        Some(&"b".repeat(64))
    );

    let assets = vec![
        json!({"name": "PoE2-Exalt-Overlay.exe"}),
        json!({"name": "PoE2-Exalt-Overlay-Portable-Windows.zip"}),
        json!({"name": "PoE2-Exalt-Overlay-Setup.exe"}),
    ];
    let (inst_pick, inst_kind) = select_best_asset(&assets, InstallMode::Installed);
    assert_eq!(inst_kind, AssetKind::Setup);
    assert_eq!(inst_pick.unwrap()["name"], "PoE2-Exalt-Overlay-Setup.exe");

    let (port_pick, port_kind) = select_best_asset(&assets, InstallMode::Portable);
    assert_eq!(port_kind, AssetKind::PortableZip);
    assert_eq!(
        port_pick.unwrap()["name"],
        "PoE2-Exalt-Overlay-Portable-Windows.zip"
    );
}

#[tokio::test]
async fn app_updater_installed_mode_sha256sums_and_mismatch_rejection() {
    let server = MockServer::start().await;
    let base = server.uri();
    let payload = b"fake-inno-setup-installer-v2";
    let good_sha = sha256_hex(payload);

    let release = json!({
        "tag_name": "v2.0.0",
        "name": "PoE2 Exalt Overlay v2.0.0",
        "body": "## Highlights\n- Native Rust rewrite",
        "published_at": "2026-12-22T12:00:00Z",
        "html_url": "https://github.com/akinba/poe2-exalt-overlay/releases/tag/v2.0.0",
        "assets": [
            {
                "name": "PoE2-Exalt-Overlay-Setup.exe",
                "browser_download_url": format!("{base}/dl/PoE2-Exalt-Overlay-Setup.exe"),
                "size": payload.len(),
            },
            {
                "name": "SHA256SUMS.txt",
                "browser_download_url": format!("{base}/dl/SHA256SUMS.txt"),
                "size": 120,
            }
        ]
    });
    Mock::given(method("GET"))
        .and(path("/releases/latest"))
        .respond_with(ResponseTemplate::new(200).set_body_json(release))
        .mount(&server)
        .await;
    Mock::given(method("GET"))
        .and(path("/dl/SHA256SUMS.txt"))
        .respond_with(
            ResponseTemplate::new(200)
                .set_body_string(format!("{good_sha}  PoE2-Exalt-Overlay-Setup.exe\n")),
        )
        .mount(&server)
        .await;
    Mock::given(method("GET"))
        .and(path("/dl/PoE2-Exalt-Overlay-Setup.exe"))
        .respond_with(ResponseTemplate::new(200).set_body_bytes(payload.to_vec()))
        .mount(&server)
        .await;

    let tmp = tempfile::tempdir().unwrap();
    let updates_dir = tmp.path().join("updates");
    let updater = AppUpdater::new(
        Some(updates_dir.clone()),
        Some(format!("{base}/releases/latest")),
        InstallMode::Installed,
    )
    .unwrap();

    let res = updater.check_for_updates("1.47.0", false, "").await;
    assert_eq!(res.status, CheckStatus::UpdateAvailable);
    let info = res.info.unwrap();
    assert_eq!(info.latest_version, "2.0.0");
    assert_eq!(info.asset_kind, AssetKind::Setup);
    assert_eq!(info.sha256, good_sha);
    assert_eq!(info.published_at, "2026-12-22");

    // Skipped version honored unless ignore_skipped = true.
    assert_eq!(
        updater
            .check_for_updates("1.47.0", false, "2.0.0")
            .await
            .status,
        CheckStatus::Skipped
    );
    assert_eq!(
        updater
            .check_for_updates("1.47.0", true, "2.0.0")
            .await
            .status,
        CheckStatus::UpdateAvailable
    );

    // Installed mode returns verified installer metadata.
    let meta = updater.prepare_installed_update(&info).unwrap();
    assert_eq!(meta.download_url, info.download_url);
    assert_eq!(meta.sha256, good_sha);
    assert_eq!(meta.release_notes, info.release_notes);
    assert_eq!(meta.installer_args, build_installer_args("1.47.0"));

    // Valid download succeeds with progress events.
    let seen_progress = Arc::new(Mutex::new(Vec::new()));
    let p_cb = Arc::clone(&seen_progress);
    let dl = updater
        .download_update(
            &info,
            Some(Arc::new(move |d, t| p_cb.lock().unwrap().push((d, t)))),
            None,
            true,
        )
        .await
        .unwrap();
    assert_eq!(fs::read(&dl).unwrap(), payload);
    assert_eq!(
        seen_progress.lock().unwrap().last().map(|(d, _)| *d),
        Some(payload.len() as u64)
    );

    // Mismatching SHA-256 deletes `.part` and rejects.
    let mut bad_info = info.clone();
    bad_info.sha256 = "0".repeat(64);
    let err = updater
        .download_update(&bad_info, None, None, true)
        .await
        .unwrap_err();
    assert!(matches!(err, UpdaterError::ChecksumMismatch { .. }));
    assert!(!updates_dir
        .join("PoE2-Exalt-Overlay-Setup.exe.part")
        .exists());

    // Missing SHA-256 fails closed when require_sha256 = true.
    let mut missing_sha = info;
    missing_sha.sha256.clear();
    let err = updater
        .download_update(&missing_sha, None, None, true)
        .await
        .unwrap_err();
    assert!(matches!(err, UpdaterError::MissingChecksum(_)));
}

#[tokio::test]
async fn app_updater_bad_json_and_non_numeric_asset_size() {
    for body in [json!([1, 2, 3]), Value::Null, json!("not-an-object")] {
        let server = MockServer::start().await;
        Mock::given(method("GET"))
            .and(path("/releases/latest"))
            .respond_with(ResponseTemplate::new(200).set_body_json(body))
            .mount(&server)
            .await;
        let updater = AppUpdater::new(
            None,
            Some(format!("{}/releases/latest", server.uri())),
            InstallMode::Installed,
        )
        .unwrap();
        let res = updater.check_for_updates("1.9.0", false, "").await;
        assert_eq!(res.status, CheckStatus::Error);
        assert!(res.info.is_none());
    }

    let server = MockServer::start().await;
    Mock::given(method("GET"))
        .and(path("/releases/latest"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "tag_name": "v2.0.0",
            "assets": [
                "garbage",
                {
                    "name": "PoE2-Exalt-Overlay-Setup.exe",
                    "browser_download_url": "https://example.com/setup.exe",
                    "size": "not-a-number"
                }
            ]
        })))
        .mount(&server)
        .await;
    let updater = AppUpdater::new(
        None,
        Some(format!("{}/releases/latest", server.uri())),
        InstallMode::Installed,
    )
    .unwrap();
    let res = updater
        .check_for_updates("1.9.0", false, "2.0.0-beta.1")
        .await;
    assert_eq!(res.status, CheckStatus::UpdateAvailable);
    assert_eq!(res.info.unwrap().asset_size, 0);
}

#[test]
fn portable_atomic_exe_swap_and_zip_update_without_spawning() {
    let tmp = tempfile::tempdir().unwrap();
    let app_dir = tmp.path().join("portable_app");
    let updates_dir = tmp.path().join("updates");
    fs::create_dir_all(&app_dir).unwrap();
    fs::create_dir_all(&updates_dir).unwrap();

    let current_exe = app_dir.join("PoE2-Exalt-Overlay.exe");
    fs::write(&current_exe, b"binary-v1").unwrap();
    assert_eq!(detect_install_mode(&current_exe), InstallMode::Portable);

    // Presence of `unins000.exe` (legacy Inno) or `uninstall.exe` (NSIS) switches detection to Installed mode.
    let fake_installed_dir = tmp.path().join("installed_app");
    fs::create_dir_all(&fake_installed_dir).unwrap();
    let installed_exe = fake_installed_dir.join("PoE2-Exalt-Overlay.exe");
    fs::write(&installed_exe, b"binary-v1").unwrap();
    fs::write(fake_installed_dir.join("unins000.exe"), b"unins").unwrap();
    assert_eq!(detect_install_mode(&installed_exe), InstallMode::Installed);

    let fake_nsis_dir = tmp.path().join("nsis_installed_app");
    fs::create_dir_all(&fake_nsis_dir).unwrap();
    let nsis_exe = fake_nsis_dir.join("PoE2-Exalt-Overlay.exe");
    fs::write(&nsis_exe, b"binary-v2").unwrap();
    fs::write(fake_nsis_dir.join("uninstall.exe"), b"nsis-unins").unwrap();
    assert_eq!(detect_install_mode(&nsis_exe), InstallMode::Installed);
    assert_eq!(
        build_installer_args("2.0.0"),
        vec!["/S", "/UPDATE", "/RELAUNCH=1", "/PREVVER=2.0.0"]
    );

    // 1. Direct atomic swap `.exe` -> `.exe.old`.
    let new_exe = updates_dir.join("PoE2-Exalt-Overlay-v2.exe");
    fs::write(&new_exe, b"binary-v2").unwrap();
    let backup = atomic_swap_executable(&current_exe, &new_exe).unwrap();
    assert_eq!(
        backup,
        PathBuf::from(format!("{}.old", current_exe.display()))
    );
    assert_eq!(fs::read(&current_exe).unwrap(), b"binary-v2");
    assert_eq!(fs::read(&backup).unwrap(), b"binary-v1");

    // Verify relaunch command builder passes `--updated-from=<prev>` without spawning.
    let cmd = build_relaunch_command(&current_exe, "1.47.0").unwrap();
    assert_eq!(cmd.get_program(), current_exe.as_os_str());
    let args: Vec<_> = cmd.get_args().collect();
    assert_eq!(args, vec!["--updated-from=1.47.0"]);

    cleanup_old_executable(&current_exe);
    assert!(!backup.exists());

    // 2. Portable ZIP self-update (wrapper directory + executable + sibling asset).
    let portable_zip_bytes = make_zip(&[
        (
            "PoE2-Exalt-Overlay/PoE2-Exalt-Overlay.exe",
            b"binary-v3",
            Some(0o100755),
        ),
        ("PoE2-Exalt-Overlay/README.txt", b"v3 notes", Some(0o100644)),
    ]);
    let zip_path = updates_dir.join("PoE2-Exalt-Overlay-Portable.zip");
    fs::write(&zip_path, &portable_zip_bytes).unwrap();

    let updater = AppUpdater::new(Some(updates_dir.clone()), None, InstallMode::Portable).unwrap();
    let info = poe2_updater::UpdateInfo {
        current_version: "2.0.0".to_string(),
        latest_version: "2.1.0".to_string(),
        tag_name: "v2.1.0".to_string(),
        title: "v2.1.0".to_string(),
        release_notes: "notes".to_string(),
        published_at: "2026-12-23".to_string(),
        release_url: "https://example.com".to_string(),
        asset_name: "PoE2-Exalt-Overlay-Portable.zip".to_string(),
        download_url: "https://example.com/p.zip".to_string(),
        asset_size: portable_zip_bytes.len() as u64,
        asset_kind: AssetKind::PortableZip,
        sha256: sha256_hex(&portable_zip_bytes),
        is_update_available: true,
        install_mode: InstallMode::Portable,
    };

    let swap_res = updater
        .apply_portable_update(&zip_path, &info, &current_exe, "2.0.0")
        .unwrap();
    assert_eq!(swap_res.updated_from, "2.0.0");
    assert_eq!(fs::read(&current_exe).unwrap(), b"binary-v3");
    assert_eq!(fs::read(&swap_res.backup_path).unwrap(), b"binary-v2");
    assert_eq!(fs::read(app_dir.join("README.txt")).unwrap(), b"v3 notes");

    // 3. Portable ZIP containing symlink rejected without overwriting current executable.
    let bad_zip = make_zip(&[
        ("PoE2-Exalt-Overlay.exe", b"evil", Some(0o100755)),
        ("evil_link", b"/etc/passwd", Some(0o120777)),
    ]);
    let bad_zip_path = updates_dir.join("bad.zip");
    fs::write(&bad_zip_path, &bad_zip).unwrap();
    let mut bad_info = info.clone();
    bad_info.sha256 = sha256_hex(&bad_zip);
    let err = updater
        .apply_portable_update(&bad_zip_path, &bad_info, &current_exe, "2.1.0")
        .unwrap_err();
    assert!(matches!(err, UpdaterError::SymlinkRejected(_)));
    assert_eq!(fs::read(&current_exe).unwrap(), b"binary-v3");

    // 4. Legacy script artifacts cleaned up properly by cleanup_old_downloads.
    fs::write(updates_dir.join("old.ps1"), b"legacy").unwrap();
    fs::write(updates_dir.join("old.cmd"), b"legacy").unwrap();
    updater.cleanup_old_downloads("PoE2-Exalt-Overlay-Portable.zip");
    assert!(!updates_dir.join("old.ps1").exists());
    assert!(!updates_dir.join("old.cmd").exists());
    assert!(zip_path.exists());
}

#[test]
fn build_installer_command_verifies_sha256_and_rejects_tampering() {
    let tmp = tempfile::tempdir().unwrap();
    let installer = tmp.path().join("PoE2-Exalt-Overlay-Setup.exe");
    let bytes = b"nsis-installer-payload";
    fs::write(&installer, bytes).unwrap();
    let good_sha = sha256_hex(bytes);

    let info = poe2_updater::UpdateInfo {
        current_version: "2.3.0".to_string(),
        latest_version: "2.4.0".to_string(),
        tag_name: "v2.4.0".to_string(),
        title: "v2.4.0".to_string(),
        release_notes: "notes".to_string(),
        published_at: "2026-12-23".to_string(),
        release_url: "https://example.com".to_string(),
        asset_name: "PoE2-Exalt-Overlay-Setup.exe".to_string(),
        download_url: "https://example.com/setup.exe".to_string(),
        asset_size: bytes.len() as u64,
        asset_kind: AssetKind::Setup,
        sha256: good_sha,
        is_update_available: true,
        install_mode: InstallMode::Installed,
    };

    let cmd = build_installer_command(&installer, &info, "2.3.0").unwrap();
    assert_eq!(cmd.get_program(), installer.as_os_str());
    let args: Vec<_> = cmd.get_args().collect();
    assert_eq!(args, vec!["/S", "/UPDATE", "/RELAUNCH=1", "/PREVVER=2.3.0"]);

    let mut bad_sha = info.clone();
    bad_sha.sha256 = "f".repeat(64);
    assert!(matches!(
        build_installer_command(&installer, &bad_sha, "2.3.0").unwrap_err(),
        UpdaterError::ChecksumMismatch { .. }
    ));

    let mut missing_sha = info.clone();
    missing_sha.sha256.clear();
    assert!(matches!(
        build_installer_command(&installer, &missing_sha, "2.3.0").unwrap_err(),
        UpdaterError::MissingChecksum(_)
    ));

    assert!(matches!(
        build_installer_command(&installer, &info, "2.3.0\n/EVIL").unwrap_err(),
        UpdaterError::InvalidArgument(_)
    ));
}
