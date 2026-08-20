"""Stage A geometric space-access graph construction."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import networkx as nx
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .geometry import MeshLog, bbox_passage_dimensions, expand_perpendicular, geometry_settings, mesh_footprint
from .units import detect_length_unit, passage_weight, to_metres
from .util import safe_name

try:
    from ifcopenshell.util.element import get_aggregate, get_container, get_psets
except ImportError:  # pragma: no cover - supported IfcOpenShell provides these
    get_aggregate = get_container = get_psets = None


@dataclass
class GraphBundle:
    """All Stage A graph views and accounting for one IFC model."""

    bipartite: nx.Graph
    collapsed: nx.Graph
    stats: dict[str, Any]
    mesh_log: MeshLog
    storeys: dict[str, dict[str, Any]]
    elements: dict[str, dict[str, Any]]


def _storey(element: Any) -> Any | None:
    try:
        contained = get_container(element, ifc_class="IfcBuildingStorey") if get_container else None
        if contained is not None:
            return contained
        aggregate = get_aggregate(element) if get_aggregate else None
        while aggregate is not None:
            if aggregate.is_a("IfcBuildingStorey"):
                return aggregate
            aggregate = get_aggregate(aggregate) if get_aggregate else None
        return None
    except Exception:
        return None


def _stored_quantities(element: Any) -> tuple[float | None, float | None]:
    """Read only explicitly stored area/height quantities or properties."""
    try:
        psets = get_psets(element, qtos_only=False) if get_psets else {}
    except Exception:
        return None, None
    area = height = None
    for values in psets.values():
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            low = key.lower()
            if isinstance(value, (int, float)):
                if area is None and low in {"netfloorarea", "grossfloorarea", "area"}:
                    area = float(value)
                if height is None and low in {"height", "clearheight", "finishceilingheight"}:
                    height = float(value)
    return area, height


def _app_name(model: Any) -> str | None:
    apps = model.by_type("IfcApplication")
    if not apps:
        return None
    app = apps[0]
    return " ".join(filter(None, [getattr(app, "ApplicationFullName", None), getattr(app, "Version", None)])) or None


def _boundary_map(model: Any) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for boundary in model.by_type("IfcRelSpaceBoundary"):
        element = getattr(boundary, "RelatedBuildingElement", None)
        space = getattr(boundary, "RelatingSpace", None)
        if element is not None and space is not None and getattr(element, "GlobalId", None):
            result[element.GlobalId].add(space.GlobalId)
    return result


def _derive_spaces(
    model: Any,
    settings: Any,
    scale: float,
    storeys: dict[str, dict[str, Any]],
    mesh_log: MeshLog,
    existing_by_storey: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Derive enclosed plan regions from slab envelopes minus wall/column obstacles."""
    derived: list[dict[str, Any]] = []
    for storey_id, storey_data in storeys.items():
        existing = existing_by_storey.get(storey_id, [])
        slab_polys, obstacle_polys = [], []
        for type_name, destination in (("IfcSlab", slab_polys), ("IfcWall", obstacle_polys), ("IfcColumn", obstacle_polys)):
            for element in model.by_type(type_name):
                containing = _storey(element)
                if containing is None or containing.GlobalId != storey_id:
                    continue
                shape = mesh_footprint(element, settings, scale, mesh_log, storey_data["mid_z_m"])
                if shape and not shape.footprint.is_empty:
                    destination.append(shape.footprint)
        envelope = unary_union(slab_polys).buffer(0) if slab_polys else (
            unary_union(obstacle_polys).convex_hull if obstacle_polys else Polygon()
        )
        represented_area = sum(item["footprint"].area for item in existing)
        coverage = represented_area / envelope.area if envelope.area > 0 else (1.0 if existing else 0.0)
        if existing and coverage >= 0.30:
            continue
        free = envelope.difference(unary_union(obstacle_polys)).buffer(0) if not envelope.is_empty else Polygon()
        polygons = list(free.geoms) if hasattr(free, "geoms") else [free]
        polygons = [polygon for polygon in polygons if not polygon.is_empty and polygon.area > 0]
        occupied = unary_union([item["footprint"] for item in existing]).buffer(0) if existing else Polygon()
        index = 0
        for polygon in sorted(polygons, key=lambda p: (-p.area, p.centroid.x, p.centroid.y)):
            candidate = polygon.difference(occupied).buffer(0)
            parts = list(candidate.geoms) if hasattr(candidate, "geoms") else [candidate]
            for part in parts:
                if part.is_empty or part.area <= 1.0:
                    continue
                index += 1
                derived.append({
                    "id": f"DERIVED_{storey_id}_{index}",
                    "name": f"Derived space {index}",
                    "long_name": None,
                    "storey": storey_id,
                    "footprint": part,
                    "centroid": (part.centroid.x, part.centroid.y),
                    "stored_area": None,
                    "stored_height": None,
                    "derived": True,
                    "evidence": "wall_slab_free_region",
                })
    return derived


