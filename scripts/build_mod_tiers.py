"""PoE 2 1.0 eşya sınıfı ve Item Level bazlı gerçek mod Tier (T1..Tn) veri üreticisi.

PoE2DB üzerindeki tüm ekipman sınıflarının gömülü ``ModsView`` ``normal`` (Prefix/Suffix)
tablolarını çeker, resmi GGG Trade2 ``explicit.stat_*`` kimlikleriyle eşleştirir ve
``poe2_exalt_overlay/data/mod_tiers.json`` dosyasını deterministik olarak üretir.
"""

from __future__ import annotations

import base64
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import html
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poe2_exalt_overlay.models import ItemMod, ModOrigin  # noqa: E402
from poe2_exalt_overlay.stat_matcher import StatMatcher  # noqa: E402

OUT_PATH = ROOT / "poe2_exalt_overlay" / "data" / "mod_tiers.json"

# PoE 2 1.0 item_class -> PoE2DB slug listesi
CLASS_SLUGS: dict[str, tuple[str, ...]] = {
    "Claws": ("Claws",),
    "Daggers": ("Daggers",),
    "Wands": ("Wands",),
    "One Hand Swords": ("One_Hand_Swords",),
    "One Hand Axes": ("One_Hand_Axes",),
    "One Hand Maces": ("One_Hand_Maces",),
    "Sceptres": ("Sceptres",),
    "Spears": ("Spears",),
    "Flails": ("Flails",),
    "Bows": ("Bows",),
    "Staves": ("Staves",),
    "Two Hand Swords": ("Two_Hand_Swords",),
    "Two Hand Axes": ("Two_Hand_Axes",),
    "Two Hand Maces": ("Two_Hand_Maces",),
    "Quarterstaves": ("Quarterstaves",),
    "Crossbows": ("Crossbows",),
    "Traps": ("Traps",),
    "Talismans": ("Talismans",),
    "Amulets": ("Amulets",),
    "Rings": ("Rings",),
    "Belts": ("Belts",),
    "Quivers": ("Quivers",),
    "Tower Shields": ("Tower_Shields",),
    "Targes": ("Targes",),
    "Bucklers": ("Bucklers",),
    "Crest Shields": ("Crest_Shields",),
    "Shields": ("Tower_Shields", "Targes", "Crest_Shields", "Bucklers"),
    "Foci": ("Foci",),
    "Gloves": (
        "Gloves_str",
        "Gloves_dex",
        "Gloves_int",
        "Gloves_str_dex",
        "Gloves_str_int",
        "Gloves_dex_int",
    ),
    "Boots": (
        "Boots_str",
        "Boots_dex",
        "Boots_int",
        "Boots_str_dex",
        "Boots_str_int",
        "Boots_dex_int",
    ),
    "Body Armours": (
        "Body_Armours_str",
        "Body_Armours_dex",
        "Body_Armours_int",
        "Body_Armours_str_dex",
        "Body_Armours_str_int",
        "Body_Armours_dex_int",
        "Body_Armours_str_dex_int",
    ),
    "Helmets": (
        "Helmets_str",
        "Helmets_dex",
        "Helmets_int",
        "Helmets_str_dex",
        "Helmets_str_int",
        "Helmets_dex_int",
    ),
    "Jewels": ("Ruby", "Emerald", "Sapphire", "Diamond"),
    "Life Flasks": ("Life_Flasks",),
    "Mana Flasks": ("Mana_Flasks",),
    "Charms": ("Charms",),
}

