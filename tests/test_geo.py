import numpy as np
import pytest

from planner.geo import cumulative_miles, densify, encode_polyline, haversine_miles, thin


def test_haversine_chicago_houston():
    assert haversine_miles(41.8781, -87.6298, 29.7604, -95.3698) == pytest.approx(940, abs=5)


def test_densify_keeps_ends_and_step():
    lat, lon = densify(np.array([40.0, 41.0]), np.array([-100.0, -100.0]), max_step_mi=0.5)
    assert lat[0] == 40.0 and lat[-1] == 41.0
    assert np.diff(cumulative_miles(lat, lon)).max() <= 0.5 + 1e-9


def test_thin_keeps_first_and_last():
    lat = np.linspace(30, 31, 500)
    lon = np.full(500, -95.0)
    idx = thin(lat, lon, every_mi=5)
    assert idx[0] == 0 and idx[-1] == 499 and len(idx) < 30


def test_encode_polyline_reference_example():
    # Google's documented example
    assert encode_polyline([38.5, 40.7, 43.252], [-120.2, -120.95, -126.453]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
