"""Fuel stop optimizer.

The route is fixed, so this is the "fixed-path gas station problem"
(Khuller, Malekian and Mestre, "To fill or not to fill"). We solve it exactly
with dynamic programming, and add two things a real fleet cares about:

* detours: a stop that sits `off` miles from the road costs 2 * off extra miles;
* a cost per stop (driver time), which turns "cheapest" into "balanced" and
  "fewest stops" plans.

Key fact used by the DP: for any fixed set of stops, the cheapest way to fill
is the classic greedy rule, and under it every stop either fills the tank or
buys exactly enough to reach the next stop on empty. So when we arrive at a
stop, the fuel left is either 0 or (tank - distance since a full fill). That
keeps the number of states small and the answer exact.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

EPS = 1e-9


@dataclass(frozen=True)
class Vehicle:
    range_miles: float = 500.0
    mpg: float = 10.0

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.mpg


@dataclass(frozen=True)
class Candidate:
    """A fuel station seen from the route."""
    key: object            # caller's id for the station
    mile: float            # distance along the route of the closest route point
    off_route: float       # miles from the road to the station (one way)
    price: float           # $ per gallon


@dataclass
class Purchase:
    key: object
    mile: float
    off_route: float
    price: float
    gallons: float
    fuel_before: float     # gallons in tank on arrival
    is_origin: bool = False

    @property
    def cost(self) -> float:
        return self.gallons * self.price


@dataclass
class Plan:
    purchases: list[Purchase]
    fuel_cost: float
    stops: int                      # purchases made at stations (the origin top-up is not a stop)
    detour_miles: float
    gallons_bought: float
    leftover_gallons: float = 0.0
    extra: dict = field(default_factory=dict)


class InfeasibleRoute(Exception):
    def __init__(self, message: str, gap_start_mile: float | None = None, gap_miles: float | None = None):
        super().__init__(message)
        self.gap_start_mile = gap_start_mile
        self.gap_miles = gap_miles


def _nodes(total_miles, candidates, origin_price):
    origin = Candidate("__origin__", 0.0, 0.0, origin_price)
    end = Candidate("__end__", total_miles, 0.0, 0.0)
    mid = sorted((c for c in candidates if 0.0 <= c.mile <= total_miles), key=lambda c: (c.mile, c.price))
    return [origin, *mid, end]


def _dist(a: Candidate, b: Candidate) -> float:
    """Miles driven from stop a to stop b: back to the road, along it, out to b."""
    return (b.mile - a.mile) + a.off_route + b.off_route


def _raise_gap(nodes, vehicle, start_fuel):
    reach = max(start_fuel * vehicle.mpg, 0.0)
    best_gap, at = 0.0, 0.0
    for a, b in zip(nodes, nodes[1:]):
        gap = b.mile - a.mile
        if gap > best_gap:
            best_gap, at = gap, a.mile
    raise InfeasibleRoute(
        f"No fuel plan fits a {vehicle.range_miles:.0f}-mile range: the longest stretch without a usable "
        f"station is {best_gap:.0f} miles, starting at mile {at:.0f}.",
        gap_start_mile=at,
        gap_miles=best_gap,
    )


def optimize(total_miles: float, candidates: list[Candidate], origin_price: float,
             vehicle: Vehicle = Vehicle(), stop_cost: float = 0.0, start_fuel: float = 0.0,
             tie_break: float = 1e-6) -> Plan:
    """Cheapest plan by (fuel $ + stop_cost per stop). Exact for the given candidates.

    The origin is a virtual station priced at `origin_price` (fuel bought before leaving);
    buying there is not counted as a stop. `tie_break` adds a hair per stop so equal-cost
    plans prefer fewer stops.
    """
    cap = vehicle.tank_gallons
    start_fuel = min(max(start_fuel, 0.0), cap)
    nodes = _nodes(total_miles, candidates, origin_price)
    n = len(nodes)
    per_stop = stop_cost + tie_break

    # states[i]: {fuel_on_arrival_rounded: (objective, fuel_cost, fuel, back)}
    # back = (prev_node, prev_key, gallons_bought_at_prev, fuel_before_at_prev)
    states: list[dict] = [dict() for _ in range(n)]
    states[0][round(start_fuel, 9)] = (0.0, 0.0, start_fuel, None)

    def relax(j, fuel, obj, cost, back):
        k = round(max(fuel, 0.0), 9)
        cur = states[j].get(k)
        if cur is None or obj < cur[0] - EPS:
            states[j][k] = (obj, cost, max(fuel, 0.0), back)

    for i in range(n - 1):
        if not states[i]:
            continue
        a = nodes[i]
        p = a.price
        # Sort states by fuel and drop dominated ones (less fuel for more money).
        items = sorted(states[i].items(), key=lambda kv: kv[1][2])
        pruned, best_obj = [], float("inf")
        for key, st in reversed(items):
            if st[0] < best_obj - EPS:
                pruned.append((key, st))
                best_obj = st[0]
        pruned.reverse()
        fuels = [st[2] for _, st in pruned]
        # prefix minimum of (objective - fuel * price): buying up to level h from fuel g costs (h - g) * p
        pref, pref_idx, best, best_i = [], [], float("inf"), -1
        for idx, (_, st) in enumerate(pruned):
            v = st[0] - st[2] * p
            if v < best:
                best, best_i = v, idx
            pref.append(best)
            pref_idx.append(best_i)
        stop_fee = 0.0 if i == 0 else per_stop

        # fill the tank (only if something below a full tank exists)
        full_pos = bisect.bisect_left(fuels, cap - EPS)
        for j in range(i + 1, n):
            b = nodes[j]
            d = _dist(a, b)
            if d > vehicle.range_miles + EPS:
                if b.mile - a.mile > vehicle.range_miles:
                    break
                continue
            need = d / vehicle.mpg
            # (1) pass through without buying (only meaningful at the origin: a station
            #     visited without buying is simply not a stop, handled by reaching j directly)
            if i == 0:
                for key, st in pruned:
                    if st[2] >= need - EPS:
                        relax(j, st[2] - need, st[0], st[1], (0, key, 0.0, st[2]))
            # (2) buy exactly enough to reach j on empty
            pos = bisect.bisect_left(fuels, need - EPS)
            if pos > 0:
                src = pruned[pref_idx[pos - 1]]
                g = src[1][2]
                bought = need - g
                obj = src[1][0] + bought * p + stop_fee
                relax(j, 0.0, obj, src[1][1] + bought * p, (i, src[0], bought, g))
            # (3) fill up, arrive with cap - need
            if full_pos > 0:
                src = pruned[pref_idx[full_pos - 1]]
                g = src[1][2]
                bought = cap - g
                obj = src[1][0] + bought * p + stop_fee
                relax(j, cap - need, obj, src[1][1] + bought * p, (i, src[0], bought, g))

    if not states[-1]:
        _raise_gap(nodes, vehicle, start_fuel)

    end_key, end_state = min(states[-1].items(), key=lambda kv: kv[1][0])
    purchases: list[Purchase] = []
    j, key, back = n - 1, end_key, end_state[3]
    while back is not None:
        i, prev_key, bought, fuel_before = back
        if bought > EPS:
            c = nodes[i]
            purchases.append(Purchase(c.key, c.mile, c.off_route, c.price, bought, fuel_before, is_origin=(i == 0)))
        j, key = i, prev_key
        back = states[j][key][3]
    purchases.reverse()
    stops = [pu for pu in purchases if not pu.is_origin]
    return Plan(
        purchases=purchases,
        fuel_cost=end_state[1],
        stops=len(stops),
        detour_miles=sum(2 * pu.off_route for pu in stops),
        gallons_bought=sum(pu.gallons for pu in purchases),
        leftover_gallons=end_state[2],
    )


def naive_plan(total_miles: float, candidates: list[Candidate], origin_price: float,
               vehicle: Vehicle = Vehicle(), start_fuel: float = 0.0) -> Plan:
    """The common approach, used only as a baseline: fill up, drive to the cheapest station
    you can reach, fill up again. Fuel left at the end is refunded at its purchase price."""
    cap = vehicle.tank_gallons
    nodes = _nodes(total_miles, candidates, origin_price)
    i, fuel, cost, purchases, last_price, left = 0, min(start_fuel, cap), 0.0, [], origin_price, 0.0
    while True:
        a = nodes[i]
        bought = cap - fuel
        if bought > EPS:
            purchases.append(Purchase(a.key, a.mile, a.off_route, a.price, bought, fuel, is_origin=(i == 0)))
            cost += bought * a.price
            last_price = a.price
        fuel = cap
        end_d = _dist(a, nodes[-1])
        if end_d <= vehicle.range_miles + EPS:
            left = fuel - end_d / vehicle.mpg
            cost -= left * last_price
            break
        reach = [j for j in range(i + 1, len(nodes) - 1) if _dist(a, nodes[j]) <= vehicle.range_miles + EPS]
        if not reach:
            _raise_gap(nodes, vehicle, start_fuel)
        j = min(reach, key=lambda k: (nodes[k].price, -nodes[k].mile))
        fuel -= _dist(a, nodes[j]) / vehicle.mpg
        i = j
    stops = [pu for pu in purchases if not pu.is_origin]
    return Plan(purchases, cost, len(stops), sum(2 * pu.off_route for pu in stops),
                sum(pu.gallons for pu in purchases), leftover_gallons=left)


STRATEGIES = {
    # name: stop cost in $ (None = use the request's stop_cost)
    "cheapest": 0.0,
    "balanced": None,
    "fewest_stops": 10_000.0,
}
