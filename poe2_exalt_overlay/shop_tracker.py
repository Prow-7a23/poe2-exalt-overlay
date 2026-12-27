"""PoE 2 Merchant Shop / Public Stash ilan takibi, piyasa kıyaslama ve satış hızı modülü."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from .config import AppConfig, get_config_dir
from .economy_client import EconomyClient
from .i18n import format_duration_short, shop_verdict_label, t
from .item_parser import normalize_currency_alias, parse_trade_api_item
from .models import (
    CurrencyRates,
    ModOrigin,
    ParsedItem,
    ShopItemAudit,
    ShopScanResult,
    SoldShopEvent as _BaseSoldShopEvent,
)
from .stat_matcher import StatMatcher, build_trade_site_url
from .trade_client import (
    Trade2Client,
    _format_age,
    _safe_int,
    build_account_shop_query,
    convert_to_exalted,
    parse_age_hours,
)

_FP_WS_RE = re.compile(r"\s+")
_FP_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


@dataclass
class SoldShopEvent(_BaseSoldShopEvent):
    """Backwards-compatible SoldShopEvent with optional ledger metadata."""

    craft_cost_exalted: float | None = None
    item_class: str = ""
    divine_rate_at_sale: float = 0.0


def _normalize_mod_template_for_fp(text: str) -> str:
    low = _FP_WS_RE.sub(" ", (text or "").strip().lower())
    return _FP_NUM_RE.sub("#", low)


def item_content_fingerprint(item: ParsedItem) -> str:
    """Return a stable SHA-256 fingerprint of an item's identity and modifiers.

    Listing metadata (price, currency, tab, listing_id, indexed timestamp) is
    intentionally excluded so repriced or moved listings are not misclassified
    as sold events.
    """
    mod_parts: list[tuple[str, str, tuple[float, ...]]] = []
    for mod in item.mods:
        origin = mod.origin.value if isinstance(mod.origin, ModOrigin) else str(mod.origin or "")
        tmpl = _normalize_mod_template_for_fp(mod.clean_text or mod.raw_text)
        vals = tuple(round(float(v), 4) for v in (mod.values or []))
        mod_parts.append((origin, tmpl, vals))
    mod_parts.sort()

    payload = {
        "base_type": _FP_WS_RE.sub(" ", (item.base_type or "").strip().lower()),
        "item_class": _FP_WS_RE.sub(" ", (item.item_class or "").strip().lower()),
        "rarity": (item.rarity or "").strip().lower(),
        "mods": mod_parts,
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class ProfitLedgerSummary:
    """Aggregated profit & velocity metrics computed from sold shop events."""

    today_exalted: float = 0.0
    today_divines_at_sale: float = 0.0
    today_divines_current: float = 0.0
    week_exalted: float = 0.0
    week_divines_at_sale: float = 0.0
    week_divines_current: float = 0.0
    league_exalted: float = 0.0
    league_divines_at_sale: float = 0.0
    league_divines_current: float = 0.0
    total_craft_cost_exalted: float = 0.0
    net_profit_exalted: float = 0.0
    net_profit_divines_current: float = 0.0
    sold_count: int = 0
    today_count: int = 0
    week_count: int = 0
    avg_sell_hours: float | None = None
    by_category: dict[str, tuple[int, float]] = field(default_factory=dict)


def _parse_iso_utc(raw: str) -> datetime | None:
    txt = (raw or "").strip()
    if not txt:
        return None
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_profit_ledger(
    events: list[_BaseSoldShopEvent],
    rates: CurrencyRates | None = None,
    *,
    now: datetime | None = None,
) -> ProfitLedgerSummary:
    """Compute Today / 7d / League revenue, net profit, sell duration, and category breakdown."""
    now_dt = now.astimezone(timezone.utc) if (now and now.tzinfo) else (
        now.replace(tzinfo=timezone.utc) if now else datetime.now(timezone.utc)
    )
    week_cutoff = now_dt - timedelta(days=7)
    current_div_rate = float(rates.exalted_per_divine) if (rates and rates.exalted_per_divine > 0) else 0.0

    today_ex = 0.0
    today_div_sale = 0.0
    week_ex = 0.0
    week_div_sale = 0.0
    league_ex = 0.0
    league_div_sale = 0.0
    total_craft = 0.0
    today_cnt = 0
    week_cnt = 0
    durations: list[float] = []
    cat_agg: dict[str, list[float]] = {}

    for ev in events:
        ex_val = float(ev.listed_exalted or 0.0)
        sale_rate = float(getattr(ev, "divine_rate_at_sale", 0.0) or 0.0)
        eff_sale_rate = sale_rate if sale_rate > 0 else current_div_rate
        div_at_sale = (ex_val / eff_sale_rate) if eff_sale_rate > 0 else 0.0

        league_ex += ex_val
        league_div_sale += div_at_sale

        craft_cost = getattr(ev, "craft_cost_exalted", None)
        if craft_cost is not None:
            total_craft += max(0.0, float(craft_cost))

        dur = getattr(ev, "duration_hours", None)
        if dur is not None and float(dur) >= 0.0:
            durations.append(float(dur))

        cat = str(getattr(ev, "item_class", "") or "").strip() or "Other"
        bucket = cat_agg.setdefault(cat, [0.0, 0.0])
        bucket[0] += 1.0
        bucket[1] += ex_val

        sold_dt = _parse_iso_utc(ev.sold_detected_at)
        if sold_dt is not None:
            if sold_dt.date() == now_dt.date():
                today_ex += ex_val
                today_div_sale += div_at_sale
                today_cnt += 1
            if sold_dt >= week_cutoff:
                week_ex += ex_val
                week_div_sale += div_at_sale
                week_cnt += 1

    net_ex = league_ex - total_craft
    div_cur = (lambda v: round(v / current_div_rate, 3) if current_div_rate > 0 else 0.0)
    avg_h = round(sum(durations) / len(durations), 2) if durations else None

    sorted_cats = sorted(cat_agg.items(), key=lambda kv: (-kv[1][1], kv[0].lower()))
    by_category = {cat: (int(vals[0]), round(vals[1], 2)) for cat, vals in sorted_cats}

    return ProfitLedgerSummary(
        today_exalted=round(today_ex, 2),
        today_divines_at_sale=round(today_div_sale, 3),
        today_divines_current=div_cur(today_ex),
        week_exalted=round(week_ex, 2),
        week_divines_at_sale=round(week_div_sale, 3),
        week_divines_current=div_cur(week_ex),
        league_exalted=round(league_ex, 2),
        league_divines_at_sale=round(league_div_sale, 3),
        league_divines_current=div_cur(league_ex),
        total_craft_cost_exalted=round(total_craft, 2),
        net_profit_exalted=round(net_ex, 2),
        net_profit_divines_current=div_cur(net_ex),
        sold_count=len(events),
        today_count=today_cnt,
        week_count=week_cnt,
        avg_sell_hours=avg_h,
        by_category=by_category,
    )



def evaluate_pricing_verdict(
    listed_exalted: float,
    market_exalted: float | None,
    age_hours: float | None = None,
) -> tuple[str, str, float | None, float | None, bool]:
    """Koyulan fiyat ile piyasa fiyatını kıyaslar -> (verdict, label, diff_pct, suggested_ex, stale)."""
    stale = age_hours is not None and age_hours >= 48.0
    if market_exalted is None or market_exalted <= 0 or listed_exalted <= 0:
        if stale:
            return "stale", shop_verdict_label("stale"), None, None, True
        return "pending", shop_verdict_label("pending"), None, None, False

    diff_pct = round(((listed_exalted - market_exalted) / market_exalted) * 100.0, 1)
    suggested = float(int(round(market_exalted))) if market_exalted >= 10 else round(market_exalted, 1)

    if diff_pct <= -35.0:
        return "very_low", shop_verdict_label("very_low"), diff_pct, suggested, stale
    if diff_pct <= -15.0:
        return "low", shop_verdict_label("low"), diff_pct, suggested, stale
    if diff_pct <= 15.0:
        return "fair", shop_verdict_label("fair"), diff_pct, suggested, stale
    if diff_pct <= 40.0:
        return "high", shop_verdict_label("high"), diff_pct, suggested, stale
    return "very_high", shop_verdict_label("very_high"), diff_pct, suggested, stale


def _format_duration_hours(hours: float | None) -> str:
    return format_duration_short(hours)


def _sell_speed_hint(duration_hours: float | None) -> str:
    if duration_hours is None:
        return t("shop.speed.unknown")
    if duration_hours < 0.25:
        return t("shop.speed.very_fast")
    if duration_hours < 2.0:
        return t("shop.speed.fast")
    if duration_hours < 24.0:
        return t("shop.speed.normal")
    return t("shop.speed.slow")


@dataclass
class RepriceRecommendation:
    """Dükkan ilanı için otomatik indirim/artış/kontrol önerisi."""

    listing_id: str
    current_exalted: float
    recommended_exalted: float | None
    cut_pct: int
    action: Literal["hold", "lower", "raise", "disenchant", "recheck"]
    protected: bool
    reason_key: str


def _round_exalted_price(value: float) -> float:
    if value >= 10.0:
        return float(int(round(value)))
    return round(value, 1)


def _is_protected_chase_item(item: ParsedItem) -> bool:
    """Yüksek roll'lü Unique, fractured/desecrated, 5 soketli/Lv20+ Gem veya >=2 T1 explicit modlu eşyaları korur."""
    if item.unrevealed_desecrated:
        return True
    if (item.rarity == "Gem" or "Gem" in item.item_class) and (
        item.rune_sockets >= 5 or (item.gem_level or 0) >= 20
    ):
        return True

    t1_explicit_count = 0
    unique_roll_ratios: list[float] = []
    for mod in item.mods:
        if mod.origin in (ModOrigin.FRACTURED, ModOrigin.DESECRATED) or mod.affix_type == "desecrated":
            return True
        if mod.origin == ModOrigin.EXPLICIT and mod.tier == 1:
            t1_explicit_count += 1
        if (
            item.rarity == "Unique"
            and mod.roll_min is not None
            and mod.roll_max is not None
            and mod.roll_max > mod.roll_min
            and mod.values
        ):
            ratio = (mod.values[0] - mod.roll_min) / (mod.roll_max - mod.roll_min)
            unique_roll_ratios.append(max(0.0, min(1.0, ratio)))

    if t1_explicit_count >= 2:
        return True
    if item.rarity == "Unique" and unique_roll_ratios:
        if (sum(unique_roll_ratios) / len(unique_roll_ratios)) >= 0.75:
            return True
    return False


