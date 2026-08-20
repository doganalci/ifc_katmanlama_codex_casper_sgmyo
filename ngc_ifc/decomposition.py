"""Stages B and C: natural structural cuts and budget-constrained refinement."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import networkx as nx

from .graph import GraphBundle


@dataclass
class Decomposition:
    """Layer reports plus the final unique connected space partition."""

    layer1: dict[str, Any]
    groups: list[set[str]]
    assignment: dict[str, str]
    cut_set: list[dict[str, Any]]
    quotient_edges: list[list[str]]
    split_edges: list[tuple[str, str]]


def _space_nodes(graph: nx.Graph) -> set[str]:
    return {node for node, data in graph.nodes(data=True) if data.get("node_type") == "space"}


def _true_bridges(graph: nx.Graph) -> list[tuple[str, str]]:
    """Return bridge pairs from a collapsed graph, excluding parallel accesses."""
    if graph.number_of_nodes() == 0:
        return []
    result = []
    for left, right in nx.bridges(graph):
        if len(graph[left][right].get("elements", [])) == 1:
            result.append(tuple(sorted((left, right))))
    return sorted(set(result))


def layer1_analysis(bundle: GraphBundle) -> tuple[dict[str, Any], list[set[str]]]:
    """Analyse the collapsed view and return parameter-free Layer 1 blocks.

    The collapsed view is expected: spaces/EXTERIOR are nodes and physical
    doors/verticals are edge attributes. Critical physical nodes are checked on
    the separate bipartite view.
    """
    graph = bundle.collapsed
    spaces = _space_nodes(graph)
    bridges = _true_bridges(graph)
    articulation_all = sorted(nx.articulation_points(graph)) if graph.number_of_nodes() else []
    articulation_spaces = [node for node in articulation_all if node in spaces]
    bip_articulation = sorted(nx.articulation_points(bundle.bipartite)) if bundle.bipartite.number_of_nodes() else []
    critical_doors = [node for node in bip_articulation if bundle.bipartite.nodes[node].get("node_type") == "door"]
    critical_verticals = [node for node in bip_articulation if bundle.bipartite.nodes[node].get("node_type") == "vertical"]
    critical_corridors = [node for node in bip_articulation if bundle.bipartite.nodes[node].get("node_type") == "space"]

    raw_components = [set(component) for component in nx.biconnected_components(graph)] if graph.number_of_edges() else []
    covered = set().union(*raw_components) if raw_components else set()
    raw_components.extend([{node} for node in sorted(graph.nodes) if node not in covered])
    raw_components.sort(key=lambda values: (min(values) if values else "", len(values)))
    membership: dict[str, list[int]] = defaultdict(list)
    for index, component in enumerate(raw_components):
        for node in component & spaces:
            membership[node].append(index)

    assigned_component: dict[str, int] = {}
    for node in sorted(spaces):
        candidates = membership.get(node, [])
        if not candidates:
            continue
        if len(candidates) == 1 or node not in articulation_spaces:
            assigned_component[node] = candidates[0]
            continue
        scores = []
        for index in candidates:
            component = raw_components[index]
            internal_edges = sum(1 for neighbor in graph.neighbors(node) if neighbor in component)
            component_spaces = len(component & spaces)
            scores.append((-internal_edges, component_spaces, index))
        assigned_component[node] = min(scores)[2]

    blocks: list[set[str]] = []
    for index in range(len(raw_components)):
        values = {node for node, owner in assigned_component.items() if owner == index}
        if values and values not in blocks:
            blocks.append(values)
    assigned = set().union(*blocks) if blocks else set()
    blocks.extend([{node} for node in sorted(spaces - assigned)])

    # Removing shared articulation ownership can expose disconnected remnants;
    # split those now so every candidate passed to Layer 2 is connected.
    connected_blocks: list[set[str]] = []
    for block in blocks:
        induced = graph.subgraph(block)
        if induced.number_of_nodes() and nx.is_connected(induced):
            connected_blocks.append(block)
        else:
            connected_blocks.extend(set(component) for component in nx.connected_components(induced))
    connected_blocks.sort(key=lambda values: (min(values), len(values)))

    bridge_records = []
    for left, right in bridges:
        for element_id in graph[left][right].get("elements", []):
            element = bundle.elements.get(element_id, {})
            bridge_records.append({
                "between_nodes": [left, right], "element_id": element_id,
                "kind": element.get("kind", "door"), "name": element.get("name", element_id),
                "width_m": element.get("width_m"),
            })
    block_cut_nodes, block_cut_edges = [], []
    for index, component in enumerate(raw_components, start=1):
        block_id = f"B{index}"
        block_cut_nodes.append({"id": block_id, "kind": "block", "members": sorted(component)})
        for articulation in sorted(set(component) & set(articulation_all)):
            articulation_id = f"A::{articulation}"
            block_cut_edges.append([block_id, articulation_id])
    for articulation in articulation_all:
        block_cut_nodes.append({"id": f"A::{articulation}", "kind": "articulation", "element_id": articulation})

    layer1 = {
        "bridges": bridge_records,
        "bridge_pairs": [list(edge) for edge in bridges],
        "articulation_points": articulation_all,
        "articulation_spaces": articulation_spaces,
        "critical_doors": critical_doors,
        "critical_verticals": critical_verticals,
        "critical_corridors": critical_corridors,
        "biconnected_components": [sorted(component) for component in raw_components],
        "blocks": [{"id": f"L1_{i + 1}", "space_ids": sorted(block), "n_spaces": len(block)} for i, block in enumerate(connected_blocks)],
        "block_cut_tree": {"nodes": block_cut_nodes, "edges": block_cut_edges},
    }
    return layer1, connected_blocks


def _girvan_newman_split(graph: nx.Graph, budget: int) -> tuple[list[set[str]], list[tuple[str, str]]]:
    """Split one connected collapsed-view block by weighted edge betweenness."""
    work = graph.copy()
    removed: list[tuple[str, str]] = []
    while work.number_of_nodes() > budget:
        components = [set(component) for component in nx.connected_components(work)]
        if components and max(map(len, components)) <= budget:
            break
        oversized = min(
            (component for component in components if len(component) > budget),
            key=lambda values: (-len(values), min(values)),
        )
        subgraph = work.subgraph(oversized)
        centrality = nx.edge_betweenness_centrality(subgraph, weight="distance", normalized=True)
        if not centrality:
            break
        maximum = max(centrality.values())
        edge = min(tuple(sorted(pair)) for pair, value in centrality.items() if abs(value - maximum) <= 1e-12)
        work.remove_edge(*edge)
        removed.append(edge)
    groups = [set(component) for component in nx.connected_components(work)]
    return sorted(groups, key=lambda values: min(values)), removed


def _leiden_split(graph: nx.Graph, budget: int) -> tuple[list[set[str]], list[tuple[str, str]]]:
    """Split one connected collapsed-view block with deterministic Leiden resolution."""
    import igraph as ig
    import leidenalg

    nodes = sorted(graph.nodes)
    node_index = {node: index for index, node in enumerate(nodes)}
    edges = [(node_index[left], node_index[right]) for left, right in graph.edges]
    weights = [float(graph[left][right].get("weight", 1.0)) for left, right in graph.edges]
    igraph = ig.Graph(n=len(nodes), edges=edges, directed=False)
    resolution = 0.05
    groups: list[set[str]] = [set(nodes)]
    for _ in range(18):
        partition = leidenalg.find_partition(
            igraph, leidenalg.RBConfigurationVertexPartition,
            weights=weights, resolution_parameter=resolution, seed=0,
        )
        groups = []
        for community in partition:
            members = {nodes[index] for index in community}
            groups.extend(set(component) for component in nx.connected_components(graph.subgraph(members)))
        if max(map(len, groups), default=0) <= budget:
            break
        resolution *= 1.7
    if max(map(len, groups), default=0) > budget:
        final, removed = _girvan_newman_split(graph, budget)
        return final, removed
    assignment = {node: index for index, group in enumerate(groups) for node in group}
    removed = [tuple(sorted((left, right))) for left, right in graph.edges if assignment[left] != assignment[right]]
    return sorted(groups, key=lambda values: min(values)), sorted(removed)


def _element_between(bundle: GraphBundle, element_id: str, between: list[str]) -> dict[str, Any]:
    element = bundle.elements.get(element_id, {})
    return {
        "element_id": element_id,
        "kind": str(element.get("kind", "door")).lower(),
        "name": element.get("name", element_id),
        "width_m": element.get("width_m"),
        "between": between,
    }


def decompose(bundle: GraphBundle, budget: int = 12, method: str = "betweenness") -> Decomposition:
    """Run both cut layers on a GraphBundle and assert a connected partition.

    The collapsed graph is used for cuts; the bipartite view supplies critical
    doors, verticals, and corridors for the Layer 1 report.
    """
    if budget < 1:
        raise ValueError("budget must be positive")
    layer1, blocks = layer1_analysis(bundle)
    final_groups: list[set[str]] = []
    split_edges: list[tuple[str, str]] = []
    for block in blocks:
        induced = bundle.collapsed.subgraph(block).copy()
        if len(block) <= budget:
            final_groups.append(set(block))
            continue
        if method == "leiden":
            groups, removed = _leiden_split(induced, budget)
        elif method == "betweenness":
            groups, removed = _girvan_newman_split(induced, budget)
        else:
            raise ValueError(f"Unknown Layer 2 method: {method}")
        final_groups.extend(groups)
        split_edges.extend(removed)
    final_groups = [group for group in final_groups if group]
    final_groups.sort(key=lambda values: min(values))
    assignment = {node: f"G{index + 1}" for index, group in enumerate(final_groups) for node in sorted(group)}
    expected_spaces = _space_nodes(bundle.collapsed)
    if set(assignment) != expected_spaces:
        missing = sorted(expected_spaces - set(assignment))
        raise AssertionError(f"Partition does not cover all spaces: {missing}")
    for group in final_groups:
        induced = bundle.collapsed.subgraph(group)
        if len(group) > 1 and not nx.is_connected(induced):
            raise AssertionError(f"Final subgraph is disconnected: {sorted(group)}")
        if len(group) > budget:
            raise AssertionError(f"Final subgraph exceeds budget {budget}: {len(group)}")

    cut_by_element: dict[str, dict[str, Any]] = {}
    quotient_edges: list[list[str]] = []
    for left, right, data in bundle.collapsed.edges(data=True):
        left_group = assignment.get(left, "EXTERIOR")
        right_group = assignment.get(right, "EXTERIOR")
        if left_group == right_group:
            continue
        between = sorted([left_group, right_group])
        for element_id in sorted(data.get("elements", [])):
            cut_by_element[element_id] = _element_between(bundle, element_id, between)
            quotient_edges.append([between[0], between[1], element_id])

    critical_spaces = set(layer1["critical_corridors"])
    for space_id in sorted(critical_spaces):
        neighbor_groups = sorted({assignment.get(neighbor, "EXTERIOR") for neighbor in bundle.collapsed.neighbors(space_id)} | {assignment[space_id]})
        if len(neighbor_groups) > 1:
            data = bundle.collapsed.nodes[space_id]
            cut_by_element[space_id] = {
                "element_id": space_id, "kind": "space",
                "name": data.get("name", space_id), "width_m": None,
                "between": neighbor_groups,
            }
    return Decomposition(
        layer1=layer1, groups=final_groups, assignment=assignment,
        cut_set=sorted(cut_by_element.values(), key=lambda value: value["element_id"]),
        quotient_edges=sorted(quotient_edges), split_edges=sorted(set(split_edges)),
    )


def decomposition_payload(
    bundle: GraphBundle,
    result: Decomposition,
    model_name: str,
    corpus_name: str,
    manifest_ok: bool,
    budget: int,
    method: str,
    stamp: dict[str, Any],
    status: str,
) -> dict[str, Any]:
    """Create the exact shared C3 JSON schema from a completed decomposition."""
    subgraphs = []
    for index, spaces in enumerate(result.groups, start=1):
        group_id = f"G{index}"
        door_ids: set[str] = set()
        storeys: set[str] = set()
        for space_id in spaces:
            storey_id = bundle.collapsed.nodes[space_id].get("storey")
            if storey_id in bundle.storeys:
                storeys.add(bundle.storeys[storey_id]["name"])
            for neighbor in bundle.collapsed.neighbors(space_id):
                door_ids.update(bundle.collapsed[space_id][neighbor].get("elements", []))
        subgraphs.append({
            "id": group_id, "space_ids": sorted(spaces), "door_ids": sorted(door_ids),
            "storeys": sorted(storeys), "n_spaces": len(spaces),
        })
    edges = []
    for left, right, data in bundle.collapsed.edges(data=True):
        for element_id in data.get("elements", []):
            edges.append([left, right, element_id])
    stats = bundle.stats
    return {
        "stamp": stamp,
        "model": model_name,
        "corpus": corpus_name,
        "manifest_ok": bool(manifest_ok),
        "method": "natural_geometric",
        "budget": int(budget),
        "layer2_method": method,
        "status": status,
        "subgraphs": subgraphs,
        "cut_set": result.cut_set,
        "quotient_edges": result.quotient_edges,
        "edges": sorted(edges),
        "unassigned_spaces": sorted(_space_nodes(bundle.collapsed) - set(result.assignment)),
        "coverage": {
            "doors_total": stats["doors_total"],
            "doors_two_endpoints": stats["doors_two_endpoints"],
            "doors_one_endpoint": stats["doors_one_endpoint"],
            "doors_zero_endpoints": stats["doors_zero_endpoints"],
        },
    }
