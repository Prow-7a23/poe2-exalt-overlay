"""Pure-Python Path of Exile 2 news, patch notes & server maintenance feed client.

Zero Qt imports so unit tests and background threads can import safely.
Multi-source fallback chain:
  1. Steam Official PoE 2 Announcements JSON (appid=2694490, official GGG feed only)
  2. GGG Tracker RSS (strictly filtered to PoE 2 posts, patches, hotfixes & restarts)
  3. PoE2DB News HTML fallback (used only when primary sources yield < 3 items)
"""

from __future__ import annotations

import email.utils
import html
import json
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from . import __version__
from .config import get_cache_dir

NewsCategory = Literal["maintenance", "hotfix", "patch", "announcement", "dev_post"]
NewsSeverity = Literal["urgent", "warning", "info"]
NoticeSource = Literal["client_log", "ggg_tracker", "steam", "poe2db", "api_503"]

_STEAM_NEWS_URL = (
    "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
    "?appid=2694490&count=12&maxlength=240&feeds=steam_community_announcements"
)
_GGG_TRACKER_RSS_URL = "https://www.gggtracker.com/rss"
_POE2DB_NEWS_URL_EN = "https://poe2db.tw/us/news"
_POE2DB_NEWS_URL_ZH = "https://poe2db.tw/cn/news"
_POE2DB_NEWS_URL_TW = "https://poe2db.tw/tw/news"


def _news_lang_bucket(lang: str | None) -> str:
    low = (lang or "").strip().lower().replace("_", "-")
    if low in ("zh-tw", "zh-hant", "zh-hk", "zh-mo", "tw") or low.startswith(("zh-tw", "zh-hant", "zh-hk", "zh-mo")):
        return "tw"
    if low.startswith("zh") or low.startswith("cn"):
        return "zh"
    return "en"

_MAX_FEED_ITEMS = 15
_URGENT_TTL_SECONDS = 6 * 3600
_API_503_TTL_SECONDS = 15 * 60

_URGENT_KEYWORDS: tuple[str, ...] = (
    "realm restart",
    "server restart",
    "restarting in",
    "servers are restarting",
    "server maintenance",
    "realm maintenance",
    "scheduled maintenance",
    "emergency maintenance",
    "under maintenance",
    "servers are down",
    "realm is down",
    "server outage",
    "deploying patch",
    "deploying hotfix",
    "downtime",
    "bakım",
    "sunucu yeniden başlat",
    "维护",
    "停服",
    "重启",
)

# Note: intentionally do NOT match "fixed" because "hotfix" contains it.
_RESOLVED_KEYWORDS: tuple[str, ...] = (
    "back online",
    "back up",
    "maintenance complete",
    "maintenance has concluded",
    "resolved",
    "completed",
    "tamamlandı",
    "tekrar açık",
    "恢复",
    "已完成",
)

_HOTFIX_KEYWORDS: tuple[str, ...] = (
    "hotfix",
    "live update",
    "restartless",
    "server-side fix",
    "acil yama",
    "热修复",
)

_PATCH_KEYWORDS: tuple[str, ...] = (
    "patch notes",
    "patch 0.",
    "patch 1.",
    "update 0.",
    "update 1.",
    "content update",
    "yama notları",
    "补丁",
    "更新日志",
)

_POE1_MARKERS: tuple[str, ...] = (
    "poe 1",
    "poe1",
    "path of exile 1",
    "covens of umbra",
)

_POE2_MARKERS: tuple[str, ...] = (
    "path of exile 2",
    "poe 2",
    "poe2",
)

_POE1_VERSION_RE = re.compile(r"\b3\.\d{2}\b")
_POE2_VERSION_RE = re.compile(r"\b(?:0\.\d+|1\.\d+(?:\.\d+)?[a-z]?)\s*(?:patch|hotfix|restart|update)\b", re.I)
_IMPORTANT_DEV_KEYWORDS: tuple[str, ...] = (
    "patch",
    "hotfix",
    "maintenance",
    "restart",
    "announcement",
    "server",
    "realm",
    "downtime",
    "outage",
    "live update",
    "yama",
    "bakım",
    "维护",
    "重启",
    "补丁",
)

