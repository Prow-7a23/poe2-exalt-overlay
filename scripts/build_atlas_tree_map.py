#!/usr/bin/env python3
"""PoE 2 1.0.1 (Conquerors of Wraeclast) Atlas Skill Tree çevrimdışı geometri
haritası (poe2_exalt_overlay/data/atlas_tree_map.json) ve yetenek ikonu sprite
sayfası (poe2_exalt_overlay/assets/atlas_trees/atlas_skills_sheet.{png,json}) üreticisi.

Doğrulanmış PoE 2 1.0.1 kuralları:
- Birincil geometri, spline, orbit_radii ve 1.0.1.1.2 stat kaynağı:
  repoe-fork/poe2 `data/passive_skill_trees/Atlas.json`
- Çoktan seçmeli (isMultipleChoiceVariant / variantEffects) alt seçenek kaynağı:
  poe2db.tw `data/atlas-skill-tree/1.0/data_us.json` + 1.0.1 yama güncellemeleri
  (`On the Wind` 3 seçenek, `Armaments of Evil` 3 seçenek).
- Koordinat: x = round(gx + r * sin(a)), y = round(gy - r * cos(a)).
- Yaylar: Aynı grup ve aynı orbit (orb > 0) düğümleri grup merkezli dairesel yay;
  açık spline (0 < |spline| < len(orbit_radii)) yönlü yay; INT32_MAX (2147483647) düz çizgi.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

DEFAULT_ATLAS_URL = "https://raw.githubusercontent.com/repoe-fork/poe2/master/data/passive_skill_trees/Atlas.json"
DEFAULT_POE2DB_URL = "https://poe2db.tw/data/atlas-skill-tree/1.0/data_us.json"
CDN_IMAGE_BASE = "https://cdn.poe2db.tw/image/"

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_PATH = REPO_ROOT / "poe2_exalt_overlay" / "data" / "atlas_tree_map.json"
DEFAULT_ASSETS_DIR = REPO_ROOT / "poe2_exalt_overlay" / "assets" / "atlas_trees"

TREE_DEFS: tuple[dict[str, str], ...] = (
    {
        "id": "core",
        "start_id": "25703",
        "start_raw_id": "AtlasGenericStart",
        "start_label": "Atlas Start",
        "accent": "#E8B84B",
    },
    {
        "id": "breach",
        "start_id": "5477",
        "start_raw_id": "AtlasBreachStart",
        "start_label": "Atlas Breach Start",
        "accent": "#D96BC8",
    },
    {
        "id": "expedition",
        "start_id": "25844",
        "start_raw_id": "AtlasExpeditionStart",
        "start_label": "Atlas Expedition Start",
        "accent": "#9B86F5",
    },
    {
        "id": "delirium",
        "start_id": "30679",
        "start_raw_id": "AtlasDeliriumStart",
        "start_label": "Atlas Delirium Start",
        "accent": "#67C6EB",
    },
    {
        "id": "ritual",
        "start_id": "18887",
        "start_raw_id": "AtlasRitualStart",
        "start_label": "Atlas Ritual Start",
        "accent": "#E85A5A",
    },
    {
        "id": "abyss",
        "start_id": "63227",
        "start_raw_id": "AtlasAbyssStart",
        "start_label": "Atlas Abyss Start",
        "accent": "#5CE09A",
    },
    {
        "id": "temple",
        "start_id": "14255",
        "start_raw_id": "AtlasIncursionStart_",
        "start_label": "Atlas Vaal Temple Start",
        "accent": "#E8A84C",
    },
)

# PoE 2 1.0.1 yamasında eklenen/güncellenen çoktan seçmeli Keystone seçenekleri
_PATCH_101_CHOICE_OVERRIDES: dict[str, list[list[Any]]] = {
    "45795": [
        [1, ["Azmeri Spirits have 50% increased Movement Speed"]],
        [2, ["Azmeri Spirits no longer dematerialise when there are no players nearby"]],
        [3, ["Natural Azmeri Spirits are trapped in brambles and cannot Influence monsters until they are released"]],
    ],
    "59874": [
        [1, ["Add a Desecrated Modifier"]],
        [2, ["10% chance to add 2 Desecrated Modifiers"]],
        [3, ["Guarantee maximum Sockets"]],
    ],
}

_LINK_RE = re.compile(r"\[[^|\]]+\|([^\]]+)\]")
_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_SECONDARY_SPAN_RE = re.compile(r"<span\s+class=[\"']secondary[\"']>(.*?)</span>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t]+")

_PERMYRIAD_SPIRIT_RE = re.compile(
    r"^map monster dropped item rarity permyriad if possessed by (primal|wild|vivid) \[?(\d+)\]?$",
    re.IGNORECASE,
)

_INTERNAL_STAT_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"^map item drop rarity \+% \[?(\d+)\]?$", re.IGNORECASE),
        r"\1% increased Rarity of Items found in your Maps",
    ),
    (
        re.compile(r"^map ritual type queen chance \+% \[?(\d+)\]?$", re.IGNORECASE),
        r"\1% increased chance for Rituals to be the Queen's Ritual",
    ),
    (
        re.compile(r"^map shrine extra drops from boss \[?(\d+)\]?$", re.IGNORECASE),
        r"Map Boss drops \1 additional Item",
    ),
    (
        re.compile(r"^map sacred spirit chance \+% hidden \[?(\d+)\]?$", re.IGNORECASE),
        r"\1% increased chance for Sacred Spirits",
    ),
    (
        re.compile(
            r"^map rogue exile (?:strength|dexterity|intelligence) dropped item rarity \+% \[?(\d+)\]?$",
            re.IGNORECASE,
        ),
        r"\1% increased Rarity of Items Dropped by Rogue Exiles of the chosen Attribute",
    ),
    (
        re.compile(
            r"^map strongbox blacksmith armourer basic quantity \+% \[?(\d+)\]?$",
            re.IGNORECASE,
        ),
        r"\1% increased Quantity of Items contained in Blacksmith's, Armourer's and Basic Strongboxes",
    ),
    (
        re.compile(r"^map abyss spawn near boss chance \+\s*\[?(\d+)\]?$", re.IGNORECASE),
        r"\1% increased chance for Abysses to spawn near the Map Boss",
    ),
)


def normalize_icon_path(raw_icon: str) -> str:
    ic = str(raw_icon or "").strip()
    if not ic:
        return ""
    if ic.startswith(CDN_IMAGE_BASE):
        ic = ic[len(CDN_IMAGE_BASE) :]
    ic = ic.lstrip("/")
    for ext in (".dds", ".webp"):
        if ic.lower().endswith(ext):
            ic = ic[: -len(ext)] + ".png"
            break
    return ic


def _humanize_internal_stat(line: str) -> str:
    s = line.strip()
    m_sp = _PERMYRIAD_SPIRIT_RE.match(s)
    if m_sp:
        spirit = m_sp.group(1).title()
        pct = int(m_sp.group(2)) // 100
        return f"{pct}% increased Rarity of Items Dropped by Monsters Possessed by {spirit} Spirits"
    for pat, repl in _INTERNAL_STAT_MAP:
        if pat.match(s):
            return pat.sub(repl, s)
    return s


def clean_stat_text(text: str) -> str:
    """PoE 2 stat metnindeki HTML etiketlerini, [Key|Label] ve dahili stat satırlarını temizler."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = _BR_TAG_RE.sub("\n", s)
    s = _SECONDARY_SPAN_RE.sub(lambda m: _humanize_internal_stat(m.group(1)), s)
    s = _HTML_TAG_RE.sub("", s)
    s = _LINK_RE.sub(r"\1", s)
    s = _BRACKET_RE.sub(r"\1", s)
    lines: list[str] = []
    for raw_ln in s.splitlines():
        ln = _humanize_internal_stat(_SPACE_RE.sub(" ", raw_ln).strip())
        if ln:
            lines.append(ln)
    return "\n".join(lines)


