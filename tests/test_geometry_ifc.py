from __future__ import annotations

from pathlib import Path

import ifcopenshell

from ngc_ifc.graph import build_geometric_graph


def _placement(model, x: float, y: float, z: float = 0.0):
    point = model.create_entity("IfcCartesianPoint", Coordinates=(x, y, z))
    return model.create_entity("IfcAxis2Placement3D", Location=point)


def _representation(model, context, x: float, y: float, xdim: float, ydim: float, height: float):
    profile_pos = model.create_entity(
        "IfcAxis2Placement2D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
    )
    profile = model.create_entity(
        "IfcRectangleProfileDef", ProfileType="AREA", Position=profile_pos,
        XDim=xdim, YDim=ydim,
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid", SweptArea=profile,
        Position=_placement(model, x, y),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=height,
    )
    shape = model.create_entity(
        "IfcShapeRepresentation", ContextOfItems=context,
        RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[shape])


def make_two_room_ifc(path: Path) -> tuple[str, str, str]:
    model = ifcopenshell.file(schema="IFC4")
    unit = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    units = model.create_entity("IfcUnitAssignment", Units=[unit])
    world = _placement(model, 0.0, 0.0)
    context = model.create_entity(
        "IfcGeometricRepresentationContext", ContextIdentifier="Model", ContextType="Model",
        CoordinateSpaceDimension=3, Precision=1e-5, WorldCoordinateSystem=world,
    )
    project = model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="Toy project", RepresentationContexts=[context], UnitsInContext=units)
    storey = model.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Ground", CompositionType="ELEMENT", Elevation=0.0)
    space1 = model.create_entity(
        "IfcSpace", GlobalId=ifcopenshell.guid.new(), Name="Left room", CompositionType="ELEMENT",
        Representation=_representation(model, context, -2.0, 0.0, 4.0, 4.0, 3.0),
    )
    space2 = model.create_entity(
        "IfcSpace", GlobalId=ifcopenshell.guid.new(), Name="Right room", CompositionType="ELEMENT",
        Representation=_representation(model, context, 2.0, 0.0, 4.0, 4.0, 3.0),
    )
    door = model.create_entity(
        "IfcDoor", GlobalId=ifcopenshell.guid.new(), Name="Shared door",
        OverallHeight=2.1, OverallWidth=1.0, PredefinedType="DOOR",
        Representation=_representation(model, context, 0.0, 0.0, 0.2, 1.0, 2.1),
    )
    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=project, RelatedObjects=[storey])
    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=storey, RelatedObjects=[space1, space2])
    model.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), RelatedElements=[door], RelatingStructure=storey)
    model.write(str(path))
    return space1.GlobalId, space2.GlobalId, door.GlobalId


def test_door_matches_exactly_two_geometric_spaces(tmp_path: Path):
    path = tmp_path / "two_rooms.ifc"
    left, right, door = make_two_room_ifc(path)
    model = ifcopenshell.open(str(path))
    bundle = build_geometric_graph(model, path)
    assert set(bundle.elements[door]["endpoints"]) == {left, right}
    assert bundle.stats["doors_two_endpoints"] == 1
    assert bundle.collapsed.has_edge(left, right)
