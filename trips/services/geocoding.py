import logging
import os
from decimal import Decimal, InvalidOperation
import requests

from decimal import Decimal, InvalidOperation

US_STATE_BOUNDING_BOXES: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {
    "AL": (Decimal("30.1"), Decimal("35.05"), Decimal("-88.55"), Decimal("-84.85")),
    "AK": (Decimal("51.0"), Decimal("71.5"), Decimal("-180.0"), Decimal("-129.9")),
    "AZ": (Decimal("31.3"), Decimal("37.05"), Decimal("-114.85"), Decimal("-109.0")),
    "AR": (Decimal("32.95"), Decimal("36.55"), Decimal("-94.65"), Decimal("-89.6")),
    "CA": (Decimal("32.5"), Decimal("42.05"), Decimal("-124.5"), Decimal("-114.1")),
    "CO": (Decimal("36.95"), Decimal("41.05"), Decimal("-109.1"), Decimal("-102.0")),
    "CT": (Decimal("40.95"), Decimal("42.1"), Decimal("-73.75"), Decimal("-71.75")),
    "DE": (Decimal("38.4"), Decimal("39.85"), Decimal("-75.8"), Decimal("-75.0")),
    "FL": (Decimal("24.4"), Decimal("31.05"), Decimal("-87.65"), Decimal("-79.95")),
    "GA": (Decimal("30.35"), Decimal("35.05"), Decimal("-85.65"), Decimal("-80.8")),
    "HI": (Decimal("18.85"), Decimal("28.5"), Decimal("-178.4"), Decimal("-154.75")),
    "ID": (Decimal("41.95"), Decimal("49.05"), Decimal("-117.3"), Decimal("-111.0")),
    "IL": (Decimal("36.95"), Decimal("42.55"), Decimal("-91.55"), Decimal("-87.45")),
    "IN": (Decimal("37.75"), Decimal("41.8"), Decimal("-88.15"), Decimal("-84.75")),
    "IA": (Decimal("40.35"), Decimal("43.55"), Decimal("-96.65"), Decimal("-90.1")),
    "KS": (Decimal("36.95"), Decimal("40.05"), Decimal("-102.1"), Decimal("-94.55")),
    "KY": (Decimal("36.45"), Decimal("39.18"), Decimal("-89.6"), Decimal("-81.95")),
    "LA": (Decimal("28.85"), Decimal("33.05"), Decimal("-94.08"), Decimal("-88.8")),
    "ME": (Decimal("42.95"), Decimal("47.5"), Decimal("-71.15"), Decimal("-66.9")),
    "MD": (Decimal("37.9"), Decimal("39.75"), Decimal("-79.5"), Decimal("-75.0")),
    "MA": (Decimal("41.2"), Decimal("42.92"), Decimal("-73.55"), Decimal("-69.9")),
    "MI": (Decimal("41.65"), Decimal("48.3"), Decimal("-90.45"), Decimal("-82.15")),
    "MN": (Decimal("43.45"), Decimal("49.4"), Decimal("-97.25"), Decimal("-89.45")),
    "MS": (Decimal("30.15"), Decimal("35.05"), Decimal("-91.7"), Decimal("-88.05")),
    "MO": (Decimal("35.95"), Decimal("40.65"), Decimal("-95.8"), Decimal("-89.1")),
    "MT": (Decimal("44.35"), Decimal("49.05"), Decimal("-116.1"), Decimal("-104.0")),
    "NE": (Decimal("39.95"), Decimal("43.05"), Decimal("-104.1"), Decimal("-95.3")),
    "NV": (Decimal("34.95"), Decimal("42.05"), Decimal("-120.05"), Decimal("-114.0")),
    "NH": (Decimal("42.68"), Decimal("45.35"), Decimal("-72.6"), Decimal("-70.65")),
    "NJ": (Decimal("38.9"), Decimal("41.4"), Decimal("-75.6"), Decimal("-73.88")),
    "NM": (Decimal("31.3"), Decimal("37.05"), Decimal("-109.08"), Decimal("-103.0")),
    "NY": (Decimal("40.48"), Decimal("45.05"), Decimal("-79.8"), Decimal("-71.8")),
    "NC": (Decimal("33.8"), Decimal("36.62"), Decimal("-84.35"), Decimal("-75.4")),
    "ND": (Decimal("45.9"), Decimal("49.05"), Decimal("-104.1"), Decimal("-96.55")),
    "OH": (Decimal("38.4"), Decimal("42.35"), Decimal("-84.85"), Decimal("-80.5")),
    "OK": (Decimal("33.6"), Decimal("37.05"), Decimal("-103.05"), Decimal("-94.4")),
    "OR": (Decimal("41.95"), Decimal("46.35"), Decimal("-124.6"), Decimal("-116.45")),
    "PA": (Decimal("39.7"), Decimal("42.3"), Decimal("-80.55"), Decimal("-74.68")),
    "RI": (Decimal("41.1"), Decimal("42.05"), Decimal("-71.9"), Decimal("-71.1")),
    "SC": (Decimal("32.0"), Decimal("35.25"), Decimal("-83.4"), Decimal("-78.5")),
    "SD": (Decimal("42.45"), Decimal("46.0"), Decimal("-104.1"), Decimal("-96.4")),
    "TN": (Decimal("34.95"), Decimal("36.7"), Decimal("-90.35"), Decimal("-81.64")),
    "TX": (Decimal("25.8"), Decimal("36.55"), Decimal("-106.68"), Decimal("-93.5")),
    "UT": (Decimal("36.95"), Decimal("42.05"), Decimal("-114.1"), Decimal("-109.0")),
    "VT": (Decimal("42.7"), Decimal("45.05"), Decimal("-73.48"), Decimal("-71.45")),
    "VA": (Decimal("36.5"), Decimal("39.5"), Decimal("-83.7"), Decimal("-75.2")),
    "WA": (Decimal("45.5"), Decimal("49.05"), Decimal("-124.85"), Decimal("-116.9")),
    "WV": (Decimal("37.2"), Decimal("40.68"), Decimal("-82.68"), Decimal("-77.7")),
    "WI": (Decimal("42.45"), Decimal("47.35"), Decimal("-92.95"), Decimal("-86.25")),
    "WY": (Decimal("40.95"), Decimal("45.05"), Decimal("-111.1"), Decimal("-104.0")),
}


