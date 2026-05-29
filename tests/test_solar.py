"""Unit tests for orientation math and solar integration."""

from __future__ import annotations

import numpy as np
import pytest

from ifc2solar.utils import (
    azimuth_to_cardinal,
    classify_orientation,
    normal_to_azimuth_tilt,
    sun_direction_vector,
)


def test_normal_to_azimuth_tilt_south():
    az, tilt = normal_to_azimuth_tilt(np.array([0.0, -1.0, 0.0]))
    assert tilt == pytest.approx(90.0, abs=1e-6)
    assert az == pytest.approx(180.0, abs=1e-6)  # facing -Y = South


def test_normal_to_azimuth_tilt_roof():
    az, tilt = normal_to_azimuth_tilt(np.array([0.0, 0.0, 1.0]))
    assert tilt == pytest.approx(0.0, abs=1e-6)


def test_normal_to_azimuth_tilt_east():
    az, tilt = normal_to_azimuth_tilt(np.array([1.0, 0.0, 0.0]))
    assert az == pytest.approx(90.0, abs=1e-6)
    assert tilt == pytest.approx(90.0, abs=1e-6)


def test_cardinal():
    assert azimuth_to_cardinal(0) == "N"
    assert azimuth_to_cardinal(90) == "E"
    assert azimuth_to_cardinal(180) == "S"
    assert azimuth_to_cardinal(270) == "W"


def test_classify():
    assert classify_orientation(180, 90) == "South"
    assert classify_orientation(0, 90) == "North"
    assert classify_orientation(0, 5) == "Roof"
    assert classify_orientation(0, 175) == "Floor"
    assert classify_orientation(180, 90, is_window=True) == "Window"


def test_sun_vector_zenith_up():
    v = sun_direction_vector(0.0, 180.0)  # sun overhead
    assert v[2] == pytest.approx(1.0, abs=1e-6)


def test_sun_vector_south_horizon():
    v = sun_direction_vector(90.0, 180.0)  # on horizon, due south
    assert v[1] == pytest.approx(-1.0, abs=1e-6)  # points South (-Y)
    assert v[2] == pytest.approx(0.0, abs=1e-6)


def test_solar_context_smoke():
    pytest.importorskip("pvlib", reason="pvlib not installed")
    from ifc2solar.solar import build_solar_context

    ctx = build_solar_context(
        latitude=41.39, longitude=2.17, timezone="Europe/Madrid",
        year=2025, timestep_hours=6.0, albedo=0.2,
    )
    assert len(ctx.times) > 100
    assert ctx.ghi.max() > 0
