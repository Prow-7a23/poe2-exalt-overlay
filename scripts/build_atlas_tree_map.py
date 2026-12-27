#!/usr/bin/env python3
"""PoE2DB Atlas Skill Tree (PoE 2 1.0 / 0.5 data_us.json) verisinden kompakt çevrimdışı
geometri haritası (poe2_exalt_overlay/data/atlas_tree_map.json) üretir.

Doğrulanmış PoE2DB kuralları:
- groups[str(group_id)] sözlüğü {x, y} içerir.
- orbitAngles: 16 ve 40 düğümlü özel açılar + diğerleri eşit 360/n aralık.
- Koordinat: x = round(gx + r * sin(a)), y = round(gy - r * cos(a)).
- Bağlantılar: 'root' düğümü hariç 7 resmi başlangıç düğümünden BFS ile ayrılır.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

DEFAULT_ATLAS_URL = "https://poe2db.tw/data/atlas-skill-tree/0.5/data_us.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_PATH = REPO_ROOT / "poe2_exalt_overlay" / "data" / "atlas_tree_map.json"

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

_LINK_RE = re.compile(r"\[[^|\]]+\|([^\]]+)\]")
_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_SECONDARY_SPAN_RE = re.compile(r"<span\s+class=[\"']secondary[\"']>(.*?)</span>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t]+")

_INTERNAL_STAT_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^map item drop rarity \+% \[?(\d+)\]?$", re.IGNORECASE), r"\1% increased Rarity of Items found in your Maps"),
    (re.compile(r"^map ritual type queen chance \+% \[?(\d+)\]?$", re.IGNORECASE), r"\1% increased chance for Rituals to be the Queen's Ritual"),
    (re.compile(r"^map shrine extra drops from boss \[?(\d+)\]?$", re.IGNORECASE), r"Map Boss drops \1 additional Item"),
    (re.compile(r"^map sacred spirit chance \+% hidden \[?(\d+)\]?$", re.IGNORECASE), r"\1% increased chance for Sacred Spirits"),
    (re.compile(r"^map rogue exile (?:strength|dexterity|intelligence) dropped item rarity \+% \[?(\d+)\]?$", re.IGNORECASE), r"\1% increased Rarity of Items Dropped by Rogue Exiles of the chosen Attribute"),
    (re.compile(r"^map abyss spawn near boss chance \+\s*(\d+)$", re.IGNORECASE), r"\1% increased chance for Abysses to spawn near the Map Boss"),
)


def _humanize_internal_stat(line: str) -> str:
    s = line.strip()
    for pat, repl in _INTERNAL_STAT_MAP:
        m = pat.match(s)
        if m:
            return pat.sub(repl, s)
    return s


def clean_stat_text(text: str) -> str:
    """PoE2DB stat metnindeki HTML etiketlerini, [Key|Label] ve dahili stat satırlarını temizler."""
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


def extract_choice_options(nd: dict[str, Any]) -> list[list[Any]]:
    """Çoktan seçmeli (isMultipleChoiceVariant) düğümlerin 1-tabanlı seçeneklerini çıkarır."""
    raw_variants = nd.get("variantEffects")
    if not isinstance(raw_variants, list) or not raw_variants:
        return []
    choices: list[list[Any]] = []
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


def _fetch_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; poe2-exalt-overlay-atlas-builder/1.0)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_atlas_tree_map(data: dict[str, Any], source: str) -> dict[str, Any]:
    constants = data.get("constants") or {}
    skills_per_orbit: list[int] = [
        int(x) for x in (constants.get("skillsPerOrbit") or [1, 12, 24, 24, 72, 72, 72, 24, 72, 144])
    ]
    orbit_radii: list[int] = [
        int(round(x)) for x in (constants.get("orbitRadii") or [0, 82, 162, 335, 493, 662, 846, 248, 1086, 1326])
    ]
    orbit_angles = compute_orbit_angles(skills_per_orbit)

    groups: dict[str, Any] = data.get("groups") or {}
    raw_nodes: dict[str, Any] = data.get("nodes") or {}

    # Her düğüm için mutlak (x, y) koordinatını hesapla
    coords: dict[str, tuple[int, int]] = {}
    for nid, nd in raw_nodes.items():
        if nid == "root" or not isinstance(nd, dict):
            continue
        grp = groups.get(str(nd.get("group")))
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

    # Yönsüz komşuluk ve bağlantı orbit bilgisi ('root' hariç)
    adj: dict[str, set[str]] = {nid: set() for nid in coords}
    edge_orbits: dict[tuple[str, str], tuple[str, str, int]] = {}

    def _record_edge(a_id: str, b_id: str, raw_orb: int) -> None:
        if a_id == b_id or a_id not in coords or b_id not in coords:
            return
        key = (a_id, b_id) if int(a_id) < int(b_id) else (b_id, a_id)
        adj[a_id].add(b_id)
        adj[b_id].add(a_id)
        if key in edge_orbits:
            return
        na = raw_nodes[a_id]
        nb = raw_nodes[b_id]
        # PoE2DB aynı grup ve aynı orbit çizim kuralı (kısa yay)
        if na.get("group") == nb.get("group") and na.get("orbit") == nb.get("orbit") and int(na.get("orbit") or 0) > 0:
            orb = int(na["orbit"])
            sp = skills_per_orbit[orb] if 0 <= orb < len(skills_per_orbit) else 1
            ia = int(na.get("orbitIndex") or 0)
            ib = int(nb.get("orbitIndex") or 0)
            diff = (ia - ib + sp) % sp
            # diff > sp / 2 ise b -> a yerine a -> b en kısa yaydır
            signed_orb = orb if diff > (sp / 2.0) else -orb
            edge_orbits[key] = (a_id, b_id, signed_orb)
        elif raw_orb != 0:
            edge_orbits[key] = (a_id, b_id, int(raw_orb))
        else:
            edge_orbits[key] = (a_id, b_id, 0)

    for nid, nd in raw_nodes.items():
        if nid == "root" or nid not in coords or not isinstance(nd, dict):
            continue
        for conn in nd.get("connections") or []:
            if isinstance(conn, dict):
                cid = str(conn.get("id") or "").strip()
                c_orb = int(conn.get("orbit") or 0)
            else:
                cid = str(conn).strip()
                c_orb = 0
            if cid:
                _record_edge(nid, cid, c_orb)
        for field in ("out", "in"):
            for cid_raw in nd.get(field) or []:
                cid = str(cid_raw).strip()
                if cid and cid != "root":
                    _record_edge(nid, cid, 0)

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
                if nxt not in vis:
                    vis.add(nxt)
                    q.append(nxt)
        vis_by_tree[tid] = vis
        for nid in vis:
            if nid == sid:
                continue
            ic = str((raw_nodes.get(nid) or {}).get("icon") or "").strip()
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
            nd = raw_nodes[nid]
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
                if nd.get("isKeystone"):
                    kind = "keystone"
                elif nd.get("isNotable"):
                    kind = "notable"
                else:
                    kind = "small"
                display_name = str(nd.get("name") or "").strip()
                stats_clean = [
                    cleaned
                    for raw_st in (nd.get("stats") or [])
                    if (cleaned := clean_stat_text(raw_st))
                ]
                choices_clean = extract_choice_options(nd)
                raw_icon = str(nd.get("icon") or "").strip()
                icon_idx = icon_to_idx.get(raw_icon, -1)
            row_out: list[Any] = [x, y, kind, display_name, stats_clean, choices_clean, icon_idx]
            t_nodes[nid] = row_out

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
        "version": "1.0",
        "source": source,
        "orbit_radii": orbit_radii,
        "overview_bounds": [ov_min_x, ov_min_y, ov_max_x, ov_max_y],
        "icons": icons_list,
        "trees": trees_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build offline atlas_tree_map.json from PoE2DB data.")
    parser.add_argument("--url", default=DEFAULT_ATLAS_URL, help="PoE2DB Atlas JSON URL")
    parser.add_argument("--input", type=Path, default=None, help="Optional local JSON file path")
    parser.add_argument("--source", default=None, help="Optional source URL/label recorded in output JSON")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH, help="Output atlas_tree_map.json path")
    args = parser.parse_args()

    if args.input is not None:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        source = str(args.source or args.url)
    else:
        raw = _fetch_json(args.url)
        source = str(args.source or args.url)

    out_doc = build_atlas_tree_map(raw, source=source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    total_nodes = sum(len(t["nodes"]) for t in out_doc["trees"].values())
    total_edges = sum(len(t["edges"]) for t in out_doc["trees"].values())
    print(
        f"Wrote {args.out} ({args.out.stat().st_size} bytes): "
        f"{len(out_doc['trees'])} trees, {total_nodes} nodes, {total_edges} edges, {len(out_doc['icons'])} icons"
    )
    for tid, tdata in out_doc["trees"].items():
        print(f"  - {tid:10s}: {len(tdata['nodes']):3d} nodes, {len(tdata['edges']):3d} edges, start={tdata['start_label']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