_BBCODE_RE = re.compile(r"\[/?[a-zA-Z0-9_\*]+(?:=[^\]]*)?\]")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_NORM_TITLE_RE = re.compile(r"[^a-z0-9\u00c0-\u024f\u4e00-\u9fff]+", re.I)
_POE2DB_ANCHOR_RE = re.compile(
    r"<a[^>]*class=['\"][^'\"]*list-group-item[^'\"]*['\"][^>]*href=['\"]([^'\"]+)['\"][^>]*>(.*?)</a>",
    re.I | re.S,
)
_POE2DB_DATE_PREFIX_RE = re.compile(r"^\d{1,2}/\d{1,2}\s+")


@dataclass(frozen=True)
class NewsItem:
    id: str
    title: str
    url: str
    source: str
    category: NewsCategory
    severity: NewsSeverity
    published_at: float
    summary: str = ""
    author: str = ""
    is_urgent: bool = False


@dataclass(frozen=True)
class ServerNotice:
    id: str
    message: str
    severity: NewsSeverity
    source: NoticeSource
    url: str = ""
    detected_at: float = 0.0
    expires_at: float = 0.0
    countdown_minutes: int | None = None


@dataclass(frozen=True)
class NewsFeedSnapshot:
    items: list[NewsItem] = field(default_factory=list)
    active_notice: ServerNotice | None = None
    fetched_at: float = 0.0
    sources_ok: tuple[str, ...] = ()
    from_cache: bool = False
    error: str = ""


def _safe_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    try:
        parsed = urlparse(url)
    except Exception:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return url


def _clean_text(raw: str, *, max_len: int = 220) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = _HTML_TAG_RE.sub(" ", txt)
    txt = _BBCODE_RE.sub(" ", txt)
    txt = html.unescape(txt)
    txt = _WS_RE.sub(" ", txt).strip()
    if max_len > 0 and len(txt) > max_len:
        txt = txt[: max_len - 1].rstrip() + "…"
    return txt


def _norm_title(title: str) -> str:
    return _NORM_TITLE_RE.sub(" ", (title or "").lower()).strip()


def _parse_rss_pubdate(raw: str) -> float:
    txt = (raw or "").strip()
    if not txt:
        return 0.0
    try:
        dt = email.utils.parsedate_to_datetime(txt)
        return float(dt.timestamp())
    except Exception:
        return 0.0


def classify_news_item(
    title: str,
    summary: str = "",
    published_at: float = 0.0,
    now: float | None = None,
    *,
    default_category: NewsCategory = "announcement",
) -> tuple[NewsCategory, NewsSeverity, bool]:
    """Classify a headline/snippet into (category, severity, is_urgent)."""
    ts_now = time.time() if now is None else float(now)
    haystack = f"{title} {summary}".lower()

    if any(kw in haystack for kw in _URGENT_KEYWORDS):
        is_resolved = any(rk in haystack for rk in _RESOLVED_KEYWORDS)
        is_stale = published_at > 0.0 and (ts_now - published_at) > _URGENT_TTL_SECONDS
        if is_resolved or is_stale:
            return "maintenance", "warning", False
        return "maintenance", "urgent", True

    if any(kw in haystack for kw in _HOTFIX_KEYWORDS):
        return "hotfix", "warning", False

    if any(kw in haystack for kw in _PATCH_KEYWORDS):
        return "patch", "info", False

    return default_category, "info", False


