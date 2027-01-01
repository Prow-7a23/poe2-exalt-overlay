"""Opportunistic PoECDN base-icon index populated passively from existing API responses.

Zero extra HTTP requests are made: whenever ``trade_client`` or ``economy_client``
already receives an ``icon_url`` alongside item metadata, we record the mapping
into a persistent JSON cache so clipboard-pasted items (which carry no icon URL)
can render real PoE 2 art whenever that unique or base type has been seen before.
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .config import get_cache_dir
from .models import ParsedItem

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"['’`]+")
_POECDN_B64_RE = re.compile(r"/gen/image/([A-Za-z0-9_+=-]+)/")
_NON_ITEM_CATEGORIES = {
    "currency",
    "fragments",
    "runes",
    "soul cores",
    "essences",
    "omens",
    "catalysts",
    "distilled emotions",
    "abyss",
    "expedition",
    "ritual",
    "delirium",
    "breach",
    "uncut gems",
    "lineage supports",
}


def normalize_icon_key(text: str) -> str:
    """Normalize an item name, base type, or class for case-insensitive lookup."""
    s = str(text or "").strip().lower()
    if not s:
        return ""
    s = _PUNCT_RE.sub("", s)
    s = _WS_RE.sub(" ", s)
    return s


def normalize_icon_url(url: str) -> str:
    """Normalize PoECDN relative URLs to HTTPS; reject non-http(s) schemes."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if raw.startswith("//"):
        raw = f"https:{raw}"
    elif raw.startswith("/"):
        raw = f"https://web.poecdn.com{raw}"
    if not (raw.startswith("https://") or raw.startswith("http://")):
        return ""
    return raw


def _looks_like_unique_icon_url(url: str) -> bool:
    """Return True if a poe2db or PoECDN URL points to a Unique item sprite."""
    low = str(url or "").lower()
    if "/uniques/" in low or "/unique/" in low or "uniquecharm" in low:
        return True
    m = _POECDN_B64_RE.search(url)
    if m:
        b64 = m.group(1)
        pad = "=" * ((4 - len(b64) % 4) % 4)
        try:
            decoded = base64.b64decode(b64 + pad).decode("utf-8", errors="ignore").lower()
            if "/uniques/" in decoded or "/unique/" in decoded or "uniquecharm" in decoded:
                return True
        except Exception:
            pass
    return False


def _is_generic_base(name: str) -> bool:
    return not name or len(name) < 2


_BUNDLED_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "base_icons.json"

_BASE_PREFIXES: tuple[str, ...] = (
    "superior ",
    "exceptional ",
    "advanced ",
    "expert ",
    "runeforged ",
    "runemastered ",
    "runefathers ",
    "enriched ",
    "refined ",
    "corrupted ",
    "vaal ",
)

