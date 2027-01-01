"""PoE 2 1.0 çevrimdışı 7 Atlas Ağacı geometri yükleyicisi ve sorgu yardımcıları.

Saf Python modülü — Qt bağımlılığı yoktur.
"""

from __future__ import annotations

import json
import math
import sys
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .data_updater import resolve_data_file

ATLAS_TREE_ORDER: tuple[str, ...] = (
    "core",
    "breach",
    "expedition",
    "delirium",
    "ritual",
    "abyss",
    "temple",
)


@dataclass(frozen=True)
class AtlasChoiceOption:
    index: int
    stats: tuple[str, ...]

    @property
    def label(self) -> str:
        if not self.stats:
            return f"Option {self.index}"
        first = self.stats[0].splitlines()[0].strip()
        return first or f"Option {self.index}"


@dataclass(frozen=True)
class AtlasGraphNode:
    node_id: int
    x: int
    y: int
    kind: str  # "start" | "choice" | "keystone" | "notable" | "small"
    name: str
    stats: tuple[str, ...]
    choices: tuple[AtlasChoiceOption, ...] = ()
    icon: str = ""

    @property
    def is_choice(self) -> bool:
        return bool(self.choices) or self.kind == "choice"


@dataclass(frozen=True)
class AtlasGraphEdge:
    src_id: int
    dst_id: int
    orbit: int


@dataclass(frozen=True)
class AtlasTreeGraph:
    tree_id: str
    start_id: int
    start_raw_id: str
    start_label: str
    accent: str
    bounds: tuple[int, int, int, int]
    nodes: dict[int, AtlasGraphNode]
    edges: tuple[AtlasGraphEdge, ...]


@dataclass(frozen=True)
class AtlasTreeMap:
    version: str
    orbit_radii: tuple[int, ...]
    overview_bounds: tuple[int, int, int, int]
    trees: dict[str, AtlasTreeGraph]
    icons: tuple[str, ...] = ()


def _empty_atlas_map() -> AtlasTreeMap:
    return AtlasTreeMap(
        version="",
        orbit_radii=(0, 82, 162, 335, 493, 662, 846, 251, 1080, 1332),
        overview_bounds=(-4559, -6372, 4573, -211),
        trees={},
        icons=(),
    )


def _atlas_map_path() -> Path | None:
    try:
        hot = resolve_data_file("atlas_tree_map.json")
        if hot is not None:
            return hot
    except (OSError, PermissionError):
        pass
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "poe2_exalt_overlay" / "data" / "atlas_tree_map.json"
        if candidate.exists():
            return candidate
    bundled = Path(__file__).resolve().parent / "data" / "atlas_tree_map.json"
    return bundled if bundled.exists() else None


def _parse_bounds(raw: object, fallback: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        try:
            return (int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))
        except (TypeError, ValueError):
            pass
    return fallback


def _parse_choice_options(raw_choices: object) -> tuple[AtlasChoiceOption, ...]:
    if not isinstance(raw_choices, list) or not raw_choices:
        return ()
    parsed: list[AtlasChoiceOption] = []
    for pos, entry in enumerate(raw_choices, start=1):
        if isinstance(entry, list) and len(entry) >= 2:
            try:
                idx = int(entry[0])
            except (TypeError, ValueError):
                idx = pos
            raw_st = entry[1] if isinstance(entry[1], list) else [entry[1]]
            st_tuple = tuple(str(s).strip() for s in raw_st if str(s).strip())
            if st_tuple:
                parsed.append(AtlasChoiceOption(index=idx, stats=st_tuple))
        elif isinstance(entry, dict):
            try:
                idx = int(entry.get("index") or pos)
            except (TypeError, ValueError):
                idx = pos
            raw_st = entry.get("stats") or []
            if isinstance(raw_st, str):
                raw_st = [raw_st]
            st_tuple = tuple(str(s).strip() for s in raw_st if str(s).strip())
            if st_tuple:
                parsed.append(AtlasChoiceOption(index=idx, stats=st_tuple))
    return tuple(parsed)


def _resolve_node_icon(raw_ref: object, icons: tuple[str, ...]) -> str:
    if isinstance(raw_ref, int) and not isinstance(raw_ref, bool):
        if 0 <= raw_ref < len(icons):
            return icons[raw_ref]
        return ""
    if isinstance(raw_ref, str) and raw_ref.strip():
        return raw_ref.strip()
    return ""


