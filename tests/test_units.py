from __future__ import annotations

import ifcopenshell

from ngc_ifc.units import detect_length_unit, passage_weight, to_metres


def _unit_model(prefix: str | None):
    model = ifcopenshell.file(schema="IFC4")
    unit = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix=prefix, Name="METRE")
    assignment = model.create_entity("IfcUnitAssignment", Units=[unit])
    model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="Units", UnitsInContext=assignment)
    return model


def test_millimetre_and_metre_widths_normalise_identically():
    mm_scale, mm_label, mm_assumed = detect_length_unit(_unit_model("MILLI"))
    m_scale, m_label, m_assumed = detect_length_unit(_unit_model(None))
    assert to_metres(900.0, mm_scale) == to_metres(0.9, m_scale) == 0.9
    assert mm_label == "MILLI METRE"
    assert m_label == "METRE"
    assert not mm_assumed and not m_assumed


def test_passage_weight_clamps_and_logs_unknown():
    assert passage_weight(0.2) == (0.5, False)
    assert passage_weight(5.0) == (3.0, False)
    assert passage_weight(None) == (1.0, True)
