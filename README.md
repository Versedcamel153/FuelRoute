# FuelRoute — Django fuel-stop planning assessment

A small Django backend that finds an estimated minimum-cost fueling plan along a US road route. It returns both a JSON API response (including GeoJSON for the map) and a simple browser interface. No database server, API key or external paid services are required.

## Run locally

Requires Python 3.12 or newer and internet access for live routing. Cities are resolved offline, and the application's fuel-price data is loaded from the supplied assessment CSV.

```sh
python -m venv .venv
source .venv/bin/activate       # Linux/macOS
# PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py check
python manage.py test
python manage.py runserver
```

On Windows you may use `py -3.12 -m venv .venv` if `python` is not the desired installation. Open http://127.0.0.1:8000/ for the optional map UI.

Place the original **fuel-prices-for-be-assessment.csv** in `data/` before running. The file is intentionally gitignored: it belongs to the assessment provider and should not be published without permission. The private delivery ZIP contains the supplied file for local use. The assessor already has the original; alternatively share it privately if authorized. The application is read-only and requires no migrations.

## API

```http
GET /api/route/?start=Atlanta%2C%20GA&finish=Chicago%2C%20IL
GET /api/health/
```

Test with the included Postman collection, or:

```sh
curl --get http://127.0.0.1:8000/api/route/ \
  --data-urlencode 'start=Atlanta, GA' \
  --data-urlencode 'finish=Chicago, IL'
```

Endpoint fields:

- `start`, `finish`: US city/state (state abbreviation or full name), or a full numbered street address.
- `distance_miles`, `duration_minutes`: road length and estimated driving time from OSRM.
- `fuel`: 10 MPG, 50-gallon tank (500-mile maximum range), gallons required, estimated total cost, and ordered fuel purchases; each stop contains station metadata, estimated coordinates, miles along route, arrival/departure fuel and price.
- `map`: GeoJSON FeatureCollection with the route polyline and projected fuel pins. The browser page displays these directly.
- `metadata`: request counts, elapsed milliseconds, catalog coverage, and modeling assumptions.
- HTTP 400 on invalid locations, 422 when a drivable/feasible fuel plan cannot be found, 502 if an upstream provider is unavailable, 503 if fuel data is absent or malformed.

No account or token is required for this local assessment. For public deployment, configure hosts, a real Django secret and permissions, rate limits, persistent caching, and production infrastructure. Do not use Django's development server in production.

## Design

```text
API request
  -> offline GeoNames city lookup / cached US Census street geocoding
  -> OSRM route (1 request for uncached city-to-city trip)
  -> cached station catalog + spatial nearest-neighbor lookup
  -> ordered candidate stops along the route
  -> greedy minimum-cost fuel purchases
  -> JSON + GeoJSON map
```

### Data preprocessing

The CSV contains station identity, textual address, city, state and retail price, but **does not include station GPS coordinates**. At startup on first use:

1. Ignore non-US records and invalid/non-positive prices.
2. Group by OPIS Truckstop ID; use the median observed price for duplicate records (the dataset contains duplicate IDs and prices but no dates).
3. Resolve the station's city and state against GeoNames via the local geonamescache package. Canonical names are preferred over aliases; unresolved names are excluded and counted.
4. Cache the resulting catalog in memory. This avoids thousands of remote station lookups on every route.

To supply verified, more accurate station locations, add the optional `data/station-coordinates.csv` with headers:
```csv
OPIS Truckstop ID,longitude,latitude
```
Overrides are keyed by the station ID and take precedence over the city approximation. The metadata distinguishes `station_override` from `city_centroid`.

### Spatial matching

OSRM provides the road polyline and total road distance. The polyline is resampled at approximate half-mile intervals; projected mile markers are scaled to the OSRM reported distance. A SciPy k-d tree indexes the sampled route in 3D unit-sphere coordinates. Stations are projected to the closest sample and retained within a 10-mile geographic corridor. When two stations project to the same mile, the lower-priced one is retained. Geographic distance is an approximation, not turn-by-turn road detour distance.

### Fuel optimization

The vehicle consumes one gallon per 10 miles; tank capacity is 50 gallons. This gives a 500-mile maximum range.

The initial tank is modeled as empty; the nearest catalog station price (lowest price among virtually equidistant matches) is used as a proxy for purchasing fuel at the origin. The destination is a zero-price sentinel, so the algorithm buys only enough to finish the trip, without a leftover reserve. For each current purchase location:

1. Find stops within the 500-mile tank range.
2. If a cheaper stop is reachable, buy just enough to reach the first cheaper stop.
3. If not, fill the tank (taking existing fuel into account) and proceed to the cheapest reachable stop; use the farthest stop to break price ties.
4. Repeat to the destination. If the gap between adjacent candidates exceeds the tank range, report an infeasible plan.

This is the usual minimum-fuel-cost greedy solution for a fixed ordered path with known station prices, continuous purchases and no stop fees. Buying additional fuel before reaching a cheaper location cannot reduce cost; if no cheaper location is reachable, buying at the current cheaper price avoids unnecessary higher-priced fuel. Unit tests independently compare this result against a discrete dynamic-programming solver on integer-gallon fixtures.

Matching uses a k-d tree rather than a station-by-segment cross product. Catalog loading happens once per process. The route cache stores recent route geometry for an hour; repeat identical endpoint requests make zero routing calls. Full street addresses use one additional Census request each on a cache miss (maximum 3 provider calls when both are addresses); results are cached for 24 hours.

## Limitations (important)

- Precise truck-stop positions cannot be recovered from the supplied CSV alone. City-centroid estimates may misplace a station by miles, and some settlements are absent from the gazetteer. Exact station coordinate overrides should be supplied for production.
- The cost optimizer is exact **for the projected, fixed-route model**, not a globally optimal road-and-detour plan. Off-route travel, real station accessibility, fueling time, vehicle restrictions, stock and live fuel prices are not modeled; a real truck trip requires verified GPS coordinates and a reserve. Do not use this demo for navigation.
- With pure fuel expenditure as the objective, very small buys and extra stops can be cost-optimal. A practical enhancement would introduce stop penalties, detour distance and a safety reserve.
- No address or city data is used to claim coverage outside the US; unavailable, ambiguous and disconnected endpoints return explicit errors.
- The free OSRM public demo is intended for reasonable evaluation usage, may throttle requests, and has no availability guarantee. `OSRM_BASE_URL` can point to a self-hosted OSRM server for production. We use a driving/car profile; it is not a truck-specific router.
- Live routing needs internet; all automated tests mock the routing service. GeoNames data is packaged by geonamescache; credit below.

## Sources

- Django latest stable version at the time of implementation: 6.1.4 — https://www.djangoproject.com/download/
- OSRM HTTP API — https://github.com/Project-OSRM/osrm-backend/blob/master/docs/http.md
- OSRM demo usage information — https://routing.openstreetmap.de/about.html
- OpenStreetMap contributors (ODbL) — https://www.openstreetmap.org/copyright
- GeoNames data (CC BY 4.0) — https://www.geonames.org/ ; geonamescache — https://github.com/yaph/geonamescache
- US Census Geocoder — https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html
- Leaflet 1.9.4 and OpenStreetMap tiles for optional web display — https://leafletjs.com/
