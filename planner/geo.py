"""Offline US place lookup and route geometry utilities."""
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata
import geonamescache
import numpy as np

EARTH_MILES = 3958.7613

def normalize(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower())

@dataclass(frozen=True)
class Place:
    city: str
    state: str
    lon: float
    lat: float
    population: int
    display_name: str | None = None

    @property
    def label(self):
        return self.display_name or f"{self.city}, {self.state}"

    @property
    def coords(self):
        return [self.lon, self.lat]

@lru_cache(maxsize=1)
def gazetteer():
    cache = geonamescache.GeonamesCache(min_city_population=500)
    states = cache.get_us_states()
    state_names = {normalize(k): k for k in states}
    state_names.update({normalize(v["name"]): k for k, v in states.items()})
    state_names.update({"dc": "DC", "districtofcolumbia": "DC"})
    canonical = {}
    aliases = {}
    for city in cache.get_cities().values():
        if city["countrycode"] != "US":
            continue
        place = Place(city["name"], city["admin1code"], city["longitude"], city["latitude"], city["population"])
        key = normalize(place.city), place.state
        if key not in canonical or canonical[key].population < place.population:
            canonical[key] = place
        for alias in city.get("alternatenames", []):
            key = normalize(alias), place.state
            if key not in aliases or aliases[key].population < place.population:
                aliases[key] = place
    return canonical, aliases, state_names

def lookup(city, state):
    canonical, aliases, _ = gazetteer()
    key = normalize(city), state.upper()
    return canonical.get(key) or aliases.get(key)

def resolve(value):
    canonical, aliases, state_names = gazetteer()
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if parts and normalize(parts[-1]) in {"usa", "us", "unitedstates", "unitedstatesofamerica"}:
        parts.pop()
    if len(parts) == 2:
        state = state_names.get(normalize(parts[1]))
        place = lookup(parts[0], state) if state else None
        if place:
            return place
    elif len(parts) == 1:
        matches = [p for (name, _), p in canonical.items() if name == normalize(parts[0])]
        if not matches:
            matches = [p for (name, _), p in aliases.items() if name == normalize(parts[0])]
        if len(matches) == 1:
            return matches[0]
        if matches:
            matches.sort(key=lambda p: -p.population)
            raise ValueError(f"Ambiguous city; specify city and state, e.g. {matches[0].label}.")
    raise ValueError(f"Unknown US city: {value!r}. Use City, ST (e.g. Atlanta, GA).")

def xyz(coords):
    """Unit sphere Cartesian points from [longitude, latitude]."""
    radians = np.radians(np.asarray(coords, dtype=float))
    lon, lat = radians[..., 0], radians[..., 1]
    return np.stack((np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)), axis=-1)

def chord_to_miles(distance):
    return 2 * EARTH_MILES * np.arcsin(np.clip(distance / 2, 0, 1))

def sampled_route(coords, route_miles, spacing=0.5):
    """Resample the line at <=~0.5 mile; use provider distance for mile markers."""
    coords = np.asarray(coords, dtype=float)
    if len(coords) < 2 or not np.isfinite(coords).all():
        raise ValueError("Invalid route geometry.")
    segment_lengths = chord_to_miles(np.linalg.norm(np.diff(xyz(coords), axis=0), axis=1))
    cumulative = np.r_[0.0, np.cumsum(segment_lengths)]
    if cumulative[-1] <= 0:
        return coords[:1], np.array([0.0])
    keep = np.r_[True, np.diff(cumulative) > 1e-9]
    cumulative, coords = cumulative[keep], coords[keep]
    count = max(2, int(np.ceil(cumulative[-1] / spacing)) + 1)
    chainage = np.linspace(0, cumulative[-1], count)
    samples = np.column_stack([np.interp(chainage, cumulative, coords[:, j]) for j in (0, 1)])
    return samples, chainage * (route_miles / cumulative[-1])
