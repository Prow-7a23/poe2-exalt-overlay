"""Resmi Path of Exile 2 Trade2 API istemcisi ve hız limiti (Rate Limit) yöneticisi."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from statistics import median
from typing import Any
from urllib.parse import quote

import httpx

from . import __version__
from .config import get_trade_host
from .i18n import format_duration_short, t
from .item_parser import normalize_currency_alias, parse_trade_api_item
from .models import CurrencyRates, TradeActionResult, TradeListing, TradeSearchResult
from .stat_matcher import build_seller_trade_url, build_trade_site_url, localize_trade_query_for_host


class Trade2Error(RuntimeError):
    """Trade2 API yanıtı ayrıştırılamadığında veya geçersiz olduğunda fırlatılır."""


def _safe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_json_dict(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except Exception as exc:
        raise Trade2Error(f"{t('trade.search_err', code=resp.status_code)}: invalid JSON response") from exc
    if not isinstance(data, dict):
        raise Trade2Error(f"{t('trade.search_err', code=resp.status_code)}: unexpected JSON payload")
    return data


def _format_http_error(resp: httpx.Response, fallback_key: str, *, is_shop: bool = False) -> str:
    """HTTP 403/429 ve JSON error.message detaylarını tutarlı biçimde biçimlendirir."""
    if resp.status_code == 403:
        return t("trade.shop_403") if is_shop else t("trade.http_403")
    if resp.status_code == 429:
        return t("trade.http_429")
    detail = ""
    try:
        err_data = resp.json()
        if isinstance(err_data, dict):
            err_obj = err_data.get("error")
            if isinstance(err_obj, dict):
                detail = str(err_obj.get("message") or "").strip()
            elif err_obj:
                detail = str(err_obj).strip()
    except Exception:
        detail = ""
    msg = t(fallback_key, code=resp.status_code)
    if detail:
        base = msg.rstrip(".")
        return f"{base}: {detail}"
    return msg if msg.endswith(".") else f"{msg}."


def localize_trade_api_error(message: str, http_status: int = 0) -> str | None:
    """Bilinen PoE 2 Trade/Whisper API hata mesajlarını aktif dile çevirir.

    Eşleşme bulunamazsa ``None`` döndürür (çağıran ham mesajı gösterebilir).
    """
    low = (message or "").strip().lower()
    if any(k in low for k in (
        "item no longer available",
        "no longer available",
        "resource not found",
        "listing not found",
        "item has been sold",
    )):
        return t("trade.err.item_unavailable")
    if "do not disturb" in low or " dnd" in low or low == "dnd":
        return t("trade.err.seller_dnd")
    if any(k in low for k in ("player is offline", "not online", "is offline")):
        return t("trade.err.seller_offline")
    if "hideout" in low and any(k in low for k in ("unavailable", "cannot", "unable", "full", "not accessible", "locked")):
        return t("trade.err.hideout_unavailable")
    if any(k in low for k in ("own hideout", "own listing", "to yourself")):
        return t("trade.err.own_listing")
    if any(k in low for k in ("must be logged in", "not logged in", "not in game", "cannot be reached", "character not online")):
        return t("trade.err.not_in_game")
    if any(k in low for k in ("no longer listed", "item moved")) or ("price" in low and ("changed" in low or "mismatch" in low)):
        return t("trade.err.price_changed")
    if any(k in low for k in ("query has expired", "invalid query", "invalid token", "token expired", "expired")):
        return t("trade.err.expired_token")
    if http_status == 429 or any(k in low for k in ("rate limit", "too many requests")):
        return t("trade.err.rate_limited")
    if http_status == 401 or "unauthorized" in low:
        return t("trade.err.unauthorized")
    if http_status == 403 or "forbidden" in low:
        return t("trade.err.forbidden")
    if any(k in low for k in ("timed out", "timeout")):
        return t("trade.err.timeout")
    if any(k in low for k in ("connection error", "connecterror", "name or service not known", "failed to establish")):
        return t("trade.err.connection")
    return None


class RateLimitWaitError(RuntimeError):
    """GGG API hız limitine yaklaşıldığında fırlatılır."""

    def __init__(self, wait_seconds: float, message: str = "") -> None:
        self.wait_seconds = max(1.0, float(wait_seconds))
        super().__init__(message or t("trade.rate_wait", sec=int(round(self.wait_seconds))))


class RateLimiter:
    """X-Rate-Limit-Ip ve X-Rate-Limit-Ip-State başlıklarını takip eder."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._rules: dict[str, list[tuple[int, int, int]]] = {}
        self._blocked_until: dict[str, float] = {}

    def check(self, bucket: str) -> None:
        now = time.monotonic()
        with self._lock:
            until = self._blocked_until.get(bucket, 0.0)
        if now < until:
            wait = until - now
            raise RateLimitWaitError(
                wait,
                t("trade.rate_wait_active", sec=f"{wait:.0f}"),
            )

    def update_from_headers(self, bucket: str, headers: httpx.Headers, status_code: int = 200) -> None:
        now = time.monotonic()
        with self._lock:
            retry_after = headers.get("Retry-After")
            if retry_after:
                try:
                    sec = float(retry_after)
                    self._blocked_until[bucket] = max(self._blocked_until.get(bucket, 0.0), now + sec)
                except ValueError:
                    pass

            limit_hdr = headers.get("X-Rate-Limit-Ip")
            state_hdr = headers.get("X-Rate-Limit-Ip-State")
            if not limit_hdr or not state_hdr:
                if status_code == 429:
                    self._blocked_until[bucket] = max(self._blocked_until.get(bucket, 0.0), now + 15.0)
                return

            limit_parts = limit_hdr.split(",")
            state_parts = state_hdr.split(",")
            for lim_str, st_str in zip(limit_parts, state_parts):
                try:
                    max_hits, period, penalty = (int(x) for x in lim_str.strip().split(":"))
                    cur_hits, _st_period, active_penalty = (int(x) for x in st_str.strip().split(":"))
                except ValueError:
                    continue

                if active_penalty > 0:
                    self._blocked_until[bucket] = max(
                        self._blocked_until.get(bucket, 0.0),
                        now + float(active_penalty),
                    )
                elif max_hits >= 2 and cur_hits >= (max_hits - 1):
                    # 1 istek güvenlik payı bırakılır
                    wait = max(2.0, min(float(period), 15.0))
                    self._blocked_until[bucket] = max(self._blocked_until.get(bucket, 0.0), now + wait)


