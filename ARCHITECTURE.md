# Spotter — System Architecture

## 1. Overview

Spotter follows a modular monolithic architecture built with Django and Django REST Framework.

The application separates HTTP handling, business logic, external API communication, data persistence, and fuel optimization into dedicated components.

The main objective is to keep the trip-planning workflow easy to understand, test, and maintain without introducing unnecessary infrastructure or architectural complexity.

## 2. High-Level Architecture

The application follows this general flow:

```mermaid
flowchart TD
    A[Client / Postman] --> B[Django REST API]
    B --> C[Request Serializer]
    C --> D[Trip Planner Service]

    D --> E[Geocoding Service]
    D --> F[Routing Service]
    D --> G[Station Service]

    E --> H[HeiGIT Pelias API]
    F --> I[OpenRouteService API]

    G --> J[(PostgreSQL)]
    G --> K[Route Geometry]

    D --> L[Fuel Optimizer]
    L --> M[Trip Plan Response]
    M --> B
```

### Main components

| Component | Responsibility |
|---|---|
| API | Receives HTTP requests and returns responses |
| Serializers | Validates origin and destination input |
| Trip Planner | Coordinates the trip-planning workflow |
| Geocoding Service | Resolves locations into geographic coordinates |
| Routing Service | Retrieves driving routes and route geometry |
| Station Service | Finds fuel stations near the calculated route |
| Fuel Optimizer | Selects fuel stops while minimizing estimated cost |
| PostgreSQL | Stores fuel station information and geocoding data |
| Management Commands | Imports and geocodes fuel stations in batches |

## 3. Request Lifecycle

When a client sends a request to `POST /api/trips/plan/`, the following steps take place:

1. **Input validation:** The serializer validates the origin and destination and rejects invalid or identical locations.
2. **Origin and destination geocoding:** The Geocoding Service resolves both locations into geographic coordinates.
3. **Route calculation:** The Routing Service requests a driving route from OpenRouteService.
4. **Station discovery:** The Station Service searches the local database for geocoded stations near the calculated route.
5. **Route projection:** Candidate stations are projected onto route segments to estimate their position along the route and their distance from it.
6. **Fuel optimization:** The optimizer evaluates feasible refueling combinations and selects the lowest estimated-cost solution.
7. **Response generation:** The trip planner returns the route, selected stations, and estimated fuel cost.

The API layer translates domain and provider errors into appropriate HTTP responses.

## 4. Fuel Station Data Pipeline

Fuel station data is processed before trip requests are handled.

This avoids importing, parsing, or geocoding the entire dataset during an API request.

### 4.1 Dataset Import

The `import_station` management command imports fuel station records from the supplied CSV dataset.

The process:

- Validates required CSV columns and station data.
- Normalizes station identifiers and text fields.
- Builds a composite external key using station identity information.
- Consolidates repeated observations using the median fuel price.
- Bulk inserts or updates records in PostgreSQL.

The import process is idempotent: running it repeatedly updates existing records instead of creating duplicates.

The median is used because the dataset does not contain timestamps that would allow the latest price observation to be identified reliably.

### 4.2 Station Geocoding

The `geocode_stations` management command processes stations that do not yet have valid coordinates.

It uses the HeiGIT Pelias Geocoding API and supports:

- Batch processing.
- Configurable request delays.
- Retry handling for failed attempts.
- Attempt tracking.
- Rate-limit handling.
- Geographic validation against the station's state.

Stations with invalid or geographically inconsistent results remain unavailable for route planning.

Geocoding is performed as a separate data-preparation operation rather than during every trip request.

## 5. Route-Based Station Discovery

Once a route is available, the Station Service identifies fuel stations that are sufficiently close to it.

The process uses the route geometry and station coordinates:

1. Build route segments and calculate cumulative route distances.
2. Calculate a bounding box around the route to reduce the database search area.
3. Retrieve geocoded stations within that bounding box.
4. Project each candidate station onto the route segments.
5. Calculate its approximate distance from the route and its position along the route.
6. Keep candidates within the configured route corridor.

The resulting candidates contain information such as:

- Station ID.
- Fuel price per gallon.
- Route mile.
- Approximate distance to the route.

