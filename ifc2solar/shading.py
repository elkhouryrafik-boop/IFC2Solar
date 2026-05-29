"""Self-shading analysis: Moller-Trumbore ray-triangle intersection + spatial grid.

Performance note: for ~hourly timesteps on a medium building (~1000 faces),
this takes ~30 seconds. Use ``--skip-shading`` or ``--resolution low`` to skip
the per-timestep ray casting entirely.
"""

from __future__ import annotations

import logging

import numpy as np

from .geometry import Surface
from .solar import SolarContext
from .utils import sun_direction_vector

log = logging.getLogger(__name__)

EPS = 1e-7
RAY_OFFSET = 1e-3   # nudge ray origin off the surface to avoid self-hit
SUN_DISTANCE = 1e6  # treat the sun as effectively at infinity


def moller_trumbore(origin, direction, tris) -> np.ndarray:
    """Vectorized Moller-Trumbore. Returns t (ray param) per triangle, NaN if no hit.

    ``tris`` is (M,3,3). Hits require t in (EPS, SUN_DISTANCE).
    """
    v0 = tris[:, 0]
    edge1 = tris[:, 1] - v0
    edge2 = tris[:, 2] - v0
    d = np.asarray(direction, dtype=float)

    pvec = np.cross(d, edge2)
    det = np.einsum("ij,ij->i", edge1, pvec)

    out = np.full(len(tris), np.nan)
    parallel = np.abs(det) < EPS
    inv_det = np.where(parallel, 0.0, 1.0 / np.where(parallel, 1.0, det))

    tvec = origin - v0
    u = np.einsum("ij,ij->i", tvec, pvec) * inv_det
    qvec = np.cross(tvec, edge1)
    v = np.einsum("ij,j->i", qvec, d) * inv_det
    t = np.einsum("ij,ij->i", edge2, qvec) * inv_det

    valid = (~parallel) & (u >= -EPS) & (v >= -EPS) & (u + v <= 1.0 + EPS) & (t > EPS)
    out[valid] = t[valid]
    return out


class SpatialGrid:
    """Uniform 3D grid binning triangle AABBs for accelerated ray queries."""

    def __init__(self, tris: np.ndarray, target_per_cell: int = 8):
        self.tris = tris
        self.empty = len(tris) == 0
        if self.empty:
            return
        pts = tris.reshape(-1, 3)
        self.bb_min = pts.min(axis=0)
        self.bb_max = pts.max(axis=0)
        extent = np.maximum(self.bb_max - self.bb_min, 1e-6)

        n = max(1, len(tris))
        res = max(1, int(round((n / target_per_cell) ** (1.0 / 3.0))))
        self.res = np.array([res, res, res], dtype=int)
        self.cell = extent / self.res

        self.cells: dict[tuple[int, int, int], list[int]] = {}
        tmin = tris.min(axis=1)
        tmax = tris.max(axis=1)
        lo = self._to_cell(tmin)
        hi = self._to_cell(tmax)
        for i in range(len(tris)):
            for cx in range(lo[i, 0], hi[i, 0] + 1):
                for cy in range(lo[i, 1], hi[i, 1] + 1):
                    for cz in range(lo[i, 2], hi[i, 2] + 1):
                        self.cells.setdefault((cx, cy, cz), []).append(i)

    def _to_cell(self, pts: np.ndarray) -> np.ndarray:
        idx = np.floor((pts - self.bb_min) / self.cell).astype(int)
        return np.clip(idx, 0, self.res - 1)

    def candidates(self, origin: np.ndarray, direction: np.ndarray) -> np.ndarray:
        """Triangle indices in cells the ray passes through (3D DDA traversal)."""
        if self.empty:
            return np.empty(0, dtype=int)

        # Clip ray to bounding box first.
        tmin_box, tmax_box = self._ray_box(origin, direction)
        if tmin_box is None:
            return np.empty(0, dtype=int)

        start = origin + direction * max(tmin_box, 0.0)
        cell = self._to_cell(start[None, :])[0]

        step = np.where(direction > 0, 1, -1)
        with np.errstate(divide="ignore", invalid="ignore"):
            next_bound = self.bb_min + (cell + (direction > 0).astype(int)) * self.cell
            t_max = np.where(direction != 0, (next_bound - origin) / direction, np.inf)
            t_delta = np.where(direction != 0, np.abs(self.cell / direction), np.inf)

        found: list[int] = []
        seen: set[int] = set()
        max_steps = int(self.res.sum() * 3 + 6)
        for _ in range(max_steps):
            key = (int(cell[0]), int(cell[1]), int(cell[2]))
            bucket = self.cells.get(key)
            if bucket:
                for ti in bucket:
                    if ti not in seen:
                        seen.add(ti)
                        found.append(ti)
            axis = int(np.argmin(t_max))
            cell[axis] += step[axis]
            if cell[axis] < 0 or cell[axis] >= self.res[axis]:
                break
            t_max[axis] += t_delta[axis]
        return np.array(found, dtype=int)

    def _ray_box(self, origin, direction):
        inv = np.where(direction != 0, 1.0 / np.where(direction != 0, direction, 1.0), np.inf)
        t1 = (self.bb_min - origin) * inv
        t2 = (self.bb_max - origin) * inv
        tmin = np.max(np.minimum(t1, t2))
        tmax = np.min(np.maximum(t1, t2))
        if tmax < max(tmin, 0.0):
            return None, None
        return tmin, tmax


def compute_shading_masks(
    ctx: SolarContext,
    surfaces: list[Surface],
    obstacles: np.ndarray,
    *,
    brute_force_limit: int = 200,
    progress=None,
) -> dict[str, np.ndarray]:
    """Compute, per surface, a boolean mask over ctx.times (True = sun visible).

    A timestep is only evaluated when the sun is above the horizon. Surfaces that
    face away from the sun at a timestep are marked shaded (False) for that step.
    Direct beam is then attenuated by these masks during solar accumulation.
    """
    ntimes = len(ctx.times)
    use_grid = len(obstacles) > brute_force_limit
    grid = SpatialGrid(obstacles) if use_grid else None

    # Precompute sun-up timesteps and sun direction vectors.
    sun_up = ctx.solar_zenith < 90.0
    up_idx = np.nonzero(sun_up)[0]
    sun_dirs = np.zeros((ntimes, 3))
    for t in up_idx:
        sun_dirs[t] = sun_direction_vector(ctx.solar_zenith[t], ctx.solar_azimuth[t])

    masks: dict[str, np.ndarray] = {}
    total = len(surfaces)
    for si, surf in enumerate(surfaces):
        mask = np.zeros(ntimes, dtype=bool)
        origin = surf.centroid + surf.normal * RAY_OFFSET
        for t in up_idx:
            d = sun_dirs[t]
            # Back-face: sun behind the surface -> no direct beam anyway.
            if float(np.dot(surf.normal, d)) <= 0.0:
                mask[t] = False
                continue
            if len(obstacles) == 0:
                mask[t] = True
                continue
            if grid is not None:
                cand = grid.candidates(origin, d)
                if len(cand) == 0:
                    mask[t] = True
                    continue
                tris = obstacles[cand]
            else:
                tris = obstacles
            hits = moller_trumbore(origin, d, tris)
            blocked = np.any(np.isfinite(hits) & (hits < SUN_DISTANCE))
            mask[t] = not bool(blocked)
        masks[surf.id] = mask
        if progress is not None:
            progress(si + 1, total)
    return masks
