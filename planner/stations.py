"""Load the provided CSV once per process, normalize prices, and locate stations."""
import csv
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from statistics import median
import math
import numpy as np
from scipy.spatial import cKDTree
from django.conf import settings
from .geo import lookup, gazetteer, xyz, chord_to_miles, sampled_route

@dataclass(frozen=True)
class Station:
    id: str
    name: str
    address: str
    city: str
    state: str
    price: float
    lon: float
    lat: float
    precision: str

    @property
    def coords(self):
        return [self.lon, self.lat]

@dataclass(frozen=True)
class Candidate:
    station: Station
    mile: float
    offset_miles: float
    route_coords: tuple

def read_overrides(path):
    result = {}
    if not Path(path).is_file():
        return result
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lon, lat = float(row["longitude"]), float(row["latitude"])
            if not (-180 <= lon <= -60 and 18 <= lat <= 75):
                raise ValueError("Invalid US station coordinate override.")
            result[row["OPIS Truckstop ID"].strip()] = (lon, lat)
    return result

@lru_cache(maxsize=1)
def catalog():
    records = defaultdict(list)
    _, _, states = gazetteer()
    allowed = set(states.values())
    stats = {"rows": 0, "non_us_rows": 0, "invalid_rows": 0, "unmatched_stations": 0}
    with open(settings.FUEL_CSV, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            stats["rows"] += 1
            state = row["State"].strip().upper()
            if state not in allowed:
                stats["non_us_rows"] += 1
                continue
            try:
                price = float(row["Retail Price"])
                if not math.isfinite(price) or price <= 0:
                    raise ValueError
                key = row["OPIS Truckstop ID"].strip()
                if not key:
                    raise ValueError
            except (ValueError, TypeError):
                stats["invalid_rows"] += 1
                continue
            records[key].append((row, price))
    overrides = read_overrides(settings.STATION_COORDINATES_CSV)
    stations = []
    for key, group in records.items():
        row = group[0][0]
        city, state = row["City"].strip(), row["State"].strip().upper()
        place = lookup(city, state)
        if key in overrides:
            lon, lat = overrides[key]
            precision = "station_override"
        elif place:
            lon, lat = place.coords
            precision = "city_centroid"
        else:
            stats["unmatched_stations"] += 1
            continue
        stations.append(Station(key, row["Truckstop Name"].strip(), row["Address"].strip(), city, state, median(price for _, price in group), lon, lat, precision))
    if not stations:
        raise ValueError("No usable station records.")
    stats["located_stations"] = len(stations)
    stats["unique_us_stations"] = len(records)
    return tuple(stations), xyz([s.coords for s in stations]), stats

def origin_price(coords):
    stations, points, _ = catalog()
    distance = chord_to_miles(np.linalg.norm(points - xyz(coords), axis=1))
    nearest = float(np.min(distance))
    closest = min(np.flatnonzero(distance <= nearest + 0.01), key=lambda i: (stations[i].price, stations[i].id))
    return stations[closest], float(distance[closest])

def route_candidates(coords, distance_miles, corridor=10.0):
    stations, points, _ = catalog()
    samples, miles = sampled_route(coords, distance_miles)
    tree = cKDTree(xyz(samples))
    chords, indexes = tree.query(points)
    offsets = chord_to_miles(chords)
    result = []
    for i in np.flatnonzero(offsets <= corridor):
        j = int(indexes[i])
        if 1e-6 < miles[j] < distance_miles - 1e-6:
            result.append(Candidate(stations[i], float(miles[j]), float(offsets[i]), tuple(float(v) for v in samples[j])))
    # Multiple prices at identical projected mile: keep the cheapest.
    best = {}
    for candidate in result:
        previous = best.get(candidate.mile)
        if previous is None or (candidate.station.price, candidate.offset_miles, candidate.station.id) < (previous.station.price, previous.offset_miles, previous.station.id):
            best[candidate.mile] = candidate
    return sorted(best.values(), key=lambda c: c.mile)