The route position allows the optimizer to evaluate stations in travel order.

**Important:** Distance to the route is a geographic proximity estimate, not an actual driving detour distance.

## 6. Fuel Stop Optimization

The Fuel Optimizer uses dynamic programming to select fuel stops that minimize estimated refueling costs while respecting vehicle range constraints.

### Assumptions

| Parameter | Value |
|---|---:|
| Maximum vehicle range | 500 miles |
| Fuel efficiency | 10 MPG |
| Starting tank | Full |
| Refueling strategy | Full refill at each selected stop |
| Initial tank cost | Excluded |

### Optimization approach

The optimizer models the trip as a sequence of nodes:

- Origin.
- Candidate fuel stations.
- Destination.

A transition between two nodes is feasible only when the distance between them does not exceed the vehicle's maximum range.

For each feasible transition to a fuel station, the algorithm calculates the fuel required to reach it and the corresponding refueling cost using that station's price.

The destination does not incur an additional refueling cost.

Dynamic programming evaluates feasible combinations and retains the minimum-cost solution for reaching each node.

If no feasible sequence of stops can reach the destination, the optimizer raises a fuel-planning error.

### Complexity

The optimizer evaluates transitions between ordered route nodes. Its time complexity is quadratic in the number of candidate nodes in the worst case, while its dynamic programming state and parent information require linear space.

## 7. External Services

Spotter relies on external providers for location and route information.

| Service | Purpose |
|---|---|
| HeiGIT Pelias | Origin, destination, and fuel station geocoding |
| OpenRouteService | Driving route calculation and route geometry |

Provider requests are isolated inside dedicated service modules.

This separation keeps external HTTP communication out of the API views and fuel optimization logic.

External service errors are classified and propagated to the trip planner, which allows the API layer to return meaningful HTTP status codes.

## 8. Error Handling

The application uses explicit service-level exceptions to distinguish between different failure scenarios.

Examples include:

- Geocoding failures.
- Geocoding provider authentication or rate-limit errors.
- Routing failures.
- Routing provider availability errors.
- Impossible fuel stop combinations.
- Unexpected internal errors.

The API maps these failures to HTTP responses:

| HTTP Status | Meaning |
|---|---|
| 400 | Invalid input or unresolved location |
| 422 | No feasible fuel stop combination |
| 502 | Routing provider failure |
| 503 | External provider temporarily unavailable |
| 500 | Unexpected internal error |

Unexpected errors are logged server-side rather than exposing internal exception details to API clients.

## 9. Testing Strategy

The project uses Pytest and pytest-django.

The test suite focuses on three main areas:

### Unit tests

- Coordinate extraction and validation.
- Fuel stop optimization.
- Invalid inputs and edge cases.
- Stations located beyond the destination.

### Service orchestration tests

- Successful trip-planning flow.
- Geocoding failures.
- Routing failures.
- Invalid route responses.
- Fuel optimization failures.

### API tests

- Successful HTTP requests.
- Invalid request payloads.
- Identical origin and destination.
- Provider errors and unavailable services.
- Impossible fuel plans.

External service interactions are mocked in automated tests to keep the suite deterministic and independent of provider availability.

## 10. Design Decisions and Trade-offs

### Modular monolith instead of microservices

The application is a relatively small backend system. Keeping its components inside one Django project reduces operational complexity while preserving separation of responsibilities.

### Preprocessing station data

Fuel station import and geocoding are performed outside the request lifecycle. This avoids repeating expensive data preparation operations for every trip.

### Local station discovery

Fuel stations are stored in PostgreSQL, allowing the application to search locally rather than querying an external provider for every candidate station.

### Dynamic programming for optimization

A greedy strategy could select the cheapest immediately available station without considering whether a different combination of stops produces a lower total cost.

Dynamic programming evaluates feasible combinations across the route and minimizes the estimated total refueling cost.

### Explicit limitations

The current implementation prioritizes a clear and reproducible optimization model.

It does not currently calculate actual road detours to fuel stations, dynamically refresh fuel prices, or account for partial refueling strategies.

These are potential areas for future improvement rather than assumptions hidden inside the current implementation.

