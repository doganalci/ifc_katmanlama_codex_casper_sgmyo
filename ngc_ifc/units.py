"""IFC length-unit detection and normalisation."""

from __future__ import annotations

from typing import Any


PREFIX_SCALE = {
    None: 1.0,
    "": 1.0,
    "MILLI": 1e-3,
    "CENTI": 1e-2,
    "DECI": 1e-1,
    "DECA": 1e1,
    "HECTO": 1e2,
    "KILO": 1e3,
    "MICRO": 1e-6,
}


def prefix_scale(prefix: str | None) -> float:
    """Return metres per SI metre-prefix unit; raises for unknown prefixes."""
    key = prefix.upper() if isinstance(prefix, str) else prefix
    if key not in PREFIX_SCALE:
        raise ValueError(f"Unsupported SI prefix: {prefix!r}")
    return PREFIX_SCALE[key]


def detect_length_unit(model: Any) -> tuple[float, str, bool]:
    """Return ``(metres_per_model_unit, label, assumed)`` for an IFC model."""
    try:
        projects = model.by_type("IfcProject")
        assignment = projects[0].UnitsInContext if projects else None
        units = list(getattr(assignment, "Units", ()) or ())
        for unit in units:
            if getattr(unit, "UnitType", None) != "LENGTHUNIT":
                continue
            if unit.is_a("IfcSIUnit"):
                prefix = getattr(unit, "Prefix", None)
                scale = prefix_scale(prefix)
                label = f"{prefix + ' ' if prefix else ''}METRE"
                return scale, label, False
            if unit.is_a("IfcConversionBasedUnit"):
                factor = unit.ConversionFactor
                value = float(factor.ValueComponent.wrappedValue)
                component = factor.UnitComponent
                base = prefix_scale(getattr(component, "Prefix", None))
                return value * base, str(unit.Name), False
    except Exception:
        pass
    return 1.0, "METRE (assumed)", True


def to_metres(value: float | int | None, scale: float) -> float | None:
    """Convert a scalar model-space length to metres."""
    return None if value is None else float(value) * float(scale)


def passage_weight(width_m: float | None) -> tuple[float, bool]:
    """Return width capacity clamped to [0.5, 3.0] and an unknown-width flag."""
    if width_m is None or width_m <= 0:
        return 1.0, True
    return max(0.5, min(3.0, float(width_m))), False
