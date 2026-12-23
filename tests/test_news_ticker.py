"""Unit and offscreen UI tests for PoE 2 news ticker, maintenance banner, and Client.txt notices."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.client_log import ClientLogTailer
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import get_language, set_language
from poe2_exalt_overlay.news_client import (
    NewsClient,
    NewsFeedSnapshot,
    NewsItem,
    ServerNotice,
    classify_news_item,
    detect_api_maintenance_notice,
)
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget
from poe2_exalt_overlay.ui.news_ticker import NewsTickerBar
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25"
)
PREVIEW_PATH = ARTIFACT_DIR / "news_ticker_maintenance_preview.png"


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_classify_news_and_api_503() -> None:
    now = time.time()
    cat, sev, urg = classify_news_item(
        "PoE2 servers are restarting in 10 minutes",
        "Scheduled maintenance downtime.",
        now - 120,
        now=now,
    )
    assert cat == "maintenance"
    assert sev == "urgent"
    assert urg is True

    # Resolved maintenance should NOT remain urgent
    cat_res, sev_res, urg_res = classify_news_item(
        "Realm restart completed - servers are back online",
        "",
        now - 60,
        now=now,
    )
    assert cat_res == "maintenance"
    assert urg_res is False
    assert sev_res != "urgent"

    # Hotfix containing "fixed" word must still be hotfix, not resolved maintenance
    cat_hf, _sev_hf, urg_hf = classify_news_item(
        "1.0.1b Hotfix - Fixed instance crashes",
        "",
        now - 60,
        now=now,
    )
    assert cat_hf == "hotfix"
    assert urg_hf is False

    # Patch notes classification
    cat_p, _sev_p, _urg_p = classify_news_item("1.0.2 Patch Notes", "", now - 3600, now=now)
    assert cat_p == "patch"

    # API 503 detection
    n503 = detect_api_maintenance_notice("HTTP 503 Service Unavailable", http_status=503, now=now)
    assert n503 is not None and n503.source == "api_503" and n503.severity == "urgent"
    assert detect_api_maintenance_notice("HTTP 429 Too Many Requests", http_status=429, now=now) is None
    assert detect_api_maintenance_notice("Item not found", http_status=404, now=now) is None


def test_news_client_sources_filtering_xxe_and_fallback(tmp_path: Path) -> None:
    now = int(time.time())
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        calls.append(url)
        if "api.steampowered.com" in url:
            return httpx.Response(
                200,
                json={
                    "appnews": {
                        "newsitems": [
                            {
                                "gid": "1001",
                                "title": "1.0.2 Patch Notes",
                                "url": "https://pathofexile2.com/community/post/1001",
                                "author": "Grinding Gear Games",
                                "contents": "[b]Balance[/b] adjustments and bug fixes.",
                                "date": now - 1800,
                            },
                            {
                                "gid": "1002",
                                "title": "PoE2 servers are restarting now",
                                "url": "https://pathofexile2.com/community/post/1002",
                                "author": "Grinding Gear Games",
                                "contents": "Back in approximately 10 minutes.",
                                "date": now - 120,
                            },
                        ]
                    }
                },
            )
        if "gggtracker.com/rss" in url:
            rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Adam_GGG - 1.0.1c Hotfix Notes</title>
    <link>https://pathofexile2.com/community/post/24252</link>
    <description>Server-side fix deployed for PoE 2.</description>
    <guid>ggg-24252</guid>
  </item>
  <item>
    <title>Mark_GGG - PoE 1 3.26 Patch Notes</title>
    <link>https://www.pathofexile.com/forum/view-thread/99999</link>
    <description>Path of Exile 1 Covens of Umbra update.</description>
    <guid>ggg-poe1</guid>
  </item>
</channel></rss>"""
            return httpx.Response(200, text=rss_xml)
        if "poe2db.tw" in url:
            html_txt = (
                '<a class="list-group-item" href="https://pathofexile2.com/community/post/99">'
                '12/23 PoE2DB News Fallback Item</a>'
            )
            return httpx.Response(200, text=html_txt)
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = NewsClient(http_client=http, cache_dir=tmp_path)
    snap = client.fetch_feed(lang="tr", force=True)
    assert "steam" in snap.sources_ok
    assert "ggg_tracker" in snap.sources_ok
    assert "poe2db" not in snap.sources_ok  # >= 3 items already collected
    titles = [it.title for it in snap.items]
    assert any("1.0.2 Patch Notes" in t for t in titles)
    assert any("1.0.1c Hotfix" in t for t in titles)
    assert not any("PoE 1" in t or "3.26" in t for t in titles)
    assert snap.active_notice is not None
    assert "restarting" in snap.active_notice.message.lower()
    assert snap.active_notice.severity == "urgent"

    # RSS XML <!ENTITY payload must be safely rejected without failing Steam/fallback
    def xxe_handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "api.steampowered.com" in url:
            return httpx.Response(503)
        if "gggtracker.com/rss" in url:
            return httpx.Response(
                200,
                content=b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY lol "boom">]><rss>&lol;</rss>',
            )
        if "poe2db.tw" in url:
            return httpx.Response(
                200,
                text='<a class="list-group-item" href="https://pathofexile2.com/community/post/77">'
                '12/23 PoE2DB Fallback Patch</a>',
            )
        return httpx.Response(404)

    client2 = NewsClient(
        http_client=httpx.Client(transport=httpx.MockTransport(xxe_handler)),
        cache_dir=tmp_path / "fb",
    )
    snap2 = client2.fetch_feed(lang="en", force=True)
    assert "ggg_tracker" not in snap2.sources_ok
    assert "poe2db" in snap2.sources_ok
    assert any("PoE2DB Fallback Patch" in it.title for it in snap2.items)
    client.close()
    client2.close()


