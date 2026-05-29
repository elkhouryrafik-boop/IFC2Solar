"""Generate a simple box-building IFC file for testing IFC2Solar.

Builds a 10 x 10 x 5 m box as 4 external walls (single outward faces) + a flat
roof slab + one south-facing window, using explicit planar faces so each surface
has a clean, correctly-oriented outward normal (no phantom interior faces).

Usage:
    python gen_test_ifc.py [output.ifc]   # default: simple_box.ifc
"""

from __future__ import annotations

import sys

import ifcopenshell
import ifcopenshell.guid


def _point(model, xyz):
    return model.create_entity("IfcCartesianPoint", Coordinates=[float(c) for c in xyz])


def _surface_model_rep(model, ctx, loops):
    """Build an IfcShapeRepresentation (SurfaceModel) from a list of CCW loops.

    Each loop is a list of (x,y,z) tuples ordered CCW as seen from outside, so
    the face normal points outward.
    """
    faces = []
    for loop in loops:
        pts = [_point(model, p) for p in loop]
        polyloop = model.create_entity("IfcPolyLoop", Polygon=pts)
        bound = model.create_entity("IfcFaceOuterBound", Bound=polyloop, Orientation=True)
        face = model.create_entity("IfcFace", Bounds=[bound])
        faces.append(face)
    cfs = model.create_entity("IfcConnectedFaceSet", CfsFaces=faces)
    sm = model.create_entity("IfcFaceBasedSurfaceModel", FbsmFaces=[cfs])
    return model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SurfaceModel",
        Items=[sm],
    )


def _identity_placement(model, rel_to=None):
    origin = _point(model, (0.0, 0.0, 0.0))
    axis2 = model.create_entity("IfcAxis2Placement3D", Location=origin)
    return model.create_entity("IfcLocalPlacement", PlacementRelTo=rel_to, RelativePlacement=axis2)


def _add_pset_isexternal(model, element, value=True):
    prop = model.create_entity(
        "IfcPropertySingleValue",
        Name="IsExternal",
        NominalValue=model.create_entity("IfcBoolean", value),
    )
    pset = model.create_entity(
        "IfcPropertySet",
        GlobalId=ifcopenshell.guid.new(),
        Name="Pset_WallCommon",
        HasProperties=[prop],
    )
    model.create_entity(
        "IfcRelDefinesByProperties",
        GlobalId=ifcopenshell.guid.new(),
        RelatedObjects=[element],
        RelatingPropertyDefinition=pset,
    )


def _add_window_shgc(model, element, shgc=0.6):
    prop = model.create_entity(
        "IfcPropertySingleValue",
        Name="SolarHeatGainCoefficient",
        NominalValue=model.create_entity("IfcReal", float(shgc)),
    )
    pset = model.create_entity(
        "IfcPropertySet",
        GlobalId=ifcopenshell.guid.new(),
        Name="Pset_WindowCommon",
        HasProperties=[prop],
    )
    model.create_entity(
        "IfcRelDefinesByProperties",
        GlobalId=ifcopenshell.guid.new(),
        RelatedObjects=[element],
        RelatingPropertyDefinition=pset,
    )


def build(output="simple_box.ifc"):
    model = ifcopenshell.file(schema="IFC4")

    # ---- Units (metre) ----
    length_unit = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    area_unit = model.create_entity("IfcSIUnit", UnitType="AREAUNIT", Name="SQUARE_METRE")
    units = model.create_entity("IfcUnitAssignment", Units=[length_unit, area_unit])

    # ---- Geometric context ----
    world_origin = _point(model, (0.0, 0.0, 0.0))
    wcs = model.create_entity("IfcAxis2Placement3D", Location=world_origin)
    ctx = model.create_entity(
        "IfcGeometricRepresentationContext",
        ContextType="Model",
        CoordinateSpaceDimension=3,
        Precision=1e-5,
        WorldCoordinateSystem=wcs,
    )

    # ---- Project / spatial structure ----
    project = model.create_entity(
        "IfcProject",
        GlobalId=ifcopenshell.guid.new(),
        Name="IFC2Solar Test Box",
        UnitsInContext=units,
        RepresentationContexts=[ctx],
    )

    site = model.create_entity(
        "IfcSite", GlobalId=ifcopenshell.guid.new(), Name="Test Site",
        ObjectPlacement=_identity_placement(model), CompositionType="ELEMENT",
        RefLatitude=[41, 23, 14], RefLongitude=[2, 10, 7],
    )
    building = model.create_entity(
        "IfcBuilding", GlobalId=ifcopenshell.guid.new(), Name="Test Building",
        ObjectPlacement=_identity_placement(model), CompositionType="ELEMENT",
    )
    storey = model.create_entity(
        "IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Ground Floor",
        ObjectPlacement=_identity_placement(model), CompositionType="ELEMENT",
    )

    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(),
                        RelatingObject=project, RelatedObjects=[site])
    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(),
                        RelatingObject=site, RelatedObjects=[building])
    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(),
                        RelatingObject=building, RelatedObjects=[storey])

    # ---- Box geometry: 10 x 10 x 5 m, origin at corner (0,0,0) ----
    L, W, H = 10.0, 10.0, 5.0
    elements = []

    def make(klass, name, loops, predefined=None):
        kwargs = dict(
            GlobalId=ifcopenshell.guid.new(),
            Name=name,
            ObjectPlacement=_identity_placement(model),
            Representation=model.create_entity(
                "IfcProductDefinitionShape",
                Representations=[_surface_model_rep(model, ctx, loops)],
            ),
        )
        if predefined is not None:
            kwargs["PredefinedType"] = predefined
        el = model.create_entity(klass, **kwargs)
        elements.append(el)
        return el

    # Walls (single outward face each). Loops ordered CCW from outside.
    south = make("IfcWall", "South Wall",
                 [[(0, 0, 0), (L, 0, 0), (L, 0, H), (0, 0, H)]])           # -Y
    north = make("IfcWall", "North Wall",
                 [[(0, W, 0), (0, W, H), (L, W, H), (L, W, 0)]])           # +Y
    west = make("IfcWall", "West Wall",
                [[(0, 0, 0), (0, 0, H), (0, W, H), (0, W, 0)]])            # -X
    east = make("IfcWall", "East Wall",
                [[(L, 0, 0), (L, W, 0), (L, W, H), (L, 0, H)]])            # +X
    for w in (south, north, west, east):
        _add_pset_isexternal(model, w, True)

    # Flat roof slab (+Z).
    roof = make("IfcSlab", "Roof",
                [[(0, 0, H), (L, 0, H), (L, W, H), (0, W, H)]],
                predefined="ROOF")

    # South-facing window, slightly outside the south wall plane (-Y).
    window = make("IfcWindow", "South Window",
                  [[(4, -0.01, 1), (6, -0.01, 1), (6, -0.01, 2.5), (4, -0.01, 2.5)]])
    _add_window_shgc(model, window, 0.6)

    model.create_entity(
        "IfcRelContainedInSpatialStructure",
        GlobalId=ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=elements,
    )

    model.write(output)
    print(f"Wrote {output} ({len(elements)} elements: 4 walls, 1 roof, 1 window).")
    return output


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "simple_box.ifc"
    build(out)
