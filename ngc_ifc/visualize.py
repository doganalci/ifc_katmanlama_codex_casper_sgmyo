"""Human-checkable Stage A–C visual evidence."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.patches import Polygon as MplPolygon

from .graph import GraphBundle


EVIDENCE_COLORS = {
    "door_space_intersection": "#2b8cbe",
    "door_space_nearest_geometry": "#fdae6b",
    "vertical_footprint_storey_intersection": "#756bb1",
    "no_geometric_match": "#969696",
    "geometry_unavailable": "#d7301f",
}


def slug(value: str) -> str:
    """Make a stable, Windows-safe filename component."""
    result = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_.")
    return result or "storey"


def _parts(geometry: Any) -> list[Any]:
    if geometry is None or geometry.is_empty:
        return []
    return list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]


def draw_storey_plan(
    bundle: GraphBundle,
    storey_id: str,
    output: Path,
    partition: dict[str, str] | None = None,
    bridges: set[tuple[str, str]] | None = None,
    articulations: set[str] | None = None,
    title_prefix: str = "Stage A geometry graph",
) -> None:
    """Draw a real-coordinate plan from a GraphBundle's bipartite view.

    ``partition`` maps space IDs to block/final IDs for Stage B/C recolouring.
    """
    partition = partition or {}
    bridges = {tuple(sorted(edge)) for edge in (bridges or set())}
    articulations = articulations or set()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 8), constrained_layout=True)
    palette = plt.get_cmap("tab20")
    group_names = sorted(set(partition.values()))
    group_color = {name: palette(i % 20) for i, name in enumerate(group_names)}
    positions: dict[str, tuple[float, float]] = {}
    for node, data in bundle.bipartite.nodes(data=True):
        if data.get("node_type") != "space" or data.get("storey") != storey_id:
            continue
        footprint = data.get("footprint")
        color = group_color.get(partition.get(node), (0.78, 0.88, 0.93, 0.75))
        for polygon in _parts(footprint):
            if hasattr(polygon, "exterior"):
                ax.add_patch(MplPolygon(list(polygon.exterior.coords), closed=True, facecolor=color, edgecolor="#4d4d4d", linewidth=0.8, alpha=0.72))
        positions[node] = tuple(data.get("centroid", (0.0, 0.0)))
    for element_id, element in bundle.elements.items():
        center = element.get("center")
        element_storeys = set(element.get("storeys", [element.get("storey")]))
        if center is not None and storey_id in element_storeys:
            positions[element_id] = tuple(center)
    for left, right, data in bundle.bipartite.edges(data=True):
        if left not in positions or right not in positions:
            continue
        collapsed_pair = None
        if bundle.bipartite.nodes[left].get("node_type") == "space":
            element, space = right, left
        else:
            element, space = left, right
        endpoints = bundle.elements.get(element, {}).get("endpoints", [])
        if len(endpoints) == 2:
            collapsed_pair = tuple(sorted(endpoints))
        is_bridge = collapsed_pair in bridges if collapsed_pair else False
        color = "#cb181d" if is_bridge else EVIDENCE_COLORS.get(data.get("evidence"), "#636363")
        width = 3.2 if is_bridge else 0.7 + 1.2 * float(data.get("weight", 1.0))
        ax.plot([positions[left][0], positions[right][0]], [positions[left][1], positions[right][1]], color=color, linewidth=width, alpha=0.85, zorder=3)
    for node, point in positions.items():
        data = bundle.bipartite.nodes[node]
        node_type = data.get("node_type")
        marker = "o" if node_type == "space" else ("^" if node_type == "vertical" else "s")
        size = 115 if node_type == "space" else 60
        face = "#fee391" if node in articulations else ("white" if node_type != "space" else "#3182bd")
        hatch = "///" if node in articulations else None
        ax.scatter([point[0]], [point[1]], marker=marker, s=size, c=[face], edgecolors="#202020", linewidths=1.0, zorder=5, hatch=hatch)
        label = str(data.get("name", node))
        ax.annotate(label, point, xytext=(4, 4), textcoords="offset points", fontsize=7, zorder=6)
    storey_name = bundle.storeys[storey_id]["name"]
    ax.set_title(f"{title_prefix} — {storey_name}")
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlabel("world X (m)")
    ax.set_ylabel("world Y (m)")
    ax.grid(True, color="#eeeeee", linewidth=0.5)
    fig.savefig(output, dpi=160)
    plt.close(fig)


def draw_stage_a(bundle: GraphBundle, output_dir: Path) -> list[Path]:
    """Draw Stage A per-storey plans and a whole-building bipartite overview."""
    paths: list[Path] = []
    for storey_id, storey in bundle.storeys.items():
        path = output_dir / f"A1_storey_graph_{slug(storey['name'])}.png"
        draw_storey_plan(bundle, storey_id, path)
        paths.append(path)
    graph = bundle.bipartite
    fig, ax = plt.subplots(figsize=(11, 8), constrained_layout=True)
    pos = nx.spring_layout(graph, seed=0, weight="weight", iterations=200)
    storey_ids = list(bundle.storeys)
    palette = plt.get_cmap("tab10")
    colors = []
    shapes = {"space": "o", "door": "s", "vertical": "^", "exterior": "D"}
    for node, data in graph.nodes(data=True):
        if data.get("node_type") == "exterior":
            colors.append("#e31a1c")
        else:
            sid = data.get("storey") or next(iter(data.get("storeys", [])), None)
            colors.append(palette(storey_ids.index(sid) % 10) if sid in storey_ids else "#969696")
    for node_type, marker in shapes.items():
        nodes = [n for n, d in graph.nodes(data=True) if d.get("node_type") == node_type]
        if nodes:
            nx.draw_networkx_nodes(graph, pos, nodelist=nodes, node_shape=marker, node_size=170 if node_type == "space" else 100,
                                   node_color=[colors[list(graph.nodes).index(n)] for n in nodes], edgecolors="#222222", ax=ax, label=node_type)
    nx.draw_networkx_edges(graph, pos, width=[0.5 + graph[u][v].get("weight", 1.0) for u, v in graph.edges], alpha=0.7, ax=ax)
    labels = {n: str(d.get("name", n))[:28] for n, d in graph.nodes(data=True)}
    nx.draw_networkx_labels(graph, pos, labels=labels, font_size=6, ax=ax)
    ax.legend(frameon=False)
    ax.set_title("A2 — Whole-building geometric access graph")
    ax.axis("off")
    overview = output_dir / "A2_graph_overview.png"
    fig.savefig(overview, dpi=160)
    plt.close(fig)
    paths.append(overview)
    return paths