def detect_api_maintenance_notice(
    error_text: str,
    http_status: int = 0,
    now: float | None = None,
) -> ServerNotice | None:
    """Detect HTTP 503 / maintenance wording from Trade or Economy API failures."""
    ts = time.time() if now is None else float(now)
    low = (error_text or "").lower()
    if (
        int(http_status or 0) == 503
        or "503" in low
        or "service unavailable" in low
        or "down for maintenance" in low
        or "under maintenance" in low
    ):
        return ServerNotice(
            id="api_503_maintenance",
            message="",  # UI substitutes localized t("news.maint.api_503")
            severity="urgent",
            source="api_503",
            url="https://pathofexile2.com",
            detected_at=ts,
            expires_at=ts + _API_503_TTL_SECONDS,
        )
    return None


def _is_poe2_ggg_post(title: str, summary: str, link: str) -> bool:
    link_low = (link or "").lower()
    text_low = f"{title} {summary}".lower()

    # Reject obvious PoE 1 posts even if they mention general terms
    if any(m in text_low for m in _POE1_MARKERS) or _POE1_VERSION_RE.search(text_low):
        if "pathofexile2.com" not in link_low:
            return False

    if "pathofexile2.com" in link_low:
        # Still skip trivial reply spam unless announcement/patch/hotfix/maintenance
        clean_title = title.split(" - ", 1)[-1] if " - " in title else title
        is_reply = clean_title.lower().startswith("re:")
        if is_reply and not any(kw in text_low for kw in _IMPORTANT_DEV_KEYWORDS):
            return False
        return True

    if "pathofexile.com/forum/" in link_low:
        mentions_poe2 = any(m in text_low for m in _POE2_MARKERS) or bool(
            _POE2_VERSION_RE.search(text_low)
        )
        if not mentions_poe2:
            return False
        return any(kw in text_low for kw in _IMPORTANT_DEV_KEYWORDS)

    return False


