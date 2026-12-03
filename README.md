# Spotter — Fuel Stop Optimization API

Spotter is a Django REST API that plans road trips across the United States and recommends fuel stops based on fuel prices and vehicle range.

Given an origin and destination, the API calculates a driving route, identifies fuel stations near that route, and selects fuel stops that minimize estimated refueling costs while respecting the vehicle's maximum driving range.

## Features

- **Route calculation:** Generates driving routes using OpenRouteService.
- **Location geocoding:** Resolves origin and destination addresses and geocodes fuel stations.
- **Fuel station database:** Imports station information from a CSV dataset into PostgreSQL.
- **Fuel stop optimization:** Uses dynamic programming to select cost-effective fuel stops.
- **Vehicle constraints:** Supports a maximum driving range of 500 miles.
- **Fuel consumption estimation:** Assumes a fuel efficiency of 10 MPG.
- **Batch geocoding:** Processes stations in batches with rate limiting and retry handling.
- **Automated tests:** Covers API behavior, service orchestration, coordinate validation, and optimization logic.

## Tech Stack

- Python
- Django 5.2
- Django REST Framework
- PostgreSQL
- OpenRouteService
- HeiGIT Pelias Geocoding API
- Requests
- Pytest

## Project Structure

```text
Take Home/
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── trips/
│   ├── api/
│   │   ├── serializers.py
│   │   └── views.py
│   ├── management/
│   │   └── commands/
│   │       ├── import_station.py
│   │       └── geocode_stations.py
│   ├── services/
│   │   ├── fuel.py
│   │   ├── geocoding.py
│   │   ├── optimizer.py
│   │   ├── routing.py
│   │   ├── stations.py
│   │   └── trip_planner.py
│   ├── tests/
│   ├── models.py
│   └── urls.py
├── manage.py
├── requirements.txt
├── pytest.ini
└── .env.example
```

## Requirements

- Python 3.10 or newer (adjust if your implementation requires a different version).
- PostgreSQL.
- An API key for the supported HeiGIT services.

## Environment Variables

Create a `.env` file in the project root:

```env
SECRET_KEY=your-secret-key
DEBUG=True

DB_NAME=spotter
DB_USER=your-database-user
DB_PASSWORD=your-database-password
DB_HOST=localhost
DB_PORT=5432

ORS_API_KEY=your-api-key
```

The `ORS_API_KEY` variable is used to authenticate requests to the routing and geocoding services.

Never commit your actual `.env` file or API credentials. Use `.env.example` as a reference.

## Installation & Setup

Clone the repository:

```bash
git clone <YOUR_REPOSITORY_URL>
cd ...
```

Create and activate a virtual environment:

```bash
python -m venv .venv
```

On Windows:

```bash
.venv\Scripts\activate
```

On Linux/macOS:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure your `.env` file and create the PostgreSQL database.

Apply migrations:

```bash
python manage.py migrate
```

## Dataset Import

Spotter uses the provided fuel station CSV dataset.

Import the stations into PostgreSQL:

```bash
python manage.py import_station --file fuel-prices-for-be-assessment.csv
```

The import process is designed to be idempotent, so running it multiple times does not create duplicate station records.

Duplicate observations for the same station are consolidated using the median fuel price because the dataset does not provide timestamps to identify the latest observation.

## Geocoding Fuel Stations

After importing the dataset, geocode the stations in batches:

```bash
python manage.py geocode_stations --limit 500 --sleep 0.2
```

Available options:

| Option | Description |
|---|---|
| `--limit` | Maximum number of stations processed |
| `--sleep` | Delay between requests |
| `--retry-failed` | Retry previously failed stations |
| `--max-attempts` | Maximum number of attempts per station |
| `--log-every` | Logging interval |

Only successfully geocoded stations with valid coordinates are considered for route planning.

## API Usage

### Plan a trip

**Endpoint**

```http
POST /api/trips/plan/
```

**Request body**

```json
{
  "origin": "New York, NY",
  "destination": "Miami, FL"
}
```

**Example response**

```json
{
  "origin": "New York, NY",
  "destination": "Miami, FL",
  "origin_coordinates": {
    "latitude": 40.68295,
    "longitude": -73.9708
  },
  "destination_coordinates": {
    "latitude": 25.766368,
    "longitude": -80.210268
  },
  "distance_miles": 1282.9501,
  "stops_count": 2,
  "stops": [
    {
      "station_id": 191,
      "route_mile": 476.4086,
      "price_per_gallon": "3.199",
      "gallons_added": 47.6409,
      "stop_cost": "152.40"
    },
    {
      "station_id": 73,
      "route_mile": 930.4255,
      "price_per_gallon": "3.316",
      "gallons_added": 45.4017,
      "stop_cost": "150.55"
    }
  ],
  "estimated_fuel_cost": "302.95",
  "geometry": []
}
```

The geometry field is abbreviated in this example. The actual response includes the route geometry for map visualization.

### HTTP Status Codes

| Status | Description |
|---|---|
| `200 OK` | Trip successfully planned |
| `400 Bad Request` | Invalid input or geocoding failure |
| `422 Unprocessable Entity` | No feasible fuel stop combination |
| `502 Bad Gateway` | Routing provider failure |
| `503 Service Unavailable` | Geocoding or routing provider temporarily unavailable |
| `500 Internal Server Error` | Unexpected server error |

## Running the Application

Start the Django development server:

```bash
python manage.py runserver
```

The API will be available at:

```text
http://127.0.0.1:8000/api/trips/plan/
```

## Running Tests

Install the testing dependencies:

```bash
pip install pytest pytest-django
```

Run the complete test suite:

```bash
pytest -v
```

## Optimization Assumptions

The fuel optimization algorithm follows these assumptions:

- The vehicle starts with a full tank.
- Maximum vehicle range is 500 miles.
- Fuel consumption is 10 miles per gallon.
- Each selected fuel stop refills the tank completely.
- The initial fuel tank cost is excluded from the estimated trip cost.
- Fuel costs are calculated using the selected station's price per gallon.
- The optimizer minimizes estimated refueling costs while ensuring the vehicle can reach the destination.

## Limitations

- Fuel prices depend on the supplied dataset and may not represent current market prices.
- The dataset does not include timestamps, so duplicate price observations are consolidated using their median.
- Fuel stations are selected based on their proximity to the calculated route. Actual driving detour distances are not calculated.
- Geocoding accuracy depends on the external provider and the quality of the station address data.
- The application depends on external routing and geocoding services, so provider availability and API limits can affect requests.

## Future Improvements

Potential improvements include:

- More accurate driving detour calculations.
- Caching route and geocoding results.
- Periodic fuel price updates.
- Improved spatial database queries for large station datasets.