def _add_collapsed_edge(graph: nx.Graph, a: str, b: str, element: dict[str, Any]) -> None:
    """Add one access element to the collapsed space-only graph view."""
    if a == b:
        return
    if graph.has_edge(a, b):
        data = graph[a][b]
        data["elements"].append(element["id"])
        data["weights"].append(element["weight"])
        data["weight"] = sum(data["weights"])
        data["distance"] = 1.0 / data["weight"]
    else:
        graph.add_edge(
            a, b, elements=[element["id"]], weights=[element["weight"]],
            weight=element["weight"], weight_uniform=1.0,
            distance=1.0 / element["weight"], evidence=element["evidence"],
        )


def build_geometric_graph(model: Any, source_path: Path, element_timeout_s: float = 30.0) -> GraphBundle:
    """Build bipartite and collapsed graphs from IFC geometry.

    Returns a bipartite graph (spaces/access elements as nodes) for critical
    element analysis and a collapsed graph (spaces/EXTERIOR as nodes, access
    elements stored on edges) for cut algorithms.
    """
    scale, unit_label, unit_assumed = detect_length_unit(model)
    settings = geometry_settings()
    mesh_log = MeshLog()
    storey_entities = sorted(model.by_type("IfcBuildingStorey"), key=lambda s: (float(s.Elevation or 0), s.GlobalId))
    storeys: dict[str, dict[str, Any]] = {}
    elevations = [float(s.Elevation or 0) * scale for s in storey_entities]
    for index, storey in enumerate(storey_entities):
        elevation = elevations[index]
        upper = elevations[index + 1] if index + 1 < len(elevations) else elevation + 3.0
        storeys[storey.GlobalId] = {
            "id": storey.GlobalId,
            "name": safe_name(storey.Name, f"Storey {index + 1}"),
            "elevation_m": elevation,
            "mid_z_m": elevation + max(0.5, (upper - elevation) / 2),
        }
    if not storeys:
        storeys["UNASSIGNED_STOREY"] = {"id": "UNASSIGNED_STOREY", "name": "Unassigned storey", "elevation_m": 0.0, "mid_z_m": 1.5}

    default_storey = next(iter(storeys))
    spaces: list[dict[str, Any]] = []
    spaces_by_storey: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for space in model.by_type("IfcSpace"):
        containing = _storey(space)
        storey_id = containing.GlobalId if containing is not None and containing.GlobalId in storeys else default_storey
        shape = mesh_footprint(space, settings, scale, mesh_log, storeys[storey_id]["mid_z_m"], element_timeout_s)
        if shape is None or shape.footprint.is_empty:
            continue
        stored_area, stored_height = _stored_quantities(space)
        record = {
            "id": space.GlobalId,
            "name": safe_name(space.Name, space.GlobalId),
            "long_name": getattr(space, "LongName", None),
            "storey": storey_id,
            "footprint": shape.footprint,
            "centroid": (shape.footprint.centroid.x, shape.footprint.centroid.y),
            "stored_area": stored_area,
            "stored_height": to_metres(stored_height, scale),
            "derived": False,
            "evidence": "ifcspace_geometry",
        }
        spaces.append(record)
        spaces_by_storey[storey_id].append(record)

    derived = _derive_spaces(model, settings, scale, storeys, mesh_log, spaces_by_storey)
    for record in derived:
        spaces.append(record)
        spaces_by_storey[record["storey"]].append(record)

    bipartite = nx.Graph(view="bipartite")
    collapsed = nx.Graph(view="collapsed")
    elements: dict[str, dict[str, Any]] = {}
    for space in spaces:
        attrs = {key: value for key, value in space.items() if key != "footprint"}
        attrs.update(node_type="space", bipartite=0, footprint=space["footprint"])
        bipartite.add_node(space["id"], **attrs)
        collapsed.add_node(space["id"], **attrs)
    for storey_id, storey in storeys.items():
        exterior_id = f"EXTERIOR::{storey_id}"
        attrs = {"node_type": "exterior", "bipartite": 0, "storey": storey_id, "name": f"EXTERIOR — {storey['name']}"}
        bipartite.add_node(exterior_id, **attrs)
        collapsed.add_node(exterior_id, **attrs)

    boundary_map = _boundary_map(model)
    candidates: list[tuple[Any, str]] = [(door, "door") for door in model.by_type("IfcDoor")]
    filled_openings: set[str] = set()
    for rel in model.by_type("IfcRelFillsElement"):
        opening = getattr(rel, "RelatingOpeningElement", None)
        filling = getattr(rel, "RelatedBuildingElement", None)
        if opening is not None and filling is not None and filling.is_a("IfcDoor"):
            filled_openings.add(opening.GlobalId)
    opening_shapes: dict[str, Any] = {}
    for opening in model.by_type("IfcOpeningElement"):
        if opening.GlobalId in filled_openings:
            continue
        containing = _storey(opening)
        storey_id = containing.GlobalId if containing is not None and containing.GlobalId in storeys else default_storey
        shape = mesh_footprint(opening, settings, scale, mesh_log, storeys[storey_id]["mid_z_m"], element_timeout_s)
        opening_shapes[opening.GlobalId] = shape
        width, height = bbox_passage_dimensions(shape)
        label = f"{getattr(opening, 'Name', '')} {getattr(opening, 'ObjectType', '')}".lower()
        if any(token in label for token in ("door", "pass", "entry", "entrance")) or (
            width is not None and height is not None and 0.5 <= width <= 3.0 and height >= 1.8
        ):
            candidates.append((opening, "door"))

    agreement_counts: Counter[str] = Counter()
    evidence_counts: Counter[str] = Counter()
    doors_endpoint_counts = Counter()
    missing_width = 0
    per_door_agreement: list[dict[str, Any]] = []
    for element, kind in candidates:
        containing = _storey(element)
        storey_id = containing.GlobalId if containing is not None and containing.GlobalId in storeys else default_storey
        shape = opening_shapes.get(element.GlobalId) or mesh_footprint(
            element, settings, scale, mesh_log, storeys[storey_id]["mid_z_m"], element_timeout_s
        )
        if shape is None or shape.footprint.is_empty:
            endpoints: list[str] = []
            evidence = "geometry_unavailable"
            geom_width = geom_height = None
            center = None
        else:
            expanded = expand_perpendicular(shape.footprint, 0.3)
            ranked = []
            for space in spaces_by_storey.get(storey_id, []):
                area = expanded.intersection(space["footprint"]).area
                if area > 1e-8:
                    ranked.append((area, space["id"]))
            ranked.sort(key=lambda item: (-item[0], item[1]))
            endpoints = [item[1] for item in ranked[:2]]
            evidence = "door_space_intersection"
            if not endpoints:
                nearest = sorted(
                    (shape.footprint.distance(space["footprint"]), space["id"])
                    for space in spaces_by_storey.get(storey_id, [])
                )
                endpoints = [space_id for distance, space_id in nearest[:2] if distance <= 0.45]
                evidence = "door_space_nearest_geometry" if endpoints else "no_geometric_match"
            geom_width, geom_height = bbox_passage_dimensions(shape)
            center = (shape.footprint.centroid.x, shape.footprint.centroid.y)
        explicit_width = to_metres(getattr(element, "OverallWidth", None), scale)
        width_m = explicit_width if explicit_width and explicit_width > 0 else geom_width
        weight, was_missing = passage_weight(width_m)
        missing_width += int(was_missing)
        relationship_spaces = boundary_map.get(element.GlobalId, set())
        geometric_spaces = set(endpoints)
        if not relationship_spaces:
            agreement = "no_relationship_evidence"
        elif geometric_spaces == relationship_spaces or (len(geometric_spaces) == 2 and relationship_spaces.issuperset(geometric_spaces)):
            agreement = "agree"
        elif geometric_spaces & relationship_spaces:
            agreement = "partial"
        else:
            agreement = "disagree"
        agreement_counts[agreement] += 1
        evidence_counts[evidence] += 1
        doors_endpoint_counts[len(endpoints)] += 1
        record = {
            "id": element.GlobalId,
            "kind": kind,
            "ifc_class": element.is_a(),
            "name": safe_name(getattr(element, "Name", None), element.GlobalId),
            "storey": storey_id,
            "width_m": width_m,
            "height_m": to_metres(getattr(element, "OverallHeight", None), scale) or geom_height,
            "weight": weight,
            "weight_uniform": 1.0,
            "endpoints": endpoints.copy(),
            "evidence": evidence,
            "endpoint_evidence": [
                {"space_id": endpoint, "rule": evidence} for endpoint in endpoints
            ] + ([{
                "space_id": f"EXTERIOR::{storey_id}",
                "rule": "single_geometric_endpoint_exterior",
            }] if len(endpoints) == 1 else []),
            "center": center,
            "boundary_spaces": sorted(relationship_spaces),
            "boundary_agreement": agreement,
        }
        elements[record["id"]] = record
        node_attrs = {key: value for key, value in record.items() if key != "id"}
        bipartite.add_node(record["id"], node_type="door", bipartite=1, **node_attrs)
        targets = endpoints.copy()
        if len(targets) == 1:
            targets.append(f"EXTERIOR::{storey_id}")
        for target in targets:
            bipartite.add_edge(record["id"], target, weight=weight, weight_uniform=1.0, evidence=evidence)
        if len(targets) == 2:
            _add_collapsed_edge(collapsed, targets[0], targets[1], record)
        per_door_agreement.append({
            "door_id": record["id"], "name": record["name"],
            "geometric_spaces": sorted(geometric_spaces),
            "relationship_spaces": sorted(relationship_spaces), "agreement": agreement,
        })

    vertical_types = ("IfcStair", "IfcStairFlight", "IfcRamp", "IfcRampFlight", "IfcTransportElement")
    seen_vertical: set[str] = set()
    for type_name in vertical_types:
        for element in model.by_type(type_name):
            if element.GlobalId in seen_vertical:
                continue
            seen_vertical.add(element.GlobalId)
            shape = mesh_footprint(element, settings, scale, mesh_log, None, element_timeout_s)
            if shape is None:
                continue
            touched_storeys = [
                storey_id for storey_id, storey in storeys.items()
                if shape.z_min - 0.5 <= storey["elevation_m"] <= shape.z_max + 0.5
            ]
            containing = _storey(element)
            if containing is not None and containing.GlobalId in storeys and containing.GlobalId not in touched_storeys:
                touched_storeys.append(containing.GlobalId)
            landing_spaces: list[str] = []
            for storey_id in sorted(touched_storeys, key=lambda sid: storeys[sid]["elevation_m"]):
                ranked = sorted(
                    ((shape.footprint.buffer(0.3).intersection(space["footprint"]).area, space["id"])
                     for space in spaces_by_storey.get(storey_id, [])),
                    key=lambda item: (-item[0], item[1]),
                )
                matches = [space_id for area, space_id in ranked if area > 1e-8]
                if not matches and ranked:
                    nearest = min(
                        ((shape.footprint.distance(space["footprint"]), space["id"])
                         for space in spaces_by_storey.get(storey_id, [])), default=None
                    )
                    if nearest and nearest[0] <= 1.0:
                        matches = [nearest[1]]
                if matches:
                    landing_spaces.append(matches[0])
            landing_spaces = list(dict.fromkeys(landing_spaces))
            kind = "lift" if element.is_a("IfcTransportElement") else ("ramp" if "Ramp" in element.is_a() else "stair")
            record = {
                "id": element.GlobalId, "kind": kind, "ifc_class": element.is_a(),
                "name": safe_name(element.Name, element.GlobalId), "storeys": touched_storeys,
                "endpoints": landing_spaces, "width_m": None, "height_m": shape.z_max - shape.z_min,
                "weight": 1.0, "weight_uniform": 1.0,
                "evidence": "vertical_footprint_storey_intersection",
                "endpoint_evidence": [
                    {"space_id": endpoint, "rule": "vertical_footprint_storey_intersection"}
                    for endpoint in landing_spaces
                ],
                "center": (shape.footprint.centroid.x, shape.footprint.centroid.y),
            }
            elements[record["id"]] = record
            bipartite.add_node(record["id"], node_type="vertical", bipartite=1, **{k: v for k, v in record.items() if k != "id"})
            for target in landing_spaces:
                bipartite.add_edge(record["id"], target, weight=1.0, weight_uniform=1.0, evidence=record["evidence"])
            for left, right in zip(landing_spaces, landing_spaces[1:]):
                _add_collapsed_edge(collapsed, left, right, record)
            evidence_counts[record["evidence"]] += max(0, len(landing_spaces) - 1)

    total_doors = len(candidates)
    isolated_spaces = sorted(node for node, data in collapsed.nodes(data=True) if data.get("node_type") == "space" and collapsed.degree(node) == 0)
    components = nx.number_connected_components(collapsed) if collapsed.number_of_nodes() else 0
    stats = {
        "model": source_path.name,
        "schema_version": model.schema,
        "authoring_tool": _app_name(model),
        "entity_count": len(list(model)),
        "storeys": len(storeys),
        "spaces_ifc": len(model.by_type("IfcSpace")),
        "spaces_meshed": sum(not s["derived"] for s in spaces),
        "spaces_derived_geometrically": len(derived),
        "doors_total": total_doors,
        "doors_two_endpoints": doors_endpoint_counts[2],
        "doors_one_endpoint": doors_endpoint_counts[1],
        "doors_zero_endpoints": doors_endpoint_counts[0],
        "edge_count_per_evidence_rule": dict(sorted(evidence_counts.items())),
        "spaces_with_no_connection": isolated_spaces,
        "connected_components": components,
        "detected_unit": unit_label,
        "length_scale_to_m": scale,
        "unit_assumed": unit_assumed,
        "elements_failed_to_mesh": len(mesh_log.failures),
        "mesh_failures": mesh_log.failures,
        "slow_meshes": mesh_log.slow,
        "missing_passage_widths": missing_width,
        "space_boundaries_total": len(model.by_type("IfcRelSpaceBoundary")),
        "door_boundary_agreement_counts": dict(sorted(agreement_counts.items())),
        "per_door_boundary_agreement": per_door_agreement,
    }
    return GraphBundle(bipartite, collapsed, stats, mesh_log, storeys, elements)