def compute_reprice_suggestion(
    audit: ShopItemAudit,
    *,
    median_exalted: float | None = None,
) -> RepriceRecommendation:
    """Tek bir dükkan ilanı için akıllı fiyat güncelleme önerisi üretir.

    cut_pct işaret kuralı: indirimler negatif (-10, -20, -35), artışlar pozitif (+50 vb.).
    """
    current = float(audit.listed_exalted or 0.0)
    protected = _is_protected_chase_item(audit.item)
    market_ex = median_exalted if (median_exalted is not None and median_exalted > 0) else audit.market_exalted

    if median_exalted is not None and median_exalted > 0 and current > 0:
        verdict, _lbl, _diff, _sug, eval_stale = evaluate_pricing_verdict(
            current, median_exalted, audit.age_hours
        )
    else:
        verdict = audit.verdict
        eval_stale = bool(audit.stale)

    # 1. Düşük fiyatlı ilanlar (piyasanın belirgin altında) -> fiyatı yükselt
    if verdict in ("very_low", "low") and market_ex is not None and market_ex > 0:
        rec = _round_exalted_price(market_ex)
        raise_pct = int(round(((rec - current) / current) * 100.0)) if current > 0 else 0
        return RepriceRecommendation(
            listing_id=audit.listing_id,
            current_exalted=current,
            recommended_exalted=rec,
            cut_pct=max(0, raise_pct),
            action="raise",
            protected=protected,
            reason_key="dash.shop.reprice.raise",
        )

    # 2. Eski / satılmamış ilan yaşı kontrolü
    age_hours = audit.age_hours
    if age_hours is None and (eval_stale or audit.stale or verdict == "stale"):
        age_hours = 48.0

    if age_hours is not None and age_hours >= 24.0:
        # Chase eşyalar körü körüne indirilmez -> tekrar kontrol et
        if protected:
            return RepriceRecommendation(
                listing_id=audit.listing_id,
                current_exalted=current,
                recommended_exalted=None,
                cut_pct=0,
                action="recheck",
                protected=True,
                reason_key="dash.shop.reprice.recheck",
            )

        if age_hours >= 72.0:
            cut = -35
        elif age_hours >= 48.0:
            cut = -20
        else:
            cut = -10

        if current <= 0:
            return RepriceRecommendation(
                listing_id=audit.listing_id,
                current_exalted=current,
                recommended_exalted=None,
                cut_pct=0,
                action="recheck",
                protected=False,
                reason_key="dash.shop.reprice.recheck",
            )

        raw_rec = current * (1.0 + cut / 100.0)
        if raw_rec < 0.5:
            return RepriceRecommendation(
                listing_id=audit.listing_id,
                current_exalted=current,
                recommended_exalted=None,
                cut_pct=cut,
                action="disenchant",
                protected=False,
                reason_key="dash.shop.reprice.disenchant",
            )

        return RepriceRecommendation(
            listing_id=audit.listing_id,
            current_exalted=current,
            recommended_exalted=_round_exalted_price(raw_rec),
            cut_pct=cut,
            action="lower",
            protected=False,
            reason_key="dash.shop.reprice.lower",
        )

    # 3. Uygun veya taze ilan -> bekle
    return RepriceRecommendation(
        listing_id=audit.listing_id,
        current_exalted=current,
        recommended_exalted=None,
        cut_pct=0,
        action="hold",
        protected=protected,
        reason_key="dash.shop.reprice.hold",
    )


