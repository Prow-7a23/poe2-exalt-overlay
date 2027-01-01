"""포크 전용 업데이터(Prow-7a23/poe2-exalt-overlay) 및 버전 비교 단위 테스트."""

from __future__ import annotations

import httpx

from poe2_exalt_overlay import __fork_version__, __version__
from poe2_exalt_overlay.updater import (
    AppUpdater,
    FORK_GITHUB_REPO,
    FORK_LATEST_RELEASE_API,
    FORK_RELEASES_PAGE_URL,
    GITHUB_REPO,
    LATEST_RELEASE_API,
)


def test_fork_updater_constants_are_distinct() -> None:
    assert FORK_GITHUB_REPO == "Prow-7a23/poe2-exalt-overlay"
    assert FORK_GITHUB_REPO != GITHUB_REPO
    assert FORK_LATEST_RELEASE_API != LATEST_RELEASE_API
    assert __fork_version__.startswith(__version__)


def test_fork_updater_detects_newer_and_up_to_date_releases() -> None:
    payload: dict = {}

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    updater = AppUpdater(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        api_url=FORK_LATEST_RELEASE_API,
        releases_page_url=FORK_RELEASES_PAGE_URL,
    )

    payload = {
        "tag_name": "v1.69.1-ko.2",
        "name": "PoE2 Exalt Overlay v1.69.1-ko.2",
        "body": "Fork update notes",
        "published_at": "2027-01-01T00:00:00Z",
        "assets": [
            {
                "name": "PoE2-Exalt-Overlay-Portable-Windows.zip",
                "browser_download_url": "https://example.com/portable.zip",
                "size": 1234,
                "digest": "sha256:" + ("a" * 64),
            }
        ],
    }
    res_new = updater.check_for_updates(current_version="1.69.1-ko.1", ignore_skipped=True)
    assert res_new.status == "update_available"
    assert res_new.info is not None
    assert res_new.info.latest_version == "1.69.1-ko.2"
    assert res_new.info.release_url == FORK_RELEASES_PAGE_URL
    assert res_new.info.asset_kind == "portable_zip"

    payload = {
        "tag_name": "v1.69.1-ko.1",
        "name": "PoE2 Exalt Overlay v1.69.1-ko.1",
        "body": "Current release",
        "published_at": "2027-01-01T00:00:00Z",
        "assets": [],
    }
    res_same = updater.check_for_updates(current_version="1.69.1-ko.1", ignore_skipped=True)
    assert res_same.status == "up_to_date"
    assert res_same.info is not None
    assert res_same.info.is_update_available is False


def test_fork_default_config_values() -> None:
    from poe2_exalt_overlay.config import AppConfig, DEFAULT_DISPLAY_CURRENCY, DEFAULT_TRADE_HOST

    cfg = AppConfig()
    assert cfg.language == "ko"
    assert cfg.league == "auto"
    assert DEFAULT_TRADE_HOST == "poe2.kakaogames.com"
    assert cfg.trade_host == "poe2.kakaogames.com"
    assert DEFAULT_DISPLAY_CURRENCY == "chaos"
    assert cfg.display_currency == "chaos"
    assert cfg.auto_check_updates is False
    assert cfg.auto_check_fork_updates is True


def test_display_currency_formatting_chaos_and_exalted() -> None:
    from poe2_exalt_overlay.config import set_display_currency, set_display_exalted_per_chaos
    from poe2_exalt_overlay.ui.theme import (
        format_b_o,
        format_exalted,
        format_exalted_full,
        format_exalted_raw,
    )

    set_display_exalted_per_chaos(20.0)
    set_display_currency("chaos")
    assert format_exalted(200.0) == "10.0 C"
    assert format_exalted_full(200.0) == "10.0 Chaos"
    assert format_b_o(200.0) == "~b/o 10 chaos"
    assert format_exalted_raw(200.0) == "200.0 Ex"

    set_display_currency("exalted")
    assert format_exalted(200.0) == "200.0 Ex"
    assert format_exalted_full(200.0) == "200.0 Exalted"
    assert format_b_o(200.0) == "~b/o 200 exalted"


def test_portable_zip_update_script_uses_dotnet_extract_no_window_and_logging(
    tmp_path,
    monkeypatch,
) -> None:
    import subprocess
    import sys
    from poe2_exalt_overlay import updater as upd_mod
    from poe2_exalt_overlay.updater import UpdateInfo

    zip_path = tmp_path / "PoE2-Exalt-Overlay-Portable-Windows.zip"
    zip_path.write_bytes(b"PK\x03\x04dummy")
    fake_exe = tmp_path / "app" / "PoE2-Exalt-Overlay.exe"
    fake_exe.parent.mkdir(parents=True, exist_ok=True)
    fake_exe.write_bytes(b"exe")

    captured: dict = {}

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return None

    monkeypatch.setattr(upd_mod, "is_frozen_windows", lambda: True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    u = AppUpdater(updates_dir=tmp_path / "updates")
    (tmp_path / "updates").mkdir(parents=True, exist_ok=True)
    info = UpdateInfo(
        current_version="1.69.1-ko.1",
        latest_version="1.69.1-ko.2",
        tag_name="v1.69.1-ko.2",
        title="Test",
        notes_markdown="",
        published_at="2027-01-01",
        release_url="",
        asset_name=zip_path.name,
        asset_url="https://example.com/a.zip",
        asset_size=10,
        asset_kind="portable_zip",
        is_update_available=True,
    )
    ok, err = u.launch_update_and_prepare_exit(zip_path, info, current_version="1.69.1-ko.1")
    assert ok is True and err == ""

    ps_script = (tmp_path / "updates" / "apply_zip_update.ps1").read_text(encoding="utf-8-sig")
    assert "$ProgressPreference = 'SilentlyContinue'" in ps_script
    assert "System.IO.Compression.FileSystem" in ps_script
    assert "ExtractToDirectory" in ps_script
    assert "-WorkingDirectory" in ps_script
    assert "apply_zip_update.log" in ps_script
    assert "Expand-Archive" not in ps_script

    assert "-WindowStyle" in captured["cmd"] and "Hidden" in captured["cmd"]
    kw = captured["kwargs"]
    expected_no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    assert kw["creationflags"] & expected_no_win
    assert kw["stdin"] is subprocess.DEVNULL
    assert kw["stdout"] is subprocess.DEVNULL
    assert kw["stderr"] is subprocess.DEVNULL