def test_client_log_server_notice_and_whisper_antispoof(tmp_path: Path) -> None:
    log_file = tmp_path / "Client.txt"
    log_file.write_text("", encoding="utf-8")
    tailer = ClientLogTailer(str(log_file), start_at_end=False)

    lines = [
        "2026/12/23 20:00:01 123456 [INFO Client 100] : The realm is restarting in 10 minutes.\n",
        "2026/12/23 20:00:02 123456 [INFO Client 100] : Sunucu 5 dakika içinde bakım için yeniden başlatılacaktır.\n",
        "2026/12/23 20:00:03 123456 [INFO Client 100] : 服务器将在 15 分钟后重启维护。\n",
        # Player whisper attempting to spoof a server restart -> MUST be whisper, NOT server_notice!
        "2026/12/23 20:00:04 123456 [INFO Client 100] @From Scammer: The realm is restarting in 1 minute!\n",
    ]
    log_file.write_text("".join(lines), encoding="utf-8")
    events = tailer.poll()
    notices = [e for e in events if e.kind == "server_notice"]
    assert len(notices) == 3
    assert notices[0].notice_minutes == 10
    assert notices[1].notice_minutes == 5
    assert notices[2].notice_minutes == 15
    assert any(e.kind == "whisper" for e in events)
    assert not any("Scammer" in (e.notice_text or "") for e in notices)


