"""Path of Exile 2 ekonomi API istemcisi (poe.ninja + poe2scout fallback)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from .config import get_cache_dir
from .i18n import category_label
from .models import CurrencyRates, EconomyQuote, ParsedItem

POE_NINJA_BASE = "https://poe.ninja/poe2/api/economy"
POE2SCOUT_BASE = "https://api.poe2scout.com/poe2"

CORE_EXCHANGE_CATEGORIES: tuple[str, ...] = (
    "Currency",
    "Runes",
    "SoulCores",
    "Fragments",
    "Essences",
    "Ritual",
    "Breach",
    "Delirium",
    "Abyss",
)

ALL_EXCHANGE_CATEGORIES: tuple[str, ...] = CORE_EXCHANGE_CATEGORIES + (
    "Expedition",
    "UncutGems",
    "LineageSupportGems",
    "Idols",
    "Verisium",
    "Forgemarks",
)

CORE_STASH_CATEGORIES: tuple[str, ...] = (
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueCharms",
    "UniqueJewels",
)

ALL_STASH_CATEGORIES: tuple[str, ...] = CORE_STASH_CATEGORIES + (
    "UniqueSanctumRelics",
    "UniqueTablets",
    "PrecursorTablets",
)

CATEGORY_LABELS_TR: dict[str, str] = {
    "Currency": "Currency (Birimler)",
    "Runes": "Runelar",
    "SoulCores": "Soul Core'lar",
    "Fragments": "Fragmentler",
    "Essences": "Essence'ler",
    "Ritual": "Omen'ler (Ritual)",
    "Breach": "Catalyst'ler (Breach)",
    "Delirium": "Liquid Emotion'lar",
    "Expedition": "Expedition",
    "UncutGems": "Uncut Gem'ler",
    "LineageSupportGems": "Lineage Gem'ler",
    "Abyss": "Abyssal Bone'lar",
    "Idols": "Idol'lar",
    "Verisium": "Verisium",
    "Forgemarks": "Forgemark & Bloodmark",
    "UniqueWeapons": "Unique Silahlar",
    "UniqueArmours": "Unique Zırhlar",
    "UniqueAccessories": "Unique Takılar",
    "UniqueFlasks": "Unique Flask'lar",
    "UniqueCharms": "Unique Charm'lar",
    "UniqueJewels": "Unique Jewel'lar",
    "UniqueSanctumRelics": "Unique Relic'ler",
    "UniqueTablets": "Unique Tablet'ler",
    "PrecursorTablets": "Precursor Tablet'ler",
}


def get_category_label(category: str, lang: str | None = None) -> str:
    return category_label(category, lang=lang)

_TRADE_CURRENCY_ALIASES: dict[str, list[str]] = {
    "exalted": ["exalted", "exalt", "exa", "exalted-orb"],
    "divine": ["divine", "div", "divine-orb"],
    "chaos": ["chaos", "chaos-orb"],
    "orb-of-alchemy": ["alch", "alchemy", "orb-of-alchemy"],
    "regal-orb": ["regal", "regal-orb"],
    "vaal-orb": ["vaal", "vaal-orb"],
    "orb-of-annulment": ["annul", "orb-of-annulment"],
    "orb-of-chance": ["chance", "orb-of-chance"],
    "mirror-of-kalandra": ["mirror", "mirror-of-kalandra"],
    "gemcutters-prism": ["gcp", "gemcutters-prism"],
    "artificers-orb": ["artificer", "artificers-orb"],
    "orb-of-augmentation": ["aug", "orb-of-augmentation"],
    "orb-of-transmutation": ["transmute", "orb-of-transmutation"],
    "glassblowers-bauble": ["bauble", "glassblowers-bauble"],
    "armourers-scrap": ["scrap", "armourers-scrap"],
    "blacksmiths-whetstone": ["whetstone", "blacksmiths-whetstone"],
}


def _norm_key(text: str) -> str:
    return " ".join(text.strip().lower().replace("’", "'").split())


class EconomyClient:
    """PoE 2 ekonomi fiyatlarını poe.ninja üzerinden çeker ve Exalted Orb'a normalize eder."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = 1800,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.cache_dir = (cache_dir or get_cache_dir()) / "economy"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl = cache_ttl_seconds
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(
            timeout=10.0,
            headers={
                "User-Agent": "PoE2-Exalt-Overlay/1.0 (desktop-price-checker)",
                "Accept": "application/json",
            },
            follow_redirects=True,
        )
        self._leagues_cache: list[dict[str, str]] = []
        self._leagues_fetched_at: float = 0.0
        self._league_quotes: dict[str, list[EconomyQuote]] = {}
        self._league_rates: dict[str, CurrencyRates] = {}
        self._loaded_categories: dict[str, set[str]] = {}

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _safe_slug(self, value: str) -> str:
        return "".join(c if c.isalnum() or c in "-_" else "_" for c in value)

    def _cache_file(self, league: str, kind: str, category: str) -> Path:
        return self.cache_dir / f"{self._safe_slug(league)}__{kind}__{category}.json"

    def _fetch_json_cached(
        self,
        url: str,
        cache_file: Path,
        force_refresh: bool = False,
    ) -> dict[str, Any] | list[Any] | None:
        now = time.time()
        cached_obj: dict[str, Any] | None = None
        if cache_file.exists():
            try:
                cached_obj = json.loads(cache_file.read_text(encoding="utf-8"))
                fetched_at = float(cached_obj.get("fetched_at", 0.0))
                if not force_refresh and (now - fetched_at) < self.cache_ttl and "payload" in cached_obj:
                    return cached_obj["payload"]
            except Exception:
                cached_obj = None

        headers: dict[str, str] = {}
        if cached_obj and cached_obj.get("etag"):
            headers["If-None-Match"] = str(cached_obj["etag"])

        try:
            resp = self.http.get(url, headers=headers)
            if resp.status_code == 304 and cached_obj and "payload" in cached_obj:
                cached_obj["fetched_at"] = now
                cache_file.write_text(json.dumps(cached_obj), encoding="utf-8")
                return cached_obj["payload"]
            if resp.status_code == 200:
                payload = resp.json()
                wrapper = {
                    "fetched_at": now,
                    "etag": resp.headers.get("ETag", ""),
                    "payload": payload,
                }
                cache_file.write_text(json.dumps(wrapper), encoding="utf-8")
                return payload
        except Exception:
            pass

        if cached_obj and "payload" in cached_obj:
            return cached_obj["payload"]
        return None

    def get_leagues(self, force_refresh: bool = False) -> list[dict[str, str]]:
        """Aktif PoE 2 lig listesini döndürür (ilk sıra güncel challenge ligi)."""
        now = time.time()
        if not force_refresh and self._leagues_cache and (now - self._leagues_fetched_at) < self.cache_ttl:
            return list(self._leagues_cache)

        cache_file = self.cache_dir / "leagues.json"
        data = self._fetch_json_cached(f"{POE_NINJA_BASE}/leagues", cache_file, force_refresh=force_refresh)
        leagues: list[dict[str, str]] = []
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and entry.get("id"):
                    leagues.append({
                        "id": str(entry["id"]),
                        "name": str(entry.get("name") or entry["id"]),
                    })

        if not leagues:
            # poe2scout fallback
            scout_file = self.cache_dir / "leagues_scout.json"
            scout_data = self._fetch_json_cached(f"{POE2SCOUT_BASE}/leagues", scout_file, force_refresh=force_refresh)
            if isinstance(scout_data, list):
                current = [x for x in scout_data if x.get("IsCurrent")]
                others = [x for x in scout_data if not x.get("IsCurrent")]
                for entry in current + others:
                    val = entry.get("Value")
                    if val:
                        leagues.append({"id": str(val), "name": str(val)})

        if not leagues:
            leagues = [
                {"id": "Conquerors of Wraeclast", "name": "Conquerors of Wraeclast"},
                {"id": "Standard", "name": "Standard"},
                {"id": "Hardcore", "name": "Hardcore"},
            ]

        self._leagues_cache = leagues
        self._leagues_fetched_at = now
        return list(leagues)

    def resolve_league(self, configured_league: str) -> str:
        """'auto' ayarını güncel challenge ligine çözer."""
        leagues = self.get_leagues()
        if not configured_league or configured_league.lower() == "auto":
            return leagues[0]["id"] if leagues else "Standard"
        for lg in leagues:
            if lg["id"].lower() == configured_league.lower():
                return lg["id"]
        return configured_league

    def _compute_core_multipliers(self, core: dict[str, Any], fallback_exalt_per_divine: float = 0.0) -> tuple[float, float, float]:
        primary = str(core.get("primary") or "exalted").lower()
        rates = core.get("rates") or {}

        exalt_per_primary = 1.0 if primary == "exalted" else float(rates.get("exalted") or 0.0)
        chaos_per_primary = 1.0 if primary == "chaos" else float(rates.get("chaos") or 0.0)
        divine_per_primary = 1.0 if primary == "divine" else float(rates.get("divine") or 0.0)

        if exalt_per_primary <= 0 and primary == "divine" and fallback_exalt_per_divine > 0:
            exalt_per_primary = fallback_exalt_per_divine

        return exalt_per_primary, divine_per_primary, chaos_per_primary

    def _parse_exchange_payload(
        self,
        data: dict[str, Any],
        category: str,
        rates_acc: dict[str, float],
        fallback_exalt_per_divine: float = 0.0,
    ) -> tuple[list[EconomyQuote], float, float]:
        core = data.get("core") or {}
        exalt_per_primary, divine_per_primary, chaos_per_primary = self._compute_core_multipliers(
            core, fallback_exalt_per_divine=fallback_exalt_per_divine
        )

        primary = str(core.get("primary") or "exalted").lower()
        core_rates = core.get("rates") or {}

        items_meta: dict[str, dict[str, Any]] = {}
        for item_obj in core.get("items") or []:
            if isinstance(item_obj, dict) and item_obj.get("id"):
                items_meta[str(item_obj["id"])] = item_obj
        for item_obj in data.get("items") or []:
            if isinstance(item_obj, dict) and item_obj.get("id"):
                items_meta[str(item_obj["id"])] = item_obj

        quotes: list[EconomyQuote] = []
        seen_ids: set[str] = set()

        for line in data.get("lines") or []:
            if not isinstance(line, dict):
                continue
            item_id = str(line.get("id") or "")
            if not item_id:
                continue
            meta = items_meta.get(item_id, {})
            name = str(meta.get("name") or item_id.replace("-", " ").title())
            primary_val = float(line.get("primaryValue") or 0.0)
            exalted_val = round(primary_val * exalt_per_primary, 4) if exalt_per_primary > 0 else 0.0
            divine_val = round(primary_val * divine_per_primary, 4) if divine_per_primary > 0 else 0.0
            chaos_val = round(primary_val * chaos_per_primary, 4) if chaos_per_primary > 0 else 0.0

            spark = line.get("sparkline") or {}
            change_7d = spark.get("totalChange") if isinstance(spark, dict) else None
            spark_data = list(spark.get("data") or []) if isinstance(spark, dict) else []
            vol_primary = line.get("volumePrimaryValue")
            vol_ex = round(float(vol_primary) * exalt_per_primary, 2) if (vol_primary is not None and exalt_per_primary > 0) else None

            quotes.append(
                EconomyQuote(
                    name=name,
                    base_type=name,
                    category=category,
                    exalted_value=exalted_val,
                    divine_value=divine_val,
                    chaos_value=chaos_val,
                    change_7d=float(change_7d) if change_7d is not None else None,
                    sparkline=spark_data,
                    volume_exalted=vol_ex,
                    icon_url=str(meta.get("image") or ""),
                    source="poe.ninja",
                )
            )
            seen_ids.add(item_id)
            if exalted_val > 0:
                rates_acc[item_id] = exalted_val
                details_id = str(meta.get("detailsId") or "")
                if details_id:
                    rates_acc[details_id] = exalted_val

        # core.items (Divine Orb, Exalted Orb, Chaos Orb) her zaman indekslensin
        if category == "Currency":
            for core_item in core.get("items") or []:
                if not isinstance(core_item, dict):
                    continue
                cid = str(core_item.get("id") or "")
                cname = str(core_item.get("name") or cid.title())
                if not cid:
                    continue
                if cid == primary:
                    pval = 1.0
                else:
                    r = float(core_rates.get(cid) or 0.0)
                    pval = (1.0 / r) if r > 0 else 0.0

                exalted_val = 1.0 if cid == "exalted" else (round(pval * exalt_per_primary, 4) if exalt_per_primary > 0 else 0.0)
                divine_val = 1.0 if cid == "divine" else (round(pval * divine_per_primary, 4) if divine_per_primary > 0 else 0.0)
                chaos_val = 1.0 if cid == "chaos" else (round(pval * chaos_per_primary, 4) if chaos_per_primary > 0 else 0.0)

                if exalted_val > 0:
                    rates_acc[cid] = exalted_val
                    details_id = str(core_item.get("detailsId") or "")
                    if details_id:
                        rates_acc[details_id] = exalted_val

                if cid not in seen_ids:
                    quotes.append(
                        EconomyQuote(
                            name=cname,
                            base_type=cname,
                            category="Currency",
                            exalted_value=exalted_val,
                            divine_value=divine_val,
                            chaos_value=chaos_val,
                            icon_url=str(core_item.get("image") or ""),
                            source="poe.ninja",
                        )
                    )
                    seen_ids.add(cid)

        ex_per_div = exalt_per_primary if primary == "divine" else (
            exalt_per_primary / divine_per_primary if divine_per_primary > 0 else 0.0
        )
        ex_per_chaos = exalt_per_primary if primary == "chaos" else (
            exalt_per_primary / chaos_per_primary if chaos_per_primary > 0 else 0.0
        )
        return quotes, ex_per_div, ex_per_chaos

    def _parse_stash_payload(
        self,
        data: dict[str, Any],
        category: str,
        fallback_exalt_per_divine: float = 0.0,
    ) -> list[EconomyQuote]:
        core = data.get("core") or {}
        exalt_per_primary, divine_per_primary, chaos_per_primary = self._compute_core_multipliers(
            core, fallback_exalt_per_divine=fallback_exalt_per_divine
        )
        quotes: list[EconomyQuote] = []
        for line in data.get("lines") or []:
            if not isinstance(line, dict):
                continue
            name = str(line.get("name") or "")
            base_type = str(line.get("baseType") or name)
            if not name:
                continue
            primary_val = float(line.get("primaryValue") or 0.0)
            exalted_val = round(primary_val * exalt_per_primary, 4) if exalt_per_primary > 0 else 0.0
            divine_val = round(primary_val * divine_per_primary, 4) if divine_per_primary > 0 else 0.0
            chaos_val = round(primary_val * chaos_per_primary, 4) if chaos_per_primary > 0 else 0.0

            spark = line.get("sparkLine") or line.get("sparkline") or {}
            change_7d = spark.get("totalChange") if isinstance(spark, dict) else None
            spark_data = list(spark.get("data") or []) if isinstance(spark, dict) else []

            quotes.append(
                EconomyQuote(
                    name=name,
                    base_type=base_type,
                    category=category,
                    exalted_value=exalted_val,
                    divine_value=divine_val,
                    chaos_value=chaos_val,
                    change_7d=float(change_7d) if change_7d is not None else None,
                    sparkline=spark_data,
                    listing_count=int(line["listingCount"]) if line.get("listingCount") is not None else None,
                    corrupted=bool(line.get("corrupted", False)),
                    icon_url=str(line.get("icon") or ""),
                    source="poe.ninja",
                    variant=str(line.get("variant") or ""),
                )
            )
        return quotes

    def ensure_loaded(
        self,
        league: str,
        include_all_categories: bool = False,
        force_refresh: bool = False,
    ) -> None:
        """Seçili lig için ekonomi verilerini yükler (önbellekli)."""
        resolved = self.resolve_league(league)
        loaded_set = self._loaded_categories.setdefault(resolved, set())
        ex_cats = ALL_EXCHANGE_CATEGORIES if include_all_categories else CORE_EXCHANGE_CATEGORIES
        st_cats = ALL_STASH_CATEGORIES if include_all_categories else CORE_STASH_CATEGORIES

        if not force_refresh and all(c in loaded_set for c in (*ex_cats, *st_cats)):
            return

        existing = [
            q for q in self._league_quotes.get(resolved, [])
            if q.category not in set((*ex_cats, *st_cats)) or (not force_refresh and q.category in loaded_set)
        ]
        rates_obj = self._league_rates.get(resolved) or CurrencyRates(league=resolved)
        rates_acc = dict(rates_obj.currency_to_exalted)
        rates_acc["exalted"] = 1.0

        new_quotes: list[EconomyQuote] = list(existing)
        encoded_league = quote(resolved)

        # İlk olarak Currency yüklenerek güncel Divine/Chaos -> Exalt kuru çıkarılır
        for cat in ex_cats:
            if not force_refresh and cat in loaded_set:
                continue
            url = f"{POE_NINJA_BASE}/exchange/current/overview?league={encoded_league}&type={cat}"
            payload = self._fetch_json_cached(
                url,
                self._cache_file(resolved, "exchange", cat),
                force_refresh=force_refresh,
            )
            if isinstance(payload, dict):
                qs, ex_div, ex_chaos = self._parse_exchange_payload(
                    payload,
                    cat,
                    rates_acc,
                    fallback_exalt_per_divine=rates_obj.exalted_per_divine,
                )
                new_quotes.extend(qs)
                if cat == "Currency" or rates_obj.exalted_per_divine <= 0:
                    if ex_div > 0:
                        rates_obj.exalted_per_divine = round(ex_div, 2)
                    if ex_chaos > 0:
                        rates_obj.exalted_per_chaos = round(ex_chaos, 2)
                loaded_set.add(cat)

        for cat in st_cats:
            if not force_refresh and cat in loaded_set:
                continue
            url = f"{POE_NINJA_BASE}/stash/current/item/overview?league={encoded_league}&type={cat}"
            payload = self._fetch_json_cached(
                url,
                self._cache_file(resolved, "stash", cat),
                force_refresh=force_refresh,
            )
            if isinstance(payload, dict):
                qs = self._parse_stash_payload(
                    payload,
                    cat,
                    fallback_exalt_per_divine=rates_obj.exalted_per_divine,
                )
                new_quotes.extend(qs)
                loaded_set.add(cat)

        # Trade2 kısa para birimi kodlarını eşle
        for ninja_key, aliases in _TRADE_CURRENCY_ALIASES.items():
            val = rates_acc.get(ninja_key)
            if val and val > 0:
                for alias in aliases:
                    rates_acc[alias] = val
        if rates_obj.exalted_per_divine > 0:
            rates_acc["divine"] = rates_obj.exalted_per_divine
            rates_acc["div"] = rates_obj.exalted_per_divine
        if rates_obj.exalted_per_chaos > 0:
            rates_acc["chaos"] = rates_obj.exalted_per_chaos
        rates_acc["exalted"] = 1.0
        rates_acc["exalt"] = 1.0
        rates_acc["exa"] = 1.0

        rates_obj.currency_to_exalted = rates_acc
        rates_obj.fetched_at = time.time()

        self._league_rates[resolved] = rates_obj
        self._league_quotes[resolved] = new_quotes

    def get_rates(self, league: str) -> CurrencyRates:
        resolved = self.resolve_league(league)
        self.ensure_loaded(resolved, include_all_categories=False)
        return self._league_rates.get(resolved) or CurrencyRates(league=resolved, currency_to_exalted={"exalted": 1.0})

    def get_all_quotes(self, league: str, include_all: bool = False) -> list[EconomyQuote]:
        resolved = self.resolve_league(league)
        self.ensure_loaded(resolved, include_all_categories=include_all)
        return list(self._league_quotes.get(resolved, []))

    def lookup_item(self, league: str, item: ParsedItem) -> EconomyQuote | None:
        """Ayrıştırılmış bir eşyayı poe.ninja fiyat listesinde arar."""
        resolved = self.resolve_league(league)
        self.ensure_loaded(resolved, include_all_categories=False)
        quotes = self._league_quotes.get(resolved, [])

        target_name = _norm_key(item.name or item.base_type)
        target_base = _norm_key(item.base_type)
        if not target_name and not target_base:
            return None

        def _find(qlist: list[EconomyQuote]) -> EconomyQuote | None:
            if item.rarity == "Unique":
                exact = [
                    q for q in qlist
                    if q.category.startswith("Unique")
                    and _norm_key(q.name) == target_name
                    and (not target_base or _norm_key(q.base_type) == target_base)
                ]
                if not exact:
                    exact = [
                        q for q in qlist
                        if q.category.startswith("Unique") and _norm_key(q.name) == target_name
                    ]
                if exact:
                    corr_match = [q for q in exact if q.corrupted == item.corrupted]
                    pool = corr_match or [q for q in exact if not q.corrupted] or exact
                    # En yüksek listing sayısına sahip varyantı öne al
                    pool.sort(key=lambda x: (x.listing_count or 0, x.exalted_value), reverse=True)
                    return pool[0]
                return None

            # Currency / Rune / Soul Core / Fragment / Essence / Gem
            candidates = [
                q for q in qlist
                if not q.category.startswith("Unique")
                and (_norm_key(q.name) == target_name or _norm_key(q.name) == target_base)
            ]
            if not candidates and target_name.endswith("s"):
                singular = target_name[:-1]
                candidates = [
                    q for q in qlist
                    if not q.category.startswith("Unique") and _norm_key(q.name) == singular
                ]
            if candidates:
                return candidates[0]
            return None

        match = _find(quotes)
        if match is None:
            # İkincil kategorileri de yükleyip tekrar dene (UncutGems, Abyss, Idols vb.)
            self.ensure_loaded(resolved, include_all_categories=True)
            match = _find(self._league_quotes.get(resolved, []))
        return match

    def lookup_unidentified_unique(self, league: str, base_type: str) -> list[EconomyQuote]:
        """Tanımsız (Unidentified) bir Unique tabanının tüm olası Unique fiyatlarını döndürür."""
        resolved = self.resolve_league(league)
        self.ensure_loaded(resolved, include_all_categories=False)
        target = _norm_key(base_type)
        matches: dict[str, EconomyQuote] = {}
        for q in self._league_quotes.get(resolved, []):
            if not q.category.startswith("Unique"):
                continue
            if _norm_key(q.base_type) == target:
                existing = matches.get(q.name)
                if existing is None or (existing.corrupted and not q.corrupted):
                    matches[q.name] = q
        return sorted(matches.values(), key=lambda x: x.exalted_value, reverse=True)

    def search_market(
        self,
        league: str,
        query: str = "",
        category: str | None = None,
        include_all: bool = False,
    ) -> list[EconomyQuote]:
        """Piyasa gezgini ve hızlı arama için isim/kategori filtreler."""
        resolved = self.resolve_league(league)
        self.ensure_loaded(resolved, include_all_categories=include_all)
        quotes = self._league_quotes.get(resolved, [])
        q_norm = _norm_key(query)
        results: list[EconomyQuote] = []
        for q in quotes:
            if category and category != "ALL" and q.category != category:
                continue
            if q_norm:
                if q_norm not in _norm_key(q.name) and q_norm not in _norm_key(q.base_type):
                    continue
            results.append(q)
        results.sort(key=lambda x: x.exalted_value, reverse=True)
        return results