_MODSVIEW_RE = re.compile(r"new ModsView\((\{.*?\})\);", re.DOTALL)
_NDASH_SPAN_RE = re.compile(r"<span\s+class=[\"']ndash[\"']\s*>.*?</span>", re.IGNORECASE | re.DOTALL)
_MOD_VALUE_RE = re.compile(r"<span\s+class=[\"']mod-value[\"']\s*>(.*?)</span>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_RANGE_PAREN_RE = re.compile(r"\(([-+]?\d+(?:\.\d+)?)\s*[—\-–]\s*([-+]?\d+(?:\.\d+)?)\)")
_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _fmt_num(val: float) -> int | float:
    rounded = round(float(val), 2)
    if abs(rounded - round(rounded)) < 1e-9:
        return int(round(rounded))
    return rounded


def _fmt_pair(lo: float, hi: float) -> str:
    a, b = _fmt_num(lo), _fmt_num(hi)
    return f"{a}" if a == b else f"{a}–{b}"


def _decode_trade_stat_ids(trade_b64: str) -> list[str]:
    raw = (trade_b64 or "").strip()
    if not raw:
        return []
    try:
        padded = raw + "=" * ((4 - (len(raw) % 4)) % 4)
        payload = json.loads(gzip.decompress(base64.urlsafe_b64decode(padded)).decode("utf-8"))
    except Exception:
        return []
    out: list[str] = []
    for grp in payload.get("stats") or ():
        if not isinstance(grp, dict):
            continue
        for flt in grp.get("filters") or ():
            if isinstance(flt, dict) and flt.get("id"):
                out.append(str(flt["id"]))
    return out


def _extract_value_slots(line_html: str) -> list[tuple[float, float]]:
    collapsed = _NDASH_SPAN_RE.sub("—", line_html)
    slots: list[tuple[float, float]] = []
    for m in _MOD_VALUE_RE.finditer(collapsed):
        txt = html.unescape(_TAG_RE.sub("", m.group(1))).strip()
        if not txt:
            continue
        m_rng = _RANGE_PAREN_RE.search(txt)
        if m_rng:
            a, b = float(m_rng.group(1)), float(m_rng.group(2))
            # Handle leading minus outside parens: e.g. -(10—15)
            prefix = txt[: m_rng.start()].strip()
            if prefix == "-" and a > 0 and b > 0:
                a, b = -b, -a
            slots.append((min(a, b), max(a, b)))
            continue
        nums = [float(x) for x in _NUM_RE.findall(txt)]
        if len(nums) == 1:
            slots.append((nums[0], nums[0]))
        elif len(nums) >= 2 and ("—" in txt or "–" in txt):
            slots.append((min(nums[0], nums[1]), max(nums[0], nums[1])))
    return slots


def _clean_line_to_sample_text(line_html: str) -> str:
    collapsed = _NDASH_SPAN_RE.sub("—", line_html)
    plain = html.unescape(_TAG_RE.sub("", collapsed)).strip()
    return _RANGE_PAREN_RE.sub(r"\1", plain)


def _fetch_slug_normal(slug: str) -> tuple[str, list[dict[str, Any]]]:
    url = f"https://poe2db.tw/us/{slug}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PoE2ExaltOverlayModTierBuilder/1.0",
        "Accept-Language": "en-US,en;q=0.9",
    }
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = httpx.get(url, headers=headers, timeout=25.0, follow_redirects=True)
            resp.raise_for_status()
            m = _MODSVIEW_RE.search(resp.text)
            if not m:
                return slug, []
            data = json.loads(m.group(1))
            normal = data.get("normal")
            return slug, (normal if isinstance(normal, list) else [])
        except Exception as exc:  # pragma: no cover - build script retry
            last_err = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def _parse_line_record(
    matcher: StatMatcher,
    item_class: str,
    entry: dict[str, Any],
    line_html: str,
    fallback_trade_sid: str | None,
) -> dict[str, Any] | None:
    gen_id = str(entry.get("ModGenerationTypeID") or "")
    if gen_id not in ("1", "2"):
        return None
    side = "P" if gen_id == "1" else "S"
    try:
        req_ilvl = max(1, int(entry.get("Level") or 1))
    except (TypeError, ValueError):
        return None

    slots = _extract_value_slots(line_html)
    if not slots:
        return None

    sample_txt = _clean_line_to_sample_text(line_html)
    nums = [float(x) for x in _NUM_RE.findall(sample_txt)]
    mod = ItemMod(raw_text=sample_txt, clean_text=sample_txt, values=nums, origin=ModOrigin.EXPLICIT)
    matched_sid, invert, fixed_val = matcher.match_mod(mod, item_class)
    if fixed_val is not None and "#" not in sample_txt:
        return None

    sid = matched_sid or fallback_trade_sid or ""
    if not sid:
        return None
    if "." in sid and not sid.startswith("explicit."):
        # Normal base affixes are always explicit on items
        prefix, rest = sid.split(".", 1)
        if prefix in ("implicit", "fractured", "desecrated", "crafted", "enchant", "rune"):
            sid = f"explicit.{rest}"

    is_avg = False
    if len(slots) == 1:
        lo, hi = slots[0]
        # Take magnitude when StatMatcher flags invert=True (e.g. "reduced Attribute Requirements")
        if invert and lo < 0 and hi < 0:
            lo, hi = abs(hi), abs(lo)
        trade_min = _fmt_num(lo)
        trade_max = _fmt_num(hi)
        raw_range = _fmt_pair(lo, hi)
    elif len(slots) == 2:
        (a1, a2), (b1, b2) = slots[0], slots[1]
        is_avg = True
        trade_min = _fmt_num((a1 + b1) / 2.0)
        trade_max = _fmt_num((a2 + b2) / 2.0)
        raw_range = f"{_fmt_pair(a1, a2)} to {_fmt_pair(b1, b2)}"
    else:
        lo, hi = slots[0]
        trade_min = _fmt_num(lo)
        trade_max = _fmt_num(hi)
        raw_range = _fmt_pair(lo, hi)

    fam_raw = entry.get("ModFamilyList") or []
    fam_key = "|".join(str(x) for x in fam_raw) if isinstance(fam_raw, list) else str(fam_raw)
    mod_name = str(entry.get("Name") or "").strip()

    return {
        "stat_id": sid,
        "side": side,
        "family": fam_key or sid,
        "ilvl": req_ilvl,
        "min": trade_min,
        "max": trade_max,
        "rng": raw_range,
        "nm": mod_name,
        "avg": is_avg,
        "inv": bool(invert),
    }