def test_news_ticker_banner_dashboard_dock_and_preview() -> None:
    app = _get_app()
    prev_lang = get_language()
    set_language("tr")
    try:
        bar = NewsTickerBar()
        bar.setStyleSheet(DARK_QSS)
        bar.resize(1100, 60)

        clicked_urls: list[str] = []
        dismissed_ids: list[str] = []
        bar.open_url_requested.connect(clicked_urls.append)
        bar.notice_dismissed.connect(dismissed_ids.append)

        now = time.time()
        items = [
            NewsItem(
                id="n1",
                title="PoE2 servers are restarting in approximately 10 minutes.",
                url="https://pathofexile2.com/community/post/1",
                source="ggg_tracker",
                category="maintenance",
                severity="urgent",
                published_at=now - 60,
                is_urgent=True,
            ),
            NewsItem(
                id="n2",
                title="1.0.1c Hotfix — Instance crash fix deployed",
                url="https://pathofexile2.com/community/post/2",
                source="ggg_tracker",
                category="hotfix",
                severity="warning",
                published_at=now - 1800,
            ),
            NewsItem(
                id="n3",
                title="1.0.2 Content Update & Patch Notes Preview",
                url="https://pathofexile2.com/community/post/3",
                source="steam",
                category="patch",
                severity="info",
                published_at=now - 7200,
            ),
            NewsItem(
                id="n4",
                title="Endgame Atlas & Trial Balance Discussion",
                url="https://pathofexile2.com/community/post/4",
                source="steam",
                category="announcement",
                severity="info",
                published_at=now - 14400,
            ),
        ]
        notice = ServerNotice(
            id="maint-10m",
            message="PoE2 servers are restarting now — They should be back up in approximately 10 minutes.",
            severity="urgent",
            source="ggg_tracker",
            url="https://pathofexile2.com/community/post/1",
            detected_at=now - 60,
            expires_at=now + 600,
            countdown_minutes=10,
        )
        snap = NewsFeedSnapshot(
            items=items,
            active_notice=notice,
            fetched_at=now,
            sources_ok=("steam", "ggg_tracker"),
        )
        bar.set_news_snapshot(snap)
        bar.set_server_notice(notice)
        bar.show()
        app.processEvents()

        assert bar.maintenance_banner.isHidden() is False
        assert bar.ticker_frame.isHidden() is False
        # Click first segment in marquee
        ev = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(24.0, 11.0),
            QPointF(24.0, 11.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        bar.marquee.mousePressEvent(ev)
        assert clicked_urls == ["https://pathofexile2.com/community/post/1"]

        # Dismiss maintenance banner tracks notice ID
        bar.maintenance_banner.dismiss_btn.click()
        assert bar.maintenance_banner.isHidden() is True
        assert dismissed_ids == ["maint-10m"]
        bar.set_server_notice(notice)
        assert bar.maintenance_banner.isHidden() is True
        bar.stop()
        bar.close()

        # Dashboard integration + preview screenshot
        cfg = AppConfig(language="tr")
        dash = DashboardWindow(cfg)
        dash.setStyleSheet(DARK_QSS)
        dash.resize(1240, 760)
        assert dash.tabs.count() == 11
        # Default minimumSizeHint stays compact
        assert dash.minimumSizeHint().height() <= 660

        dash.set_news_snapshot(snap)
        dash.set_server_notice(notice)
        dash.show()
        app.processEvents()
        assert dash.news_ticker.maintenance_banner.isHidden() is False
        assert dash.news_ticker.ticker_frame.isHidden() is False

        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        pm = dash.grab()
        assert not pm.isNull()
        assert pm.save(str(PREVIEW_PATH), "PNG")
        dash.news_ticker.stop()
        dash.close()

        # Dock maintenance chip test (hidden by default, visible with countdown when active)
        dock = IngameDockWidget()
        dock.setStyleSheet(DARK_QSS)
        assert dock.hud_maint_btn.isHidden() is True
        assert dock.collapsed_maint_btn.isHidden() is True
        dock.set_maintenance_notice(True, "Server restart in 10m", minutes=10, url="https://pathofexile2.com")
        assert dock.hud_maint_btn.isHidden() is False
        assert dock.collapsed_maint_btn.isHidden() is False
        assert "10" in dock.hud_maint_btn.text()
        dock.set_maintenance_notice(False)
        assert dock.hud_maint_btn.isHidden() is True
        dock.close()
    finally:
        set_language(prev_lang)
