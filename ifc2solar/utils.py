"""Helpers: coordinate transforms, orientation classification, units."""

from __future__ import annotations

import math

import numpy as np

# Architectural azimuth convention: 0=North, 90=East, 180=South, 270=West.
CARDINAL_BOUNDS = [
    ("N", 337.5, 360.0),
    ("N", 0.0, 22.5),
    ("NE", 22.5, 67.5),
    ("E", 67.5, 112.5),
    ("SE", 112.5, 157.5),
    ("S", 157.5, 202.5),
    ("SW", 202.5, 247.5),
    ("W", 247.5, 292.5),
    ("NW", 292.5, 337.5),
]

# Orientation groups used for charts/aggregation.
ORIENTATION_GROUPS = ["North", "East", "South", "West", "Roof", "Floor", "Window"]

# Tilt thresholds (degrees from horizontal-up).
ROOF_MAX_TILT = 30.0       # tilt <= 30 -> roof-like (faces up)
FLOOR_MIN_TILT = 150.0     # tilt >= 150 -> floor-like (faces down)


def azimuth_to_cardinal(azimuth: float) -> str:
    """Map an architectural azimuth (deg) to an 8-point compass label."""
    a = azimuth % 360.0
    for label, lo, hi in CARDINAL_BOUNDS:
        if lo <= a < hi:
            return label
    return "N"


def normal_to_azimuth_tilt(normal: np.ndarray) -> tuple[float, float]:
    """Convert an outward face normal (x=East, y=North, z=Up) to (azimuth, tilt).

    azimuth: 0=North, 90=East, 180=South, 270=West.
    tilt:    0=horizontal facing up, 90=vertical, 180=horizontal facing down.
    """
    n = np.asarray(normal, dtype=float)
    norm = np.linalg.norm(n)
    if norm < 1e-12:
        return 0.0, 90.0
    n = n / norm
    nx, ny, nz = n
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, nz))))
    # azimuth from horizontal projection; atan2(East, North)
    if abs(nx) < 1e-9 and abs(ny) < 1e-9:
        azimuth = 0.0  # purely horizontal face; azimuth undefined -> 0
    else:
        azimuth = math.degrees(math.atan2(nx, ny)) % 360.0
    return azimuth, tilt


def classify_orientation(azimuth: float, tilt: float, is_window: bool = False) -> str:
    """Classify a surface into an orientation group for aggregation/charts."""
    if is_window:
        return "Window"
    if tilt <= ROOF_MAX_TILT:
        return "Roof"
    if tilt >= FLOOR_MIN_TILT:
        return "Floor"
    card = azimuth_to_cardinal(azimuth)
    if card in ("N", "NE", "NW"):
        return "North"
    if card in ("E",):
        return "East"
    if card in ("S", "SE", "SW"):
        return "South"
    if card in ("W",):
        return "West"
    return "North"


def sun_direction_vector(solar_zenith_deg: float, solar_azimuth_deg: float) -> np.ndarray:
    """Unit vector pointing toward the sun in world coords (x=East, y=North, z=Up).

    solar_azimuth uses the compass convention returned by pvlib's
    get_solarposition: 0=North, 90=East, 180=South, 270=West.
    """
    elev = math.radians(90.0 - solar_zenith_deg)
    az = math.radians(solar_azimuth_deg)
    cos_e = math.cos(elev)
    x = math.sin(az) * cos_e   # East
    y = math.cos(az) * cos_e   # North
    z = math.sin(elev)         # Up
    return np.array([x, y, z], dtype=float)


def wh_per_m2_to_kwh(values_wh: np.ndarray) -> np.ndarray:
    """Convert Wh/m2 to kWh/m2."""
    return np.asarray(values_wh, dtype=float) / 1000.0


def human_area(area_m2: float) -> str:
    return f"{area_m2:,.1f} m²"


def human_energy(kwh: float) -> str:
    if abs(kwh) >= 1_000_000:
        return f"{kwh / 1_000_000:,.2f} GWh"
    if abs(kwh) >= 1_000:
        return f"{kwh / 1_000:,.1f} MWh"
    return f"{kwh:,.0f} kWh"
