"""The optimizer is checked against a brute-force oracle on thousands of random trips."""
import itertools
import random

import pytest

from planner.optimizer import STRATEGIES, Candidate, InfeasibleRoute, Vehicle, naive_plan, optimize

V = Vehicle(500, 10)


def leg(a, b):
    return (b.mile - a.mile) + a.off_route + b.off_route


def greedy_fixed_sequence(seq, start_fuel, vehicle):
    """Cheapest fuel bill when every node in `seq` is visited (classic greedy, exact for a fixed path).
    seq[0] is the origin, seq[-1] the end (price 0). Returns None if a leg is too long."""
    cap, mpg = vehicle.tank_gallons, vehicle.mpg
    legs = [leg(seq[i], seq[i + 1]) for i in range(len(seq) - 1)]
    if any(d > vehicle.range_miles + 1e-9 for d in legs):
        return None
    fuel, cost, buys = start_fuel, 0.0, 0
    for i in range(len(seq) - 1):
        price = seq[i].price
        # first node ahead (within range) that is cheaper; the end counts as cheapest
        dist, target = 0.0, None
        for j in range(i + 1, len(seq)):
            dist += legs[j - 1]
            if dist > vehicle.range_miles + 1e-9:
                break
            if j == len(seq) - 1 or seq[j].price < price:
                target = dist
                break
        want = target / mpg if target is not None else cap
        bought = max(0.0, want - fuel)
        if bought > 1e-12:
            cost += bought * price
            buys += i > 0
        fuel += bought
        fuel -= legs[i] / mpg
        if fuel < -1e-9:
            return None
    return cost, buys


def brute_force(total, cands, origin_price, stop_cost, start_fuel=0.0, vehicle=V):
    origin = Candidate("o", 0, 0, origin_price)
    end = Candidate("e", total, 0, 0)
    mids = sorted(cands, key=lambda c: c.mile)
    best = None
    for r in range(len(mids) + 1):
        for subset in itertools.combinations(mids, r):
            res = greedy_fixed_sequence([origin, *subset, end], start_fuel, vehicle)
            if res is None:
                continue
            cost, buys = res
            obj = cost + stop_cost * buys
            if best is None or obj < best[0] - 1e-9:
                best = (obj, cost, buys)
    return best


def random_case(rng, n):
    total = rng.uniform(150, 1400)
    cands = [Candidate(i, rng.uniform(0, total), rng.choice([0, 0, rng.uniform(0, 4)]),
                       rng.choice([2.89, 3.09, 3.29, 3.49, 3.79, rng.uniform(2.7, 4.2)]))
             for i in range(n)]
    return total, cands, rng.uniform(2.9, 3.9)


@pytest.mark.parametrize("stop_cost", [0.0, 15.0, 10_000.0])
def test_matches_brute_force(stop_cost):
    rng = random.Random(42 + int(stop_cost))
    checked = 0
    for _ in range(400):
        total, cands, op = random_case(rng, rng.randint(0, 9))
        start_fuel = rng.choice([0.0, 0.0, rng.uniform(0, 50)])
        oracle = brute_force(total, cands, op, stop_cost, start_fuel)
        if oracle is None:
            with pytest.raises(InfeasibleRoute):
                optimize(total, cands, op, V, stop_cost=stop_cost, start_fuel=start_fuel)
            continue
        plan = optimize(total, cands, op, V, stop_cost=stop_cost, start_fuel=start_fuel)
        obj = plan.fuel_cost + stop_cost * plan.stops
        assert obj == pytest.approx(oracle[0], abs=1e-4), (total, cands, op, start_fuel)
        checked += 1
    assert checked > 200


def test_plan_is_physically_valid():
    rng = random.Random(7)
    for _ in range(300):
        total, cands, op = random_case(rng, rng.randint(3, 25))
        try:
            plan = optimize(total, cands, op, V, stop_cost=15)
        except InfeasibleRoute:
            continue
        fuel, mile, off = 0.0, 0.0, 0.0
        for pu in plan.purchases:
            fuel -= ((pu.mile - mile) + off + pu.off_route) / V.mpg
            assert fuel >= -1e-6                       # never runs dry
            assert fuel == pytest.approx(pu.fuel_before, abs=1e-6)
            fuel += pu.gallons
            assert fuel <= V.tank_gallons + 1e-6       # never overfills
            mile, off = pu.mile, pu.off_route
        fuel -= ((total - mile) + off) / V.mpg
        assert fuel >= -1e-6
        assert sum(pu.cost for pu in plan.purchases) == pytest.approx(plan.fuel_cost, abs=1e-6)


def test_strategies_trade_cost_for_stops():
    rng = random.Random(3)
    for _ in range(100):
        total, cands, op = random_case(rng, 30)
        try:
            plans = {k: optimize(total, cands, op, V, stop_cost=15 if v is None else v) for k, v in STRATEGIES.items()}
        except InfeasibleRoute:
            continue
        assert plans["cheapest"].fuel_cost <= plans["balanced"].fuel_cost + 1e-6
        assert plans["balanced"].fuel_cost <= plans["fewest_stops"].fuel_cost + 1e-6
        assert plans["fewest_stops"].stops <= plans["balanced"].stops <= plans["cheapest"].stops


def test_never_worse_than_naive():
    rng = random.Random(11)
    for _ in range(200):
        total, cands, op = random_case(rng, 20)
        try:
            best = optimize(total, cands, op, V)
            naive = naive_plan(total, cands, op, V)
        except InfeasibleRoute:
            continue
        assert best.fuel_cost <= naive.fuel_cost + 1e-6


def test_short_trip_buys_only_what_it_needs():
    plan = optimize(120, [Candidate("a", 60, 0, 2.5)], 4.0, V)
    # cheaper station halfway: buy 6 gal at the start, 6 gal at the cheap station
    assert plan.fuel_cost == pytest.approx(6 * 4.0 + 6 * 2.5)
    assert plan.stops == 1
    assert optimize(120, [Candidate("a", 60, 0, 2.5)], 4.0, V, stop_cost=50).stops == 0


def test_buys_full_tank_before_expensive_stretch():
    plan = optimize(900, [Candidate("cheap", 100, 0, 2.0), Candidate("dear", 500, 0, 5.0)], 3.0, V)
    cheap = next(p for p in plan.purchases if p.key == "cheap")
    assert cheap.gallons == pytest.approx(50 - 0)  # arrives empty, fills the tank
    assert plan.fuel_cost == pytest.approx(10 * 3.0 + 50 * 2.0 + 30 * 5.0)


def test_start_fuel_is_used():
    assert optimize(300, [], 3.0, V, start_fuel=30).fuel_cost == pytest.approx(0.0)
    assert optimize(300, [], 3.0, V, start_fuel=10).fuel_cost == pytest.approx(20 * 3.0)


def test_gap_longer_than_range_is_reported():
    with pytest.raises(InfeasibleRoute) as err:
        optimize(1300, [Candidate("a", 450, 0, 3.0), Candidate("b", 1100, 0, 3.0)], 3.0, V)
    assert err.value.gap_miles == pytest.approx(650)
    assert err.value.gap_start_mile == pytest.approx(450)


def test_detour_counts_both_ways():
    # station 5 miles off the road: 10 extra miles driven
    plan = optimize(800, [Candidate("off", 400, 5, 3.0)], 3.0, V)
    assert plan.detour_miles == pytest.approx(10)
    assert plan.fuel_cost == pytest.approx(81 * 3.0)
