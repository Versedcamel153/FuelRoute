"""City lookup first; geocode full street addresses only when necessary."""
import hashlib
import re
import requests
from django.core.cache import cache
from .geo import resolve, Place, gazetteer

class GeocodingUnavailable(RuntimeError):
    pass

def resolve_endpoint(value):
    try:
        return resolve(value), 0
    except ValueError as city_error:
        # Census requires a structure number and a street name; do not send
        # invalid or ambiguous city-only queries to the network.
        if not re.match(r"^\d+\s+\S+", value):
            raise city_error
    key = "geocode:" + hashlib.sha256(value.casefold().encode()).hexdigest()
    existing = cache.get(key)
    if existing is not None:
        return existing, 0
    try:
        response = requests.get(
            "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
            params={"address": value, "benchmark": "Public_AR_Current", "format": "json"},
            timeout=(4, 15),
        )
        response.raise_for_status()
        matches = response.json()["result"]["addressMatches"]
        if not matches:
            raise ValueError(f"No matching US address found for {value!r}.")
        match = matches[0]
        address = match["addressComponents"]
        state = address["state"]
        if state not in set(gazetteer()[2].values()):
            raise ValueError("Only addresses within US states and DC are supported.")
        lon, lat = float(match["coordinates"]["x"]), float(match["coordinates"]["y"])
        place = Place(address.get("city", ""), state, lon, lat, 0, display_name=match["matchedAddress"])
        cache.set(key, place, timeout=86400)
        return place, 1
    except (requests.RequestException, KeyError, TypeError, IndexError) as exc:
        raise GeocodingUnavailable("US Census address lookup is currently unavailable.") from exc
