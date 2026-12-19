"""Otomatik güncelleyici, SHA-256 doğrulama ve sürüm notları testleri."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest

from poe2_exalt_overlay import __version__
from poe2_exalt_overlay.changelog import (
    get_entry_for_version,
    markdown_to_simple_html,
    render_all_changelog_html,
    render_markdown_release_notes,
)
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.updater import (
    AppUpdater,
    build_installer_command,
    is_newer_version,
    parse_sha256sums,
    parse_version,
    select_best_asset,
)


def test_version_parsing_and_comparison() -> None:
    assert parse_version("v1.9.0") == (1, 9, 0)
    assert parse_version("1.8.1") == (1, 8, 1)
    assert is_newer_version("v1.9.0", "1.8.1") is True
    assert is_newer_version("1.10.0", "1.9.9") is True
    assert is_newer_version("1.9.0", "1.9.0") is False
    assert is_newer_version("1.8.0", "1.9.0") is False


def test_asset_selection_priority_and_sha256_parsing() -> None:
    assets = [
        {"name": "PoE2-Exalt-Overlay.exe", "browser_download_url": "https://example.com/old.exe"},
        {"name": "PoE2-Exalt-Overlay-Portable-Windows.zip", "browser_download_url": "https://example.com/p.zip"},
        {"name": "PoE2-Exalt-Overlay-Setup.exe", "browser_download_url": "https://example.com/setup.exe"},
    ]
    picked, kind = select_best_asset(assets)
    assert picked is not None and picked["name"] == "PoE2-Exalt-Overlay-Setup.exe"
    assert kind == "setup"

    picked_zip, kind_zip = select_best_asset(assets[:2])
    assert picked_zip is not None and picked_zip["name"] == "PoE2-Exalt-Overlay-Portable-Windows.zip"
    assert kind_zip == "portable_zip"

    sample_hash = "a" * 64
    sums = parse_sha256sums(f"{sample_hash}  PoE2-Exalt-Overlay-Setup.exe\n# comment\n")
    assert sums["PoE2-Exalt-Overlay-Setup.exe"] == sample_hash
    assert sums["poe2-exalt-overlay-setup.exe"] == sample_hash


def test_updater_check_download_verify_and_corrupt_rejection(tmp_path: Path) -> None:
    payload_bytes = b"fake-inno-setup-binary-payload-v2"
    good_sha = hashlib.sha256(payload_bytes).hexdigest()

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/releases/latest"):
            return httpx.Response(
                200,
                json={
                    "tag_name": "v2.0.0",
                    "name": "PoE2 Exalt Overlay v2.0.0",
                    "body": "## Yenilikler\n- Yeni **hızlı** güncelleme",
                    "published_at": "2026-12-20T12:00:00Z",
                    "html_url": "https://github.com/akinba/poe2-exalt-overlay/releases/tag/v2.0.0",
                    "assets": [
                        {
                            "name": "PoE2-Exalt-Overlay-Setup.exe",
                            "browser_download_url": "https://example.com/dl/PoE2-Exalt-Overlay-Setup.exe",
                            "size": len(payload_bytes),
                        },
                        {
                            "name": "SHA256SUMS.txt",
                            "browser_download_url": "https://example.com/dl/SHA256SUMS.txt",
                            "size": 100,
                        },
                    ],
                },
            )
        if url.endswith("/SHA256SUMS.txt"):
            return httpx.Response(200, text=f"{good_sha}  PoE2-Exalt-Overlay-Setup.exe\n")
        if url.endswith("/PoE2-Exalt-Overlay-Setup.exe"):
            return httpx.Response(200, content=payload_bytes, headers={"content-length": str(len(payload_bytes))})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    updater = AppUpdater(http_client=client, updates_dir=tmp_path / "updates")
    try:
        res = updater.check_for_updates(current_version="1.9.0")
        assert res.status == "update_available"
        assert res.info is not None
        assert res.info.latest_version == "2.0.0"
        assert res.info.asset_kind == "setup"
        assert res.info.expected_sha256 == good_sha

        skipped = updater.check_for_updates(current_version="1.9.0", skipped_version="2.0.0")
        assert skipped.status == "skipped"

        manual_ignore = updater.check_for_updates(
            current_version="1.9.0", ignore_skipped=True, skipped_version="2.0.0"
        )
        assert manual_ignore.status == "update_available"

        progress_events: list[tuple[int, int]] = []
        dl_path = updater.download_update(res.info, progress_cb=lambda d, t: progress_events.append((d, t)))
        assert dl_path.exists()
        assert dl_path.read_bytes() == payload_bytes
        assert progress_events and progress_events[-1][0] == len(payload_bytes)

        cmd = build_installer_command(dl_path, "1.9.0")
        assert "/SILENT" in cmd
        assert "/CLOSEAPPLICATIONS" in cmd
        assert "/RELAUNCH=1" in cmd
        assert "/PREVVER=1.9.0" in cmd

        # Bozuk SHA-256 reddedilmeli ve dosya silinmeli
        bad_info = type(res.info)(**{**res.info.__dict__, "expected_sha256": "0" * 64})
        with pytest.raises(ValueError, match="SHA-256"):
            updater.download_update(bad_info)
        assert not (tmp_path / "updates" / "PoE2-Exalt-Overlay-Setup.exe.part").exists()
    finally:
        updater.close()
        client.close()


def test_changelog_entries_and_markdown_rendering() -> None:
    entry = get_entry_for_version(__version__)
    assert entry is not None
    assert entry.version == __version__
    for lang in ("tr", "en", "zh"):
        rendered = render_all_changelog_html(lang=lang, highlight_version=__version__)
        assert f"v{__version__}" in rendered
        assert len(rendered) > 300

    notes = render_markdown_release_notes(__version__)
    assert "PoE2-Exalt-Overlay-Setup.exe" in notes
    assert "SHA256SUMS.txt" in notes
    html_out = markdown_to_simple_html(notes)
    assert "<ul" in html_out
    assert "PoE2-Exalt-Overlay-Setup.exe" in html_out


def test_config_update_fields_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "cfg.json"
    cfg = AppConfig(
        auto_check_updates=False,
        show_whats_new=False,
        last_seen_version="1.9.0",
        skipped_version="2.0.1",
    )
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.auto_check_updates is False
    assert loaded.show_whats_new is False
    assert loaded.last_seen_version == "1.9.0"
    assert loaded.skipped_version == "2.0.1"


def test_version_prerelease_comparison() -> None:
    assert parse_version("1.13.0-beta.1") == (1, 13, 0)
    assert is_newer_version("1.13.0-beta.1", "1.13.0") is False
    assert is_newer_version("1.13.0", "1.13.0-beta.1") is True
    assert is_newer_version("1.13.0-beta.2", "1.13.0-beta.1") is True
    assert is_newer_version("1.13.0-beta.10", "1.13.0-beta.2") is True
    assert is_newer_version("1.13.0-rc.1", "1.13.0-beta.9") is True
    assert is_newer_version("1.13.1-alpha.1", "1.13.0") is True
    assert is_newer_version("1.13.0+build.5", "1.13.0") is False


def test_updater_bad_json_and_non_numeric_asset_size(tmp_path: Path) -> None:
    for payload in ([1, 2, 3], None, "not-a-dict"):
        client = httpx.Client(
            transport=httpx.MockTransport(lambda _req, p=payload: httpx.Response(200, json=p))
        )
        updater = AppUpdater(http_client=client, updates_dir=tmp_path / "updates")
        try:
            res = updater.check_for_updates(current_version="1.9.0")
            assert res.status == "error"
            assert res.info is None
        finally:
            updater.close()
            client.close()

    def _bad_asset_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/releases/latest"):
            return httpx.Response(
                200,
                json={
                    "tag_name": "v2.0.0",
                    "assets": [
                        "garbage",
                        {
                            "name": "PoE2-Exalt-Overlay-Setup.exe",
                            "browser_download_url": "https://example.com/setup.exe",
                            "size": "not-a-number",
                        },
                    ],
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_bad_asset_handler))
    updater = AppUpdater(http_client=client, updates_dir=tmp_path / "updates")
    try:
        res = updater.check_for_updates(current_version="1.9.0", skipped_version="2.0.0-beta.1")
        assert res.status == "update_available"
        assert res.info is not None
        assert res.info.asset_size == 0
        # Missing expected_sha256 must fail closed on download
        with pytest.raises(ValueError, match="Missing expected SHA-256"):
            updater.download_update(res.info)
        bad_fmt = type(res.info)(**{**res.info.__dict__, "expected_sha256": "xyz"})
        with pytest.raises(ValueError, match="Invalid expected SHA-256"):
            updater.download_update(bad_fmt)
    finally:
        updater.close()
        client.close()