def _parse_atlas_doc(doc: dict) -> AtlasTreeMap:
    raw_radii = doc.get("orbit_radii") or (0, 82, 162, 335, 493, 662, 846, 251, 1080, 1332)
    orbit_radii = tuple(int(r) for r in raw_radii)
    overview_bounds = _parse_bounds(doc.get("overview_bounds"), (-4559, -6372, 4573, -211))
    raw_icons = doc.get("icons")
    icons: tuple[str, ...] = (
        tuple(str(ic).strip() for ic in raw_icons) if isinstance(raw_icons, list) else ()
    )

    raw_trees = doc.get("trees") or {}
    trees: dict[str, AtlasTreeGraph] = {}
    if isinstance(raw_trees, dict):
        ordered_ids = [tid for tid in ATLAS_TREE_ORDER if tid in raw_trees] + [
            tid for tid in raw_trees if tid not in ATLAS_TREE_ORDER
        ]
        for tid in ordered_ids:
            td = raw_trees.get(tid)
            if not isinstance(td, dict):
                continue
            nodes: dict[int, AtlasGraphNode] = {}
            for raw_nid, val in (td.get("nodes") or {}).items():
                if not isinstance(val, list) or len(val) < 5:
                    continue
                try:
                    nid = int(raw_nid)
                    x, y = int(val[0]), int(val[1])
                except (TypeError, ValueError):
                    continue
                kind = str(val[2] or "small")
                name = str(val[3] or "")
                stats_raw = val[4] if isinstance(val[4], list) else []
                stats = tuple(str(s) for s in stats_raw if str(s).strip())
                choices = (
                    _parse_choice_options(val[5])
                    if len(val) >= 6 and isinstance(val[5], list)
                    else ()
                )
                if len(val) >= 7:
                    icon = _resolve_node_icon(val[6], icons)
                elif len(val) == 6 and not isinstance(val[5], list):
                    icon = _resolve_node_icon(val[5], icons)
                else:
                    icon = ""
                nodes[nid] = AtlasGraphNode(
                    node_id=nid,
                    x=x,
                    y=y,
                    kind=kind,
                    name=name,
                    stats=stats,
                    choices=choices,
                    icon=icon,
                )
            edges: list[AtlasGraphEdge] = []
            for raw_edge in td.get("edges") or []:
                if isinstance(raw_edge, list) and len(raw_edge) >= 2:
                    try:
                        s_id = int(raw_edge[0])
                        d_id = int(raw_edge[1])
                        orb = int(raw_edge[2]) if len(raw_edge) >= 3 else 0
                    except (TypeError, ValueError):
                        continue
                    if s_id in nodes and d_id in nodes:
                        edges.append(AtlasGraphEdge(src_id=s_id, dst_id=d_id, orbit=orb))
            try:
                start_id = int(td.get("start_id") or 0)
            except (TypeError, ValueError):
                start_id = 0
            trees[tid] = AtlasTreeGraph(
                tree_id=str(tid),
                start_id=start_id,
                start_raw_id=str(td.get("start_raw_id") or ""),
                start_label=str(td.get("start_label") or tid),
                accent=str(td.get("accent") or "#E8B84B"),
                bounds=_parse_bounds(td.get("bounds"), (-1000, -1000, 1000, 1000)),
                nodes=nodes,
                edges=tuple(edges),
            )
    return AtlasTreeMap(
        version=str(doc.get("version") or ""),
        orbit_radii=orbit_radii,
        overview_bounds=overview_bounds,
        trees=trees,
        icons=icons,
    )


_LOCK = threading.RLock()
_LOADED = False
_CACHE: AtlasTreeMap | None = None


def load_atlas_tree_map() -> AtlasTreeMap:
    global _LOADED, _CACHE
    with _LOCK:
        if _LOADED and _CACHE is not None:
            return _CACHE
        candidates: list[Path] = []
        primary = _atlas_map_path()
        if primary is not None:
            candidates.append(primary)
        bundled = Path(__file__).resolve().parent / "data" / "atlas_tree_map.json"
        if bundled.exists() and bundled not in candidates:
            candidates.append(bundled)
        for path in candidates:
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(doc, dict) and doc.get("trees"):
                    _CACHE = _parse_atlas_doc(doc)
                    _LOADED = True
                    return _CACHE
            except (OSError, PermissionError, json.JSONDecodeError, ValueError):
                continue
        _CACHE = _empty_atlas_map()
        _LOADED = True
        return _CACHE


def reset_atlas_tree_map_cache() -> None:
    global _LOADED, _CACHE
    with _LOCK:
        _LOADED = False
        _CACHE = None


def find_nearest_atlas_node(
    tree: AtlasTreeGraph,
    wx: float,
    wy: float,
    max_dist: float = 120.0,
) -> AtlasGraphNode | None:
    best: AtlasGraphNode | None = None
    best_d = max_dist
    for nd in tree.nodes.values():
        d = math.hypot(nd.x - wx, nd.y - wy)
        if d <= best_d:
            best_d = d
            best = nd
    return best


def match_recommended_node_ids(
    tree: AtlasTreeGraph,
    stage_node_names: Iterable[str],
) -> frozenset[int]:
    """Rehber aşama metinlerindeki gerçek notable/keystone adlarını düğüm ID'leriyle eşleştirir."""
    blobs = [str(s or "").strip().lower() for s in stage_node_names if str(s or "").strip()]
    if not blobs:
        return frozenset()
    matched: set[int] = set()
    for nd in tree.nodes.values():
        if nd.kind not in ("notable", "keystone", "choice"):
            continue
        nm = nd.name.strip().lower()
        if len(nm) < 4:
            continue
        if any(nm in blob for blob in blobs):
            matched.add(nd.node_id)
    return frozenset(matched)


