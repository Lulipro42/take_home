from decimal import Decimal, ROUND_HALF_UP
import math


MAX_RANGE_MILES = 500.0
MPG = 10.0
TWO_PLACES = Decimal("0.01")


class FuelOptimizationError(ValueError):
    """Raised when route fuel inputs are invalid or a route cannot be completed."""


def _is_valid_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return False
    num = float(value)
    return math.isfinite(num)


def _quantize_money(amount: Decimal) -> Decimal:
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _validate_and_prepare_nodes(
    total_distance_miles: float,
    candidate_stations: list[dict],
) -> tuple[float, list[dict]]:
    if not _is_valid_number(total_distance_miles):
        raise FuelOptimizationError("total_distance_miles must be a finite number.")

    total_miles = float(total_distance_miles)
    if total_miles < 0.0:
        raise FuelOptimizationError("total_distance_miles must be >= 0.")

    if not isinstance(candidate_stations, list):
        raise FuelOptimizationError("candidate_stations must be a list of dicts.")

    seen_station_ids: set[object] = set()
    valid_stations: list[dict] = []

    for idx, st in enumerate(candidate_stations):
        if not isinstance(st, dict):
            raise FuelOptimizationError(f"Station at index {idx} must be a dict.")

        if (
            "route_mile" not in st
            or "price_per_gallon" not in st
            or "station_id" not in st
        ):
            raise FuelOptimizationError(
                f"Station at index {idx} is missing required keys."
            )

        station_id = st["station_id"]
        if station_id in seen_station_ids:
            raise FuelOptimizationError(
                f"Duplicate station_id detected: {station_id!r}."
            )
        seen_station_ids.add(station_id)

        if not _is_valid_number(st["route_mile"]):
            raise FuelOptimizationError(
                f"Station at index {idx} has an invalid route_mile."
            )
        route_mile = float(st["route_mile"])
        if route_mile < 0.0:
            raise FuelOptimizationError(
                f"Station at index {idx} has a negative route_mile."
            )

        if not _is_valid_number(st["price_per_gallon"]):
            raise FuelOptimizationError(
                f"Station at index {idx} has an invalid price_per_gallon."
            )
        price_decimal = Decimal(str(st["price_per_gallon"]))
        if price_decimal <= Decimal("0"):
            raise FuelOptimizationError(
                f"Station at index {idx} must have a positive price_per_gallon."
            )

        raw_dist = st.get("distance_to_route_miles", 0.0)
        if not _is_valid_number(raw_dist):
            raise FuelOptimizationError(
                f"Station at index {idx} has an invalid distance_to_route_miles."
            )
        dist_to_route = float(raw_dist)
        if dist_to_route < 0.0:
            raise FuelOptimizationError(
                f"Station at index {idx} has a negative distance_to_route_miles."
            )

        # Ignore stations located past the destination
        if route_mile <= total_miles:
            valid_stations.append(
                {
                    "station_id": station_id,
                    "route_mile": route_mile,
                    "price_per_gallon": price_decimal,
                    "distance_to_route_miles": dist_to_route,
                }
            )

    valid_stations.sort(
        key=lambda item: (item["route_mile"], item["price_per_gallon"])
    )
    return total_miles, valid_stations


def optimize_fuel_stops(
    total_distance_miles: float,
    candidate_stations: list[dict],
) -> dict:
    """
    Find minimum-cost refueling stops along a route using Dynamic Programming.

    Assumptions:
    - Start at mile 0.0 with a full tank (500 miles range, not charged to trip cost).
    - Fuel efficiency is 10 MPG.
    - Max range per full tank is 500 miles.
    - Refueling at a station fills the tank back to 500 miles range.
    - Each stop cost is quantized to two decimal places before summing.
    """
    total_miles, stations = _validate_and_prepare_nodes(
        total_distance_miles, candidate_stations
    )

    # Nodes:
    # index 0 -> origin (mile 0.0, cost 0.00, no station)
    # index 1..N -> stations
    # index N+1 -> destination (mile total_miles, no refill cost)
    nodes: list[dict] = [{"mile": 0.0, "station": None, "is_destination": False}]
    for st in stations:
        nodes.append({"mile": st["route_mile"], "station": st, "is_destination": False})
    nodes.append({"mile": total_miles, "station": None, "is_destination": True})

    n_nodes = len(nodes)
    dp_cost: list[Decimal | None] = [None] * n_nodes
    parent: list[int | None] = [None] * n_nodes

    dp_cost[0] = Decimal("0.00")

    for j in range(1, n_nodes):
        target_mile = nodes[j]["mile"]
        best_cost: Decimal | None = None
        best_prev: int | None = None

        for i in range(j):
            if dp_cost[i] is None:
                continue

            prev_mile = nodes[i]["mile"]
            if j < n_nodes - 1 and target_mile <= prev_mile:
                continue

            segment_miles = target_mile - prev_mile
            if segment_miles < 0.0 or segment_miles > MAX_RANGE_MILES:
                continue

            if nodes[j]["is_destination"]:
                refill_cost = Decimal("0.00")
            else:
                gallons_used = Decimal(str(segment_miles / MPG))
                raw_refill_cost = gallons_used * nodes[j]["station"]["price_per_gallon"]
                refill_cost = _quantize_money(raw_refill_cost)

            candidate_cost = dp_cost[i] + refill_cost
            if best_cost is None or candidate_cost < best_cost:
                best_cost = candidate_cost
                best_prev = i

        dp_cost[j] = best_cost
        parent[j] = best_prev

    dest_idx = n_nodes - 1
    if dp_cost[dest_idx] is None:
        raise FuelOptimizationError(
            f"Cannot complete route of {total_miles:.2f} miles within "
            f"{MAX_RANGE_MILES:.0f}-mile tank range using available stations."
        )

    chosen_station_indices: list[int] = []
    curr = parent[dest_idx]
    while curr is not None and curr > 0:
        if not nodes[curr]["is_destination"]:
            chosen_station_indices.append(curr)
        curr = parent[curr]
    chosen_station_indices.reverse()

    stops: list[dict] = []
    prev_mile = 0.0
    total_fuel_cost = Decimal("0.00")

    for idx in chosen_station_indices:
        st_info = nodes[idx]["station"]
        stop_mile = st_info["route_mile"]
        miles_driven = stop_mile - prev_mile
        gallons_added = miles_driven / MPG
        stop_cost = _quantize_money(
            Decimal(str(gallons_added)) * st_info["price_per_gallon"]
        )
        total_fuel_cost += stop_cost

        stops.append(
            {
                "station_id": st_info["station_id"],
                "route_mile": round(stop_mile, 4),
                "price_per_gallon": st_info["price_per_gallon"],
                "gallons_added": round(gallons_added, 4),
                "stop_cost": stop_cost,
            }
        )
        prev_mile = stop_mile

    return {
        "total_distance_miles": round(total_miles, 4),
        "stops_count": len(stops),
        "stops": stops,
        "estimated_fuel_cost": _quantize_money(total_fuel_cost),
    }