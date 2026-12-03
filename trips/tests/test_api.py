from decimal import Decimal
import pytest

from trips.services.geocoding import _extract_lat_lon


def test_extract_lat_lon_valid_coordinates():
    payload = {
        "features": [
            {"geometry": {"coordinates": [-112.702211, 32.960027]}}
        ]
    }
    result = _extract_lat_lon(payload)
    assert result == (Decimal("32.960027"), Decimal("-112.702211"))


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"features": []},
        {"features": None},
        {"features": ["not_a_dict"]},
        {"features": [{"geometry": None}]},
        {"features": [{"geometry": "not_a_dict"}]},
    ],
)
def test_extract_lat_lon_empty_or_malformed_features(payload):
    assert _extract_lat_lon(payload) is None


@pytest.mark.parametrize(
    "coords",
    [
        [],
        [-112.702211],
        None,
    ],
)
def test_extract_lat_lon_incomplete_coordinates(coords):
    payload = {"features": [{"geometry": {"coordinates": coords}}]}
    assert _extract_lat_lon(payload) is None


@pytest.mark.parametrize(
    "coords",
    [
        ["abc", "32.960027"],
        [-112.702211, "not-a-number"],
        [object(), 32.960027],
    ],
)
def test_extract_lat_lon_non_numeric_values(coords):
    payload = {"features": [{"geometry": {"coordinates": coords}}]}
    assert _extract_lat_lon(payload) is None


@pytest.mark.parametrize(
    "coords",
    [
        [-112.0, 95.0],
        [-112.0, -90.5],
        [185.0, 32.0],
        [-181.0, 32.0],
    ],
)
def test_extract_lat_lon_out_of_range(coords):
    payload = {"features": [{"geometry": {"coordinates": coords}}]}
    assert _extract_lat_lon(payload) is None


@pytest.mark.parametrize(
    "coords",
    [
        ["NaN", 32.960027],
        [-112.702211, "Infinity"],
        ["-Infinity", "NaN"],
    ],
)
def test_extract_lat_lon_nan_or_infinity(coords):
    payload = {"features": [{"geometry": {"coordinates": coords}}]}
    assert _extract_lat_lon(payload) is None