def parse_age_hours(iso_ts: str) -> float | None:
    if not iso_ts:
        return None
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0)
    except Exception:
        return None


def _format_age(iso_ts: str) -> str:
    if not iso_ts:
        return "?"
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())
        return format_duration_short(delta / 3600.0)
    except Exception:
        return "?"


def convert_to_exalted(amount: float, currency: str, rates: CurrencyRates) -> float:
    raw = currency.strip().lower()
    cur = normalize_currency_alias(raw)
    if cur == "exalted" or raw in ("exalted", "exalt", "exa", "exalted-orb"):
        return round(amount, 2)
    mult = rates.currency_to_exalted.get(cur) or rates.currency_to_exalted.get(raw)
    if mult and mult > 0:
        return round(amount * mult, 2)
    if cur == "divine" and rates.exalted_per_divine > 0:
        return round(amount * rates.exalted_per_divine, 2)
    if cur == "chaos" and rates.exalted_per_chaos > 0:
        return round(amount * rates.exalted_per_chaos, 2)
    return 0.0


_convert_to_exalted = convert_to_exalted


def build_account_shop_query(account_name: str, status: str = "any") -> dict[str, Any]:
    """Kullanıcının kendi Market / Public Stash ilanlarını çeken Trade2 sorgusu."""
    return {
        "query": {
            "status": {"option": status},
            "filters": {
                "trade_filters": {
                    "filters": {
                        "account": {"input": account_name.strip()},
                    }
                }
            },
        },
        "sort": {"indexed": "desc"},
    }