class NewsClient:
    """Thread-safe multi-source PoE 2 news & maintenance feed fetcher with atomic disk cache."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = 300,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.cache_dir = (Path(cache_dir) if cache_dir is not None else get_cache_dir()) / "news"
        self.cache_ttl_seconds = max(30, int(cache_ttl_seconds))
        self._lock = threading.RLock()
        self._mem_cache: dict[str, NewsFeedSnapshot] = {}
        self._source_blocked_until: dict[str, float] = {}
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(
            timeout=httpx.Timeout(connect=4.0, read=6.0, write=4.0, pool=4.0),
            headers={
                "User-Agent": f"PoE2-Exalt-Overlay/{__version__} (desktop-news-ticker)",
                "Accept": "application/json, application/rss+xml, application/xml, text/html, */*",
            },
            follow_redirects=True,
        )

    def close(self) -> None:
        if self._owns_client:
            try:
                self.http.close()
            except Exception:
                pass

    def _cache_path(self, lang: str) -> Path:
        safe_lang = _news_lang_bucket(lang)
        return self.cache_dir / f"news_feed_{safe_lang}.json"

    def _is_source_blocked(self, source: str, now: float) -> bool:
        with self._lock:
            return now < self._source_blocked_until.get(source, 0.0)

    def _mark_source_backoff(self, source: str, seconds: float, now: float) -> None:
        with self._lock:
            self._source_blocked_until[source] = max(
                self._source_blocked_until.get(source, 0.0),
                now + max(10.0, seconds),
            )

    def _handle_http_backoff(self, source: str, resp: httpx.Response, now: float) -> None:
        code = resp.status_code
        if code == 429:
            retry_hdr = resp.headers.get("Retry-After", "").strip()
            try:
                delay = min(300.0, max(30.0, float(retry_hdr)))
            except ValueError:
                delay = 120.0
            self._mark_source_backoff(source, delay, now)
        elif code in (403, 500, 502, 503, 504):
            self._mark_source_backoff(source, 300.0, now)

    def _fetch_steam_announcements(self, now: float) -> list[NewsItem]:
        if self._is_source_blocked("steam", now):
            return []
        try:
            resp = self.http.get(_STEAM_NEWS_URL)
        except Exception:
            self._mark_source_backoff("steam", 120.0, now)
            return []
        if resp.status_code != 200:
            self._handle_http_backoff("steam", resp, now)
            return []
        try:
            data = resp.json()
        except Exception:
            self._mark_source_backoff("steam", 120.0, now)
            return []

        raw_items = ((data.get("appnews") or {}).get("newsitems") or []) if isinstance(data, dict) else []
        items: list[NewsItem] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            gid = str(entry.get("gid") or "").strip()
            title = _clean_text(str(entry.get("title") or ""), max_len=140)
            url = _safe_http_url(str(entry.get("url") or ""))
            if not title or not url:
                continue
            summary = _clean_text(str(entry.get("contents") or ""), max_len=220)
            try:
                pub = float(entry.get("date") or 0.0)
            except (TypeError, ValueError):
                pub = 0.0
            author = _clean_text(str(entry.get("author") or ""), max_len=40)
            cat, sev, urgent = classify_news_item(
                title,
                summary,
                pub,
                now=now,
                default_category="announcement",
            )
            items.append(
                NewsItem(
                    id=f"steam:{gid or _norm_title(title)}",
                    title=title,
                    url=url,
                    source="steam",
                    category=cat,
                    severity=sev,
                    published_at=pub,
                    summary=summary,
                    author=author,
                    is_urgent=urgent,
                )
            )
        return items

    def _fetch_ggg_tracker(self, now: float) -> list[NewsItem]:
        if self._is_source_blocked("ggg_tracker", now):
            return []
        try:
            resp = self.http.get(_GGG_TRACKER_RSS_URL)
        except Exception:
            self._mark_source_backoff("ggg_tracker", 120.0, now)
            return []
        if resp.status_code != 200:
            self._handle_http_backoff("ggg_tracker", resp, now)
            return []

        raw_bytes = resp.content or b""
        # Defense-in-depth against XML entity expansion payloads
        if b"<!ENTITY" in raw_bytes.upper():
            return []
        try:
            root = ET.fromstring(raw_bytes)
        except ET.ParseError:
            self._mark_source_backoff("ggg_tracker", 120.0, now)
            return []

        items: list[NewsItem] = []
        for elem in root.findall(".//item"):
            raw_title = (elem.findtext("title") or "").strip()
            link = _safe_http_url(elem.findtext("link") or "")
            raw_desc = elem.findtext("description") or ""
            guid = (elem.findtext("guid") or link or raw_title).strip()
            pub = _parse_rss_pubdate(elem.findtext("pubDate") or "")

            title = _clean_text(raw_title, max_len=140)
            summary = _clean_text(raw_desc, max_len=220)
            if not title or not link:
                continue
            if not _is_poe2_ggg_post(title, summary, link):
                continue

            author = ""
            display_title = title
            if " - " in title:
                maybe_author, rest = title.split(" - ", 1)
                if "ggg" in maybe_author.lower() and rest.strip():
                    author = maybe_author.strip()
                    display_title = rest.strip()

            cat, sev, urgent = classify_news_item(
                display_title,
                summary,
                pub,
                now=now,
                default_category="dev_post",
            )
            items.append(
                NewsItem(
                    id=f"ggg:{guid}",
                    title=display_title,
                    url=link,
                    source="ggg_tracker",
                    category=cat,
                    severity=sev,
                    published_at=pub,
                    summary=summary,
                    author=author,
                    is_urgent=urgent,
                )
            )
            if len(items) >= 10:
                break
        return items

    def _fetch_poe2db_fallback(self, *, lang: str, now: float) -> list[NewsItem]:
        if self._is_source_blocked("poe2db", now):
            return []
        bucket = _news_lang_bucket(lang)
        url = (
            _POE2DB_NEWS_URL_TW
            if bucket == "tw"
            else (_POE2DB_NEWS_URL_ZH if bucket == "zh" else _POE2DB_NEWS_URL_EN)
        )
        try:
            resp = self.http.get(url)
        except Exception:
            self._mark_source_backoff("poe2db", 120.0, now)
            return []
        if resp.status_code != 200:
            self._handle_http_backoff("poe2db", resp, now)
            return []

        body = resp.text or ""
        items: list[NewsItem] = []
        seen_urls: set[str] = set()
        for href, inner in _POE2DB_ANCHOR_RE.findall(body):
            clean_url = _safe_http_url(href)
            if not clean_url or clean_url in seen_urls:
                continue
            low_url = clean_url.lower()
            # Keep only official PoE 2 / GGG / Steam / Tencent PoE2 links
            if not any(
                dom in low_url
                for dom in ("pathofexile2.com", "pathofexile.com/forum/", "poe2.qq.com", "steampowered.com")
            ):
                continue
            raw_title = _clean_text(inner, max_len=140)
            title = _POE2DB_DATE_PREFIX_RE.sub("", raw_title).strip()
            if len(title) < 6:
                continue
            seen_urls.add(clean_url)
            cat, sev, urgent = classify_news_item(
                title,
                "",
                0.0,
                now=now,
                default_category="announcement",
            )
            items.append(
                NewsItem(
                    id=f"poe2db:{clean_url}",
                    title=title,
                    url=clean_url,
                    source="poe2db",
                    category=cat,
                    severity=sev,
                    published_at=0.0,
                    is_urgent=urgent,
                )
            )
            if len(items) >= 8:
                break
        return items

    def _merge_items(self, raw_items: list[NewsItem], now: float) -> tuple[list[NewsItem], ServerNotice | None]:
        by_key: dict[str, NewsItem] = {}
        for item in raw_items:
            key = _norm_title(item.title)
            if not key:
                continue
            existing = by_key.get(key)
            if existing is None:
                by_key[key] = item
                continue
            # Prefer urgent/hotfix GGG Tracker posts; otherwise prefer Steam official announcement
            new_score = (
                1 if item.is_urgent else 0,
                1 if item.category == "hotfix" else 0,
                1 if item.source == "steam" else 0,
                item.published_at,
            )
            old_score = (
                1 if existing.is_urgent else 0,
                1 if existing.category == "hotfix" else 0,
                1 if existing.source == "steam" else 0,
                existing.published_at,
            )
            if new_score > old_score:
                by_key[key] = item

        merged = sorted(
            by_key.values(),
            key=lambda it: (1 if it.is_urgent else 0, it.published_at, 1 if it.category == "hotfix" else 0),
            reverse=True,
        )[:_MAX_FEED_ITEMS]

        active_notice: ServerNotice | None = None
        urgent_items = [it for it in merged if it.is_urgent]
        if urgent_items:
            top = urgent_items[0]
            base_ts = top.published_at if top.published_at > 0 else now
            active_notice = ServerNotice(
                id=top.id,
                message=top.title,
                severity="urgent",
                source=top.source if top.source in ("ggg_tracker", "steam", "poe2db") else "ggg_tracker",
                url=top.url,
                detected_at=base_ts,
                expires_at=base_ts + _URGENT_TTL_SECONDS,
            )
        return merged, active_notice

    def _save_disk_cache(self, lang: str, snap: NewsFeedSnapshot) -> None:
        path = self._cache_path(lang)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "fetched_at": snap.fetched_at,
                "sources_ok": list(snap.sources_ok),
                "items": [asdict(it) for it in snap.items],
                "active_notice": asdict(snap.active_notice) if snap.active_notice is not None else None,
            }
            encoded = json.dumps(payload, ensure_ascii=False, indent=2)
            fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(encoded)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_name, path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        except Exception:
            pass

    def _load_disk_cache(self, lang: str, now: float) -> NewsFeedSnapshot | None:
        path = self._cache_path(lang)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(raw, dict):
            return None
        items: list[NewsItem] = []
        for entry in raw.get("items") or []:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            url = _safe_http_url(str(entry.get("url") or ""))
            if not title or not url:
                continue
            pub = float(entry.get("published_at") or 0.0)
            cat, sev, urgent = classify_news_item(
                title,
                str(entry.get("summary") or ""),
                pub,
                now=now,
                default_category=str(entry.get("category") or "announcement"),  # type: ignore[arg-type]
            )
            items.append(
                NewsItem(
                    id=str(entry.get("id") or url),
                    title=title,
                    url=url,
                    source=str(entry.get("source") or "steam"),
                    category=cat,
                    severity=sev,
                    published_at=pub,
                    summary=str(entry.get("summary") or ""),
                    author=str(entry.get("author") or ""),
                    is_urgent=urgent,
                )
            )
        notice_raw = raw.get("active_notice")
        notice: ServerNotice | None = None
        if isinstance(notice_raw, dict):
            exp = float(notice_raw.get("expires_at") or 0.0)
            if exp <= 0.0 or now < exp:
                notice = ServerNotice(
                    id=str(notice_raw.get("id") or ""),
                    message=str(notice_raw.get("message") or ""),
                    severity="urgent" if notice_raw.get("severity") == "urgent" else "warning",
                    source=str(notice_raw.get("source") or "ggg_tracker"),  # type: ignore[arg-type]
                    url=_safe_http_url(str(notice_raw.get("url") or "")),
                    detected_at=float(notice_raw.get("detected_at") or 0.0),
                    expires_at=exp,
                    countdown_minutes=notice_raw.get("countdown_minutes"),
                )
        return NewsFeedSnapshot(
            items=items,
            active_notice=notice,
            fetched_at=float(raw.get("fetched_at") or 0.0),
            sources_ok=tuple(str(s) for s in (raw.get("sources_ok") or ())),
            from_cache=True,
        )

    def fetch_feed(self, *, lang: str = "tr", force: bool = False) -> NewsFeedSnapshot:
        """Fetch latest PoE 2 news & maintenance notices across sources with caching."""
        now = time.time()
        cache_key = _news_lang_bucket(lang)

        if not force:
            with self._lock:
                mem = self._mem_cache.get(cache_key)
                if mem is not None and (now - mem.fetched_at) < self.cache_ttl_seconds:
                    return mem
            disk = self._load_disk_cache(cache_key, now)
            if disk is not None and disk.items and (now - disk.fetched_at) < self.cache_ttl_seconds:
                with self._lock:
                    self._mem_cache[cache_key] = disk
                return disk

        sources_ok: list[str] = []
        collected: list[NewsItem] = []

        steam_items = self._fetch_steam_announcements(now)
        if steam_items:
            sources_ok.append("steam")
            collected.extend(steam_items)

        ggg_items = self._fetch_ggg_tracker(now)
        if ggg_items:
            sources_ok.append("ggg_tracker")
            collected.extend(ggg_items)

        if len(collected) < 3:
            db_items = self._fetch_poe2db_fallback(lang=cache_key, now=now)
            if db_items:
                sources_ok.append("poe2db")
                collected.extend(db_items)

        if collected:
            merged, active_notice = self._merge_items(collected, now)
            snap = NewsFeedSnapshot(
                items=merged,
                active_notice=active_notice,
                fetched_at=now,
                sources_ok=tuple(sources_ok),
                from_cache=False,
            )
            with self._lock:
                self._mem_cache[cache_key] = snap
            self._save_disk_cache(cache_key, snap)
            return snap

        # All sources failed / backed off -> return stale disk cache if available
        stale = self._load_disk_cache(cache_key, now)
        if stale is not None:
            return NewsFeedSnapshot(
                items=stale.items,
                active_notice=stale.active_notice,
                fetched_at=stale.fetched_at,
                sources_ok=stale.sources_ok,
                from_cache=True,
                error="All news sources temporarily unavailable; showing cached feed.",
            )

        return NewsFeedSnapshot(
            items=[],
            active_notice=None,
            fetched_at=now,
            sources_ok=(),
            from_cache=False,
            error="All news sources temporarily unavailable.",
        )