def extract_choice_options(nid: str, nd: dict[str, Any] | None) -> list[list[Any]]:
    """Çoktan seçmeli düğümlerin 1-tabanlı seçeneklerini çıkarır (1.0.1 yama yamaları dahil)."""
    choices: list[list[Any]] = []
    raw_variants = (nd or {}).get("variantEffects")
    if isinstance(raw_variants, list) and raw_variants:
        for idx, var in enumerate(raw_variants, start=1):
            if not isinstance(var, dict):
                continue
            v_stats = [
                cleaned
                for raw_st in (var.get("stats") or [])
                if (cleaned := clean_stat_text(raw_st))
            ]
            if v_stats:
                choices.append([idx, v_stats])
    override = _PATCH_101_CHOICE_OVERRIDES.get(str(nid))
    if override and len(choices) < len(override):
        return [[int(item[0]), list(item[1])] for item in override]
    return choices


def compute_orbit_angles(skills_per_orbit: list[int]) -> list[list[float]]:
    deg16 = [0, 30, 45, 60, 90, 120, 135, 150, 180, 210, 225, 240, 270, 300, 315, 330]
    deg40 = [
        0, 10, 20, 30, 40, 45, 50, 60, 70, 80,
        90, 100, 110, 120, 130, 135, 140, 150, 160, 170,
        180, 190, 200, 210, 220, 225, 230, 240, 250, 260,
        270, 280, 290, 300, 310, 315, 320, 330, 340, 350,
    ]
    result: list[list[float]] = []
    for count in skills_per_orbit:
        if count == 16:
            degs = deg16
        elif count == 40:
            degs = deg40
        else:
            step = 360.0 / max(1, count)
            degs = [step * i for i in range(max(1, count))]
        result.append([math.radians(d) for d in degs])
    return result


