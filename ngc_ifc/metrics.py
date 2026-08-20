"""Partition quality, spatial-label comparison, and stability metrics."""

from __future__ import annotations

import random
from statistics import mean
from typing import Any

import networkx as nx
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score

from .decomposition import Decomposition, decompose
from .graph import GraphBundle


def _space_projection(bundle: GraphBundle) -> nx.Graph:
    """Return the collapsed view induced only by represented/derived spaces."""
    spaces = [node for node, data in bundle.collapsed.nodes(data=True) if data.get("node_type") == "space"]
    return bundle.collapsed.subgraph(spaces).copy()


def partition_labels(result: Decomposition, nodes: list[str]) -> list[str]:
    """Return final group labels aligned to a list of space IDs."""
    return [result.assignment.get(node, "UNASSIGNED") for node in nodes]


def partition_metrics(bundle: GraphBundle, result: Decomposition) -> dict[str, float]:
    """Measure a decomposition on the collapsed space graph.

    Storey labels are used only as an external comparison metric; they never
    participate in graph construction or partitioning.
    """
    graph = _space_projection(bundle)
    nodes = sorted(graph.nodes)
    communities = [set(group) for group in result.groups if group]
    if graph.number_of_edges() and communities:
        modularity = float(nx.community.modularity(graph, communities, weight="weight"))
    else:
        modularity = 0.0
    conductances = []
    all_nodes = set(nodes)
    for community in communities:
        complement = all_nodes - community
        if not complement or graph.number_of_edges() == 0:
            continue
        try:
            conductances.append(float(nx.conductance(graph, community, complement, weight="weight")))
        except ZeroDivisionError:
            continue
    predicted = partition_labels(result, nodes)
    storeys = [str(graph.nodes[node].get("storey", "UNASSIGNED")) for node in nodes]
    nmi = float(normalized_mutual_info_score(storeys, predicted)) if nodes else 0.0
    ari = float(adjusted_rand_score(storeys, predicted)) if nodes else 0.0
    return {
        "weighted_modularity": modularity,
        "mean_conductance": float(mean(conductances)) if conductances else 0.0,
        "nmi_storey": nmi,
        "ari_storey": ari,
    }


def stability_check(
    bundle: GraphBundle,
    baseline: Decomposition,
    budget: int,
    method: str,
    repeats: int = 10,
    seed: int = 0,
) -> dict[str, Any]:
    """Remove one random non-bridge door and recompute ten fixed-seed partitions."""
    true_bridge_elements = {
        element_id for bridge in baseline.layer1["bridges"] for element_id in [bridge["element_id"]]
    }
    candidates = sorted(
        element_id for element_id, element in bundle.elements.items()
        if element.get("kind") == "door" and element_id not in true_bridge_elements
        and bundle.bipartite.has_node(element_id) and bundle.bipartite.degree(element_id) > 0
    )
    if not candidates:
        return {"mean_ari": 1.0, "repeats_requested": repeats, "repeats_run": 0, "candidate_doors": 0, "aris": []}
    rng = random.Random(seed)
    spaces = sorted(node for node, data in bundle.collapsed.nodes(data=True) if data.get("node_type") == "space")
    baseline_labels = partition_labels(baseline, spaces)
    aris = []
    removed_ids = []
    for _ in range(repeats):
        element_id = rng.choice(candidates)
        removed_ids.append(element_id)
        collapsed = bundle.collapsed.copy()
        bipartite = bundle.bipartite.copy()
        if bipartite.has_node(element_id):
            bipartite.remove_node(element_id)
        for left, right, data in list(collapsed.edges(data=True)):
            if element_id not in data.get("elements", []):
                continue
            ids = list(data["elements"])
            weights = list(data.get("weights", [1.0] * len(ids)))
            index = ids.index(element_id)
            ids.pop(index)
            weights.pop(index)
            if ids:
                data["elements"] = ids
                data["weights"] = weights
                data["weight"] = sum(weights)
                data["distance"] = 1.0 / data["weight"]
            else:
                collapsed.remove_edge(left, right)
            break
        perturbed = GraphBundle(collapsed=collapsed, bipartite=bipartite, stats=bundle.stats,
                                mesh_log=bundle.mesh_log, storeys=bundle.storeys, elements=bundle.elements)
        result = decompose(perturbed, budget=budget, method=method)
        aris.append(float(adjusted_rand_score(baseline_labels, partition_labels(result, spaces))))
    return {
        "mean_ari": float(mean(aris)), "repeats_requested": repeats,
        "repeats_run": len(aris), "candidate_doors": len(candidates),
        "removed_door_ids": removed_ids, "aris": aris,
    }
