"""IFC parsing & geometry extraction via IfcOpenShell."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .geometry import Surface, mesh_to_surfaces

log = logging.getLogger(__name__)

# Element types we extract and report on.
REPORTED_TYPES = (
    "IfcWall",
    "IfcWallStandardCase",
    "IfcRoof",
    "IfcSlab",
    "IfcWindow",
    "IfcShadingDevice",
    "IfcCurtainWall",
    "IfcBuildingElementProxy",
)

WINDOW_TYPES = ("IfcWindow", "IfcCurtainWall")
DEFAULT_SHGC = 0.6


@dataclass
class ParseResult:
    surfaces: list[Surface]
    counts: dict[str, int]
    project_name: str
    site_latitude: float | None
    site_longitude: float | None


def _get_psets(element):
    try:
        import ifcopenshell.util.element as ue

        return ue.get_psets(element) or {}
    except Exception:  # pragma: no cover - util may be unavailable
        return {}


def _is_external(element, element_type: str) -> bool:
    """Best-effort external check via Pset_WallCommon.IsExternal (default True)."""
    psets = _get_psets(element)
    for pset_name, props in psets.items():
        if "IsExternal" in props and props.get("IsExternal") is not None:
            return bool(props["IsExternal"])
    # Roofs/slabs/windows/shading assumed external by default.
    return True


def _window_shgc(element) -> float:
    """Pull g-value / SHGC from psets if present, else default."""
    psets = _get_psets(element)
    keys = ("SolarHeatGainCoefficient", "g-value", "GValue", "SolarHeatGainTransmittance")
    for props in psets.values():
        for k in keys:
            if k in props and props[k] is not None:
                try:
                    return float(props[k])
                except (TypeError, ValueError):
                    pass
    return DEFAULT_SHGC


def _is_roof_slab(element) -> bool:
    """Treat only roof-level slabs as solar surfaces (PredefinedType ROOF/BASESLAB)."""
    pt = getattr(element, "PredefinedType", None)
    if pt is None:
        return True  # ambiguous slab -> keep (often a roof in simple models)
    return str(pt).upper() in ("ROOF", "BASESLAB", "NOTDEFINED", "USERDEFINED")


def _site_latlon(model):
    """Extract lat/lon from IfcSite RefLatitude/RefLongitude if geo-referenced."""
    try:
        sites = model.by_type("IfcSite")
    except Exception:
        return None, None
    if not sites:
        return None, None
    site = sites[0]

    def dms_to_deg(dms):
        if not dms:
            return None
        d, m, s = (list(dms) + [0, 0, 0])[:3]
        sign = -1.0 if d < 0 else 1.0
        return sign * (abs(d) + m / 60.0 + s / 3600.0)

    lat = dms_to_deg(getattr(site, "RefLatitude", None))
    lon = dms_to_deg(getattr(site, "RefLongitude", None))
    return lat, lon


def parse_ifc(path: str, *, include_context: bool = False) -> ParseResult:
    """Open an IFC file and extract oriented surfaces for solar analysis.

    ``include_context`` controls whether IfcBuildingElementProxy elements (often
    nearby/context buildings) are treated as reported surfaces. They are always
    available as shading obstacles.
    """
    import ifcopenshell
    import ifcopenshell.geom as geom

    model = ifcopenshell.open(path)

    settings = geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    # Apply default materials so glazing/colour data is available when present.
    for opt in ("APPLY_DEFAULT_MATERIALS",):
        try:
            settings.set(getattr(settings, opt), True)
        except Exception:
            pass

    include_types = list(REPORTED_TYPES)
    iterator = geom.iterator(settings, model, include=include_types)

    surfaces: list[Surface] = []
    counts: dict[str, int] = {}

    if iterator.initialize():
        while True:
            shape = iterator.get()
            element = shape.product
            # shape.type is the IFC type string (e.g. "IfcWall"), use element for properties.
            etype = shape.type

            # Slab filtering: keep only roof-level slabs.
            if etype == "IfcSlab" and not _is_roof_slab(element):
                if not iterator.next():
                    break
                continue

            is_window = etype in WINDOW_TYPES
            is_external = True if is_window else _is_external(element, etype)

            # Skip clearly internal walls.
            if etype in ("IfcWall", "IfcWallStandardCase") and not is_external:
                if not iterator.next():
                    break
                continue

            shgc = _window_shgc(element) if is_window else DEFAULT_SHGC
            name = getattr(element, "Name", None) or f"{etype}-{element.id()}"

            geo = shape.geometry
            elem_surfaces = mesh_to_surfaces(
                geo.verts,
                geo.faces,
                element_id=str(element.id()),
                element_type=etype,
                name=name,
                is_window=is_window,
                is_external=is_external,
                shgc=shgc,
            )
            surfaces.extend(elem_surfaces)
            counts[etype] = counts.get(etype, 0) + 1

            if not iterator.next():
                break

    project_name = "Unknown project"
    try:
        projs = model.by_type("IfcProject")
        if projs and projs[0].Name:
            project_name = projs[0].Name
    except Exception:
        pass

    lat, lon = _site_latlon(model)

    log.info("Parsed %d surfaces from %s", len(surfaces), path)
    return ParseResult(
        surfaces=surfaces,
        counts=counts,
        project_name=project_name,
        site_latitude=lat,
        site_longitude=lon,
    )
