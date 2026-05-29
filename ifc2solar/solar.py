"""Solar position & radiation calculations using pvlib."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .geometry import Surface

MONTH_NAMES = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


@dataclass
class SolarContext:
    """Precomputed, surface-independent solar quantities for a time series."""

    times: pd.DatetimeIndex
    solar_zenith: np.ndarray      # apparent zenith (deg)
    solar_azimuth: np.ndarray     # compass deg (0=N, 90=E)
    dni: np.ndarray
    ghi: np.ndarray
    dhi: np.ndarray
    dni_extra: np.ndarray
    timestep_hours: float
    latitude: float
    longitude: float
    timezone: str
    albedo: float


@dataclass
class SurfaceSolar:
    """Per-surface radiation results."""

    surface: Surface
    annual_kwh_m2: float                 # incident irradiation, with shading
    annual_kwh_m2_unshaded: float
    monthly_kwh_m2: np.ndarray           # (12,), with shading
    annual_kwh: float                    # area * annual_kwh_m2
    shading_loss_frac: float
    # For windows: transmitted solar gain through glazing.
    transmitted_kwh: float = 0.0
    centroid: np.ndarray = field(default_factory=lambda: np.zeros(3))


def build_solar_context(
    *,
    latitude: float,
    longitude: float,
    timezone: str,
    year: int,
    timestep_hours: float,
    albedo: float,
    altitude: float = 0.0,
) -> SolarContext:
    """Compute solar position and clear-sky irradiance for a whole year."""
    from pvlib import irradiance, location

    loc = location.Location(latitude, longitude, tz=timezone, altitude=altitude)
    freq = pd.Timedelta(hours=timestep_hours)
    times = pd.date_range(
        start=f"{year}-01-01 00:00",
        end=f"{year}-12-31 23:59",
        freq=freq,
        tz=timezone,
    )

    solar_pos = loc.get_solarposition(times)
    clearsky = loc.get_clearsky(times, model="ineichen")
    dni_extra = irradiance.get_extra_radiation(times)

    return SolarContext(
        times=times,
        solar_zenith=solar_pos["apparent_zenith"].to_numpy(),
        solar_azimuth=solar_pos["azimuth"].to_numpy(),
        dni=clearsky["dni"].to_numpy(),
        ghi=clearsky["ghi"].to_numpy(),
        dhi=clearsky["dhi"].to_numpy(),
        dni_extra=np.asarray(dni_extra, dtype=float),
        timestep_hours=timestep_hours,
        latitude=latitude,
        longitude=longitude,
        timezone=timezone,
        albedo=albedo,
    )


def _poa_components(ctx: SolarContext, surface: Surface) -> tuple[np.ndarray, np.ndarray]:
    """Return (poa_direct, poa_diffuse_total) Wh/m2-rate series for a surface.

    pvlib's ``surface_azimuth`` uses the same compass convention as our
    architectural azimuth (0=N, 90=E, 180=S, 270=W) and the solar azimuth from
    ``get_solarposition`` — so no conversion is required here.
    """
    from pvlib import irradiance

    res = irradiance.get_total_irradiance(
        surface_tilt=surface.tilt,
        surface_azimuth=surface.azimuth,
        solar_zenith=ctx.solar_zenith,
        solar_azimuth=ctx.solar_azimuth,
        dni=ctx.dni,
        ghi=ctx.ghi,
        dhi=ctx.dhi,
        dni_extra=ctx.dni_extra,
        albedo=ctx.albedo,
        model="isotropic",
    )
    poa_direct = np.nan_to_num(np.asarray(res["poa_direct"], dtype=float), nan=0.0)
    poa_diffuse = np.nan_to_num(np.asarray(res["poa_diffuse"], dtype=float), nan=0.0)
    return poa_direct, poa_diffuse


def compute_surface_solar(
    ctx: SolarContext,
    surface: Surface,
    shading_mask: np.ndarray | None = None,
) -> SurfaceSolar:
    """Integrate incident radiation for one surface over the year.

    ``shading_mask`` is a boolean array aligned to ``ctx.times`` where ``True``
    means the surface centroid sees the sun (direct beam reaches it). ``None``
    means no shading (all direct retained).
    """
    poa_direct, poa_diffuse = _poa_components(ctx, surface)

    if shading_mask is None:
        direct_eff = poa_direct
    else:
        direct_eff = poa_direct * shading_mask.astype(float)

    rate_unshaded = poa_direct + poa_diffuse  # W/m2 (== Wh/m2 per hour)
    rate_shaded = direct_eff + poa_diffuse

    # Wh/m2 over the timestep -> kWh/m2
    factor = ctx.timestep_hours / 1000.0
    annual_unshaded = float(rate_unshaded.sum() * factor)
    annual_shaded = float(rate_shaded.sum() * factor)

    months = ctx.times.month.to_numpy()
    monthly = np.zeros(12, dtype=float)
    for m in range(1, 13):
        sel = months == m
        monthly[m - 1] = float(rate_shaded[sel].sum() * factor)

    annual_kwh = annual_shaded * surface.area
    shading_loss = 0.0
    if annual_unshaded > 1e-9:
        shading_loss = max(0.0, 1.0 - annual_shaded / annual_unshaded)

    transmitted = 0.0
    if surface.is_window:
        transmitted = annual_kwh * surface.shgc

    return SurfaceSolar(
        surface=surface,
        annual_kwh_m2=annual_shaded,
        annual_kwh_m2_unshaded=annual_unshaded,
        monthly_kwh_m2=monthly,
        annual_kwh=annual_kwh,
        shading_loss_frac=shading_loss,
        transmitted_kwh=transmitted,
        centroid=surface.centroid,
    )