_CLASS_FALLBACK_BASES: dict[str, tuple[str, ...]] = {
    "two hand swords": ("balanced longsword", "greatsword", "bastard sword"),
    "one hand swords": ("broadsword", "shortsword", "commander sword"),
    "helmets": ("hooded mask", "hunter hood", "soldier helm"),
    "body armours": ("leather vest", "colosseum plate", "arcane raiment"),
    "gloves": ("suede bracers", "titan mitts", "ancient gauntlets"),
    "boots": ("rawhide boots", "iron greaves", "bound boots"),
    "rings": ("topaz ring", "iron ring", "sapphire ring"),
    "amulets": ("crimson amulet", "gold amulet"),
    "belts": ("rawhide belt", "heavy belt"),
    "spears": ("hardwood spear", "winged spear"),
    "bows": ("shortbow", "dualstring bow"),
    "crossbows": ("makeshift crossbow", "dyad crossbow"),
    "quarterstaves": ("wrapped quarterstaff", "gothic quarterstaff"),
    "warstaves": ("wrapped quarterstaff", "gothic quarterstaff"),
    "staves": ("ashen staff", "gelid staff"),
    "wands": ("withered wand", "bone wand"),
    "sceptres": ("rattling sceptre", "omen sceptre"),
    "daggers": ("glass shank", "crescent dagger", "obsidian dagger"),
    "claws": ("forked claw", "crude claw", "arced claw"),
    "flails": ("slender flail", "iron flail", "chain flail"),
    "one hand maces": ("wooden club", "smithing hammer"),
    "two hand maces": ("felled greatclub", "oak greathammer"),
    "one hand axes": ("dull hatchet", "battle axe", "bearded axe"),
    "two hand axes": ("splitting greataxe", "savage greataxe", "jagged greataxe"),
    "shields": ("splintered tower shield", "blazon crest shield", "baroque targe"),
    "tower shields": ("splintered tower shield", "blacksteel tower shield", "aged tower shield"),
    "crest shields": ("blazon crest shield", "blacksteel crest shield", "deified crest shield"),
    "targes": ("baroque targe", "aureate targe", "avian targe"),
    "bucklers": ("wooden buckler", "leather buckler"),
    "foci": ("twig focus", "woven focus", "crystal focus"),
    "focus": ("twig focus", "woven focus", "crystal focus"),
    "quivers": ("broadhead quiver", "volant quiver"),
    "life flasks": ("lesser life flask", "ultimate life flask"),
    "mana flasks": ("lesser mana flask", "ultimate mana flask"),
    "charms": ("thawing charm", "topaz charm"),
    "jewels": ("sapphire", "emerald", "ruby"),
    "talismans": ("voltfang talisman", "alpha talisman", "fang talisman"),
}


def _iter_stripped_base_keys(nk_base: str) -> list[str]:
    """Iteratively peel known PoE 2 quality/tier/runeforged prefixes from a normalized base key."""
    results: list[str] = []
    cur = nk_base
    while cur:
        stripped = ""
        for prefix in _BASE_PREFIXES:
            if cur.startswith(prefix):
                candidate = cur[len(prefix) :].strip()
                if candidate and candidate != cur:
                    stripped = candidate
                    break
        if not stripped:
            break
        results.append(stripped)
        cur = stripped
    return results