def build_class_tiers(
    matcher: StatMatcher,
    item_class: str,
    normal_entries: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    # stat_id -> (side, family) -> list[rec]
    pure_families: dict[str, dict[tuple[str, str], list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    multi_families: dict[str, dict[tuple[str, str], list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    for entry in normal_entries:
        raw_str = str(entry.get("str") or "").strip()
        if not raw_str:
            continue
        lines = [ln.strip() for ln in re.split(r"<br\s*/?>", raw_str) if ln.strip()]
        if not lines:
            continue
        trade_ids = _decode_trade_stat_ids(str(entry.get("trade") or ""))

        if len(lines) == 1:
            fb_sid = trade_ids[0] if len(trade_ids) == 1 else None
            rec = _parse_line_record(matcher, item_class, entry, lines[0], fb_sid)
            if rec is not None:
                pure_families[rec["stat_id"]][(rec["side"], rec["family"])].append(rec)
        else:
            for idx, ln in enumerate(lines):
                fb_sid = trade_ids[idx] if len(trade_ids) == len(lines) else None
                rec = _parse_line_record(matcher, item_class, entry, ln, fb_sid)
                if rec is not None:
                    multi_families[rec["stat_id"]][(rec["side"], rec["family"])].append(rec)

    all_stat_ids = sorted(set(pure_families.keys()) | set(multi_families.keys()))
    result: dict[str, list[dict[str, Any]]] = {}

    for sid in all_stat_ids:
        fam_map = pure_families.get(sid) or multi_families.get(sid)
        if not fam_map:
            continue

        best_ladder: list[dict[str, Any]] = []
        best_score: tuple[int, float, int] = (-1, -1e18, -1)

        for (_side, _fam), recs in fam_map.items():
            # Deduplicate across multi-attribute sub-pages by (ilvl, min, max, nm)
            by_ilvl: dict[int, dict[str, Any]] = {}
            for r in recs:
                lvl = int(r["ilvl"])
                prev = by_ilvl.get(lvl)
                if prev is None or (float(r["max"]), float(r["min"])) > (float(prev["max"]), float(prev["min"])):
                    by_ilvl[lvl] = r

            ladder = sorted(
                by_ilvl.values(),
                key=lambda x: (int(x["ilvl"]), float(x["max"]), float(x["min"])),
                reverse=True,
            )
            if not ladder:
                continue
            top_max = max(abs(float(x["max"])) for x in ladder)
            top_ilvl = max(int(x["ilvl"]) for x in ladder)
            score = (len(ladder), top_max, top_ilvl)
            if score > best_score:
                best_score = score
                best_ladder = ladder

        if not best_ladder:
            continue

        compact_tiers: list[dict[str, Any]] = []
        for idx, item in enumerate(best_ladder, start=1):
            obj: dict[str, Any] = {
                "t": idx,
                "ilvl": int(item["ilvl"]),
                "min": item["min"],
                "max": item["max"],
                "rng": item["rng"],
                "s": item["side"],
                "nm": item["nm"],
            }
            if item["avg"]:
                obj["avg"] = True
            if item["inv"]:
                obj["inv"] = True
            compact_tiers.append(obj)
        result[sid] = compact_tiers

    return result


def main() -> int:
    unique_slugs = sorted({slug for slugs in CLASS_SLUGS.values() for slug in slugs})
    print(f"Fetching {len(unique_slugs)} PoE2DB item-class modifier tables...")

    slug_data: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_fetch_slug_normal, slug): slug for slug in unique_slugs}
        for fut in as_completed(futs):
            slug, entries = fut.result()
            slug_data[slug] = entries

    matcher = StatMatcher()
    classes_out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    total_ladders = 0
    total_tiers = 0

    for item_class in sorted(CLASS_SLUGS.keys()):
        combined_normal: list[dict[str, Any]] = []
        for slug in CLASS_SLUGS[item_class]:
            combined_normal.extend(slug_data.get(slug, ()))
        cls_tiers = build_class_tiers(matcher, item_class, combined_normal)
        if cls_tiers:
            classes_out[item_class] = cls_tiers
            total_ladders += len(cls_tiers)
            total_tiers += sum(len(v) for v in cls_tiers.values())

    payload = {
        "schema_version": 1,
        "game_version": "poe2-1.0",
        "classes": classes_out,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    OUT_PATH.write_text(raw_json, encoding="utf-8")
    print(
        f"Wrote {OUT_PATH} ({len(raw_json) / 1024:.1f} KB): "
        f"{len(classes_out)} item classes, {total_ladders} stat ladders, {total_tiers} tier brackets."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
