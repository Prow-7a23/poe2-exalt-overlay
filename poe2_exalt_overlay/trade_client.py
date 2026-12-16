"""Resmi Path of Exile 2 Trade2 API istemcisi ve hız limiti (Rate Limit) yöneticisi."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from statistics import median
from typing import Any
from urllib.parse import quote

import httpx

from .item_parser import normalize_currency_alias, parse_trade_api_item
from .models import CurrencyRates, TradeListing, TradeSearchResult
from .stat_matcher import build_seller_trade_url, build_trade_site_url


class RateLimitWaitError(RuntimeError):
    """GGG API hız limitine yaklaşıldığında fırlatılır."""

    def __init__(self, wait_seconds: float, message: str = "") -> None:
        self.wait_seconds = max(1.0, float(wait_seconds))
        super().__init__(message or f"GGG API hız sınırı koruması: {int(round(self.wait_seconds))} sn bekleyin.")


class RateLimiter:
    """X-Rate-Limit-Ip ve X-Rate-Limit-Ip-State başlıklarını takip eder."""

    def __init__(self) -> None:
        self._rules: dict[str, list[tuple[int, int, int]]] = {}
        self._blocked_until: dict[str, float] = {}

    def check(self, bucket: str) -> None:
        now = time.monotonic()
        until = self._blocked_until.get(bucket, 0.0)
        if now < until:
            wait = until - now
            raise RateLimitWaitError(
                wait,
                f"GGG Trade2 hız limiti koruması aktif: lütfen {wait:.0f} sn bekleyin.",
            )

    def update_from_headers(self, bucket: str, headers: httpx.Headers, status_code: int = 200) -> None:
        now = time.monotonic()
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
        if delta < 60:
            return f"{int(delta)}sn"
        if delta < 3600:
            return f"{int(delta // 60)}dk"
        if delta < 86400:
            return f"{int(delta // 3600)}sa"
        return f"{int(delta // 86400)}g"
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
        self.poesessid = poesessid.strip()
        self.limiter = RateLimiter()
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(
            timeout=12.0,
            headers={
                "User-Agent": "PoE2-Exalt-Overlay/1.3.3 (desktop-price-checker)",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            follow_redirects=True,
        )

    def set_poesessid(self, poesessid: str) -> None:
        self.poesessid = poesessid.strip()

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _request_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        # Bos POESESSID kesinlikle gonderilmez
        if self.poesessid:
            headers["Cookie"] = f"POESESSID={self.poesessid}"
        return headers

    def search_and_fetch(
        self,
        league: str,
        query_payload: dict[str, Any],
        rates: CurrencyRates,
        max_listings: int = 10,
        exclude_account: str = "",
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

        search_url = f"https://www.pathofexile.com/api/trade2/search/poe2/{quote(league)}"
        try:
            resp = self.http.post(search_url, json=query_payload, headers=self._request_headers())
            self.limiter.update_from_headers("search", resp.headers, resp.status_code)
        except Exception as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=f"Trade2 bağlantı hatası: {exc}",
            )

        if resp.status_code == 403:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=(
                    "GGG Trade2 API erişimi kısıtladı (HTTP 403). "
                    "Tarayıcıda açmak için 'Trade Sitesinde Aç ↗' butonunu kullanabilir veya "
                    "Ayarlar'dan POESESSID ekleyebilirsiniz."
                ),
            )
        if resp.status_code == 429:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error="GGG API hız sınırına (429) ulaşıldı. Birkaç saniye sonra tekrar deneyin.",
            )
        if resp.status_code >= 400:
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
            msg = f"Trade2 arama hatası (HTTP {resp.status_code})"
            msg = f"{msg}: {detail}" if detail else f"{msg}."
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=msg,
            )

        search_data = resp.json()
        query_id = str(search_data.get("id") or "")
        total = int(search_data.get("total") or 0)
        result_ids = [str(x) for x in (search_data.get("result") or [])[:max_listings]]
        direct_url = f"https://www.pathofexile.com/trade2/search/poe2/{quote(league)}/{query_id}" if query_id else trade_url

        if not result_ids:
            return TradeSearchResult(
                query_id=query_id,
                total=total,
                trade_url=direct_url,
                warning="Bu filtrelerle eşleşen ilan bulunamadı. Bazı modların işaretini kaldırıp tekrar deneyin.",
            )

        raw_entries: list[dict[str, Any]] = []
        chunk_warn: str | None = None
        for start in range(0, len(result_ids), 10):
            chunk = result_ids[start : start + 10]
            try:
                self.limiter.check("fetch")
            except RateLimitWaitError as exc:
                if raw_entries:
                    chunk_warn = f"Hız limiti koruması nedeniyle ilk {len(raw_entries)} ilan incelendi."
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=str(exc),
                )

            fetch_url = f"https://www.pathofexile.com/api/trade2/fetch/{','.join(chunk)}?query={quote(query_id)}&realm=poe2"
            try:
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            except Exception as exc:
                if raw_entries:
                    chunk_warn = f"Kısmi ilan verisi alındı ({len(raw_entries)} ilan): {exc}"
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=f"İlan detayları çekilirken hata oluştu: {exc}",
                )

            if fresp.status_code != 200:
                if raw_entries:
                    chunk_warn = f"Kısmi ilan verisi alındı (HTTP {fresp.status_code})."
                    break
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    error=f"İlan detayları alınamadı (HTTP {fresp.status_code}).",
                )

            fetch_data = fresp.json()
            for entry in fetch_data.get("result") or []:
                if isinstance(entry, dict):
                    raw_entries.append(entry)

        listings: list[TradeListing] = []
        exclude_norm = exclude_account.strip().lower()
        self_filtered = 0
        for entry in raw_entries:
            listing_obj = entry.get("listing") or {}
            price_obj = listing_obj.get("price") or {}
            amount = float(price_obj.get("amount") or 0.0)
            currency = str(price_obj.get("currency") or "exalted").lower()
            if amount <= 0:
                continue

            ex_val = convert_to_exalted(amount, currency, rates)
            if ex_val <= 0:
                continue
            div_val = round(ex_val / rates.exalted_per_divine, 2) if rates.exalted_per_divine > 0 else 0.0

            account = listing_obj.get("account") or {}
            seller = str(account.get("name") or "Bilinmeyen")
            if exclude_norm and seller.lower() == exclude_norm:
                self_filtered += 1
                continue

            indexed = str(listing_obj.get("indexed") or "")
            fee = listing_obj.get("fee")
            method = str(listing_obj.get("method") or "")
            sale_type = "securable" if (fee is not None or method == "securable" or listing_obj.get("status") == "securable") else "whisper"

            item_obj = entry.get("item") or {}
            item_name = str(item_obj.get("name") or item_obj.get("typeLine") or "")
            if item_obj.get("name") and item_obj.get("typeLine"):
                item_name = f"{item_obj['name']} ({item_obj['typeLine']})"
            parsed = parse_trade_api_item(item_obj, listing_obj) if item_obj else None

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
                    gold_fee=int(fee) if fee is not None else None,
                    item_name=item_name,
                    item_level=int(item_obj["ilvl"]) if item_obj.get("ilvl") is not None else None,
                    corrupted=bool(item_obj.get("corrupted", False)),
                    seller_url=build_seller_trade_url(league, query_payload, seller),
                    parsed_item=parsed,
                )
            )

        listings.sort(key=lambda x: x.exalted_value)

        # Fiyat manipülasyonuna (price-fixer) karşı tekil satıcı medyanı
        unique_seller_prices: list[float] = []
        seen_sellers: set[str] = set()
        for lst in listings:
            s_key = lst.seller.lower()
            if s_key not in seen_sellers:
                seen_sellers.add(s_key)
                unique_seller_prices.append(lst.exalted_value)

        warning: str | None = chunk_warn
        if not listings and self_filtered > 0:
            warning = "Benzer tek ilan size ait görünüyor — mod filtrelerini gevşeterek tekrar kontrol edin."
        elif not warning and 0 < total < 5:
            warning = f"Az sonuç bulundu ({total} ilan). Filtreleri gevşetmeniz önerilir."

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
                "error": "Lütfen PoE hesap adınızı girin (ör. OyuncuAdi#1234).",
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

        search_url = f"https://www.pathofexile.com/api/trade2/search/poe2/{quote(league)}"
        try:
            resp = self.http.post(search_url, json=payload, headers=self._request_headers())
            self.limiter.update_from_headers("search", resp.headers, resp.status_code)
        except Exception as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": f"Dükkan sorgusu bağlantı hatası: {exc}",
                "warning": None,
            }

        if resp.status_code == 403:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": (
                    "GGG Trade2 API erişimi kısıtladı (HTTP 403). Dükkanınızı tarayıcıda görmek için "
                    "'Sitede Aç ↗' butonunu kullanabilir, Ayarlar'dan POESESSID ekleyebilir veya "
                    "oyun içinde eşyanın üzerinde Ctrl+D ile anlık fiyat kıyaslayabilirsiniz."
                ),
                "warning": None,
            }
        if resp.status_code == 429:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": "GGG API hız sınırına (429) ulaşıldı. Birkaç saniye sonra tekrar deneyin.",
                "warning": None,
            }
        if resp.status_code >= 400:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": f"Trade2 dükkan araması başarısız (HTTP {resp.status_code}).",
                "warning": None,
            }

        search_data = resp.json()
        query_id = str(search_data.get("id") or "")
        total = int(search_data.get("total") or 0)
        result_ids = [str(x) for x in (search_data.get("result") or [])[:max_items]]
        direct_url = (
            f"https://www.pathofexile.com/trade2/search/poe2/{quote(league)}/{query_id}"
            if query_id
            else shop_trade_url
        )

        if not result_ids:
            return {
                "total": total,
                "entries": [],
                "shop_trade_url": direct_url,
                "error": None,
                "warning": (
                    "Bu hesap için aktif Market / Public Stash ilanı bulunamadı. "
                    "Hesap adındaki #etiket kısmını (ör. İsim#1234) ve seçili ligi kontrol edin."
                ),
            }

        raw_entries: list[dict[str, Any]] = []
        warning: str | None = None
        for start in range(0, len(result_ids), 10):
            chunk = result_ids[start : start + 10]
            try:
                self.limiter.check("fetch")
            except RateLimitWaitError as exc:
                if raw_entries:
                    warning = f"Hız limiti koruması nedeniyle ilk {len(raw_entries)}/{len(result_ids)} ilan yüklendi."
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": str(exc),
                    "warning": None,
                }

            fetch_url = (
                f"https://www.pathofexile.com/api/trade2/fetch/{','.join(chunk)}"
                f"?query={quote(query_id)}&realm=poe2"
            )
            try:
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
            except Exception as exc:
                if raw_entries:
                    warning = f"Kısmi dükkan verisi alındı ({len(raw_entries)} ilan): {exc}"
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": f"İlan detayları alınamadı: {exc}",
                    "warning": None,
                }

            if fresp.status_code != 200:
                if raw_entries:
                    warning = f"Kısmi dükkan verisi alındı (HTTP {fresp.status_code})."
                    break
                return {
                    "total": total,
                    "entries": [],
                    "shop_trade_url": direct_url,
                    "error": f"İlan detayları alınamadı (HTTP {fresp.status_code}).",
                    "warning": None,
                }

            batch_data = fresp.json()
            for entry in batch_data.get("result") or []:
                if isinstance(entry, dict):
                    raw_entries.append(entry)

        if total > len(raw_entries) and not warning:
            warning = f"Toplam {total} ilanınız var; hız limiti koruması için en güncel {len(raw_entries)} tanesi getirildi."

        return {
            "total": total,
            "entries": raw_entries,
            "shop_trade_url": direct_url,
            "error": None,
            "warning": warning,
        }
