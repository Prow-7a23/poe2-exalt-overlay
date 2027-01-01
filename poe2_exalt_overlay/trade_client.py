"""Resmi Path of Exile 2 Trade2 API istemcisi ve hız limiti (Rate Limit) yöneticisi."""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import median
from typing import Any, Callable, Iterator
from urllib.parse import quote

import httpx

from . import __version__
from .config import get_trade_host
from .i18n import format_duration_short, get_language, t
from .item_parser import normalize_currency_alias, parse_trade_api_item
from .models import CurrencyRates, TradeActionResult, TradeListing, TradeSearchResult
from .stat_matcher import (
    build_seller_trade_url,
    build_trade_site_url,
    localize_trade_query_for_host,
)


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


_WAIT_UNITS: dict[str, tuple[str, str, str, str]] = {
    # lang: (sec, min, hour, sep)
    "tr": (" sn", " dk", " sa", " "),
    "en": ("s", "m", "h", " "),
    "fr": (" s", " min", " h", " "),
    "de": (" s", " Min.", " Std.", " "),
    "pt": ("s", " min", " h", " "),
    "ru": (" с", " мин", " ч", " "),
    "th": (" วิ", " นาที", " ชม.", " "),
    "zh-tw": ("秒", "分", "小時", ""),
    "zh": ("秒", "分", "小时", ""),
    "es": (" s", " min", " h", " "),
    "ko": ("초", "분", "시간", " "),
    "ja": ("秒", "分", "時間", ""),
}


def format_rate_wait_duration(seconds: float) -> str:
    """Format a rate-limit wait duration in human-readable form for the active locale."""
    total_sec = max(1, int(round(seconds)))
    lang = get_language()
    s_u, m_u, h_u, sep = _WAIT_UNITS.get(lang, _WAIT_UNITS["en"])
    if total_sec < 60:
        return f"{total_sec}{s_u}"
    if total_sec < 3600:
        mins, secs = divmod(total_sec, 60)
        return f"{mins}{m_u}{sep}{secs}{s_u}" if secs else f"{mins}{m_u}"
    hours, rem = divmod(total_sec, 3600)
    mins = rem // 60
    return f"{hours}{h_u}{sep}{mins}{m_u}" if mins else f"{hours}{h_u}"


def _format_rate_wait_active_message(wait_seconds: float) -> str:
    if wait_seconds < 60.0:
        return t("trade.rate_wait_active", sec=f"{max(1, int(round(wait_seconds)))}")
    return t("trade.rate_wait_active_dur", dur=format_rate_wait_duration(wait_seconds))


def _iter_rate_limit_rule_names(headers: httpx.Headers) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    raw_rules = headers.get("X-Rate-Limit-Rules") or ""
    candidates = [part.strip() for part in raw_rules.split(",") if part.strip()]
    candidates.extend(("Ip", "Account", "Client"))
    for name in candidates:
        low = name.lower()
        if low not in seen:
            seen.add(low)
            names.append(name)
    return names


def _parse_rate_limit_triples(header_val: str | None) -> list[tuple[int, int, int]]:
    if not header_val:
        return []
    triples: list[tuple[int, int, int]] = []
    for part in header_val.split(","):
        piece = part.strip()
        if not piece:
            continue
        fields = piece.split(":")
        if len(fields) != 3:
            continue
        try:
            triples.append((int(fields[0].strip()), int(fields[1].strip()), int(fields[2].strip())))
        except ValueError:
            continue
    return triples


def _extract_429_wait_seconds(headers: httpx.Headers) -> float:
    best = 0.0
    retry_after = headers.get("Retry-After")
    if retry_after:
        try:
            sec = float(retry_after.strip())
            if sec > best:
                best = sec
        except ValueError:
            pass
    for rule_name in _iter_rate_limit_rule_names(headers):
        state_hdr = headers.get(f"X-Rate-Limit-{rule_name}-State")
        for _cur, _period, active_penalty in _parse_rate_limit_triples(state_hdr):
            if active_penalty > best:
                best = float(active_penalty)
    return best


