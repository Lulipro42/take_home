import logging

from trips.services.geocoding import (
    GeocodingAuthError,
    GeocodingError,
    GeocodingRateLimitError,
    geocode_location,
)
from trips.services.optimizer import FuelOptimizationError, optimize_fuel_stops
from trips.services.routing import (
    RoutingAuthError,
    RoutingError,
    RoutingRateLimitError,
    get_route,
)
from trips.services.stations import get_candidate_stations


logger = logging.getLogger(__name__)


class TripPlanningError(Exception):
    """Base error raised when a trip cannot be planned."""


class GeocodingServiceError(TripPlanningError):
    """Raised when an origin or destination cannot be resolved or geocoding fails."""


class RoutingServiceError(TripPlanningError):
    """Raised when a route cannot be calculated between coordinates."""


class FuelPlanningError(TripPlanningError):
    """Raised when candidate stations or fuel optimization fail."""


GEOCODING_EXCEPTIONS = (
    GeocodingError,
    GeocodingAuthError,
    GeocodingRateLimitError,
)

ROUTING_EXCEPTIONS = (
    RoutingError,
    RoutingAuthError,
    RoutingRateLimitError,
)


def _resolve_place(place_text: str, label: str):
    try:
        coords = geocode_location(
            address=place_text,
            city=None,
            state=None,
            country="USA",
        )
    except GEOCODING_EXCEPTIONS as exc:
        logger.warning(
            "Geocoding error while resolving %s (%r): %s", label, place_text, exc
        )
        raise GeocodingServiceError(
            f"Geocoding service failed while resolving {label}: {place_text!r}."
        ) from exc

    if coords is None:
        raise GeocodingServiceError(f"Could not geocode {label}: {place_text!r}.")

    return coords


def plan_trip(origin: str, destination: str) -> dict:
    """
    Coordinate geocoding, routing, candidate station lookup, and fuel stop optimization.
    """
    origin_coords = _resolve_place(origin, "origin")
    destination_coords = _resolve_place(destination, "destination")

    try:
        route = get_route(origin_coords, destination_coords)
    except ROUTING_EXCEPTIONS as exc:
        logger.warning(
            "Routing failed from %s to %s: %s", origin_coords, destination_coords, exc
        )
        raise RoutingServiceError(
            "Unable to compute route between origin and destination."
        ) from exc

    if (
        not isinstance(route, dict)
        or "geometry" not in route
        or "distance_miles" not in route
    ):
        raise RoutingServiceError("Routing service returned an invalid payload.")

    candidates = get_candidate_stations(route["geometry"])

    try:
        optimization = optimize_fuel_stops(route["distance_miles"], candidates)
    except FuelOptimizationError as exc:
        raise FuelPlanningError(str(exc)) from exc

    return {
        "origin": {
            "query": origin,
            "latitude": origin_coords[0],
            "longitude": origin_coords[1],
        },
        "destination": {
            "query": destination,
            "latitude": destination_coords[0],
            "longitude": destination_coords[1],
        },
        "distance_miles": optimization["total_distance_miles"],
        "geometry": route["geometry"],
        "stops_count": optimization["stops_count"],
        "stops": optimization["stops"],
        "estimated_fuel_cost": optimization["estimated_fuel_cost"],
    }