class BaseIconResolver:
    """Thread-safe persistent mapping from item identity to PoECDN / poe2db icon URL."""

    _VERSION = 1
    _FLUSH_DEBOUNCE_SEC = 1.5
    _MAX_ENTRIES_PER_BUCKET = 2500

    def __init__(self, cache_path: Path | None = None, *, load_bundled: bool | None = None) -> None:
        self._path = cache_path or (get_cache_dir() / "base_icons_index.json")
        self._load_bundled = (cache_path is None) if load_bundled is None else bool(load_bundled)
        self._lock = threading.Lock()
        self._uniques: dict[str, str] = {}
        self._bases: dict[str, str] = {}
        self._classes: dict[str, str] = {}
        self._bundled_uniques: dict[str, str] = {}
        self._bundled_bases: dict[str, str] = {}
        self._bundled_classes: dict[str, str] = {}
        self._dirty = False
        self._last_flush = 0.0
        self._loaded = False

    @property
    def path(self) -> Path:
        return self._path

    def _load_bundled_locked(self) -> None:
        if not self._load_bundled:
            return
        try:
            from .data_updater import resolve_data_file

            cat_path = resolve_data_file("base_icons.json") or _BUNDLED_CATALOG_PATH
            if not cat_path.is_file():
                return
            data = json.loads(cat_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            for bucket_name, target in (
                ("uniques", self._bundled_uniques),
                ("bases", self._bundled_bases),
            ):
                raw_bucket = data.get(bucket_name)
                if isinstance(raw_bucket, dict):
                    target.clear()
                    for k, v in raw_bucket.items():
                        nk = normalize_icon_key(str(k))
                        nv = normalize_icon_url(str(v))
                        if nk and nv:
                            target[nk] = nv
            self._bundled_classes.clear()
            for cls_key, candidates in _CLASS_FALLBACK_BASES.items():
                for cand in candidates:
                    url = self._bundled_bases.get(cand)
                    if url:
                        self._bundled_classes[cls_key] = url
                        break
        except (OSError, ValueError, TypeError):
            pass

    def reload_bundled(self) -> None:
        """Reload bundled/hot-data icon catalog after a hot-data update or rollback."""
        with self._lock:
            self._load_bundled_locked()

    def _ensure_loaded_locked(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self._load_bundled_locked()
        try:
            if not self._path.is_file():
                return
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            for bucket_name, target in (
                ("uniques", self._uniques),
                ("bases", self._bases),
                ("classes", self._classes),
            ):
                raw_bucket = data.get(bucket_name)
                if isinstance(raw_bucket, dict):
                    for k, v in raw_bucket.items():
                        nk = normalize_icon_key(str(k))
                        nv = normalize_icon_url(str(v))
                        if not (nk and nv):
                            continue
                        if bucket_name == "bases" and _looks_like_unique_icon_url(nv):
                            # Auto-heal caches polluted by pre-1.22.0 UniqueArmour/UniqueFlask quotes
                            self._dirty = True
                            continue
                        target[nk] = nv
        except (OSError, ValueError, TypeError):
            pass

    @staticmethod
    def _cap_bucket(bucket: dict[str, str], limit: int) -> None:
        if len(bucket) <= limit:
            return
        overflow = len(bucket) - limit
        for key in list(bucket.keys())[:overflow]:
            bucket.pop(key, None)

    def record(
        self,
        *,
        icon_url: str,
        name: str = "",
        base_type: str = "",
        item_class: str = "",
        rarity: str = "",
        flush: bool = False,
    ) -> bool:
        """Record an observed icon mapping. Returns True if anything changed."""
        norm_url = normalize_icon_url(icon_url)
        if not norm_url:
            return False

        rarity_low = str(rarity or "").strip().lower()
        is_unique_url = _looks_like_unique_icon_url(norm_url)
        is_unique = (rarity_low == "unique") or is_unique_url
        nk_name = normalize_icon_key(name)
        nk_base = normalize_icon_key(base_type)
        nk_cls = normalize_icon_key(item_class)

        changed = False
        should_flush = False
        with self._lock:
            self._ensure_loaded_locked()

            if is_unique and nk_name and self._uniques.get(nk_name) != norm_url:
                self._uniques[nk_name] = norm_url
                self._cap_bucket(self._uniques, self._MAX_ENTRIES_PER_BUCKET)
                changed = True

            # Only store genuine non-unique base artworks inside `bases`
            if nk_base and not _is_generic_base(nk_base) and not is_unique:
                if self._bases.get(nk_base) != norm_url:
                    self._bases[nk_base] = norm_url
                    self._cap_bucket(self._bases, self._MAX_ENTRIES_PER_BUCKET)
                    changed = True

            if nk_cls and not is_unique and nk_cls not in self._classes:
                self._classes[nk_cls] = norm_url
                self._cap_bucket(self._classes, 128)
                changed = True

            if changed:
                self._dirty = True
            now = time.monotonic()
            if self._dirty and (flush or (now - self._last_flush) >= self._FLUSH_DEBOUNCE_SEC):
                should_flush = True

        if should_flush:
            self.flush()
        return changed

    def record_parsed_item(self, item: ParsedItem | None, icon_url: str = "", *, flush: bool = False) -> bool:
        """Record icon metadata from a Trade2 ``ParsedItem``."""
        if item is None:
            return False
        return self.record(
            icon_url=icon_url or item.icon_url,
            name=item.name,
            base_type=item.base_type,
            item_class=item.item_class,
            rarity=item.rarity,
            flush=flush,
        )

    def record_economy_quote(
        self,
        *,
        name: str,
        base_type: str,
        category: str,
        icon_url: str,
        flush: bool = False,
    ) -> bool:
        """Record icon metadata from a poe.ninja / poe2db economy quote."""
        cat_low = str(category or "").strip().lower()
        if not cat_low or cat_low in _NON_ITEM_CATEGORIES:
            return False
        rarity = "Unique" if "unique" in cat_low else ""
        return self.record(
            icon_url=icon_url,
            name=name,
            base_type=base_type,
            rarity=rarity,
            flush=flush,
        )

    def record_batch_done(self) -> None:
        """Flush pending changes after a batch of API items finishes parsing."""
        with self._lock:
            dirty = self._dirty
        if dirty:
            self.flush()

    def resolve(self, item: ParsedItem | None, *, allow_class_fallback: bool = False) -> str:
        """Return the best known PoECDN / poe2db icon URL for ``item``, or empty string."""
        if item is None:
            return ""
        if item.icon_url:
            return normalize_icon_url(item.icon_url)

        rarity_low = str(item.rarity or "").strip().lower()
        nk_name = normalize_icon_key(item.name)
        nk_base = normalize_icon_key(item.base_type)
        nk_cls = normalize_icon_key(item.item_class)

        with self._lock:
            self._ensure_loaded_locked()
            # 1. Dynamic API-observed cache (exact PoECDN URLs)
            if rarity_low == "unique" and nk_name:
                hit = self._uniques.get(nk_name)
                if hit:
                    return hit
            if nk_base:
                hit = self._bases.get(nk_base)
                if hit:
                    return hit
            # 2. Bundled PoE 2 catalog (poe2db.tw official 2D item artworks)
            if rarity_low == "unique" and nk_name:
                hit = self._bundled_uniques.get(nk_name)
                if hit:
                    return hit
            if nk_base:
                hit = self._bundled_bases.get(nk_base)
                if hit:
                    return hit
                # Fallback: if base_type accidentally holds a Unique name (e.g. economy/paste)
                hit = self._bundled_uniques.get(nk_base) if rarity_low == "unique" else None
                if hit:
                    return hit
                # 2b. PoE 2 1.0 base-type prefix fallback (e.g. "Runemastered Shaded Mask" -> "Shaded Mask")
                for stripped in _iter_stripped_base_keys(nk_base):
                    hit = self._bases.get(stripped) or self._bundled_bases.get(stripped)
                    if hit:
                        return hit
            # 3. Optional class fallback (dynamic observed first, then bundled per-class artwork)
            if allow_class_fallback and nk_cls:
                hit = self._classes.get(nk_cls) or self._bundled_classes.get(nk_cls)
                if hit:
                    return hit
        return ""

    def flush(self) -> bool:
        """Atomically persist the index to disk via ``os.replace()``."""
        with self._lock:
            self._ensure_loaded_locked()
            if not self._dirty:
                return True
            payload: dict[str, Any] = {
                "version": self._VERSION,
                "uniques": dict(self._uniques),
                "bases": dict(self._bases),
                "classes": dict(self._classes),
            }
            self._dirty = False
            self._last_flush = time.monotonic()

        tmp_path: str | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(prefix=".icons_", suffix=".tmp", dir=str(self._path.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp_path, self._path)
            return True
        except OSError:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            with self._lock:
                self._dirty = True
            return False

    def stats(self) -> dict[str, int]:
        with self._lock:
            self._ensure_loaded_locked()
            return {
                "uniques": len(self._uniques),
                "bases": len(self._bases),
                "classes": len(self._classes),
                "bundled_uniques": len(self._bundled_uniques),
                "bundled_bases": len(self._bundled_bases),
                "bundled_classes": len(self._bundled_classes),
            }


_SHARED_RESOLVER: BaseIconResolver | None = None
_SHARED_LOCK = threading.Lock()


def get_icon_resolver() -> BaseIconResolver:
    """Return the process-wide ``BaseIconResolver`` singleton."""
    global _SHARED_RESOLVER
    if _SHARED_RESOLVER is None:
        with _SHARED_LOCK:
            if _SHARED_RESOLVER is None:
                _SHARED_RESOLVER = BaseIconResolver()
    return _SHARED_RESOLVER