def _format_http_error(resp: httpx.Response, fallback_key: str, *, is_shop: bool = False) -> str:
    """HTTP 403/429 ve JSON error.message detaylarını tutarlı biçimde biçimlendirir."""
    if resp.status_code == 403:
        return t("trade.shop_403") if is_shop else t("trade.http_403")
    if resp.status_code == 429:
        wait_s = _extract_429_wait_seconds(resp.headers)
        if wait_s >= 1.0:
            return t("trade.http_429_wait", dur=format_rate_wait_duration(wait_s))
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


@dataclass
class _RuleState:
    max_hits: int
    period: int
    penalty: int
    cur_hits: int
    active_penalty: int
    updated_at: float


class RateLimiter:
    """X-Rate-Limit-Rules ve Ip/Account/Client başlıklarını takip eder."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._blocked_until: dict[str, float] = {}
        self._rule_states: dict[str, dict[tuple[str, int], _RuleState]] = {}
        self._bucket_timestamps: dict[str, deque[float]] = {}
        self._in_flight: dict[str, int] = {}

    def _check_locked(self, bucket: str, *, background: bool = False) -> None:
        now = time.monotonic()
        until = self._blocked_until.get(bucket, 0.0)
        if now < until:
            wait = until - now
            raise RateLimitWaitError(wait, _format_rate_wait_active_message(wait))

        rules = self._rule_states.get(bucket)
        if not rules:
            return

        ts_dq = self._bucket_timestamps.get(bucket)
        in_flight = self._in_flight.get(bucket, 0)
        for st in rules.values():
            if st.max_hits <= 0 or st.period <= 0:
                continue
            window_ts = [ts for ts in ts_dq if (now - ts) < st.period] if ts_dq else []
            new_since = sum(1 for ts in window_ts if ts > st.updated_at)
            if (now - st.updated_at) >= st.period:
                est_hits = len(window_ts)
            else:
                est_hits = max(len(window_ts), st.cur_hits + new_since)
            projected = est_hits + in_flight

            if background:
                if st.max_hits >= 3:
                    bg_cap = max(1, min(st.max_hits - 2, int(st.max_hits * 0.6)))
                elif st.max_hits == 2:
                    bg_cap = 1
                else:
                    bg_cap = 0
                if projected >= bg_cap:
                    if len(window_ts) >= est_hits and window_ts:
                        wait = max(2.0, min(float(st.period) + 1.0, (window_ts[0] + float(st.period)) - now + 1.0))
                    else:
                        wait = max(15.0, min(float(st.period), (float(st.period) / max(1, st.max_hits)) * 2.0))
                    raise RateLimitWaitError(wait, _format_rate_wait_active_message(wait))
            else:
                if in_flight > 0 and st.max_hits >= 2 and projected >= (st.max_hits - 1):
                    wait = max(2.0, min(float(st.period), 15.0))
                    raise RateLimitWaitError(wait, _format_rate_wait_active_message(wait))

    def check(self, bucket: str, *, background: bool = False) -> None:
        with self._lock:
            self._check_locked(bucket, background=background)

    def remaining_wait(self, bucket: str, *, background: bool = False) -> float:
        with self._lock:
            try:
                self._check_locked(bucket, background=background)
                return 0.0
            except RateLimitWaitError as exc:
                return exc.wait_seconds

    @contextmanager
    def reserve(self, bucket: str, *, background: bool = False) -> Iterator[None]:
        with self._lock:
            self._check_locked(bucket, background=background)
            self._in_flight[bucket] = self._in_flight.get(bucket, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                self._in_flight[bucket] = max(0, self._in_flight.get(bucket, 0) - 1)

    def update_from_headers(self, bucket: str, headers: httpx.Headers, status_code: int = 200) -> None:
        now = time.monotonic()
        with self._lock:
            ts_dq = self._bucket_timestamps.setdefault(bucket, deque(maxlen=2000))
            ts_dq.append(now)

            retry_after = headers.get("Retry-After")
            if retry_after:
                try:
                    sec = float(retry_after.strip())
                    if sec > 0:
                        self._blocked_until[bucket] = max(self._blocked_until.get(bucket, 0.0), now + sec + 0.5)
                except ValueError:
                    pass

            bucket_rules = self._rule_states.setdefault(bucket, {})
            for rule_name in _iter_rate_limit_rule_names(headers):
                limit_hdr = headers.get(f"X-Rate-Limit-{rule_name}")
                state_hdr = headers.get(f"X-Rate-Limit-{rule_name}-State")
                if not limit_hdr or not state_hdr:
                    continue
                limit_tuples = _parse_rate_limit_triples(limit_hdr)
                state_tuples = _parse_rate_limit_triples(state_hdr)
                if not limit_tuples or not state_tuples:
                    continue

                used_idx: set[int] = set()
                by_period: dict[int, deque[tuple[int, tuple[int, int, int]]]] = {}
                for s_idx, st_tup in enumerate(state_tuples):
                    by_period.setdefault(st_tup[1], deque()).append((s_idx, st_tup))

                rule_key_prefix = rule_name.lower()
                for l_idx, lim_tup in enumerate(limit_tuples):
                    max_hits, period, penalty = lim_tup
                    q = by_period.get(period)
                    if q:
                        s_idx, st_tup = q.popleft()
                        used_idx.add(s_idx)
                    elif l_idx < len(state_tuples) and l_idx not in used_idx:
                        used_idx.add(l_idx)
                        st_tup = state_tuples[l_idx]
                    else:
                        continue
                    cur_hits, _st_period, active_penalty = st_tup
                    if period <= 0:
                        continue

                    bucket_rules[(rule_key_prefix, period)] = _RuleState(
                        max_hits=max_hits,
                        period=period,
                        penalty=penalty,
                        cur_hits=cur_hits,
                        active_penalty=active_penalty,
                        updated_at=now,
                    )

                    if active_penalty > 0:
                        self._blocked_until[bucket] = max(
                            self._blocked_until.get(bucket, 0.0),
                            now + float(active_penalty) + 1.0,
                        )
                    elif max_hits >= 1:
                        safe_cap = (max_hits - 1) if max_hits >= 2 else 1
                        if cur_hits >= safe_cap:
                            excess = (cur_hits - safe_cap) + 1
                            window_ts = [ts for ts in ts_dq if (now - ts) < period]
                            if len(window_ts) >= cur_hits and excess <= len(window_ts):
                                oldest_to_expire = window_ts[excess - 1]
                                wait = max(
                                    2.0,
                                    min(float(period) + 1.0, (oldest_to_expire + float(period)) - now + 1.0),
                                )
                            else:
                                wait = max(
                                    2.0,
                                    min(
                                        float(period),
                                        max(15.0, (float(period) / max(1, max_hits)) * float(excess)),
                                    ),
                                )
                            self._blocked_until[bucket] = max(
                                self._blocked_until.get(bucket, 0.0),
                                now + wait,
                            )

            if status_code == 429 and now >= self._blocked_until.get(bucket, 0.0):
                self._blocked_until[bucket] = now + 15.0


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


_SESSION_CACHE_TTL_S = 600.0


def _is_invalid_poesessid_format(sess: str) -> bool:
    if len(sess) < 16:
        return True
    for ch in sess:
        if ch == ";" or ch.isspace() or ord(ch) < 32 or ord(ch) == 127:
            return True
    return False


@dataclass
class PoeSessionCheckResult:
    state: str  # "valid" | "expired" | "missing" | "rate_limited" | "network_error"
    account_name: str = ""
    checked_at: float = 0.0
    http_status: int = 0
    detail: str = ""

    @property
    def is_valid(self) -> bool:
        return self.state == "valid"

    @property
    def needs_renewal(self) -> bool:
        return self.state == "expired"


class Trade2Client:
    """PoE 2 /api/trade2/search ve /api/trade2/fetch istemcisi."""

    def __init__(
        self,
        poesessid: str = "",
        http_client: httpx.Client | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.poesessid = poesessid.strip()
        self._last_session_check: tuple[str, PoeSessionCheckResult] | None = None
        self.on_auth_expired: Callable[[PoeSessionCheckResult], None] | None = None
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
        self._clear_jar()

    def _clear_jar(self) -> None:
        try:
            self.http.cookies.clear()
        except Exception:
            pass

    def set_poesessid(self, poesessid: str) -> None:
        clean = (poesessid or "").strip()
        with self._lock:
            if clean != self.poesessid:
                self._last_session_check = None
            self.poesessid = clean
        self._clear_jar()

    def last_poesessid_result(self) -> PoeSessionCheckResult | None:
        with self._lock:
            cur = (self.poesessid or "").strip()
            cached = self._last_session_check
        if cached is not None and bool(cur) and cached[0] == cur:
            return cached[1]
        return None

    def mark_poesessid_expired(
        self,
        reason: str = "",
        http_status: int = 401,
    ) -> PoeSessionCheckResult:
        now = time.time()
        with self._lock:
            cur = (self.poesessid or "").strip()
            if not cur:
                return PoeSessionCheckResult(
                    state="missing",
                    checked_at=now,
                    http_status=http_status,
                    detail=reason,
                )
            res = PoeSessionCheckResult(
                state="expired",
                checked_at=now,
                http_status=http_status,
                detail=reason,
            )
            self._last_session_check = (cur, res)
            cb = self.on_auth_expired
        if cb is not None:
            try:
                cb(res)
            except Exception:
                pass
        return res

    def _finalize_session_check(
        self,
        sess: str,
        result: PoeSessionCheckResult,
    ) -> PoeSessionCheckResult:
        cb: Callable[[PoeSessionCheckResult], None] | None = None
        with self._lock:
            cur = (self.poesessid or "").strip()
            if sess and sess == cur:
                self._last_session_check = (sess, result)
                if result.state == "expired":
                    cb = self.on_auth_expired
        if cb is not None:
            try:
                cb(result)
            except Exception:
                pass
        return result

    def verify_poesessid(
        self,
        poesessid: str | None = None,
        *,
        force: bool = False,
    ) -> PoeSessionCheckResult:
        with self._lock:
            cur_sess = (self.poesessid or "").strip()
            cached = self._last_session_check
        sess = cur_sess if poesessid is None else (poesessid or "").strip()
        now = time.time()
        if not sess:
            return PoeSessionCheckResult(state="missing", checked_at=now)

        if _is_invalid_poesessid_format(sess):
            if not force and cached is not None:
                cached_sess, cached_res = cached
                if (
                    cached_sess == sess
                    and cached_res.state == "expired"
                    and (now - cached_res.checked_at) < _SESSION_CACHE_TTL_S
                ):
                    return cached_res
            return self._finalize_session_check(
                sess,
                PoeSessionCheckResult(
                    state="expired",
                    checked_at=now,
                    detail="invalid_format",
                ),
            )

        if not force and cached is not None:
            cached_sess, cached_res = cached
            if (
                cached_sess == sess
                and cached_res.state in ("valid", "expired")
                and (now - cached_res.checked_at) < _SESSION_CACHE_TTL_S
            ):
                return cached_res

        host = get_trade_host()
        probe_headers = {
            "Cookie": f"POESESSID={sess}",
            "Origin": f"https://{host}",
            "Referer": f"https://{host}/trade",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        result: PoeSessionCheckResult

        try:
            with self.limiter.reserve("session_check"):
                self._clear_jar()
                req = self.http.build_request(
                    "POST",
                    f"https://{host}/api/trade/whisper",
                    json={"token": "poe2_session_check"},
                    headers=probe_headers,
                )
                resp = self.http.send(req, follow_redirects=False)
                self.limiter.update_from_headers("session_check", resp.headers, resp.status_code)
                self._clear_jar()

                try:
                    data = resp.json()
                except Exception:
                    data = None

                err_code: Any = None
                err_msg = ""
                if isinstance(data, dict) and isinstance(data.get("error"), dict):
                    err_obj = data["error"]
                    err_code = err_obj.get("code")
                    err_msg = str(err_obj.get("message") or "").strip()

                code = resp.status_code
                checked_now = time.time()
                if code == 401:
                    rotated = any(
                        "poesessid=" in sc.lower() for sc in resp.headers.get_list("set-cookie")
                    )
                    detail = "anonymous_or_expired" if rotated else (err_msg or "HTTP 401")
                    result = PoeSessionCheckResult(
                        state="expired",
                        checked_at=checked_now,
                        http_status=401,
                        detail=detail,
                    )
                elif code in (400, 404, 422):
                    if isinstance(data, dict) and isinstance(data.get("error"), dict):
                        err_low = err_msg.lower()
                        if (
                            err_code == 8
                            or "unauthorized" in err_low
                            or "not logged in" in err_low
                            or "must be logged in" in err_low
                        ):
                            result = PoeSessionCheckResult(
                                state="expired",
                                checked_at=checked_now,
                                http_status=code,
                                detail=err_msg or f"HTTP {code}",
                            )
                        else:
                            result = PoeSessionCheckResult(
                                state="valid",
                                checked_at=checked_now,
                                http_status=code,
                                detail="trade2_whisper_auth_ok",
                            )
                    else:
                        result = PoeSessionCheckResult(
                            state="network_error",
                            checked_at=checked_now,
                            http_status=code,
                            detail=f"HTTP {code}",
                        )
                elif code == 200:
                    if isinstance(data, dict):
                        raw_acct = data.get("accountName")
                        if isinstance(raw_acct, str) and raw_acct.strip():
                            result = PoeSessionCheckResult(
                                state="valid",
                                account_name=raw_acct.strip(),
                                checked_at=checked_now,
                                http_status=200,
                            )
                        elif raw_acct is False:
                            result = PoeSessionCheckResult(
                                state="expired",
                                checked_at=checked_now,
                                http_status=200,
                                detail="account_name_false",
                            )
                        elif isinstance(data.get("error"), dict):
                            if err_code == 8 or "unauthorized" in err_msg.lower():
                                result = PoeSessionCheckResult(
                                    state="expired",
                                    checked_at=checked_now,
                                    http_status=200,
                                    detail=err_msg or "Unauthorized",
                                )
                            else:
                                result = PoeSessionCheckResult(
                                    state="valid",
                                    checked_at=checked_now,
                                    http_status=200,
                                )
                        else:
                            result = PoeSessionCheckResult(
                                state="valid",
                                checked_at=checked_now,
                                http_status=200,
                            )
                    else:
                        result = PoeSessionCheckResult(
                            state="network_error",
                            checked_at=checked_now,
                            http_status=200,
                            detail="unexpected_non_json",
                        )
                elif code == 403:
                    if (
                        isinstance(data, dict)
                        and isinstance(data.get("error"), dict)
                        and (err_code == 8 or "unauthorized" in err_msg.lower())
                    ):
                        result = PoeSessionCheckResult(
                            state="expired",
                            checked_at=checked_now,
                            http_status=403,
                            detail=err_msg or "HTTP 403",
                        )
                    else:
                        result = PoeSessionCheckResult(
                            state="network_error",
                            checked_at=checked_now,
                            http_status=403,
                            detail="HTTP 403 (Cloudflare / WAF)",
                        )
                elif code == 429:
                    result = PoeSessionCheckResult(
                        state="rate_limited",
                        checked_at=checked_now,
                        http_status=429,
                        detail="HTTP 429",
                    )
                elif code in (301, 302, 303, 307, 308):
                    loc = (resp.headers.get("Location") or "").strip()
                    if "login" in loc.lower():
                        result = PoeSessionCheckResult(
                            state="expired",
                            checked_at=checked_now,
                            http_status=code,
                            detail=f"redirect:{loc}",
                        )
                    else:
                        result = PoeSessionCheckResult(
                            state="network_error",
                            checked_at=checked_now,
                            http_status=code,
                            detail=f"redirect:{loc}",
                        )
                else:
                    result = PoeSessionCheckResult(
                        state="network_error",
                        checked_at=checked_now,
                        http_status=code,
                        detail=f"HTTP {code}",
                    )
        except RateLimitWaitError as exc:
            result = PoeSessionCheckResult(
                state="rate_limited",
                checked_at=time.time(),
                detail=str(exc),
            )
        except Exception as exc:
            result = PoeSessionCheckResult(
                state="network_error",
                checked_at=time.time(),
                detail=str(exc),
            )
        finally:
            self._clear_jar()

        return self._finalize_session_check(sess, result)

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _request_headers(self) -> dict[str, str]:
        self._clear_jar()
        headers: dict[str, str] = {}
        with self._lock:
            sess = self.poesessid
        # Bos POESESSID kesinlikle gonderilmez
        if sess:
            headers["Cookie"] = f"POESESSID={sess}"
        return headers

    def create_trade_search_with_ids(
        self,
        league: str,
        query_payload: dict[str, Any],
        *,
        live: bool = False,
    ) -> tuple[str, str, str, int | None, list[str]]:
        """Sorguyu Trade2'ye kaydedip (query_id, url, error, total, result_ids) beşlisini döndürür."""
        from .stat_matcher import to_live_trade_url

        fallback = build_trade_site_url(league, query_payload)
        if live:
            fallback = to_live_trade_url(fallback)
        post_payload = dict(query_payload or {})
        if live:
            post_payload["sort"] = {"indexed": "desc"}
        encoded_league = quote(league, safe="")
        host = get_trade_host()
        search_url = f"https://{host}/api/trade/search/poe2/{encoded_league}"
        try:
            with self.limiter.reserve("search"):
                resp = self.http.post(
                    search_url,
                    json=localize_trade_query_for_host(post_payload),
                    headers=self._request_headers(),
                )
                self.limiter.update_from_headers("search", resp.headers, resp.status_code)
                self._clear_jar()
            if resp.status_code == 401 and (self.poesessid or "").strip():
                self.mark_poesessid_expired("HTTP 401", http_status=401)
            if resp.status_code == 200:
                body = resp.json()
                query_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
                total = _safe_int(body.get("total")) if isinstance(body, dict) else None
                raw_res = body.get("result") if isinstance(body, dict) else None
                result_ids = [
                    str(x).strip()
                    for x in (raw_res if isinstance(raw_res, list) else [])
                    if str(x).strip()
                ]
                if query_id:
                    base = f"https://{host}/trade/search/poe2/{encoded_league}/{query_id}"
                    return query_id, (f"{base}/live" if live else base), "", total, result_ids
            return "", fallback, _format_http_error(resp, "trade.search_err"), None, []
        except RateLimitWaitError as exc:
            return "", fallback, str(exc), None, []
        except Exception as exc:
            return "", fallback, t("trade.conn_err", err=exc), None, []

    def create_trade_search_detailed(
        self,
        league: str,
        query_payload: dict[str, Any],
        *,
        live: bool = False,
    ) -> tuple[str, str, str, int | None]:
        """Sorguyu Trade2'ye kaydedip (query_id, url, error, total) dörtlüsünü döndürür."""
        qid, url, err, total, _ids = self.create_trade_search_with_ids(
            league, query_payload, live=live
        )
        return qid, url, err, total

    def create_trade_search(
        self,
        league: str,
        query_payload: dict[str, Any],
        *,
        live: bool = False,
    ) -> tuple[str, str, str]:
        """Sorguyu Trade2'ye kaydedip (query_id, url, error) üçlüsünü döndürür."""
        qid, url, err, _total = self.create_trade_search_detailed(
            league, query_payload, live=live
        )
        return qid, url, err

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
        background: bool = False,
        *,
        known_ids: set[str] | frozenset[str] | None = None,
        keep_unrated: bool = False,
    ) -> TradeSearchResult:
        trade_url = build_trade_site_url(league, query_payload)

        encoded_league = quote(league, safe="")
        host = get_trade_host()
        search_url = f"https://{host}/api/trade/search/poe2/{encoded_league}"
        try:
            with self.limiter.reserve("search", background=background):
                resp = self.http.post(
                    search_url,
                    json=localize_trade_query_for_host(query_payload),
                    headers=self._request_headers(),
                )
                self.limiter.update_from_headers("search", resp.headers, resp.status_code)
                self._clear_jar()
        except RateLimitWaitError as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=str(exc),
            )
        except Exception as exc:
            return TradeSearchResult(
                query_id="",
                total=0,
                trade_url=trade_url,
                error=t("trade.conn_err", err=exc),
            )

        if resp.status_code == 401 and (self.poesessid or "").strip():
            self.mark_poesessid_expired("HTTP 401", http_status=401)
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
        top_ids = all_result_ids[:max_listings]
        direct_url = f"https://{host}/trade/search/poe2/{encoded_league}/{query_id}" if query_id else trade_url

        if known_ids is not None:
            result_ids = [lid for lid in top_ids if lid not in known_ids]
            if top_ids and not result_ids:
                return TradeSearchResult(
                    query_id=query_id,
                    total=total,
                    trade_url=direct_url,
                    all_result_ids=all_result_ids,
                )
        else:
            result_ids = top_ids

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
            fetch_url = f"https://{host}/api/trade/fetch/{','.join(chunk)}?query={quote(query_id, safe='')}&realm=poe2"
            try:
                with self.limiter.reserve("fetch", background=background):
                    fresp = self.http.get(fetch_url, headers=self._request_headers())
                    self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                    self._clear_jar()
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

            if fresp.status_code == 401 and (self.poesessid or "").strip():
                self.mark_poesessid_expired("HTTP 401", http_status=401)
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
            keep_unrated=keep_unrated,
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
        *,
        keep_unrated: bool = False,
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
                if not keep_unrated:
                    continue
                ex_val = 0.0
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
                s_url = direct_base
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
        encoded_ids = [quote(tok, safe="-_~.:,") for tok in clean_ids]
        fetch_url = (
            f"https://{get_trade_host()}/api/trade/fetch/{','.join(encoded_ids)}"
            f"?query={quote(query_id, safe='')}&realm=poe2"
        )
        try:
            with self.limiter.reserve("fetch"):
                fresp = self.http.get(fetch_url, headers=self._request_headers())
                self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                self._clear_jar()
            if fresp.status_code == 401 and (self.poesessid or "").strip():
                self.mark_poesessid_expired("HTTP 401", http_status=401)
            if fresp.status_code != 200:
                return [], _format_http_error(fresp, "trade.fetch_http")
            fetch_data = _safe_json_dict(fresp)
        except RateLimitWaitError as exc:
            return [], str(exc)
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
            keep_unrated=True,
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
        background: bool = False,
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
            used_qid = qid
            host = get_trade_host()
            if used_qid:
                fetch_url = (
                    f"https://{host}/api/trade/fetch/{','.join(chunk)}"
                    f"?query={quote(used_qid, safe='')}&realm=poe2"
                )
            else:
                fetch_url = f"https://{host}/api/trade/fetch/{','.join(chunk)}?realm=poe2"

            try:
                with self.limiter.reserve("fetch", background=background):
                    fresp = self.http.get(fetch_url, headers=self._request_headers())
                    self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                    self._clear_jar()
            except RateLimitWaitError as exc:
                return alive_by_id, expired_ids, str(exc)
            except Exception as exc:
                return alive_by_id, expired_ids, t("trade.fetch_err", err=exc)

            # Eski query_id süresi dolmuşsa ?query= olmadan bir kez yeniden dene
            if fresp.status_code == 400 and used_qid:
                used_qid = ""
                retry_url = f"https://{host}/api/trade/fetch/{','.join(chunk)}?realm=poe2"
                try:
                    with self.limiter.reserve("fetch", background=background):
                        fresp = self.http.get(retry_url, headers=self._request_headers())
                        self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                        self._clear_jar()
                except RateLimitWaitError as exc:
                    return alive_by_id, expired_ids, str(exc)
                except Exception as exc:
                    return alive_by_id, expired_ids, t("trade.fetch_err", err=exc)

            if fresp.status_code == 401 and (self.poesessid or "").strip():
                self.mark_poesessid_expired("HTTP 401", http_status=401)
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
                    keep_unrated=True,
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
        background: bool = False,
        known_ids: set[str] | frozenset[str] | None = None,
        keep_unrated: bool = True,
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
            background=background,
            known_ids=known_ids,
            keep_unrated=keep_unrated,
        )

    def travel_to_hideout(
        self,
        listing: TradeListing,
        *,
        auto_confirm_in_demand: bool = False,
    ) -> TradeActionResult:
        """Satıcının Hideout'una git / whisper gönder isteğini yürütür (auto_confirm_in_demand=True ise en fazla 1 onay isteği gönderir)."""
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

        host = get_trade_host()
        headers = self._request_headers()
        headers["Origin"] = f"https://{host}"
        headers["Referer"] = f"https://{host}/trade"
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Accept"] = "application/json, text/plain, */*"
        headers["Content-Type"] = "application/json"

        had_continue_on_entry = bool(listing.continue_token)
        payload: dict[str, Any] = {"token": token}
        if listing.continue_token:
            payload["continue"] = listing.continue_token

        def _post_and_parse(req_payload: dict[str, Any]) -> tuple[int, TradeActionResult]:
            try:
                with self.limiter.reserve("whisper"):
                    resp = self.http.post(
                        f"https://{host}/api/trade/whisper",
                        json=req_payload,
                        headers=headers,
                    )
                    self.limiter.update_from_headers("whisper", resp.headers, resp.status_code)
                    self._clear_jar()
            except RateLimitWaitError as exc:
                return 0, TradeActionResult(
                    status="error",
                    message=str(exc),
                    seller_url=listing.seller_url,
                    whisper_text=listing.whisper_text,
                )
            except Exception as exc:
                return 0, TradeActionResult(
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
                is_auth_expired = resp.status_code == 401 or (
                    isinstance(body, dict)
                    and isinstance(body.get("error"), dict)
                    and body["error"].get("code") == 8
                )
                reason = (
                    f"POESESSID invalid, expired, or from wrong domain ({host} required)."
                    if is_auth_expired
                    else "Request blocked by server/Cloudflare (HTTP 403)."
                )
                if is_auth_expired and (self.poesessid or "").strip():
                    self.mark_poesessid_expired(reason, http_status=resp.status_code)
                return resp.status_code, TradeActionResult(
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
                    return resp.status_code, TradeActionResult(
                        status="token_expired",
                        message=err_msg,
                        seller_url=listing.seller_url,
                        whisper_text=listing.whisper_text,
                        http_status=resp.status_code,
                    )
                return resp.status_code, TradeActionResult(
                    status="error",
                    message=err_msg,
                    seller_url=listing.seller_url,
                    whisper_text=listing.whisper_text,
                    http_status=resp.status_code,
                )

            if resp.status_code == 429:
                return resp.status_code, TradeActionResult(
                    status="error",
                    message=t("trade.http_429"),
                    seller_url=listing.seller_url,
                    whisper_text=listing.whisper_text,
                    http_status=429,
                )

            if resp.status_code >= 400:
                return resp.status_code, TradeActionResult(
                    status="error",
                    message=f"HTTP {resp.status_code}",
                    seller_url=listing.seller_url,
                    whisper_text=listing.whisper_text,
                    http_status=resp.status_code,
                )

            if isinstance(body, dict) and body.get("continue"):
                cont = str(body["continue"])
                listing.continue_token = cont
                return resp.status_code, TradeActionResult(
                    status="in_demand",
                    message="High demand item; click Hideout again to confirm.",
                    continue_token=cont,
                    seller_url=listing.seller_url,
                )

            listing.continue_token = ""
            return resp.status_code, TradeActionResult(
                status="success",
                message=f"Travel request sent for {listing.seller}.",
                seller_url=listing.seller_url,
            )

        code1, res1 = _post_and_parse(payload)
        if (
            auto_confirm_in_demand
            and not had_continue_on_entry
            and code1 == 200
            and res1.status == "in_demand"
        ):
            cont = res1.continue_token.strip()
            if cont:
                listing.continue_token = cont
                _code2, res2 = _post_and_parse({"token": token, "continue": cont})
                return res2
        return res1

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

        encoded_league = quote(league, safe="")
        host = get_trade_host()
        search_url = f"https://{host}/api/trade/search/poe2/{encoded_league}"
        try:
            with self.limiter.reserve("search"):
                resp = self.http.post(
                    search_url,
                    json=localize_trade_query_for_host(payload),
                    headers=self._request_headers(),
                )
                self.limiter.update_from_headers("search", resp.headers, resp.status_code)
                self._clear_jar()
        except RateLimitWaitError as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": str(exc),
                "warning": None,
            }
        except Exception as exc:
            return {
                "total": 0,
                "entries": [],
                "shop_trade_url": shop_trade_url,
                "error": t("trade.shop_conn_err", err=exc),
                "warning": None,
            }

        if resp.status_code == 401 and (self.poesessid or "").strip():
            self.mark_poesessid_expired("HTTP 401", http_status=401)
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
            f"https://{host}/trade/search/poe2/{encoded_league}/{query_id}"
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
            fetch_url = (
                f"https://{host}/api/trade/fetch/{','.join(chunk)}"
                f"?query={quote(query_id, safe='')}&realm=poe2"
            )
            try:
                with self.limiter.reserve("fetch"):
                    fresp = self.http.get(fetch_url, headers=self._request_headers())
                    self.limiter.update_from_headers("fetch", fresp.headers, fresp.status_code)
                    self._clear_jar()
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

            if fresp.status_code == 401 and (self.poesessid or "").strip():
                self.mark_poesessid_expired("HTTP 401", http_status=401)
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