def search_atlas_nodes(tree: AtlasTreeGraph, query: str) -> frozenset[int]:
    """Düğüm adı, stat metni veya çoktan seçmeli alt seçeneklerde arama yapar."""
    q = (query or "").strip().lower()
    if not q:
        return frozenset()
    matched: set[int] = set()
    for nd in tree.nodes.values():
        if q in nd.name.lower():
            matched.add(nd.node_id)
            continue
        if any(q in st.lower() for st in nd.stats):
            matched.add(nd.node_id)
            continue
        if any(q in st.lower() for opt in nd.choices for st in opt.stats):
            matched.add(nd.node_id)
    return frozenset(matched)


def _build_tree_adjacency(
    tree: AtlasTreeGraph,
    allowed: set[int] | None = None,
) -> dict[int, list[int]]:
    scope = allowed if allowed is not None else set(tree.nodes)
    adj: dict[int, set[int]] = {nid: set() for nid in scope}
    for edge in tree.edges:
        if edge.src_id in adj and edge.dst_id in adj and edge.src_id != edge.dst_id:
            adj[edge.src_id].add(edge.dst_id)
            adj[edge.dst_id].add(edge.src_id)
    return {nid: sorted(nbrs) for nid, nbrs in adj.items()}


def is_connected_atlas_path(tree: AtlasTreeGraph, node_ids: Iterable[int]) -> bool:
    """Verilen düğüm kümesinin ``tree.start_id`` üzerinden tek bağlı bileşen oluşturduğunu doğrular."""
    alloc = {int(nid) for nid in node_ids}
    if not alloc or tree.start_id not in alloc:
        return False
    if any(nid not in tree.nodes for nid in alloc):
        return False
    adj = _build_tree_adjacency(tree, allowed=alloc)
    visited: set[int] = {tree.start_id}
    queue = deque([tree.start_id])
    while queue:
        cur = queue.popleft()
        for nxt in adj[cur]:
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return visited == alloc


def shortest_atlas_path_to_node(
    tree: AtlasTreeGraph,
    allocated_ids: Iterable[int],
    target_id: int,
) -> tuple[int, ...]:
    """Tahsisli düğümlerden (veya ``tree.start_id``) hedefe en kısa BFS tahsissiz yolunu döndürür."""
    target = int(target_id)
    if target not in tree.nodes or tree.start_id not in tree.nodes:
        return ()
    sources: set[int] = ({int(nid) for nid in allocated_ids} & set(tree.nodes)) | {tree.start_id}
    if target in sources:
        return ()
    adj = _build_tree_adjacency(tree)
    parent: dict[int, int | None] = {src: None for src in sources}
    queue: deque[int] = deque(sorted(sources))
    found = False
    while queue and not found:
        cur = queue.popleft()
        for nxt in adj.get(cur, ()):
            if nxt not in parent:
                parent[nxt] = cur
                if nxt == target:
                    found = True
                    break
                queue.append(nxt)
    if not found:
        return ()
    rev_path: list[int] = []
    step: int | None = target
    while step is not None and parent[step] is not None:
        rev_path.append(step)
        step = parent[step]
    rev_path.reverse()
    return tuple(rev_path)


def prune_atlas_disconnected_nodes(
    tree: AtlasTreeGraph,
    allocated_ids: Iterable[int],
    remove_id: int,
) -> frozenset[int]:
    """``remove_id`` silindikten sonra ``tree.start_id`` bağlantısını koruyan tahsisli düğümleri döndürür."""
    if tree.start_id not in tree.nodes:
        return frozenset()
    rem = int(remove_id)
    valid: set[int] = ({int(nid) for nid in allocated_ids} & set(tree.nodes)) | {tree.start_id}
    if rem != tree.start_id:
        valid.discard(rem)
    adj = _build_tree_adjacency(tree, allowed=valid)
    reachable: set[int] = {tree.start_id}
    queue: deque[int] = deque([tree.start_id])
    while queue:
        cur = queue.popleft()
        for nxt in adj.get(cur, ()):
            if nxt not in reachable:
                reachable.add(nxt)
                queue.append(nxt)
    if not (reachable - {tree.start_id}):
        return frozenset()
    return frozenset(reachable)


__all__ = [
    "ATLAS_TREE_ORDER",
    "AtlasChoiceOption",
    "AtlasGraphEdge",
    "AtlasGraphNode",
    "AtlasTreeGraph",
    "AtlasTreeMap",
    "find_nearest_atlas_node",
    "is_connected_atlas_path",
    "load_atlas_tree_map",
    "match_recommended_node_ids",
    "prune_atlas_disconnected_nodes",
    "reset_atlas_tree_map_cache",
    "search_atlas_nodes",
    "shortest_atlas_path_to_node",
]