class Trade2Client:
    """PoE 2 /api/trade2/search ve /api/trade2/fetch istemcisi."""

    def __init__(
        self,
        poesessid: str = "",
        http_client: httpx.Client | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.poesessid = poesessid.strip()
        self.limiter = RateLimiter()
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(
            timeout=12.0,
            headers={
                "User-Agent": f"PoE2-Exalt-Overlay/{__version__} (desktop-price-checker)",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            follow_redirects=True,
        )

    def set_poesessid(self, poesessid: str) -> None:
        with self._lock:
            self.poesessid = poesessid.strip()
        try:
            self.http.cookies.clear()
        except Exception:
            pass

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _request_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        with self._lock:
            sess = self.poesessid
        # Bos POESESSID kesinlikle gonderilmez
        if sess:
            headers["Cookie"] = f"POESESSID={sess}"
        return headers

    def create_trade_search(
        self,
        league: str,
        query_payload: dict[str, Any],
        *,
        live: bool = False,
    ) -> tuple[str, str, str]:
        """Sorguyu Trade2'ye kaydedip (query_id, url, error) üçlüsünü döndürür."""
        from .stat_matcher import to_live_trade_url

        fallback = build_trade_site_url(league, query_payload)
        if live:
            fallback = to_live_trade_url(fallback)
        try:
            self.limiter.check("search")
        except RateLimitWaitError as exc:
            return "", fallback, str(exc)

        encoded_league = quote(league, safe="")
        search_url = f"https://{get_trade_host()}/api/trade/search/poe2/{encoded_league}"
        try:
            resp = self.http.post(
                search_url,
                json=localize_trade_query_for_host(query_payload),
                headers=self._request_headers(),
            )
            self.limiter.update_from_headers("search", resp.headers, resp.status_code)
            if resp.status_code == 200:
                body = resp.json()
                query_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
                if query_id:
                    base = f"https://{get_trade_host()}/trade/search/poe2/{encoded_league}/{query_id}"
                    return query_id, (f"{base}/live" if live else base), ""
            return "", fallback, _format_http_error(resp, "trade.search_err")
        except Exception as exc:
            return "", fallback, t("trade.conn_err", err=exc)

    def create_trade_search_url(
        self,
        league: str,
        query_payload: dict[str, Any],
        *,
        live: bool = False,
    ) -> str:
        """Sorguyu Trade2'ye kaydedip doğrudan açılabilir (veya /live) arama URL'si döndürür."""
        _qid, url, _err = self.create_trade_search(league, query_payload, live=live)
        return url

    def search_and_fetch(
        self,
        league: str,
        query_payload: dict[str, Any],
        rates: CurrencyRates,
        max_listings: int = 10,
        exclude_account: str = "",
        sort_by_price: bool = True,
    ) -> TradeSearchResult:
        trade_url = build_trade_site_url(league, query_payload)

        try:
            self.limiter.check("search")
        except RateLimitWaitError as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=str(exc),
            )

        encoded_league = quote(league, safe="")
        search_url = f"https://{get_trade_host()}/api/trade/search/poe2/{encoded_league}"
        try:
            resp = self.http.post(
                search_url,
                json=localize_trade_query_for_host(query_payload),
                headers=self._request_headers(),
            )
            self.limiter.update_from_headers("search", resp.headers, resp.status_code)
        except Exception as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=t("trade.conn_err", err=exc),
            )

        if resp.status_code >= 400:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=_format_http_error(resp, "trade.search_err"),
            )

        try:
            search_data = _safe_json_dict(resp)
        except Trade2Error as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=str(exc),
            )

        query_id = str(search_data.get("id") or "")
        total = _safe_int(search_data.get("total")) or 0
        raw_result = search_data.get("result")
        all_result_ids = [
            str(x).strip()
            for x in (raw_result if isinstance(raw_result, list) else [])
            if str(x).strip()
        ]
        result_ids = all_result_ids[:max_listings]
        direct_url = f"https://{get_trade_host()}/trade/search/poe2/{encoded_league}/{query_id}" if query_id else trade_url

        if not result_ids:
            warn_msg = (
                f"{t('trade.no_listings')} (total={total}, 0 fetchable IDs returned)"
                if total > 0
                else t("trade.no_listings")
            )
            return TradeSearchResult(
                query_id=query_id,
                total=total,
                trade_url=direct_url,
                warning=warn_msg,
                all_result_ids=all_result_ids,
            )

        raw_entries: list[dict[str, Any]] = []
        chunk_warn: str | None = None
        for start in range(0, len(result_ids), 10):
            chunk = result_ids[start : start + 10]
            try:
                self.limiter.check("fetch")
            except RateLimitWaitError as exc:
                if raw_entries:
                    chunk_warn = t("trade.partial_rate", count=len(raw_entries))
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=str(exc),
                )

            fetch_url = f"https://{get_trade_host()}/api/trade/fetch/{','.join(chunk)}?query={quote(query_id, safe='')}&realm=poe2"
            try:
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            except Exception as exc:
                if raw_entries:
                    chunk_warn = t("trade.partial_fetch_err", count=len(raw_entries), err=exc)
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=t("trade.fetch_err", err=exc),
                )

            if fresp.status_code != 200:
                if raw_entries:
                    chunk_warn = t("trade.partial_fetch_http", code=fresp.status_code)
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=_format_http_error(fresp, "trade.fetch_http"),
                )

            try:
                fetch_data = _safe_json_dict(fresp)
            except Trade2Error as exc:
                if raw_entries:
                    chunk_warn = t("trade.partial_fetch_err", count=len(raw_entries), err=exc)
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=str(exc),
                )

            for entry in fetch_data.get("result") or []:
                if isinstance(entry, dict):
                    raw_entries.append(entry)

        unconverted: list[str] = []
        listings, self_filtered = self._parse_raw_entries(
            raw_entries=raw_entries,
            league=league,
            query_payload=query_payload,
            rates=rates,
            exclude_account=exclude_account,
            query_id=query_id,
            unconverted_out=unconverted,
        )

        if sort_by_price:
            listings.sort(key=lambda x: x.exalted_value)

        # Fiyat manipülasyonuna (price-fixer) karşı tekil satıcı medyanı
        price_sorted = listings if sort_by_price else sorted(listings, key=lambda x: x.exalted_value)
        unique_seller_prices: list[float] = []
        seen_sellers: set[str] = set()
        for lst in price_sorted:
            s_key = lst.seller.lower()
            if s_key not in seen_sellers:
                seen_sellers.add(s_key)
                unique_seller_prices.append(lst.exalted_value)

        warning: str | None = chunk_warn
        if not listings and self_filtered > 0:
            warning = t("trade.only_self")
        elif not listings and unconverted:
            cur_list = ", ".join(sorted(set(unconverted))[:5])
            warning = f"{len(unconverted)} listing(s) hidden due to unrated currency ({cur_list})."
        elif not warning and unconverted:
            cur_list = ", ".join(sorted(set(unconverted))[:5])
            warning = f"{len(unconverted)} listing(s) skipped due to unrated currency ({cur_list})."
        elif not warning and 0 < total < 5:
            warning = t("trade.low_results", total=total)

        min_ex = unique_seller_prices[0] if unique_seller_prices else None
        max_ex = unique_seller_prices[-1] if unique_seller_prices else None
        sample_for_med = unique_seller_prices[:5]
        med_ex = round(median(sample_for_med), 1) if sample_for_med else None
        suggested = round(med_ex, 1) if med_ex is not None else None

        return TradeSearchResult(
            query_id=query_id,
            total=total,
            trade_url=direct_url,
            listings=listings,
            unique_seller_count=len(unique_seller_prices),
            min_exalted=min_ex,
            median_exalted=med_ex,
            max_exalted=max_ex,
            suggested_exalted=suggested,
            warning=warning,
            all_result_ids=all_result_ids,
        )

    def _parse_raw_entries(
        self,
        raw_entries: list[dict[str, Any]],
        league: str,
        query_payload: dict[str, Any] | None,
        rates: CurrencyRates,
        exclude_account: str = "",
        query_id: str = "",
        unconverted_out: list[str] | None = None,
    ) -> tuple[list[TradeListing], int]:
        listings: list[TradeListing] = []
        exclude_norm = exclude_account.strip().lower()
        self_filtered = 0
        encoded_league = quote(league, safe="")
        direct_base = f"https://{get_trade_host()}/trade/search/poe2/{encoded_league}/{query_id}" if query_id else ""
        for entry in raw_entries:
            listing_obj = entry.get("listing") or {}
            price_obj = listing_obj.get("price") or {}
            try:
                amount = float(price_obj.get("amount") or 0.0)
            except (TypeError, ValueError):
                continue
            currency = str(price_obj.get("currency") or "exalted").lower()
            if amount <= 0:
                continue

            ex_val = convert_to_exalted(amount, currency, rates)
            if ex_val <= 0:
                if unconverted_out is not None:
                    unconverted_out.append(currency)
                continue
            div_val = round(ex_val / rates.exalted_per_divine, 2) if rates.exalted_per_divine > 0 else 0.0

            account = listing_obj.get("account") or {}
            seller = str(account.get("name") or t("trade.unknown_seller"))
            if exclude_norm and seller.lower() == exclude_norm:
                self_filtered += 1
                continue

            indexed = str(listing_obj.get("indexed") or "")
            fee = listing_obj.get("fee")
            method = str(listing_obj.get("method") or "")
            sale_type = (
                "securable"
                if (fee is not None or method == "securable" or listing_obj.get("status") == "securable")
                else "whisper"
            )
            hideout_token = str(listing_obj.get("hideout_token") or "").strip()
            whisper_token = str(listing_obj.get("whisper_token") or "").strip()
            whisper_text = str(listing_obj.get("whisper") or "").strip()

            item_obj = entry.get("item") or {}
            note_text = str(listing_obj.get("note") or item_obj.get("note") or "").strip()
            raw_icon = str(item_obj.get("icon") or "").strip()
            if raw_icon.startswith("//"):
                raw_icon = f"https:{raw_icon}"
            elif raw_icon.startswith("/"):
                raw_icon = f"https://web.poecdn.com{raw_icon}"

            item_name = str(item_obj.get("name") or item_obj.get("typeLine") or "")
            if item_obj.get("name") and item_obj.get("typeLine"):
                item_name = f"{item_obj['name']} ({item_obj['typeLine']})"
            parsed = parse_trade_api_item(item_obj, listing_obj) if item_obj else None
            effective_icon = parsed.icon_url if parsed and parsed.icon_url else raw_icon
            if parsed is not None and effective_icon:
                from .icon_resolver import get_icon_resolver

                get_icon_resolver().record_parsed_item(parsed, effective_icon)

            if query_payload is not None:
                s_url = build_seller_trade_url(league, query_payload, seller)
            elif direct_base:
                s_url = f"{direct_base}?account={quote(seller, safe='')}"
            else:
                s_url = ""

            listings.append(
                TradeListing(
                    listing_id=str(entry.get("id") or ""),
                    seller=seller,
                    indexed=indexed,
                    age_text=_format_age(indexed),
                    original_amount=amount,
                    original_currency=currency,
                    exalted_value=ex_val,
                    divine_value=div_val,
                    sale_type=sale_type,
                    gold_fee=_safe_int(fee),
                    item_name=item_name,
                    item_level=_safe_int(item_obj.get("ilvl")),
                    corrupted=bool(item_obj.get("corrupted", False)),
                    seller_url=s_url,
                    parsed_item=parsed,
                    hideout_token=hideout_token,
                    whisper_token=whisper_token,
                    whisper_text=whisper_text,
                    note=note_text or (parsed.note if parsed else ""),
                    icon_url=effective_icon,
                )
            )

        if listings:
            from .icon_resolver import get_icon_resolver

            get_icon_resolver().record_batch_done()
        return listings, self_filtered

    def fetch_listings_by_ids_detailed(
        self,
        league: str,
        query_id: str,
        item_ids: list[str],
        rates: CurrencyRates,
        query_payload: dict[str, Any] | None = None,
        exclude_account: str = "",
    ) -> tuple[list[TradeListing], str]:
        """WebSocket Anlık Arama'dan gelen yeni ilan ID'lerinin detaylarını ve varsa hata mesajını döndürür."""
        clean_ids = [str(x).strip() for x in item_ids if str(x).strip()][:10]
        if not clean_ids or not query_id:
            return [], ""
        try:
            self.limiter.check("fetch")
        except RateLimitWaitError as exc:
            return [], str(exc)
        fetch_url = (
            f"https://{get_trade_host()}/api/trade/fetch/{','.join(clean_ids)}"
            f"?query={quote(query_id, safe='')}&realm=poe2"
        )
        try:
            fresp = self.http.get(fetch_url, headers=self._request_headers())
            self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            if fresp.status_code != 200:
                return [], _format_http_error(fresp, "trade.fetch_http")
            fetch_data = _safe_json_dict(fresp)
        except Exception as exc:
            return [], t("trade.fetch_err", err=exc)
        raw_entries = [e for e in (fetch_data.get("result") or []) if isinstance(e, dict)]
        listings, _sf = self._parse_raw_entries(
            raw_entries=raw_entries,
            league=league,
            query_payload=query_payload,
            rates=rates,
            exclude_account=exclude_account,
            query_id=query_id,
        )
        return listings, ""

    def fetch_listings_by_ids(
        self,
        league: str,
        query_id: str,
        item_ids: list[str],
        rates: CurrencyRates,
        query_payload: dict[str, Any] | None = None,
        exclude_account: str = "",
    ) -> list[TradeListing]:
        """WebSocket Anlık Arama'dan gelen yeni ilan ID'lerinin detaylarını çeker (max 10/istek)."""
        listings, _err = self.fetch_listings_by_ids_detailed(
            league=league,
            query_id=query_id,
            item_ids=item_ids,
            rates=rates,
            query_payload=query_payload,
            exclude_account=exclude_account,
        )
        return listings

    def check_listings_availability(
        self,
        league: str,
        query_id: str,
        listing_ids: list[str],
        rates: CurrencyRates,
        *,
        query_payload: dict[str, Any] | None = None,
        exclude_account: str = "",
    ) -> tuple[dict[str, TradeListing], set[str], str]:
        """Listedeki ilanların hâlâ yayında olup olmadığını kontrol eder; hata durumunda asla pasif işaretlemez."""
        seen: set[str] = set()
        clean_ids: list[str] = []
        for raw_id in listing_ids:
            lid = str(raw_id or "").strip()
            if lid and lid not in seen:
                seen.add(lid)
                clean_ids.append(lid)
                if len(clean_ids) >= 20:
                    break
        if not clean_ids:
            return {}, set(), ""

        qid = (query_id or "").strip()
        alive_by_id: dict[str, TradeListing] = {}
        expired_ids: set[str] = set()

        for start in range(0, len(clean_ids), 10):
            chunk = clean_ids[start : start + 10]
            try:
                self.limiter.check("fetch")
            except RateLimitWaitError as exc:
                return alive_by_id, expired_ids, str(exc)

            used_qid = qid
            if used_qid:
                fetch_url = (
                    f"https://{get_trade_host()}/api/trade/fetch/{','.join(chunk)}"
                    f"?query={quote(used_qid, safe='')}&realm=poe2"
                )
            else:
                fetch_url = f"https://{get_trade_host()}/api/trade/fetch/{','.join(chunk)}?realm=poe2"

            try:
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            except Exception as exc:
                return alive_by_id, expired_ids, t("trade.fetch_err", err=exc)

            # Eski query_id süresi dolmuşsa ?query= olmadan bir kez yeniden dene
            if fresp.status_code == 400 and used_qid:
                try:
                    self.limiter.check("fetch")
                except RateLimitWaitError as exc:
                    return alive_by_id, expired_ids, str(exc)
                used_qid = ""
                retry_url = f"https://{get_trade_host()}/api/trade/fetch/{','.join(chunk)}?realm=poe2"
                try:
                    fresp = self.http.get(retry_url, headers=self._request_headers())
                    self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                except Exception as exc:
                    return alive_by_id, expired_ids, t("trade.fetch_err", err=exc)

            if fresp.status_code != 200:
                return alive_by_id, expired_ids, _format_http_error(fresp, "trade.fetch_http")

            try:
                fetch_data = _safe_json_dict(fresp)
            except Trade2Error as exc:
                return alive_by_id, expired_ids, str(exc)

            raw_res = fetch_data.get("result")
            if not isinstance(raw_res, list):
                return alive_by_id, expired_ids, t("trade.fetch_err", err="Invalid result payload")

            valid_dicts = [e for e in raw_res if isinstance(e, dict)]
            present_raw_ids = {
                str(e.get("id") or "").strip()
                for e in valid_dicts
                if str(e.get("id") or "").strip()
            }

            if valid_dicts:
                parsed_listings, _sf = self._parse_raw_entries(
                    raw_entries=valid_dicts,
                    league=league,
                    query_payload=query_payload,
                    rates=rates,
                    exclude_account=exclude_account,
                    query_id=used_qid,
                )
                for lst in parsed_listings:
                    if lst.listing_id:
                        alive_by_id[lst.listing_id] = lst

            for lid in chunk:
                if lid not in present_raw_ids:
                    expired_ids.add(lid)

        return alive_by_id, expired_ids, ""

    def poll_newest_listings(
        self,
        league: str,
        query_payload: dict[str, Any],
        rates: CurrencyRates,
        *,
        max_listings: int = 10,
        exclude_account: str = "",
    ) -> TradeSearchResult:
        """WebSocket sessiz düşme durumuna karşı en yeni (indexed desc) ilanları güvenli şekilde kontrol eder."""
        poll_payload = dict(query_payload or {})
        poll_payload["sort"] = {"indexed": "desc"}
        return self.search_and_fetch(
            league=league,
            query_payload=poll_payload,
            rates=rates,
            max_listings=max_listings,
            exclude_account=exclude_account,
            sort_by_price=False,
        )

    def travel_to_hideout(self, listing: TradeListing) -> TradeActionResult:
        """Satıcının Hideout'una git / whisper gönder isteğini yürütür (tek atış, auto-retry yok)."""
        token = listing.hideout_token or listing.whisper_token
        has_sess = bool(self.poesessid and self.poesessid.strip())
        if not has_sess:
            if listing.sale_type != "securable" and listing.whisper_text:
                return TradeActionResult(
                    status="copied_whisper",
                    message=f"Copied whisper message for {listing.seller}.",
                    whisper_text=listing.whisper_text,
                    seller_url=listing.seller_url,
                )
            return TradeActionResult(
                status="auth_required",
                message="POESESSID is required for direct Hideout travel.",
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
            )

        if not token:
            if listing.whisper_text:
                return TradeActionResult(
                    status="copied_whisper",
                    message=f"Copied whisper message for {listing.seller}.",
                    whisper_text=listing.whisper_text,
                    seller_url=listing.seller_url,
                )
            return TradeActionResult(
                status="no_token",
                message=f"Listing hideout token unavailable (search again after saving a valid {get_trade_host()} POESESSID).",
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
            )

        try:
            self.limiter.check("whisper")
        except RateLimitWaitError as exc:
            return TradeActionResult(
                status="error",
                message=str(exc),
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
            )

        host = get_trade_host()
        headers = self._request_headers()
        headers["Origin"] = f"https://{host}"
        headers["Referer"] = f"https://{host}/trade"
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Accept"] = "application/json, text/plain, */*"
        headers["Content-Type"] = "application/json"

        payload: dict[str, Any] = {"token": token}
        if listing.continue_token:
            payload["continue"] = listing.continue_token

        try:
            resp = self.http.post(
                f"https://{host}/api/trade/whisper",
                json=payload,
                headers=headers,
            )
            self.limiter.update_from_headers("whisper", resp.headers, resp.status_code)
        except Exception as exc:
            return TradeActionResult(
                status="error",
                message=str(exc),
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
            )

        try:
            body = resp.json()
        except Exception:
            body = {}

        if resp.status_code in (401, 403):
            listing.continue_token = ""
            reason = (
                f"POESESSID invalid, expired, or from wrong domain ({host} required)."
                if resp.status_code == 401
                else "Request blocked by server/Cloudflare (HTTP 403)."
            )
            return TradeActionResult(
                status="auth_required",
                message=f"HTTP {resp.status_code}: {reason}",
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
                http_status=resp.status_code,
            )

        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            err = body["error"]
            err_code = err.get("code")
            err_msg = str(err.get("message") or f"HTTP {resp.status_code}")
            if err_code in (2, 6, 8):
                listing.continue_token = ""
                return TradeActionResult(
                    status="token_expired",
                    message=err_msg,
                    seller_url=listing.seller_url,
                    whisper_text=listing.whisper_text,
                    http_status=resp.status_code,
                )
            return TradeActionResult(
                status="error",
                message=err_msg,
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
                http_status=resp.status_code,
            )

        if resp.status_code == 429:
            return TradeActionResult(
                status="error",
                message=t("trade.http_429"),
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
                http_status=429,
            )

        if resp.status_code >= 400:
            return TradeActionResult(
                status="error",
                message=f"HTTP {resp.status_code}",
                seller_url=listing.seller_url,
                whisper_text=listing.whisper_text,
                http_status=resp.status_code,
            )

        if isinstance(body, dict) and body.get("continue"):
            cont = str(body["continue"])
            listing.continue_token = cont
            return TradeActionResult(
                status="in_demand",
                message="High demand item; click Hideout again to confirm.",
                continue_token=cont,
                seller_url=listing.seller_url,
            )

        listing.continue_token = ""
        return TradeActionResult(
            status="success",
            message=f"Travel request sent for {listing.seller}.",
            seller_url=listing.seller_url,
        )

    def fetch_account_listings(
        self,
        league: str,
        account_name: str,
        rates: CurrencyRates,
        max_items: int = 50,
    ) -> dict[str, Any]:
        """Kullanıcının kendi PoE 2 Market (Merchant Shop) & Public Stash ilanlarını çeker."""
        acct = account_name.strip()
        if not acct:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": "",
                "error": t("trade.enter_account"),
                "warning": None,
            }

        payload = build_account_shop_query(acct, status="any")
        shop_trade_url = build_trade_site_url(league, payload)

        try:
            self.limiter.check("search")
        except RateLimitWaitError as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": str(exc),
                "warning": None,
            }

        encoded_league = quote(league, safe="")
        search_url = f"https://{get_trade_host()}/api/trade/search/poe2/{encoded_league}"
        try:
            resp = self.http.post(
                search_url,
                json=localize_trade_query_for_host(payload),
                headers=self._request_headers(),
            )
            self.limiter.update_from_headers("search", resp.headers, resp.status_code)
        except Exception as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": t("trade.shop_conn_err", err=exc),
                "warning": None,
            }

        if resp.status_code >= 400:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": _format_http_error(resp, "trade.shop_err", is_shop=True),
                "warning": None,
            }

        try:
            search_data = _safe_json_dict(resp)
        except Trade2Error as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": str(exc),
                "warning": None,
            }

        query_id = str(search_data.get("id") or "")
        total = _safe_int(search_data.get("total")) or 0
        raw_result = search_data.get("result")
        result_ids = [str(x) for x in (raw_result if isinstance(raw_result, list) else [])[:max_items]]
        direct_url = (
            f"https://{get_trade_host()}/trade/search/poe2/{encoded_league}/{query_id}"
            if query_id
            else shop_trade_url
        )

        if not result_ids:
            return {
                "total": total,
                "entries": [],
                "shop_trade_url": direct_url,
                "error": None,
                "warning": t("trade.shop_no_listings"),
            }

        raw_entries: list[dict[str, Any]] = []
        warning: str | None = None
        for start in range(0, len(result_ids), 10):
            chunk = result_ids[start : start + 10]
            try:
                self.limiter.check("fetch")
            except RateLimitWaitError as exc:
                if raw_entries:
                    warning = t("trade.shop_partial_rate", count=len(raw_entries), total=len(result_ids))
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": str(exc),
                    "warning": None,
                }

            fetch_url = (
                f"https://{get_trade_host()}/api/trade/fetch/{','.join(chunk)}"
                f"?query={quote(query_id, safe='')}&realm=poe2"
            )
            try:
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            except Exception as exc:
                if raw_entries:
                    warning = t("trade.shop_partial_err", count=len(raw_entries), err=exc)
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": t("trade.shop_fetch_err", err=exc),
                    "warning": None,
                }

            if fresp.status_code != 200:
                if raw_entries:
                    warning = t("trade.shop_partial_http", code=fresp.status_code)
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": _format_http_error(fresp, "trade.fetch_http"),
                    "warning": None,
                }

            try:
                batch_data = _safe_json_dict(fresp)
            except Trade2Error as exc:
                if raw_entries:
                    warning = t("trade.shop_partial_err", count=len(raw_entries), err=exc)
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": str(exc),
                    "warning": None,
                }

            for entry in batch_data.get("result") or []:
                if isinstance(entry, dict):
                    raw_entries.append(entry)

        if total > len(raw_entries) and not warning:
            warning = t("trade.shop_total_cap", total=total, count=len(raw_entries))

        return {
            "total": total,
            "entries": raw_entries,
            "shop_trade_url": direct_url,
            "error": None,
            "warning": warning,
        }
