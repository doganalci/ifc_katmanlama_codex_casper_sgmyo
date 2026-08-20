from __future__ import annotations

import networkx as nx

from ngc_ifc.decomposition import decompose, layer1_analysis
from ngc_ifc.geometry import MeshLog
from ngc_ifc.graph import GraphBundle


def _bundle(edges: list[tuple[str, str, str]], spaces: list[str]) -> GraphBundle:
    collapsed = nx.Graph(view="collapsed")
    bipartite = nx.Graph(view="bipartite")
    for space in spaces:
        attrs = {"node_type": "space", "name": space, "storey": "S", "centroid": (0.0, 0.0)}
        collapsed.add_node(space, **attrs)
        bipartite.add_node(space, bipartite=0, **attrs)
    elements = {}
    for left, right, door in edges:
        record = {"id": door, "kind": "door", "name": door, "width_m": 1.0, "weight": 1.0, "endpoints": [left, right], "evidence": "toy"}
        elements[door] = record
        bipartite.add_node(door, node_type="door", bipartite=1, **{key: value for key, value in record.items() if key != "id"})
        bipartite.add_edge(left, door, weight=1.0)
        bipartite.add_edge(door, right, weight=1.0)
        collapsed.add_edge(left, right, elements=[door], weights=[1.0], weight=1.0, distance=1.0, weight_uniform=1.0)
    stats = {"doors_total": len(edges), "doors_two_endpoints": len(edges), "doors_one_endpoint": 0, "doors_zero_endpoints": 0}
    return GraphBundle(bipartite, collapsed, stats, MeshLog(), {"S": {"name": "Toy"}}, elements)


def test_two_rooms_one_door_is_exactly_one_bridge():
    bundle = _bundle([("A", "B", "D")], ["A", "B"])
    layer1, _ = layer1_analysis(bundle)
    assert len(layer1["bridges"]) == 1
    assert layer1["bridges"][0]["element_id"] == "D"
    assert layer1["critical_doors"] == ["D"]


def test_ring_is_one_block_without_bridges():
    edges = [("A", "B", "D1"), ("B", "C", "D2"), ("C", "D", "D3"), ("D", "A", "D4")]
    bundle = _bundle(edges, ["A", "B", "C", "D"])
    layer1, blocks = layer1_analysis(bundle)
    assert layer1["bridges"] == []
    assert len(blocks) == 1
    assert blocks[0] == {"A", "B", "C", "D"}


def test_corridor_serving_five_rooms_is_articulation():
    rooms = [f"R{i}" for i in range(5)]
    bundle = _bundle([("C", room, f"D{i}") for i, room in enumerate(rooms)], ["C", *rooms])
    layer1, _ = layer1_analysis(bundle)
    assert "C" in layer1["critical_corridors"]
    result = decompose(bundle, budget=12)
    assert set(result.assignment) == {"C", *rooms}
    assert all(nx.is_connected(bundle.collapsed.subgraph(group)) for group in result.groups)


def test_budget_split_is_deterministic_and_connected():
    spaces = [f"R{i}" for i in range(10)]
    edges = [(spaces[i], spaces[(i + 1) % len(spaces)], f"D{i}") for i in range(len(spaces))]
    bundle = _bundle(edges, spaces)
    first = decompose(bundle, budget=4)
    second = decompose(bundle, budget=4)
    assert first.assignment == second.assignment
    assert max(map(len, first.groups)) <= 4
    assert all(nx.is_connected(bundle.collapsed.subgraph(group)) for group in first.groups)
