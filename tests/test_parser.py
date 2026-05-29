"""Integration tests: generate a box IFC, parse it, run analysis."""

from __future__ import annotations

import os
import sys

import numpy as np
import pytest

pytest.importorskip("ifcopenshell", reason="ifcopenshell not installed")

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
sys.path.insert(0, FIX)


@pytest.fixture(scope="module")
def box_ifc(tmp_path_factory):
    from gen_test_ifc import build

    out = tmp_path_factory.mktemp("ifc") / "simple_box.ifc"
    build(str(out))
    return str(out)


def test_parse_box_surfaces(box_ifc):
    from ifc2solar.parser import parse_ifc

    res = parse_ifc(box_ifc)
    # 4 walls + 1 roof + 1 window = 6 surfaces (single face each)
    groups = sorted({s.group for s in res.surfaces})
    assert len(res.surfaces) >= 6
    assert "South" in groups
    assert "North" in groups
    assert "Roof" in groups
    assert "Window" in groups
    # site geo-reference parsed from RefLatitude/RefLongitude
    assert res.site_latitude == pytest.approx(41.387, abs=0.01)


def test_box_areas(box_ifc):
    from ifc2solar.parser import parse_ifc

    res = parse_ifc(box_ifc)
    by_group = {}
    for s in res.surfaces:
        by_group.setdefault(s.group, 0.0)
        by_group[s.group] += s.area
    # Each wall is 10 x 5 = 50 m2; roof 10 x 10 = 100 m2.
    assert by_group["Roof"] == pytest.approx(100.0, rel=0.02)
    assert by_group["South"] == pytest.approx(50.0, rel=0.05)


@pytest.mark.slow
def test_full_pipeline_south_gt_north(box_ifc):
    from ifc2solar.parser import parse_ifc
    from ifc2solar.solar import build_solar_context, compute_surface_solar

    res = parse_ifc(box_ifc)
    ctx = build_solar_context(
        latitude=41.39, longitude=2.17, timezone="Europe/Madrid",
        year=2025, timestep_hours=3.0, albedo=0.2,
    )
    by_group = {}
    for s in res.surfaces:
        r = compute_surface_solar(ctx, s)
        by_group.setdefault(s.group, []).append(r.annual_kwh_m2)

    south = np.mean(by_group["South"])
    north = np.mean(by_group["North"])
    roof = np.mean(by_group["Roof"])
    assert south > north          # south facade beats north
    assert roof > south           # flat roof beats vertical facades
    assert north >= 0             # no negative radiation