def _fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; poe2-exalt-overlay-atlas-builder/1.0.1)",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def _fetch_json(url: str) -> dict[str, Any]:
    return json.loads(_fetch_bytes(url).decode("utf-8"))


def build_atlas_tree_map(
    data: dict[str, Any],
    source: str,
    *,
    poe2db_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Hem repoe-fork/poe2 `Atlas.json` hem PoE2DB `data_us.json` şemasından 1.0.1 haritası üretir."""
    is_repoe = isinstance(data.get("passives"), dict) and isinstance(data.get("groups"), list)
    p2_nodes: dict[str, Any] = (poe2db_data or {}).get("nodes") or {}

    if is_repoe:
        skills_per_orbit = [
            int(x) for x in (data.get("skills_per_orbit") or [1, 12, 24, 24, 72, 72, 72, 24, 72, 144])
        ]
        orbit_radii = [
            int(round(x)) for x in (data.get("orbit_radii") or [0, 82, 162, 335, 493, 662, 846, 251, 1080, 1332])
        ]
    else:
        constants = data.get("constants") or {}
        skills_per_orbit = [
            int(x) for x in (constants.get("skillsPerOrbit") or [1, 12, 24, 24, 72, 72, 72, 24, 72, 144])
        ]
        orbit_radii = [
            int(round(x)) for x in (constants.get("orbitRadii") or [0, 82, 162, 335, 493, 662, 846, 251, 1080, 1332])
        ]
        p2_nodes = data.get("nodes") or p2_nodes

    orbit_angles = compute_orbit_angles(skills_per_orbit)

    coords: dict[str, tuple[int, int]] = {}
    placement_meta: dict[str, tuple[int, int, int]] = {}  # nid -> (group_id, orbit, orbit_index)
    raw_passives: dict[str, dict[str, Any]] = {}
    raw_connections: list[tuple[str, str, int]] = []

    if is_repoe:
        passives_dict: dict[str, Any] = data["passives"]
        for g_idx, grp in enumerate(data["groups"]):
            gx = float(grp.get("x") or 0.0)
            gy = float(grp.get("y") or 0.0)
            for pl in grp.get("passives") or []:
                nid = str(pl["hash"])
                orb = int(pl.get("radius") or 0)
                oidx = int(pl.get("position_clockwise") or 0)
                if 0 <= orb < len(orbit_radii) and 0 <= orb < len(orbit_angles):
                    angles = orbit_angles[orb]
                    ang = angles[oidx % len(angles)] if angles else 0.0
                    rad = float(orbit_radii[orb])
                else:
                    ang = 0.0
                    rad = 0.0
                coords[nid] = (int(round(gx + rad * math.sin(ang))), int(round(gy - rad * math.cos(ang))))
                placement_meta[nid] = (g_idx, orb, oidx)
                conns = pl.get("connections") or []
                spls = pl.get("splines") or []
                for idx, dst_hash in enumerate(conns):
                    sp_val = int(spls[idx]) if idx < len(spls) else 0
                    raw_connections.append((nid, str(dst_hash), sp_val))

        for nid, rp in passives_dict.items():
            if not isinstance(rp, dict):
                continue
            p2_nd = p2_nodes.get(nid) if isinstance(p2_nodes.get(nid), dict) else None
            raw_passives[nid] = {
                "name": str(rp.get("name") or ""),
                "icon": normalize_icon_path(str(rp.get("icon") or "")),
                "stats": list(rp.get("stat_text") or []),
                "is_keystone": bool(rp.get("is_keystone")),
                "is_notable": bool(rp.get("is_notable")),
                "is_multiple_choice": bool(rp.get("is_multiple_choice")),
                "is_multiple_choice_option": bool(rp.get("is_multiple_choice_option")),
                "p2_node": p2_nd,
            }
    else:
        groups_dict: dict[str, Any] = data.get("groups") or {}
        nodes_dict: dict[str, Any] = data.get("nodes") or {}
        for nid, nd in nodes_dict.items():
            if nid == "root" or not isinstance(nd, dict):
                continue
            grp_id_str = str(nd.get("group"))
            grp = groups_dict.get(grp_id_str)
            if not isinstance(grp, dict):
                continue
            gx = float(grp.get("x") or 0.0)
            gy = float(grp.get("y") or 0.0)
            orb = int(nd.get("orbit") or 0)
            oidx = int(nd.get("orbitIndex") or 0)
            if 0 <= orb < len(orbit_radii) and 0 <= orb < len(orbit_angles):
                angles = orbit_angles[orb]
                ang = angles[oidx % len(angles)] if angles else 0.0
                rad = float(orbit_radii[orb])
            else:
                ang = 0.0
                rad = 0.0
            coords[nid] = (int(round(gx + rad * math.sin(ang))), int(round(gy - rad * math.cos(ang))))
            placement_meta[nid] = (int(nd.get("group") or 0), orb, oidx)
            raw_passives[nid] = {
                "name": str(nd.get("name") or ""),
                "icon": normalize_icon_path(str(nd.get("icon") or "")),
                "stats": list(nd.get("stats") or []),
                "is_keystone": bool(nd.get("isKeystone")),
                "is_notable": bool(nd.get("isNotable")),
                "is_multiple_choice": bool(nd.get("isMultipleChoice") or nd.get("isMultipleChoiceVariant")),
                "is_multiple_choice_option": bool(nd.get("isMultipleChoiceOption")),
                "p2_node": nd,
            }
            for conn in nd.get("connections") or []:
                if isinstance(conn, dict):
                    cid = str(conn.get("id") or "").strip()
                    c_orb = int(conn.get("orbit") or 0)
                else:
                    cid = str(conn).strip()
                    c_orb = 0
                if cid and cid != "root":
                    raw_connections.append((nid, cid, c_orb))
            for field in ("out", "in"):
                for cid_raw in nd.get(field) or []:
                    cid = str(cid_raw).strip()
                    if cid and cid != "root":
                        raw_connections.append((nid, cid, 0))

    # Yönsüz komşuluk ve bağlantı orbit/spline yay bilgisi
    adj: dict[str, set[str]] = {nid: set() for nid in coords}
    edge_orbits: dict[tuple[str, str], tuple[str, str, int]] = {}

    def _sanitize_spline_orb(val: int) -> int:
        if val == 0 or abs(val) >= len(orbit_radii):
            return 0
        return int(val)

    def _record_edge(a_id: str, b_id: str, raw_orb: int) -> None:
        if a_id == b_id or a_id not in coords or b_id not in coords:
            return
        pa = raw_passives.get(a_id, {})
        pb = raw_passives.get(b_id, {})
        if pa.get("is_multiple_choice_option") or pb.get("is_multiple_choice_option"):
            return
        key = (a_id, b_id) if int(a_id) < int(b_id) else (b_id, a_id)
        adj[a_id].add(b_id)
        adj[b_id].add(a_id)

        ga, oa, ia = placement_meta[a_id]
        gb, ob, ib = placement_meta[b_id]
        clean_orb = _sanitize_spline_orb(raw_orb)

        if ga == gb and oa == ob and oa > 0 and abs(raw_orb) != 2147483647:
            sp = skills_per_orbit[oa] if 0 <= oa < len(skills_per_orbit) else 1
            diff = (ia - ib + sp) % sp
            # Qt (+Y aşağı) koordinat sisteminde grup merkezini (gx, gy) yakalayan kısa dairesel yay işareti
            signed_orb = oa if diff < (sp / 2.0) else -oa
            computed = (a_id, b_id, signed_orb)
        elif clean_orb != 0:
            computed = (a_id, b_id, clean_orb)
        else:
            computed = (a_id, b_id, 0)

        existing = edge_orbits.get(key)
        if existing is None or (existing[2] == 0 and computed[2] != 0):
            edge_orbits[key] = computed

    for a_id, b_id, r_orb in raw_connections:
        _record_edge(a_id, b_id, r_orb)

    vis_by_tree: dict[str, set[str]] = {}
    unique_icons_set: set[str] = set()
    for tdef in TREE_DEFS:
        tid = tdef["id"]
        sid = tdef["start_id"]
        if sid not in coords:
            raise ValueError(f"Start node {sid} for tree {tid} missing in dataset")

        q = deque([sid])
        vis: set[str] = {sid}
        while q:
            cur = q.popleft()
            for nxt in adj.get(cur, ()):
                if nxt not in vis and not raw_passives.get(nxt, {}).get("is_multiple_choice_option"):
                    vis.add(nxt)
                    q.append(nxt)
        vis_by_tree[tid] = vis
        for nid in vis:
            if nid == sid:
                continue
            ic = raw_passives.get(nid, {}).get("icon") or ""
            if ic:
                unique_icons_set.add(ic)

    icons_list: list[str] = sorted(unique_icons_set)
    icon_to_idx: dict[str, int] = {ic: idx for idx, ic in enumerate(icons_list)}

    trees_out: dict[str, dict[str, Any]] = {}
    ov_min_x = ov_min_y = 10**9
    ov_max_x = ov_max_y = -10**9

    for tdef in TREE_DEFS:
        tid = tdef["id"]
        sid = tdef["start_id"]
        vis = vis_by_tree[tid]

        t_nodes: dict[str, list[Any]] = {}
        min_x = min_y = 10**9
        max_x = max_y = -10**9

        for nid in sorted(vis, key=lambda s: int(s)):
            rp = raw_passives[nid]
            x, y = coords[nid]
            min_x = min(min_x, x)
            min_y = min(min_y, y)
            max_x = max(max_x, x)
            max_y = max(max_y, y)
            if nid == sid:
                kind = "start"
                display_name = tdef["start_label"]
                stats_clean: list[str] = []
                choices_clean: list[list[Any]] = []
                icon_idx = -1
            else:
                display_name = str(rp.get("name") or "").strip()
                stats_clean = [
                    cleaned
                    for raw_st in (rp.get("stats") or [])
                    if (cleaned := clean_stat_text(raw_st))
                ]
                choices_clean = extract_choice_options(nid, rp.get("p2_node"))
                if choices_clean or rp.get("is_multiple_choice"):
                    kind = "choice"
                elif rp.get("is_keystone"):
                    kind = "keystone"
                elif rp.get("is_notable"):
                    kind = "notable"
                else:
                    kind = "small"
                raw_icon = str(rp.get("icon") or "").strip()
                icon_idx = icon_to_idx.get(raw_icon, -1)
            t_nodes[nid] = [x, y, kind, display_name, stats_clean, choices_clean, icon_idx]

        t_edges: list[list[int]] = []
        for (k_a, k_b), (src_id, dst_id, orb) in sorted(
            edge_orbits.items(), key=lambda kv: (int(kv[0][0]), int(kv[0][1]))
        ):
            if k_a in vis and k_b in vis:
                t_edges.append([int(src_id), int(dst_id), int(orb)])

        ov_min_x = min(ov_min_x, min_x)
        ov_min_y = min(ov_min_y, min_y)
        ov_max_x = max(ov_max_x, max_x)
        ov_max_y = max(ov_max_y, max_y)

        trees_out[tid] = {
            "id": tid,
            "start_id": int(sid),
            "start_raw_id": tdef["start_raw_id"],
            "start_label": tdef["start_label"],
            "accent": tdef["accent"],
            "bounds": [min_x, min_y, max_x, max_y],
            "nodes": t_nodes,
            "edges": t_edges,
        }

    return {
        "schema_version": 1,
        "version": "1.0.1",
        "source": source,
        "orbit_radii": orbit_radii,
        "overview_bounds": [ov_min_x, ov_min_y, ov_max_x, ov_max_y],
        "icons": icons_list,
        "trees": trees_out,
    }


def repack_skill_icons_sheet(icons_list: list[str], assets_dir: Path) -> None:
    """Tüm benzersiz 1.0.1 Atlas ikonlarını 80x80 hücrelerde 76x76 kayıpsız PNG sayfasına paketler."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QImage, QPainter

    old_sheet_path = assets_dir / "atlas_skills_sheet.png"
    old_meta_path = assets_dir / "atlas_skills_sheet.json"
    old_img = QImage(str(old_sheet_path)) if old_sheet_path.is_file() else QImage()
    old_rects: dict[str, dict[str, int]] = {}
    if old_meta_path.is_file():
        try:
            old_doc = json.loads(old_meta_path.read_text(encoding="utf-8"))
            old_rects = old_doc.get("icons") or {}
        except Exception:
            old_rects = {}

    icon_sz = 76
    pad = 2
    cell_sz = icon_sz + pad * 2  # 80
    cols = 10
    rows = max(1, math.ceil(len(icons_list) / cols))
    sheet_w = cols * cell_sz
    sheet_h = rows * cell_sz

    sheet = QImage(sheet_w, sheet_h, QImage.Format.Format_ARGB32)
    sheet.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sheet)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    out_rects: dict[str, dict[str, int]] = {}
    missing: list[str] = []

    for idx, icon_key in enumerate(icons_list):
        col = idx % cols
        row = idx // cols
        dx = col * cell_sz + pad
        dy = row * cell_sz + pad

        src_img = QImage()
        no_ext = icon_key[:-4] if icon_key.lower().endswith(".png") else icon_key
        for ext in (".webp", ".png"):
            try:
                raw_bytes = _fetch_bytes(f"{CDN_IMAGE_BASE}{no_ext}{ext}")
                cand = QImage.fromData(raw_bytes)
                if not cand.isNull():
                    src_img = cand
                    break
            except Exception:
                continue

        if src_img.isNull() and not old_img.isNull() and icon_key in old_rects:
            b = old_rects[icon_key]
            src_img = old_img.copy(int(b["x"]), int(b["y"]), int(b["w"]), int(b["h"]))

        if src_img.isNull():
            missing.append(icon_key)
            continue

        scaled = src_img.scaled(
            icon_sz,
            icon_sz,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        ox = dx + (icon_sz - scaled.width()) // 2
        oy = dy + (icon_sz - scaled.height()) // 2
        painter.drawImage(QRect(ox, oy, scaled.width(), scaled.height()), scaled)
        out_rects[icon_key] = {"x": dx, "y": dy, "w": icon_sz, "h": icon_sz}

    painter.end()
    if missing:
        raise RuntimeError(f"Missing {len(missing)} skill icons during repack: {missing}")

    assets_dir.mkdir(parents=True, exist_ok=True)
    sheet_out = assets_dir / "atlas_skills_sheet.png"
    meta_out = assets_dir / "atlas_skills_sheet.json"
    if not sheet.save(str(sheet_out), "PNG"):
        raise RuntimeError(f"Failed to write {sheet_out}")

    meta_doc = {
        "schema_version": 1,
        "version": "1.0.1",
        "sheet": "atlas_skills_sheet.png",
        "width": sheet_w,
        "height": sheet_h,
        "cell": cell_sz,
        "icon_size": icon_sz,
        "padding": pad,
        "count": len(out_rects),
        "icons": out_rects,
    }
    meta_out.write_text(json.dumps(meta_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Repacked {sheet_out} ({sheet_w}x{sheet_h}, {sheet_out.stat().st_size} bytes) "
        f"& {meta_out} ({len(out_rects)} icons, 0 missing)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build offline PoE 2 1.0.1 atlas_tree_map.json and skill sheet.")
    parser.add_argument("--url", default=DEFAULT_ATLAS_URL, help="Primary repoe 1.0.1 Atlas.json URL")
    parser.add_argument("--poe2db-url", default=DEFAULT_POE2DB_URL, help="PoE2DB 1.0 data_us.json URL for variantEffects")
    parser.add_argument("--input", type=Path, default=None, help="Optional local primary JSON file path")
    parser.add_argument("--poe2db-input", type=Path, default=None, help="Optional local PoE2DB 1.0 JSON file path")
    parser.add_argument("--source", default=None, help="Optional source URL/label recorded in output JSON")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH, help="Output atlas_tree_map.json path")
    parser.add_argument("--repack-icons", action="store_true", help="Download and repack atlas_skills_sheet.{png,json}")
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR, help="Assets output dir for skill sheet")
    args = parser.parse_args()

    if args.input is not None:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        raw = _fetch_json(args.url)
    source = str(args.source or args.url)

    poe2db_raw: dict[str, Any] | None = None
    if isinstance(raw.get("passives"), dict):
        if args.poe2db_input is not None:
            poe2db_raw = json.loads(args.poe2db_input.read_text(encoding="utf-8"))
        elif args.poe2db_url:
            poe2db_raw = _fetch_json(args.poe2db_url)

    out_doc = build_atlas_tree_map(raw, source=source, poe2db_data=poe2db_raw)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    total_nodes = sum(len(t["nodes"]) for t in out_doc["trees"].values())
    total_edges = sum(len(t["edges"]) for t in out_doc["trees"].values())
    print(
        f"Wrote {args.out} ({args.out.stat().st_size} bytes): "
        f"{len(out_doc['trees'])} trees, {total_nodes} nodes, {total_edges} edges, {len(out_doc['icons'])} icons"
    )
    for tid, tdata in out_doc["trees"].items():
        n_choice = sum(1 for row in tdata["nodes"].values() if row[2] == "choice")
        print(
            f"  - {tid:10s}: {len(tdata['nodes']):3d} nodes ({len(tdata['nodes'])-1:2d} allocatable, "
            f"{n_choice:2d} choice), {len(tdata['edges']):3d} edges, start={tdata['start_label']!r}"
        )

    if args.repack_icons:
        repack_skill_icons_sheet(out_doc["icons"], args.assets_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
