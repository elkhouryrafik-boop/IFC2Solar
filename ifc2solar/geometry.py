"""Surface extraction: triangulated meshes -> oriented surfaces with normals."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .utils import classify_orientation, normal_to_azimuth_tilt


@dataclass
class Surface:
    """An oriented surface (a cluster of coplanar-ish triangles of one element)."""

    id: str
    element_id: str
    element_type: str
    name: str
    normal: np.ndarray           # unit outward normal (x=E, y=N, z=Up)
    centroid: np.ndarray         # area-weighted centroid (world coords)
    area: float                  # m^2
    azimuth: float               # 0=N,90=E,180=S,270=W
    tilt: float                  # 0=up,90=vertical,180=down
    triangles: np.ndarray        # (M,3,3) triangle vertex coords (world)
    is_window: bool = False
    is_external: bool = True
    shgc: float = 0.6            # solar heat gain coefficient (windows)
    group: str = field(default="")

    def __post_init__(self):
        if not self.group:
            self.group = classify_orientation(self.azimuth, self.tilt, self.is_window)


def _triangle_normals_areas(tris: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (unit_normals, areas, centroids) for an (M,3,3) triangle array."""
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    cross = np.cross(v1 - v0, v2 - v0)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    norms = np.linalg.norm(cross, axis=1)
    safe = np.where(norms > 1e-12, norms, 1.0)
    unit = cross / safe[:, None]
    centroids = (v0 + v1 + v2) / 3.0
    return unit, areas, centroids


def mesh_to_surfaces(
    verts_flat,
    faces_flat,
    *,
    element_id: str,
    element_type: str,
    name: str,
    is_window: bool = False,
    is_external: bool = True,
    shgc: float = 0.6,
    angle_tol_deg: float = 10.0,
    min_area: float = 1e-4,
) -> list[Surface]:
    """Convert a flat IfcOpenShell mesh into oriented :class:`Surface` clusters.

    Triangles are grouped by normal direction (within ``angle_tol_deg``) so that
    each wall/roof pitch becomes a single surface with combined area and an
    area-weighted centroid.
    """
    verts = np.asarray(verts_flat, dtype=float).reshape(-1, 3)
    faces = np.asarray(faces_flat, dtype=np.int64).reshape(-1, 3)
    if len(faces) == 0 or len(verts) == 0:
        return []

    tris = verts[faces]  # (M,3,3)
    unit, areas, centroids = _triangle_normals_areas(tris)

    keep = areas > min_area
    if not np.any(keep):
        return []
    tris, unit, areas, centroids = tris[keep], unit[keep], areas[keep], centroids[keep]

    cos_tol = np.cos(np.radians(angle_tol_deg))
    cluster_normals: list[np.ndarray] = []
    cluster_members: list[list[int]] = []

    for i in range(len(unit)):
        n = unit[i]
        placed = False
        for c, cn in enumerate(cluster_normals):
            if float(np.dot(n, cn)) >= cos_tol:
                cluster_members[c].append(i)
                placed = True
                break
        if not placed:
            cluster_normals.append(n.copy())
            cluster_members.append([i])

    surfaces: list[Surface] = []
    for c, members in enumerate(cluster_members):
        idx = np.array(members, dtype=np.int64)
        c_area = float(areas[idx].sum())
        if c_area < min_area:
            continue
        # area-weighted mean normal & centroid
        w = areas[idx][:, None]
        mean_n = (unit[idx] * w).sum(axis=0)
        nlen = np.linalg.norm(mean_n)
        mean_n = mean_n / nlen if nlen > 1e-12 else cluster_normals[c]
        centroid = (centroids[idx] * w).sum(axis=0) / c_area
        azimuth, tilt = normal_to_azimuth_tilt(mean_n)
        surfaces.append(
            Surface(
                id=f"{element_id}:{c}",
                element_id=element_id,
                element_type=element_type,
                name=name,
                normal=mean_n,
                centroid=centroid,
                area=c_area,
                azimuth=azimuth,
                tilt=tilt,
                triangles=tris[idx].copy(),
                is_window=is_window,
                is_external=is_external,
                shgc=shgc,
            )
        )
    return surfaces


def all_triangles(surfaces: list[Surface]) -> np.ndarray:
    """Concatenate every surface's triangles into one (T,3,3) obstacle array."""
    chunks = [s.triangles for s in surfaces if len(s.triangles)]
    if not chunks:
        return np.empty((0, 3, 3), dtype=float)
    return np.concatenate(chunks, axis=0)


def bounding_box(surfaces: list[Surface]) -> tuple[np.ndarray, np.ndarray]:
    """Return (min_xyz, max_xyz) over all surface triangles."""
    tris = all_triangles(surfaces)
    if len(tris) == 0:
        return np.zeros(3), np.ones(3)
    pts = tris.reshape(-1, 3)
    return pts.min(axis=0), pts.max(axis=0)
