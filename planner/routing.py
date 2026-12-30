"""External routing adapter: a single OSRM request, cached for one hour."""
import hashlib
import json
import requests
from django.conf import settings
from django.core.cache import cache

class RoutingError(RuntimeError):
    pass

class NoRoute(RoutingError):
    pass

def route(start, finish):
    if start.coords == finish.coords:
        return {"distance": 0.0, "duration": 0.0, "geometry": {"type": "LineString", "coordinates": [start.coords, finish.coords]}}, 0
    pair = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in (start.coords, finish.coords))
    key = "osrm:" + hashlib.sha256(f"{settings.OSRM_BASE_URL}|{pair}".encode()).hexdigest()
    previous = cache.get(key)
    if previous is not None:
        return previous, 0
    try:
        response = requests.get(
            f"{settings.OSRM_BASE_URL}/route/v1/driving/{pair}",
            params={"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"},
            headers={"User-Agent": "FuelRouteAssessment/1.0 (demo)"},
            timeout=(4, 25),
        )
        data = response.json()
        if data.get("code") == "NoRoute":
            raise NoRoute("No drivable route was found for these endpoints.")
        response.raise_for_status()
        if data.get("code") != "Ok":
            raise RoutingError("Routing provider could not calculate a route.")
        result = data["routes"][0]
        if result["geometry"]["type"] != "LineString" or not result["geometry"]["coordinates"]:
            raise RoutingError("Routing provider returned invalid geometry.")
        cache.set(key, result, timeout=3600)
        return result, 1
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        raise RoutingError("Routing provider unavailable or returned an invalid response.") from exc
