"""PoE 2 Merchant Shop / Public Stash ilan takibi, piyasa kıyaslama ve satış hızı modülü."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import AppConfig, get_config_dir
from .economy_client import EconomyClient
from .item_parser import normalize_currency_alias, parse_trade_api_item
from .models import (
    CurrencyRates,
    ShopItemAudit,
    ShopScanResult,
    SoldShopEvent,
)
from .stat_matcher import StatMatcher, build_trade_site_url
from .trade_client import (
    Trade2Client,
    _format_age,
    build_account_shop_query,
    convert_to_exalted,
    parse_age_hours,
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
            return "stale", "Bayat İlan (>48sa)", None, None, True
        return "pending", "Kıyasla", None, None, False

    diff_pct = round(((listed_exalted - market_exalted) / market_exalted) * 100.0, 1)
    suggested = float(int(round(market_exalted))) if market_exalted >= 10 else round(market_exalted, 1)

    if diff_pct <= -35.0:
        return "very_low", "Çok Düşük!", diff_pct, suggested, stale
    if diff_pct <= -15.0:
        return "low", "Düşük", diff_pct, suggested, stale
    if diff_pct <= 15.0:
        return "fair", "İdeal", diff_pct, suggested, stale
    if diff_pct <= 40.0:
        return "high", "Biraz Pahalı", diff_pct, suggested, stale
    return "very_high", "Çok Pahalı", diff_pct, suggested, stale


def _format_duration_hours(hours: float | None) -> str:
    if hours is None or hours < 0:
        return "?"
    mins = hours * 60.0
    if mins < 1.0:
        return "<1dk"
    if mins < 60.0:
        return f"{int(round(mins))}dk"
    if hours < 24.0:
        return f"{hours:.1f}sa"
    return f"{hours / 24.0:.1f}g"


def _sell_speed_hint(duration_hours: float | None) -> str:
    if duration_hours is None:
        return "Listeden kalktı (satılmış olabilir)"
    if duration_hours < 0.25:
        return "Çok hızlı gitti! Ucuza koymuş olabilirsin"
    if duration_hours < 2.0:
        return "Hızlı satıldı — iyi talep"
    if duration_hours < 24.0:
        return "Normal sürede satıldı"
    return "Uzun sürede satıldı / kaldırıldı"


class ShopTracker:
    """Kullanıcının PoE 2 Merchant Shop ve Public Stash ilanlarını analiz eder."""

    def __init__(
        self,
        config: AppConfig,
        economy: EconomyClient,
        matcher: StatMatcher,
        trade: Trade2Client,
        snapshot_path: Path | None = None,
    ) -> None:
        self.config = config
        self.economy = economy
        self.matcher = matcher
        self.trade = trade
        self.snapshot_path = snapshot_path or (get_config_dir() / "shop_snapshots.json")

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
        self.snapshot_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _update_snapshots(
        self,
        league: str,
        account_name: str,
        audits: list[ShopItemAudit],
        total_listed: int,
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
            new_active[a.listing_id] = {
                "title": a.item.display_title,
                "tab_name": a.tab_name,
                "listed_exalted": a.listed_exalted,
                "listed_raw": f"{amt_txt} {a.listed_currency}".strip(),
                "indexed": a.indexed,
                "first_seen": first_seen,
            }

        new_sold: list[dict[str, Any]] = []
        # Eğer tüm ilanlar kapsandıysa (cap aşımı yoksa) listeden eksilenleri satılmış say
        if prev_active and total_listed <= len(audits):
            for lid, old_rec in prev_active.items():
                if lid in new_active:
                    continue
                first_seen = str(old_rec.get("first_seen") or old_rec.get("indexed") or now_iso)
                dur_h = parse_age_hours(first_seen)
                new_sold.append({
                    "listing_id": lid,
                    "title": str(old_rec.get("title") or "Bilinmeyen Eşya"),
                    "tab_name": str(old_rec.get("tab_name") or "Dükkan"),
                    "listed_exalted": float(old_rec.get("listed_exalted") or 0.0),
                    "listed_raw": str(old_rec.get("listed_raw") or ""),
                    "first_seen": first_seen,
                    "sold_detected_at": now_iso,
                    "duration_hours": round(dur_h, 2) if dur_h is not None else None,
                    "duration_text": _format_duration_hours(dur_h),
                    "speed_hint": _sell_speed_hint(dur_h),
                })

        combined_sold = (new_sold + prev_sold_raw)[:50]
        all_snaps[key] = {
            "updated_at": now_iso,
            "active": new_active,
            "sold": combined_sold,
        }
        self._save_snapshots(all_snaps)

        events: list[SoldShopEvent] = []
        for s in combined_sold:
            events.append(
                SoldShopEvent(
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
                )
            )
        return events

    def load_cached_sold_events(self, account_name: str, league_override: str | None = None) -> list[SoldShopEvent]:
        league = self.economy.resolve_league(league_override or self.config.league)
        all_snaps = self._load_snapshots()
        key = f"{league}::{account_name.strip().lower()}"
        bucket = all_snaps.get(key) or {}
        events: list[SoldShopEvent] = []
        for s in bucket.get("sold") or []:
            events.append(
                SoldShopEvent(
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
                )
            )
        return events

    def _instant_market_price(
        self,
        league: str,
        audit: ShopItemAudit,
    ) -> tuple[float | None, str, str]:
        """poe.ninja verisiyle Unique/Rune/Currency/Tablet eşyaları anında fiyatlar."""
        item = audit.item
        if item.unidentified and item.rarity == "Unique":
            cands = self.economy.lookup_unidentified_unique(league, item.base_type)
            if len(cands) == 1:
                return cands[0].exalted_value, "poe.ninja", f"Tanımsız taban: {cands[0].name}"
            if len(cands) > 1:
                vals = sorted(c.exalted_value for c in cands if c.exalted_value > 0)
                if vals:
                    mid = round(vals[len(vals) // 2], 1)
                    return mid, "poe.ninja", f"{len(cands)} Unique adayı ({vals[0]:.1f}–{vals[-1]:.1f} Ex)"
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
            note = "Unique ortalaması (roll farklı olabilir)" if item.rarity == "Unique" else ""
            return round(quote_obj.exalted_value, 2), "poe.ninja", note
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
                error="Lütfen PoE hesap adınızı girin (ör. OyuncuAdi#1234).",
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
            tab_name = str(stash.get("name") or "Dükkan")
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
            )
            item_trade_url = build_trade_site_url(league, q_payload)

            audit = ShopItemAudit(
                listing_id=str(entry.get("id") or ""),
                tab_name=tab_name,
                item=parsed_item,
                listed_amount=amount,
                listed_currency=currency,
                listed_exalted=listed_ex,
                stash_x=int(stash["x"]) if stash.get("x") is not None else None,
                stash_y=int(stash["y"]) if stash.get("y") is not None else None,
                indexed=indexed,
                age_hours=age_hours,
                age_text=age_text,
                sale_type=sale_type,
                gold_fee=int(fee) if fee is not None else None,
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
        sold_events = self._update_snapshots(league, acct, audits, total_listed=total_listed)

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
            audit.note = res.warning or f"{res.unique_seller_count} farklı satıcı medyanı"
        else:
            audit.market_source = "none"
            audit.note = res.warning or "Benzer ilan bulunamadı"
        return audit
