"""IfcOpenShell meshing and 2D footprint extraction for Arm A."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import ifcopenshell.geom
import numpy as np
from shapely.geometry import LineString, MultiPoint, Polygon
from shapely.ops import polygonize, unary_union


@dataclass
class ShapeRecord:
    """A mesh reduced to plan geometry and vertical bounds."""

    footprint: Any
    z_min: float
    z_max: float
    elapsed_s: float
    fallback: str | None = None


@dataclass
class MeshLog:
    """Per-element meshing accounting; no failure is silently dropped."""

    failures: list[dict[str, Any]] = field(default_factory=list)
    slow: list[dict[str, Any]] = field(default_factory=list)

    def fail(self, element: Any, error: BaseException, elapsed: float) -> None:
        self.failures.append({
            "global_id": getattr(element, "GlobalId", f"#{element.id()}"),
            "class": element.is_a(),
            "error": type(error).__name__,
            "message": str(error),
            "elapsed_s": round(elapsed, 6),
        })


def geometry_settings() -> Any:
    """Create world-coordinate IfcOpenShell geometry settings."""
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    return settings


def _slice_triangle(points: np.ndarray, z: float, eps: float = 1e-8) -> LineString | None:
    hits: list[tuple[float, float]] = []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        a, b = points[i], points[j]
        da, db = a[2] - z, b[2] - z
        if abs(da) <= eps and abs(db) <= eps:
            hits.extend([(float(a[0]), float(a[1])), (float(b[0]), float(b[1]))])
        elif da * db <= 0 and abs(da - db) > eps:
            t = da / (da - db)
            p = a + t * (b - a)
            hits.append((float(p[0]), float(p[1])))
    unique = list(dict.fromkeys(hits))
    return LineString(unique[:2]) if len(unique) >= 2 and unique[0] != unique[1] else None


def mesh_footprint(
    element: Any,
    settings: Any,
    unit_scale: float,
    log: MeshLog,
    z_hint_m: float | None = None,
    element_timeout_s: float = 30.0,
) -> ShapeRecord | None:
    """Mesh one IFC element and extract a metre-based horizontal slice footprint.

    This function is the only wrapper around ``create_shape``. Native calls are
    caught per element. The Windows-compatible timeout is a soft elapsed-time
    limit; hard model isolation is supplied by the batch subprocess.
    """
    started = time.perf_counter()
    try:
        shape = ifcopenshell.geom.create_shape(settings, element)
        elapsed = time.perf_counter() - started
        vertices = np.asarray(shape.geometry.verts, dtype=float).reshape((-1, 3)) * unit_scale
        faces = np.asarray(shape.geometry.faces, dtype=int).reshape((-1, 3))
        if not len(vertices) or not len(faces):
            raise ValueError("empty tessellation")
        z_min, z_max = float(vertices[:, 2].min()), float(vertices[:, 2].max())
        z = z_hint_m if z_hint_m is not None and z_min <= z_hint_m <= z_max else (z_min + z_max) / 2
        lines = []
        for face in faces:
            line = _slice_triangle(vertices[face], z)
            if line is not None:
                lines.append(line)
        polygons = list(polygonize(unary_union(lines))) if lines else []
        footprint = unary_union(polygons).buffer(0) if polygons else Polygon()
        fallback = None
        if footprint.is_empty or footprint.area <= 1e-8:
            projected = []
            for face in faces:
                tri = Polygon(vertices[face, :2])
                if tri.is_valid and tri.area > 1e-10:
                    projected.append(tri)
            footprint = unary_union(projected).buffer(0) if projected else MultiPoint(vertices[:, :2]).convex_hull
            fallback = "triangle_projection"
        if elapsed > element_timeout_s:
            log.slow.append({
                "global_id": getattr(element, "GlobalId", f"#{element.id()}"),
                "class": element.is_a(),
                "elapsed_s": round(elapsed, 6),
                "limit_s": element_timeout_s,
            })
        return ShapeRecord(footprint, z_min, z_max, elapsed, fallback)
    except Exception as exc:
        log.fail(element, exc, time.perf_counter() - started)
        return None


def expand_perpendicular(footprint: Any, distance_m: float = 0.3) -> Any:
    """Extend a door footprint along its narrow (wall-normal) axis."""
    if footprint is None or footprint.is_empty:
        return Polygon()
    rectangle = footprint.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords)[:-1] if hasattr(rectangle, "exterior") else []
    if len(coords) != 4:
        return footprint.buffer(distance_m)
    edges = []
    for index in range(4):
        a = np.asarray(coords[index], dtype=float)
        b = np.asarray(coords[(index + 1) % 4], dtype=float)
        edges.append((float(np.linalg.norm(b - a)), b - a))
    _, long_vec = max(edges, key=lambda item: item[0])
    norm = float(np.linalg.norm(long_vec))
    if norm <= 1e-12:
        return footprint.buffer(distance_m)
    normal = np.asarray([-long_vec[1], long_vec[0]]) / norm
    points = []
    base_coords = list(footprint.convex_hull.exterior.coords) if hasattr(footprint.convex_hull, "exterior") else coords
    for point in base_coords:
        p = np.asarray(point[:2], dtype=float)
        points.extend([tuple(p + normal * distance_m), tuple(p - normal * distance_m)])
    return MultiPoint(points).convex_hull.buffer(1e-6)


def bbox_passage_dimensions(shape: ShapeRecord | None) -> tuple[float | None, float | None]:
    """Estimate horizontal clear width and vertical height from a shape record."""
    if shape is None or shape.footprint.is_empty:
        return None, None
    rect = shape.footprint.minimum_rotated_rectangle
    coords = list(rect.exterior.coords) if hasattr(rect, "exterior") else []
    lengths = [math.dist(coords[i], coords[i + 1]) for i in range(min(4, len(coords) - 1))]
    width = max(lengths) if lengths else None
    return width, max(0.0, shape.z_max - shape.z_min)