def is_coordinate_within_state(
    lat: Decimal | float | str,
    lon: Decimal | float | str,
    state: str | None,
) -> bool:
    if not state:
        return False

    normalized_state = state.strip().upper()
    bbox = US_STATE_BOUNDING_BOXES.get(normalized_state)
    if bbox is None:
        return False

    try:
        lat_dec = lat if isinstance(lat, Decimal) else Decimal(str(lat))
        lon_dec = lon if isinstance(lon, Decimal) else Decimal(str(lon))
    except (InvalidOperation, TypeError, ValueError):
        return False

    if not (lat_dec.is_finite() and lon_dec.is_finite()):
        return False

    min_lat, max_lat, min_lon, max_lon = bbox
    return (min_lat <= lat_dec <= max_lat) and (min_lon <= lon_dec <= max_lon)


GEOCODE_URL = "https://api.heigit.org/pelias/v1/search"
DEFAULT_TIMEOUT = 10
logger = logging.getLogger(__name__)


class GeocodingError(Exception):
    """Base error for geocoding service failures."""


class GeocodingAuthError(GeocodingError):
    """Raised on invalid credentials or forbidden access (401/403)."""


class GeocodingRateLimitError(GeocodingError):
    """Raised when the geocoding provider rate-limits requests (429)."""


class GeocodingTransientError(GeocodingError):
    """Raised on network errors, timeouts, or 5xx responses."""


def _clean_part(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split()).strip()


def _build_query_text(
    address: str | None,
    city: str | None,
    state: str | None,
    country: str = "USA",
) -> str:
    parts = [
        part
        for part in (
            _clean_part(address),
            _clean_part(city),
            _clean_part(state),
            _clean_part(country),
        )
        if part
    ]
    return ", ".join(parts)


def _extract_lat_lon(payload: dict) -> tuple[Decimal, Decimal] | None:
    if not isinstance(payload, dict):
        return None

    features = payload.get("features")
    if not isinstance(features, list) or not features:
        return None

    first_feature = features[0]
    if not isinstance(first_feature, dict):
        return None

    geometry = first_feature.get("geometry")
    if not isinstance(geometry, dict):
        return None

    coords = geometry.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) < 2:
        return None

    try:
        lon = Decimal(str(coords[0]))
        lat = Decimal(str(coords[1]))
    except (InvalidOperation, TypeError, ValueError):
        return None

    if not (lat.is_finite() and lon.is_finite()):
        return None

    if not (Decimal("-90") <= lat <= Decimal("90")):
        return None

    if not (Decimal("-180") <= lon <= Decimal("180")):
        return None

    return lat, lon


def geocode_location(
    address: str | None,
    city: str | None,
    state: str | None,
    country: str = "USA",
) -> tuple[Decimal, Decimal] | None:
    """
    Query HeiGIT Pelias and return (latitude, longitude) as Decimal values,
    or None if the location cannot be resolved.
    """
    api_key = os.getenv("ORS_API_KEY")
    if not api_key:
        logger.warning("ORS_API_KEY is not set in the environment.")
        return None

    query_text = _build_query_text(address, city, state, country)
    if not query_text:
        return None

    params = {
        "api_key": api_key,
        "text": query_text,
        "boundary.country": country or "USA",
        "size": 1,
    }

    try:
        response = requests.get(GEOCODE_URL, params=params, timeout=DEFAULT_TIMEOUT)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        logger.warning("HeiGIT request failed for %r: %s", query_text, exc)
        return None
    except ValueError as exc:
        logger.warning("Invalid JSON response from HeiGIT for %r: %s", query_text, exc)
        return None

    return _extract_lat_lon(data)