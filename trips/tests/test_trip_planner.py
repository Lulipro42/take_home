
from decimal import Decimal

import pytest

from trips.services.geocoding import (
    GeocodingRateLimitError,
)
from trips.services.optimizer import FuelOptimizationError
from trips.services.routing import RoutingError
from trips.services.trip_planner import (
    FuelPlanningError,
    GeocodingServiceError,
    RoutingServiceError,
    plan_trip,
)


def test_plan_trip_happy_path(monkeypatch):
    coords_map = {
        "Los Angeles, CA": (
            Decimal("34.0522"),
            Decimal("-118.2437"),
        ),
        "New York, NY": (
            Decimal("40.7128"),
            Decimal("-74.0060"),
        ),
    }

    def fake_geocode(address, city=None, state=None, country="USA"):
        return coords_map[address]

    def fake_get_route(origin_coords, destination_coords):
        return {
            "geometry": {
                "type": "LineString",
                "coordinates": [
                    [-118.2437, 34.0522],
                    [-74.0060, 40.7128],
                ],
            },
            "distance_miles": 2794.66,
            "duration_seconds": 150000,
        }

    fake_candidates = [
        {
            "station_id": 1,
            "route_mile": 400.0,
            "price_per_gallon": Decimal("3.10"),
            "distance_to_route_miles": 1.2,
        }
    ]

    fake_optimization = {
        "total_distance_miles": 2794.66,
        "stops_count": 2,
        "stops": [
            {
                "station_id": 1,
                "route_mile": 400.0,
                "price_per_gallon": Decimal("3.10"),
                "gallons_added": 40.0,
                "stop_cost": 124.0,
            },
            {
                "station_id": 2,
                "route_mile": 900.0,
                "price_per_gallon": Decimal("3.10"),
                "gallons_added": 40.0,
                "stop_cost": 124.0,
            },
        ],
        "estimated_fuel_cost": 248.0,
    }

    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        fake_geocode,
    )
    monkeypatch.setattr(
        "trips.services.trip_planner.get_route",
        fake_get_route,
    )
    monkeypatch.setattr(
        "trips.services.trip_planner.get_candidate_stations",
        lambda geometry: fake_candidates,
    )
    monkeypatch.setattr(
        "trips.services.trip_planner.optimize_fuel_stops",
        lambda distance, candidates: fake_optimization,
    )

    result = plan_trip("Los Angeles, CA", "New York, NY")

    assert result["origin"]["query"] == "Los Angeles, CA"
    assert result["origin"]["latitude"] == Decimal("34.0522")

    assert result["destination"]["query"] == "New York, NY"
    assert result["destination"]["latitude"] == Decimal("40.7128")

    assert result["distance_miles"] == 2794.66
    assert result["stops_count"] == 2
    assert len(result["stops"]) == 2
    assert result["estimated_fuel_cost"] == 248.0


def test_plan_trip_geocoding_not_found_raises_error(monkeypatch):
    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        lambda **kwargs: None,
    )

    with pytest.raises(GeocodingServiceError):
        plan_trip("Unknown Place", "Miami, FL")


def test_plan_trip_geocoding_rate_limit_preserves_cause(monkeypatch):
    def fake_geocode(**kwargs):
        raise GeocodingRateLimitError("Rate limit exceeded")

    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        fake_geocode,
    )

    with pytest.raises(GeocodingServiceError) as exc_info:
        plan_trip("Los Angeles, CA", "Las Vegas, NV")

    assert isinstance(
        exc_info.value.__cause__,
        GeocodingRateLimitError,
    )


def test_plan_trip_routing_error_preserves_cause(monkeypatch):
    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        lambda **kwargs: (
            Decimal("34.0522"),
            Decimal("-118.2437"),
        ),
    )

    def fake_route(origin, destination):
        raise RoutingError("Routing service unavailable")

    monkeypatch.setattr(
        "trips.services.trip_planner.get_route",
        fake_route,
    )

    with pytest.raises(RoutingServiceError) as exc_info:
        plan_trip("Los Angeles, CA", "Las Vegas, NV")

    assert isinstance(exc_info.value.__cause__, RoutingError)


def test_plan_trip_invalid_route_payload_raises_error(monkeypatch):
    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        lambda **kwargs: (
            Decimal("34.0522"),
            Decimal("-118.2437"),
        ),
    )

    monkeypatch.setattr(
        "trips.services.trip_planner.get_route",
        lambda origin, destination: {
            "distance_miles": 100.0,
        },
    )

    with pytest.raises(RoutingServiceError):
        plan_trip("Los Angeles, CA", "Las Vegas, NV")


def test_plan_trip_optimization_error_raises_fuel_planning_error(
    monkeypatch,
):
    monkeypatch.setattr(
        "trips.services.trip_planner.geocode_location",
        lambda **kwargs: (
            Decimal("34.0522"),
            Decimal("-118.2437"),
        ),
    )

    monkeypatch.setattr(
        "trips.services.trip_planner.get_route",
        lambda origin, destination: {
            "geometry": {
                "type": "LineString",
                "coordinates": [
                    [-118.2437, 34.0522],
                    [-87.6298, 41.8781],
                ],
            },
            "distance_miles": 1500.0,
        },
    )

    monkeypatch.setattr(
        "trips.services.trip_planner.get_candidate_stations",
        lambda geometry: [],
    )

    def fake_optimize(distance, candidates):
        raise FuelOptimizationError("No available stations")

    monkeypatch.setattr(
        "trips.services.trip_planner.optimize_fuel_stops",
        fake_optimize,
    )

    with pytest.raises(FuelPlanningError):
        plan_trip("Los Angeles, CA", "Chicago, IL")
