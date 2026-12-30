"""Minimum-cost buying on a fixed route with continuous fuel quantities."""
from dataclasses import dataclass
from bisect import bisect_right

MPG = 10.0
CAPACITY = 50.0
MAX_RANGE = MPG * CAPACITY
EPS = 1e-7

class UnreachableRoute(ValueError):
    pass

@dataclass(frozen=True)
class Stop:
    mile: float
    price: float
    payload: object = None

@dataclass(frozen=True)
class Purchase:
    stop: Stop
    gallons: float
    arrival_gallons: float
    departure_gallons: float

    @property
    def cost(self):
        return self.gallons * self.stop.price

def optimize(distance, origin_price, stations):
    """Assume empty tank at origin and no fuel left at destination.

    At each stop, buy enough to reach the first cheaper reachable stop;
    if none is cheaper, fill and drive to the cheapest reachable stop.
    The destination is a zero-price sentinel, so we never buy surplus fuel.
    """
    if distance <= EPS:
        return []
    stops = [Stop(0.0, origin_price), *sorted(stations, key=lambda s: s.mile), Stop(distance, 0)]
    positions = [s.mile for s in stops]
    if any(b - a > MAX_RANGE + EPS for a, b in zip(positions, positions[1:])):
        raise UnreachableRoute("No feasible fuel plan: a gap between available locations exceeds 500 miles.")
    purchases, fuel, i = [], 0.0, 0
    while i < len(stops) - 1:
        current = stops[i]
        end = bisect_right(positions, current.mile + MAX_RANGE + EPS)
        reachable = range(i + 1, end)
        if not reachable:
            raise UnreachableRoute("No reachable refueling location.")
        cheaper = next((j for j in reachable if stops[j].price < current.price), None)
        if cheaper is not None:
            j = cheaper
            target = (stops[j].mile - current.mile) / MPG
        else:
            j = min(reachable, key=lambda k: (stops[k].price, -stops[k].mile))
            target = CAPACITY
        amount = max(0.0, target - fuel)
        departure = fuel + amount
        if amount > EPS:
            purchases.append(Purchase(current, amount, fuel, departure))
        fuel = max(0.0, departure - (stops[j].mile - current.mile) / MPG)
        i = j
    return purchases
