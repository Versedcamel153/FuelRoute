# Verification

## Automated tests
17 tests passed using Python 3.12 and Django 6.1.4.
Tests exercise the cost optimizer, fuel accounting, an independent discrete dynamic-programming oracle, range gaps, location validation, CSV coverage, route projection, address geocoding adapter, routing errors, caching and HTTP responses.

Command: `python manage.py test -v 2`

## Live smoke test
Atlanta, GA → Chicago, IL, using the provided CSV and the live public OSRM endpoint:
- HTTP 200
- Route distance: 683.487 miles
- Fuel required: approximately 68.3487 gallons
- Estimated fuel expenditure: $192.64
- Five purchase entries, including the modeled origin purchase
- Initial request: 1 external API request, ~5.43 seconds
- Repeated request: 0 external API requests, ~26 milliseconds
- Catalog: 8,151 CSV rows; 620 non-US rows ignored; 6,626 unique US station IDs; 6,100 located; 526 unmatched.

Timing is a single measured sample, not a production performance benchmark. Prices and station positions are estimates under the assumptions described in the README. Live provider results can change; address geocoding behavior was covered by a mocked test rather than a live address request.
