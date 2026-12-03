
from decimal import Decimal

import pytest

from trips.services.optimizer import (
    FuelOptimizationError,
    optimize_fuel_stops,
)


def test_short_route_does_not_require_stops():
    result = optimize_fuel_stops(300.0, [])

    assert result["total_distance_miles"] == 300.0
    assert result["stops_count"] == 0
    assert result["stops"] == []
    assert result["estimated_fuel_cost"] == Decimal("0.00")


def test_route_exactly_at_max_range_does_not_require_stops():
    result = optimize_fuel_stops(500.0, [])

    assert result["stops_count"] == 0
    assert result["estimated_fuel_cost"] == Decimal("0.00")


def test_route_selects_one_required_stop():
    stations = [
        {
            "station_id": 1,
            "route_mile": 400.0,
            "price_per_gallon": Decimal("3.00"),
        }
    ]

    result = optimize_fuel_stops(900.0, stations)

    assert result["stops_count"] == 1
    assert result["stops"][0]["station_id"] == 1
    assert result["stops"][0]["gallons_added"] == 40.0
    assert result["stops"][0]["stop_cost"] == Decimal("120.00")
    assert result["estimated_fuel_cost"] == Decimal("120.00")


def test_route_selects_multiple_stops():
    stations = [
        {
            "station_id": 1,
            "route_mile": 400.0,
            "price_per_gallon": Decimal("3.00"),
        },
        {
            "station_id": 2,
            "route_mile": 850.0,
            "price_per_gallon": Decimal("2.50"),
        },
    ]

    result = optimize_fuel_stops(1200.0, stations)

    assert result["stops_count"] == 2
    assert [stop["station_id"] for stop in result["stops"]] == [1, 2]
    assert result["stops"][0]["stop_cost"] == Decimal("120.00")
    assert result["stops"][1]["stop_cost"] == Decimal("112.50")
    assert result["estimated_fuel_cost"] == Decimal("232.50")


def test_optimizer_selects_lowest_total_cost_not_cheapest_station():
    stations = [
        {
            "station_id": 1,
            "route_mile": 400.0,
            "price_per_gallon": Decimal("3.00"),
        },
        {
            "station_id": 2,
            "route_mile": 450.0,
            "price_per_gallon": Decimal("4.00"),
        },
        {
            "station_id": 3,
            "route_mile": 850.0,
            "price_per_gallon": Decimal("2.50"),
        },
        {
            "station_id": 4,
            "route_mile": 900.0,
            "price_per_gallon": Decimal("5.00"),
        },
    ]

    result = optimize_fuel_stops(1200.0, stations)

    assert [stop["station_id"] for stop in result["stops"]] == [1, 3]
    assert result["estimated_fuel_cost"] == Decimal("232.50")


def test_route_fails_when_no_stations_can_complete_it():
    with pytest.raises(FuelOptimizationError, match="Cannot complete route"):
        optimize_fuel_stops(1200.0, [])


def test_optimizer_rejects_duplicate_station_ids():
    stations = [
        {
            "station_id": 1,
            "route_mile": 300.0,
            "price_per_gallon": Decimal("3.00"),
        },
        {
            "station_id": 1,
            "route_mile": 400.0,
            "price_per_gallon": Decimal("3.50"),
        },
    ]

    with pytest.raises(FuelOptimizationError, match="Duplicate station_id"):
        optimize_fuel_stops(900.0, stations)


@pytest.mark.parametrize(
    "distance",
    [-100.0, float("nan"), float("inf"), True, "500"],
)
def test_optimizer_rejects_invalid_total_distance(distance):
    with pytest.raises(FuelOptimizationError):
        optimize_fuel_stops(distance, [])


@pytest.mark.parametrize(
    "price",
    [0, -1, float("nan"), float("inf"), "invalid", True],
)
def test_optimizer_rejects_invalid_station_prices(price):
    stations = [
        {
            "station_id": 1,
            "route_mile": 300.0,
            "price_per_gallon": price,
        }
    ]

    with pytest.raises(FuelOptimizationError):
        optimize_fuel_stops(900.0, stations)



def test_optimizer_ignores_stations_past_destination():
    stations = [
        {
            "station_id": 1,
            "route_mile": 950.0,
            "price_per_gallon": Decimal("3.00"),
        }
    ]

    with pytest.raises(FuelOptimizationError):
        optimize_fuel_stops(900.0, stations)
