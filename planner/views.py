import logging
import time
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET
from .geocoding import resolve_endpoint, GeocodingUnavailable
from .stations import catalog, origin_price, route_candidates
from .routing import route, RoutingError, NoRoute
from .optimizer import optimize, Stop, UnreachableRoute, MPG, CAPACITY, MAX_RANGE

logger = logging.getLogger(__name__)
METERS_PER_MILE = 1609.344

def error(code, message, status):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)

@require_GET
def health(request):
    return JsonResponse({"status": "ok"})

@require_GET
def home(request):
    return render(request, "planner/index.html")

@require_GET
def plan_route(request):
    began = time.perf_counter()
    start_raw = request.GET.get("start", "").strip()
    finish_raw = request.GET.get("finish", "").strip()
    if not start_raw or not finish_raw or max(len(start_raw), len(finish_raw)) > 150:
        return error("invalid_location", "Provide start and finish as US city, state or full street address.", 400)
    try:
        start, start_calls = resolve_endpoint(start_raw)
        finish, finish_calls = resolve_endpoint(finish_raw)
    except ValueError as exc:
        return error("invalid_location", str(exc), 400)
    except GeocodingUnavailable as exc:
        return error("geocoding_unavailable", str(exc), 502)
    try:
        routed, calls = route(start, finish)
        miles = routed["distance"] / METERS_PER_MILE
        coords = routed["geometry"]["coordinates"]
        reference, reference_distance = origin_price(start.coords)
        # A start price is an estimate, not an assertion that fuel is available there.
        candidates = route_candidates(coords, miles) if miles > 0 else []
        purchases = optimize(miles, reference.price, [Stop(c.mile, c.station.price, c) for c in candidates])
        _, _, stats = catalog()
    except NoRoute as exc:
        return error("no_route", str(exc), 422)
    except RoutingError as exc:
        return error("routing_unavailable", str(exc), 502)
    except UnreachableRoute as exc:
        return error("fuel_gap", str(exc), 422)
    except (OSError, ValueError):
        logger.exception("Fuel catalog or route geometry failure")
        return error("data_unavailable", "Fuel data unavailable or malformed. Check the configured CSV.", 503)

    stops = []
    features = [{"type": "Feature", "geometry": routed["geometry"], "properties": {"kind": "route"}}]
    total = 0.0
    for n, purchase in enumerate(purchases, 1):
        candidate = purchase.stop.payload
        source = candidate.station if candidate is not None else reference
        position = list(candidate.route_coords) if candidate is not None else coords[0]
        total += purchase.cost
        stop = {
            "order": n, "kind": "origin_estimate" if candidate is None else "fuel_stop",
            "station_id": source.id, "name": source.name if candidate else f"Origin fuel estimate ({source.name})",
            "address": source.address, "city": source.city, "state": source.state,
            "price_per_gallon_usd": round(source.price, 4),
            "route_mile": round(purchase.stop.mile, 3), "gallons": round(purchase.gallons, 4),
            "cost_usd": round(purchase.cost, 2), "arrival_gallons": round(purchase.arrival_gallons, 4),
            "departure_gallons": round(purchase.departure_gallons, 4),
            "station_coordinates": source.coords, "route_coordinates": position,
            "coordinate_precision": source.precision,
            "offset_miles": round(candidate.offset_miles if candidate else reference_distance, 3),
        }
        stops.append(stop)
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": position}, "properties": {"kind": stop["kind"], "order": n, "name": stop["name"], "cost_usd": stop["cost_usd"], "gallons": stop["gallons"]}})
    return JsonResponse({
        "start": {"label": start.label, "coordinates": start.coords},
        "finish": {"label": finish.label, "coordinates": finish.coords},
        "distance_miles": round(miles, 3),
        "duration_minutes": round(routed["duration"] / 60, 2),
        "fuel": {"mpg": MPG, "tank_capacity_gallons": CAPACITY, "maximum_range_miles": MAX_RANGE,
                 "estimated_total_gallons": round(miles / MPG, 4), "estimated_total_cost_usd": round(total, 2),
                 "stops": stops},
        "map": {"type": "FeatureCollection", "features": features},
        "metadata": {"routing_provider": "OSRM / OpenStreetMap", "routing_api_calls": calls, "geocoding_api_calls": start_calls + finish_calls,
                     "external_api_calls": calls + start_calls + finish_calls,
                     "candidate_count": len(candidates), "catalog": stats,
                     "elapsed_ms": round((time.perf_counter() - began) * 1000, 1),
                     "assumptions": ["Starts with an empty tank and uses the nearest dataset price as an origin proxy; destination has no reserve.",
                                     "Stations without exact coordinates use city centers; projected road positions and corridor matching are approximate.",
                                     "Costs optimize the fixed routed path, not alternate routes; station detour fuel is excluded.",
                                     "Repeated prices for a station are represented by their median; this is a static snapshot, not a live quote.",
                                     "Vehicle routing uses a car profile; truck-specific restrictions are not modeled."]},
    })
