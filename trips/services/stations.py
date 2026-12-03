import math
from decimal import Decimal

from trips.models import FuelStation

EARTH_RADIUS_MILES = 3958.7613
MILES_PER_LAT_DEGREE = 69.0


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in miles between two (lat, lon) points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_MILES * c


def _project_onto_segment(
    p_lat: float,
    p_lon: float,
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
) -> tuple[float, float, float]:
    """
    Project point P onto segment A->B.
    Returns (fraction_t_in_0_1, closest_lat, closest_lon).
    """
    mean_lat_rad = math.radians((a_lat + b_lat) / 2.0)
    cos_lat = max(math.cos(mean_lat_rad), 1e-6)

    vx = (b_lon - a_lon) * cos_lat
    vy = b_lat - a_lat
    wx = (p_lon - a_lon) * cos_lat
    wy = p_lat - a_lat

    denom = vx * vx + vy * vy
    if denom <= 1e-18:
        return 0.0, a_lat, a_lon

    t = (wx * vx + wy * vy) / denom
    t_clamped = max(0.0, min(1.0, t))

    closest_lat = a_lat + t_clamped * (b_lat - a_lat)
    closest_lon = a_lon + t_clamped * (b_lon - a_lon)
    return t_clamped, closest_lat, closest_lon


def _build_route_segments(
    route_geometry: list[tuple[float, float]],
) -> list[dict]:
    """Precompute segment bounds, lengths in miles, and cumulative start miles."""
    segments: list[dict] = []
    cumulative_miles = 0.0

    for i in range(len(route_geometry) - 1):
        a_lat, a_lon = route_geometry[i]
        b_lat, b_lon = route_geometry[i + 1]
        seg_miles = haversine_miles(a_lat, a_lon, b_lat, b_lon)

        segments.append(
            {
                "a_lat": a_lat,
                "a_lon": a_lon,
                "b_lat": b_lat,
                "b_lon": b_lon,
                "length_miles": seg_miles,
                "start_mile": cumulative_miles,
            }
        )
        cumulative_miles += seg_miles

    return segments


def _route_bounding_box(
    route_geometry: list[tuple[float, float]],
    corridor_miles: float,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    lats = [pt[0] for pt in route_geometry]
    lons = [pt[1] for pt in route_geometry]

    min_lat = min(lats)
    max_lat = max(lats)
    min_lon = min(lons)
    max_lon = max(lons)

    lat_pad = corridor_miles / MILES_PER_LAT_DEGREE
    max_abs_lat = max(abs(min_lat), abs(max_lat))
    lat_rad = math.radians(max_abs_lat)
    lon_denom = max(MILES_PER_LAT_DEGREE * math.cos(lat_rad), 1e-6)
    lon_pad = corridor_miles / lon_denom

    bbox_min_lat = Decimal(str(max(-90.0, min_lat - lat_pad))).quantize(Decimal("0.000001"))
    bbox_max_lat = Decimal(str(min(90.0, max_lat + lat_pad))).quantize(Decimal("0.000001"))
    bbox_min_lon = Decimal(str(max(-180.0, min_lon - lon_pad))).quantize(Decimal("0.000001"))
    bbox_max_lon = Decimal(str(min(180.0, max_lon + lon_pad))).quantize(Decimal("0.000001"))

    return bbox_min_lat, bbox_max_lat, bbox_min_lon, bbox_max_lon


def _validate_inputs(
    route_geometry: list[tuple[float, float]],
    corridor_miles: float,
) -> tuple[list[tuple[float, float]], float]:
    if not isinstance(route_geometry, (list, tuple)) or len(route_geometry) < 2:
        raise ValueError("route_geometry must contain at least two (lat, lon) points.")

    if isinstance(corridor_miles, bool) or not isinstance(corridor_miles, (int, float)):
        raise ValueError("corridor_miles must be a finite number.")

    corridor_val = float(corridor_miles)
    if not math.isfinite(corridor_val) or corridor_val < 0.0:
        raise ValueError("corridor_miles must be a finite non-negative number.")

    validated_geometry: list[tuple[float, float]] = []
    for idx, point in enumerate(route_geometry):
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError(f"Invalid coordinate pair at index {idx}: {point!r}")

        raw_lat, raw_lon = point[0], point[1]
        if isinstance(raw_lat, bool) or isinstance(raw_lon, bool):
            raise ValueError(f"Boolean is not a valid coordinate at index {idx}: {point!r}")

        try:
            lat = float(raw_lat)
            lon = float(raw_lon)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Non-numeric coordinate at index {idx}: {point!r}") from exc

        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError(f"Non-finite coordinate at index {idx}: {point!r}")

        if not (-90.0 <= lat <= 90.0):
            raise ValueError(f"Latitude out of range [-90, 90] at index {idx}: {lat}")

        if not (-180.0 <= lon <= 180.0):
            raise ValueError(f"Longitude out of range [-180, 180] at index {idx}: {lon}")

        validated_geometry.append((lat, lon))

    return validated_geometry, corridor_val


def get_candidate_stations(
    route_geometry: list[tuple[float, float]],
    corridor_miles: float = 10.0,
) -> list[dict]:
    """
    Return geocoded FuelStation candidates within `corridor_miles` of
    `route_geometry`, ordered by progress (`route_mile`) along the route.
    """
    clean_geometry, clean_corridor = _validate_inputs(route_geometry, corridor_miles)

    bbox_min_lat, bbox_max_lat, bbox_min_lon, bbox_max_lon = _route_bounding_box(
        clean_geometry, clean_corridor
    )
    segments = _build_route_segments(clean_geometry)

    queryset = (
        FuelStation.objects.filter(
            geocoded=True,
            latitude__isnull=False,
            longitude__isnull=False,
            latitude__gte=bbox_min_lat,
            latitude__lte=bbox_max_lat,
            longitude__gte=bbox_min_lon,
            longitude__lte=bbox_max_lon,
        )
        .only("id", "latitude", "longitude", "price_per_gallon")
    )

    candidates: list[dict] = []

    for station in queryset.iterator(chunk_size=1000):
        s_lat = float(station.latitude)
        s_lon = float(station.longitude)

        best_dist_miles: float | None = None
        best_route_mile: float = 0.0

        for seg in segments:
            t_val, c_lat, c_lon = _project_onto_segment(
                s_lat,
                s_lon,
                seg["a_lat"],
                seg["a_lon"],
                seg["b_lat"],
                seg["b_lon"],
            )
            dist_miles = haversine_miles(s_lat, s_lon, c_lat, c_lon)

            if best_dist_miles is None or dist_miles < best_dist_miles:
                best_dist_miles = dist_miles
                best_route_mile = seg["start_mile"] + t_val * seg["length_miles"]

        if best_dist_miles is not None and best_dist_miles <= clean_corridor:
            candidates.append(
                {
                    "station_id": station.id,
                    "price_per_gallon": station.price_per_gallon,
                    "latitude": s_lat,
                    "longitude": s_lon,
                    "distance_to_route_miles": round(best_dist_miles, 4),
                    "route_mile": round(best_route_mile, 4),
                }
            )

    candidates.sort(key=lambda item: (item["route_mile"], item["distance_to_route_miles"]))
    return candidates