def build_reprice_ladder(audits: list[ShopItemAudit]) -> dict[str, RepriceRecommendation]:
    """Dükkan ilanları için listing_id -> RepriceRecommendation haritası üretir."""
    ladder: dict[str, RepriceRecommendation] = {}
    for audit in audits:
        if not audit.listing_id:
            continue
        ladder[audit.listing_id] = compute_reprice_suggestion(audit)
    return ladder


class ShopTracker:
    """Kullanıcının PoE 2 Merchant Shop ve Public Stash ilanlarını analiz eder."""

    def __init__(
        self,
        config: AppConfig,
        economy: EconomyClient,
        matcher: StatMatcher,
        trade: Trade2Client,
        snapshot_path: Path | None = None,
        max_sold_history: int = 500,
    ) -> None:
        self.config = config
        self.economy = economy
        self.matcher = matcher
        self.trade = trade
        self.snapshot_path = snapshot_path or (get_config_dir() / "shop_snapshots.json")
        self.max_sold_history = max(1, int(max_sold_history))

    def _load_snapshots(self) -> dict[str, Any]:
        if not self.snapshot_path.exists():
            return {}
        try:
            data = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_snapshots(self, data: dict[str, Any]) -> None:
        self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.snapshot_path.parent,
                prefix=f".{self.snapshot_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                fh.write(json.dumps(data, ensure_ascii=False, indent=2))
                fh.flush()
            os.replace(tmp_path, self.snapshot_path)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def _event_from_dict(s: dict[str, Any]) -> SoldShopEvent:
        raw_cost = s.get("craft_cost_exalted")
        try:
            craft_cost = round(max(0.0, float(raw_cost)), 2) if raw_cost is not None else None
        except (TypeError, ValueError):
            craft_cost = None
        try:
            div_rate = float(s.get("divine_rate_at_sale") or 0.0)
        except (TypeError, ValueError):
            div_rate = 0.0
        return SoldShopEvent(
            listing_id=str(s.get("listing_id") or ""),
            title=str(s.get("title") or ""),
            tab_name=str(s.get("tab_name") or ""),
            listed_exalted=float(s.get("listed_exalted") or 0.0),
            listed_raw=str(s.get("listed_raw") or ""),
            first_seen=str(s.get("first_seen") or ""),
            sold_detected_at=str(s.get("sold_detected_at") or ""),
            duration_hours=s.get("duration_hours"),
            duration_text=str(s.get("duration_text") or "?"),
            speed_hint=str(s.get("speed_hint") or ""),
            craft_cost_exalted=craft_cost,
            item_class=str(s.get("item_class") or ""),
            divine_rate_at_sale=div_rate,
        )

    def _update_snapshots(
        self,
        league: str,
        account_name: str,
        audits: list[ShopItemAudit],
        total_listed: int,
        *,
        divine_rate: float = 0.0,
    ) -> list[SoldShopEvent]:
        all_snaps = self._load_snapshots()
        key = f"{league}::{account_name.strip().lower()}"
        prev_bucket = all_snaps.get(key) or {}
        prev_active: dict[str, dict[str, Any]] = prev_bucket.get("active") or {}
        prev_sold_raw: list[dict[str, Any]] = prev_bucket.get("sold") or []

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat().replace("+00:00", "Z")

        new_active: dict[str, dict[str, Any]] = {}
        for a in audits:
            if not a.listing_id:
                continue
            prev_rec = prev_active.get(a.listing_id) or {}
            first_seen = str(prev_rec.get("first_seen") or a.indexed or now_iso)
            amt_txt = int(a.listed_amount) if a.listed_amount == int(a.listed_amount) else a.listed_amount
            fp = item_content_fingerprint(a.item)
            new_active[a.listing_id] = {
                "title": a.item.display_title,
                "tab_name": a.tab_name,
                "listed_exalted": a.listed_exalted,
                "listed_raw": f"{amt_txt} {a.listed_currency}".strip(),
                "indexed": a.indexed,
                "first_seen": first_seen,
                "fingerprint": fp,
                "item_class": a.item.item_class or "",
            }

        new_sold: list[dict[str, Any]] = []
        # Eğer tüm ilanlar kapsandıysa (cap aşımı yoksa) listeden eksilenleri satılmış say;
        # ancak aynı içerik parmak izine sahip YENİ bir listing_id geldiyse (fiyat/sekme değişimi)
        # bunu satış olarak kaydetme, repriced/moved olarak değerlendir ve first_seen'i koru.
        if prev_active and total_listed <= len(audits):
            new_id_by_fp: dict[str, list[str]] = {}
            for lid, rec in new_active.items():
                if lid in prev_active:
                    continue
                fp = str(rec.get("fingerprint") or "")
                if fp:
                    new_id_by_fp.setdefault(fp, []).append(lid)
            available_new_fps = Counter({fp: len(lids) for fp, lids in new_id_by_fp.items()})

            for lid, old_rec in prev_active.items():
                if lid in new_active:
                    continue
                old_fp = str(old_rec.get("fingerprint") or "")
                if old_fp and available_new_fps[old_fp] > 0:
                    available_new_fps[old_fp] -= 1
                    matched_new_lid = new_id_by_fp[old_fp].pop(0)
                    old_first = str(old_rec.get("first_seen") or old_rec.get("indexed") or "")
                    if old_first:
                        new_active[matched_new_lid]["first_seen"] = old_first
                    continue

                first_seen = str(old_rec.get("first_seen") or old_rec.get("indexed") or now_iso)
                dur_h = parse_age_hours(first_seen)
                new_sold.append({
                    "listing_id": lid,
                    "title": str(old_rec.get("title") or t("shop.unknown_item")),
                    "tab_name": str(old_rec.get("tab_name") or t("shop.default_tab")),
                    "listed_exalted": float(old_rec.get("listed_exalted") or 0.0),
                    "listed_raw": str(old_rec.get("listed_raw") or ""),
                    "first_seen": first_seen,
                    "sold_detected_at": now_iso,
                    "duration_hours": round(dur_h, 2) if dur_h is not None else None,
                    "duration_text": _format_duration_hours(dur_h),
                    "speed_hint": _sell_speed_hint(dur_h),
                    "craft_cost_exalted": None,
                    "item_class": str(old_rec.get("item_class") or ""),
                    "divine_rate_at_sale": round(float(divine_rate or 0.0), 4),
                })

        cap = max(1, int(self.max_sold_history))
        combined_sold = (new_sold + prev_sold_raw)[:cap]
        all_snaps[key] = {
            "updated_at": now_iso,
            "active": new_active,
            "sold": combined_sold,
        }
        self._save_snapshots(all_snaps)

        return [self._event_from_dict(s) for s in combined_sold]

    def load_cached_sold_events(self, account_name: str, league_override: str | None = None) -> list[SoldShopEvent]:
        league = self.economy.resolve_league(league_override or self.config.league)
        all_snaps = self._load_snapshots()
        key = f"{league}::{account_name.strip().lower()}"
        bucket = all_snaps.get(key) or {}
        return [self._event_from_dict(s) for s in (bucket.get("sold") or [])]

    def update_sale_craft_cost(
        self,
        league: str,
        account: str,
        listing_id: str,
        cost_ex: float | None,
    ) -> bool:
        """Persist an editable craft cost (in Exalted) for a recorded sale event."""
        if not listing_id:
            return False
        acct_norm = account.strip().lower()
        all_snaps = self._load_snapshots()
        raw_key = f"{league}::{acct_norm}"
        if raw_key in all_snaps:
            key = raw_key
        else:
            resolved = self.economy.resolve_league(league or self.config.league)
            key = f"{resolved}::{acct_norm}"
        bucket = all_snaps.get(key)
        if not isinstance(bucket, dict):
            return False
        sold_list = bucket.get("sold")
        if not isinstance(sold_list, list):
            return False

        updated = False
        new_cost = None if cost_ex is None else round(max(0.0, float(cost_ex)), 2)
        for rec in sold_list:
            if isinstance(rec, dict) and str(rec.get("listing_id") or "") == listing_id:
                rec["craft_cost_exalted"] = new_cost
                updated = True
                break
        if updated:
            self._save_snapshots(all_snaps)
        return updated

    def _instant_market_price(
        self,
        league: str,
        audit: ShopItemAudit,
    ) -> tuple[float | None, str, str]:
        """Ekonomi verisiyle (poe.ninja veya poe2db.tw) Unique/Rune/Currency/Tablet eşyaları anında fiyatlar."""
        item = audit.item
        if item.unidentified and item.rarity == "Unique":
            cands = self.economy.lookup_unidentified_unique(league, item.base_type)
            if len(cands) == 1:
                src = cands[0].source or "poe.ninja"
                return cands[0].exalted_value, src, t("shop.note.unid_single", name=cands[0].name)
            if len(cands) > 1:
                vals = sorted(c.exalted_value for c in cands if c.exalted_value > 0)
                if vals:
                    mid = round(vals[len(vals) // 2], 1)
                    src = cands[0].source or "poe.ninja"
                    return mid, src, t("shop.note.unid_multi", count=len(cands), lo=vals[0], hi=vals[-1])
            return None, "pending", ""

        is_lookup_eligible = (
            item.rarity in ("Unique", "Currency")
            or item.item_class in (
                "Runes",
                "Soul Cores",
                "Socketable",
                "Stackable Currency",
                "Precursor Tablets",
                "Waystones",
                "Charms",
                "Life Flasks",
                "Mana Flasks",
                "Jewels",
            )
            or (item.rarity == "Normal" and ("Rune" in item.base_type or "Soul Core" in item.base_type))
        )
        if not is_lookup_eligible:
            return None, "pending", ""

        quote_obj = self.economy.lookup_item(league, item)
        if quote_obj and quote_obj.exalted_value > 0:
            note = t("shop.note.unique_avg") if item.rarity == "Unique" else ""
            src = quote_obj.source or "poe.ninja"
            return round(quote_obj.exalted_value, 2), src, note
        return None, "pending", ""

    def scan_shop(
        self,
        account_name: str,
        league_override: str | None = None,
        max_items: int = 50,
    ) -> ShopScanResult:
        acct = account_name.strip()
        league = self.economy.resolve_league(league_override or self.config.league)
        self.economy.ensure_loaded(league, include_all_categories=False)
        rates = self.economy.get_rates(league)

        shop_url = build_trade_site_url(league, build_account_shop_query(acct or ""))
        if not acct:
            return ShopScanResult(
                account_name="",
                league=league,
                shop_trade_url=shop_url,
                error=t("trade.enter_account"),
            )

        self.trade.set_poesessid(self.config.poesessid)
        raw = self.trade.fetch_account_listings(league, acct, rates, max_items=max_items)
        if raw.get("error"):
            return ShopScanResult(
                account_name=acct,
                league=league,
                shop_trade_url=str(raw.get("shop_trade_url") or shop_url),
                sold_events=self.load_cached_sold_events(acct, league_override=league),
                error=str(raw["error"]),
            )

        audits: list[ShopItemAudit] = []
        tabs_seen: list[str] = []
        for entry in raw.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            listing_obj = entry.get("listing") or {}
            item_obj = entry.get("item") or {}
            price_obj = listing_obj.get("price") or {}
            try:
                amount = float(price_obj.get("amount") or 0.0)
            except (TypeError, ValueError):
                amount = 0.0
            currency = normalize_currency_alias(str(price_obj.get("currency") or "exalted"))
            listed_ex = convert_to_exalted(amount, currency, rates) if amount > 0 else 0.0

            stash = listing_obj.get("stash") or {}
            tab_name = str(stash.get("name") or t("shop.default_tab"))
            if tab_name not in tabs_seen:
                tabs_seen.append(tab_name)

            indexed = str(listing_obj.get("indexed") or "")
            age_hours = parse_age_hours(indexed)
            age_text = _format_age(indexed)
            fee = listing_obj.get("fee")
            method = str(listing_obj.get("method") or "")
            sale_type = (
                "securable"
                if (fee is not None or method == "securable" or listing_obj.get("status") == "securable")
                else "whisper"
            )

            parsed_item = parse_trade_api_item(item_obj, listing_obj)
            filter_rows = self.matcher.build_filter_rows(parsed_item, min_roll_ratio=self.config.min_roll_ratio)
            use_base = parsed_item.rarity in ("Unique", "Normal") or not parsed_item.item_class
            q_payload = self.matcher.build_trade_query(
                parsed_item,
                filter_rows,
                use_base_type=use_base,
                match_all=False,
                instant_only=self.config.instant_buyout_only,
                rarity_filter="unique" if parsed_item.rarity == "Unique" else None,
            )
            item_trade_url = build_trade_site_url(league, q_payload)

            audit = ShopItemAudit(
                listing_id=str(entry.get("id") or ""),
                tab_name=tab_name,
                item=parsed_item,
                listed_amount=amount,
                listed_currency=currency,
                listed_exalted=listed_ex,
                stash_x=_safe_int(stash.get("x")),
                stash_y=_safe_int(stash.get("y")),
                indexed=indexed,
                age_hours=age_hours,
                age_text=age_text,
                sale_type=sale_type,
                gold_fee=_safe_int(fee),
                trade_url=item_trade_url,
                stale=(age_hours is not None and age_hours >= 48.0),
            )

            market_ex, src, note = self._instant_market_price(league, audit)
            verdict, verdict_lbl, diff_pct, suggested, is_stale = evaluate_pricing_verdict(
                audit.listed_exalted,
                market_ex,
                audit.age_hours,
            )
            audit.market_exalted = market_ex
            audit.market_source = src
            audit.verdict = verdict  # type: ignore[assignment]
            audit.verdict_label = verdict_lbl
            audit.diff_pct = diff_pct
            audit.suggested_exalted = suggested
            audit.stale = is_stale
            audit.note = note
            audits.append(audit)

        total_listed = int(raw.get("total") or len(audits))
        sold_events = self._update_snapshots(
            league,
            acct,
            audits,
            total_listed=total_listed,
            divine_rate=rates.exalted_per_divine,
        )

        return ShopScanResult(
            account_name=acct,
            league=league,
            total_listed=total_listed,
            items=audits,
            sold_events=sold_events,
            tabs=tabs_seen,
            shop_trade_url=str(raw.get("shop_trade_url") or shop_url),
            warning=raw.get("warning"),
        )

    def audit_item_live(
        self,
        audit: ShopItemAudit,
        league: str,
        rates: CurrencyRates,
        account_name: str = "",
    ) -> ShopItemAudit:
        """Tek bir dükkan eşyası için Trade2 üzerinden rakip ilanları çekip fiyatını kıyaslar."""
        self.trade.set_poesessid(self.config.poesessid)
        item = audit.item
        filter_rows = self.matcher.build_filter_rows(item, min_roll_ratio=self.config.min_roll_ratio)
        use_base = item.rarity in ("Unique", "Normal") or not item.item_class
        payload = self.matcher.build_trade_query(
            item,
            filter_rows,
            use_base_type=use_base,
            match_all=False,
            instant_only=self.config.instant_buyout_only,
            rarity_filter="unique" if item.rarity == "Unique" else None,
        )
        res = self.trade.search_and_fetch(
            league,
            payload,
            rates,
            max_listings=10,
            exclude_account=account_name or self.config.account_name,
        )
        audit.trade_url = res.trade_url
        if res.error:
            audit.note = res.error
            return audit

        audit.market_sample_size = res.unique_seller_count
        if res.median_exalted is not None and res.median_exalted > 0:
            audit.market_exalted = res.median_exalted
            audit.market_source = "trade2"
            verdict, lbl, diff_pct, suggested, is_stale = evaluate_pricing_verdict(
                audit.listed_exalted,
                res.median_exalted,
                audit.age_hours,
            )
            audit.verdict = verdict  # type: ignore[assignment]
            audit.verdict_label = lbl
            audit.diff_pct = diff_pct
            audit.suggested_exalted = suggested
            audit.stale = is_stale
            audit.note = res.warning or t("shop.note.sellers_median", count=res.unique_seller_count)
        else:
            audit.market_source = "none"
            audit.note = res.warning or t("shop.note.no_similar")
        return audit
