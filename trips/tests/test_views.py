
from unittest.mock import patch

import pytest
from rest_framework import status
from rest_framework.test import APIClient
from django.urls import reverse

from trips.services.geocoding import GeocodingRateLimitError
from trips.services.routing import RoutingTransientError
from trips.services.trip_planner import (
    FuelPlanningError,
    GeocodingServiceError,
    RoutingServiceError,
)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def trip_url():
    return reverse("trip-plan")


@patch("trips.api.views.plan_trip")
def test_trip_plan_success(mock_plan_trip, client, trip_url):
    expected_result = {
        "origin": "New York",
        "destination": "Miami",
        "distance_miles": 1282.95,
        "stops_count": 2,
        "stops": [],
        "estimated_fuel_cost": "302.95",
    }
    mock_plan_trip.return_value = expected_result

    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data == expected_result
    mock_plan_trip.assert_called_once_with(
        origin="New York",
        destination="Miami",
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"origin": "", "destination": "Miami"},
        {"origin": "New York", "destination": ""},
        {"origin": "New York"},
        {"destination": "Miami"},
        {},
    ],
)
def test_trip_plan_invalid_input(client, trip_url, payload):
    response = client.post(trip_url, payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_trip_plan_same_origin_and_destination(client, trip_url):
    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "new york"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@patch("trips.api.views.plan_trip")
def test_trip_plan_geocoding_error(mock_plan_trip, client, trip_url):
    mock_plan_trip.side_effect = GeocodingServiceError(
        "Could not resolve origin."
    )

    response = client.post(
        trip_url,
        {"origin": "Invalid Place", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@patch("trips.api.views.plan_trip")
def test_trip_plan_geocoding_unavailable(mock_plan_trip, client, trip_url):
    error = GeocodingServiceError("Geocoding unavailable.")
    error.__cause__ = GeocodingRateLimitError("Rate limit exceeded.")
    mock_plan_trip.side_effect = error

    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


@patch("trips.api.views.plan_trip")
def test_trip_plan_routing_error(mock_plan_trip, client, trip_url):
    mock_plan_trip.side_effect = RoutingServiceError(
        "Could not calculate route."
    )

    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_502_BAD_GATEWAY


@patch("trips.api.views.plan_trip")
def test_trip_plan_routing_unavailable(mock_plan_trip, client, trip_url):
    error = RoutingServiceError("Routing unavailable.")
    error.__cause__ = RoutingTransientError("Provider timeout.")
    mock_plan_trip.side_effect = error

    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


@patch("trips.api.views.plan_trip")
def test_trip_plan_fuel_planning_error(mock_plan_trip, client, trip_url):
    mock_plan_trip.side_effect = FuelPlanningError(
        "Cannot complete route within vehicle range."
    )

    response = client.post(
        trip_url,
        {"origin": "New York", "destination": "Miami"},
        format="json",
    )

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
