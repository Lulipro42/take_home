import logging
import os
from decimal import Decimal, InvalidOperation

import requests

ORS_DIRECTIONS_URL = (
    "https://api.heigit.org/openrouteservice/v2/directions/driving-car/geojson"
)
DEFAULT_TIMEOUT = 15
METERS_PER_MILE = Decimal("1609.344")

logger = logging.getLogger(__name__)


class RoutingError(Exception):
    """Base error for routing service failures."""


class RoutingAuthError(RoutingError):
    """Raised on invalid credentials or forbidden access (401/403)."""


class RoutingRateLimitError(RoutingError):
    """Raised when the routing provider rate-limits requests (429)."""


class RoutingTransientError(RoutingError):
    """Raised on network errors, timeouts, or 5xx responses."""


class RoutingResponseError(RoutingError):
    """Raised when the provider returns an invalid or empty route payload."""


def _to_decimal(value: float | int | str | Decimal) -> Decimal:
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    if not dec.is_finite():
        raise InvalidOperation("Non-finite numeric value")
    return dec


def _validate_coord_pair(
    coord: tuple[float, float], label: str
) -> tuple[Decimal, Decimal]:
    if not isinstance(coord, (tuple, list)) or len(coord) != 2:
        raise ValueError(f"Invalid {label} coordinate pair: {coord!r}")

    try:
        lat = _to_decimal(coord[0])
        lon = _to_decimal(coord[1])
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Non-numeric {label} coordinate: {coord!r}") from exc

    if not (Decimal("-90") <= lat <= Decimal("90")):
        raise ValueError(f"{label} latitude out of range: {lat}")

    if not (Decimal("-180") <= lon <= Decimal("180")):
        raise ValueError(f"{label} longitude out of range: {lon}")

    return lat, lon


def get_route(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> dict:
    """
    Fetch a driving route between (lat, lon) origin and destination using
    HeiGIT / OpenRouteService Directions GeoJSON API.

    Returns:
        {
            "distance_miles": float,
            "duration_seconds": float,
            "geometry": list[tuple[float, float]],  # [(lat, lon), ...]
        }
    """
    api_key = os.getenv("ORS_API_KEY")
    if not api_key:
        raise RoutingAuthError("ORS_API_KEY is not set in the environment.")

    orig_lat, orig_lon = _validate_coord_pair(origin, "origin")
    dest_lat, dest_lon = _validate_coord_pair(destination, "destination")

    headers = {
        "Authorization": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "coordinates": [
            [float(orig_lon), float(orig_lat)],
            [float(dest_lon), float(dest_lat)],
        ]
    }

    try:
        response = requests.post(
            ORS_DIRECTIONS_URL,
            json=payload,
            headers=headers,
            timeout=DEFAULT_TIMEOUT,
        )
        status = response.status_code

        if status in (401, 403):
            raise RoutingAuthError(f"ORS auth error (HTTP {status}).")
        if status == 429:
            raise RoutingRateLimitError("ORS rate limit exceeded (HTTP 429).")
        if status >= 500:
            raise RoutingTransientError(f"ORS server error (HTTP {status}).")
        if 400 <= status < 500:
            raise RoutingResponseError(
                f"ORS client/request error (HTTP {status}): {response.text[:200]}"
            )

        data = response.json()
    except (
        RoutingAuthError,
        RoutingRateLimitError,
        RoutingTransientError,
        RoutingResponseError,
    ):
        raise
    except requests.Timeout as exc:
        raise RoutingTransientError(f"ORS routing timeout: {exc}") from exc
    except requests.RequestException as exc:
        raise RoutingTransientError(f"ORS routing network error: {exc}") from exc
    except ValueError as exc:
        raise RoutingResponseError(f"Invalid JSON from ORS routing: {exc}") from exc

    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list) or not features:
        raise RoutingResponseError("ORS routing response contains no features.")

    feature = features[0]
    properties = feature.get("properties") if isinstance(feature, dict) else None
    summary = properties.get("summary") if isinstance(properties, dict) else None
    geometry_obj = feature.get("geometry") if isinstance(feature, dict) else None

    if not isinstance(summary, dict) or not isinstance(geometry_obj, dict):
        raise RoutingResponseError(
            "ORS routing response missing summary or geometry."
        )

    raw_coords = geometry_obj.get("coordinates")
    if not isinstance(raw_coords, list) or len(raw_coords) < 2:
        raise RoutingResponseError(
            "ORS routing geometry has insufficient coordinates."
        )

    try:
        distance_meters = _to_decimal(summary["distance"])
        duration_dec = _to_decimal(summary["duration"])
    except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
        raise RoutingResponseError(
            f"Invalid summary values in ORS route: {exc}"
        ) from exc

    if distance_meters < Decimal("0") or duration_dec < Decimal("0"):
        raise RoutingResponseError(
            f"Negative distance or duration in ORS route: "
            f"distance={distance_meters}, duration={duration_dec}"
        )

    geometry: list[tuple[float, float]] = []
    for pair in raw_coords:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            raise RoutingResponseError(
                "Malformed coordinate point in route geometry."
            )
        try:
            pt_lon = _to_decimal(pair[0])
            pt_lat = _to_decimal(pair[1])
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise RoutingResponseError(
                f"Non-numeric geometry point: {pair!r}"
            ) from exc

        if not (
            Decimal("-90") <= pt_lat <= Decimal("90")
            and Decimal("-180") <= pt_lon <= Decimal("180")
        ):
            raise RoutingResponseError(
                f"Geometry coordinate out of valid bounds: ({pt_lat}, {pt_lon})"
            )

        geometry.append((float(pt_lat), float(pt_lon)))

    distance_miles = float(distance_meters / METERS_PER_MILE)
    duration_seconds = float(duration_dec)

    return {
        "distance_miles": distance_miles,
        "duration_seconds": duration_seconds,
        "geometry": geometry,
    }