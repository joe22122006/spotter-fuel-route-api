"""The trip planner: places -> one routing call -> stations along the route -> fuel plans."""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from django.conf import settings

from stations.index import get_index

from . import corridor
from .geo import encode_polyline, haversine_miles, thin, to_unit_vectors
from .optimizer import STRATEGIES, Candidate, InfeasibleRoute, Plan, Vehicle, naive_plan, optimize
from .places import Place, in_contiguous_us, resolve_text
from .routing import RoutingError, get_route

__all__ = ["plan_trip", "LocationError", "RoutingError", "InfeasibleRoute", "TripRequest"]


class LocationError(ValueError):
    pass


@dataclass
class TripRequest:
    start: object
    finish: object
    strategy: str = "balanced"
    stop_cost: float | None = None
    corridor_miles: float | None = None
    start_fuel_gallons: float = 0.0
    geometry: str = "simplified"   # simplified | full | none


def resolve(value, label: str) -> Place:
    if isinstance(value, dict):
        lat, lon = float(value["lat"]), float(value.get("lng", value.get("lon")))
        place = Place(f"{lat:.5f},{lon:.5f}", "", lat, lon)
    else:
        place = resolve_text(str(value))
        if place is None:
            raise LocationError(
                f"Could not find {label} '{value}'. Try 'City, ST' (e.g. 'Dallas, TX') or 'lat,lng'.")
    if not in_contiguous_us(place.lat, place.lon):
        raise LocationError(f"The {label} must be in the contiguous USA (got {place.lat:.4f},{place.lon:.4f}).")
    return place


def _round(x, n=2):
    return round(float(x), n)


def _stop_json(order: int, pu, idx_row: dict, vehicle: Vehicle) -> dict:
    return {
        "order": order,
        "opis_id": idx_row["opis_id"],
        "name": idx_row["name"],
        "address": idx_row["address"],
        "city": idx_row["city"],
        "state": idx_row["state"],
        "location": {"lat": round(idx_row["latitude"], 5), "lng": round(idx_row["longitude"], 5)},
        "location_source": idx_row["location_source"],
        "mile_marker": _round(pu.mile, 1),
        "off_route_miles": _round(pu.off_route, 1),
        "price_per_gallon": _round(pu.price, 3),
        "fuel_on_arrival_gallons": _round(pu.fuel_before, 1),
        "gallons": _round(pu.gallons, 2),
        "cost": _round(pu.cost, 2),
    }


def _summary(plan: Plan) -> dict:
    return {"fuel_cost": _round(plan.fuel_cost), "stops": plan.stops,
            "gallons": _round(plan.gallons_bought - plan.leftover_gallons), "detour_miles": _round(plan.detour_miles, 1)}


def plan_trip(req: TripRequest) -> dict:
    t0 = time.perf_counter()
    cfg = settings.PLANNER
    vehicle = Vehicle(cfg["RANGE_MILES"], cfg["MPG"])
    stop_cost = cfg["DEFAULT_STOP_COST"] if req.stop_cost is None else float(req.stop_cost)
    corridor_miles = cfg["CORRIDOR_MILES"] if req.corridor_miles is None else float(req.corridor_miles)
    if req.strategy not in STRATEGIES:
        raise LocationError(f"strategy must be one of {', '.join(STRATEGIES)}")

    start, finish = resolve(req.start, "start"), resolve(req.finish, "finish")
    if haversine_miles(start.lat, start.lon, finish.lat, finish.lon) < 0.5:
        raise LocationError("Start and finish are the same place.")

    t_resolve = time.perf_counter()
    routed = get_route((start.lat, start.lon), (finish.lat, finish.lon))
    t_route = time.perf_counter()

    index = get_index()
    geom = corridor.prepare(routed.route.coords, routed.route.distance_miles)
    pos, mile, off = corridor.stations_near(geom, index, corridor_miles)
    cands = [Candidate(int(index.ids[p]), float(m), float(o), float(index.price[p]))
             for p, m, o in zip(pos, mile, off)]

    # Fuel bought before leaving is priced at the station nearest the start.
    _, origin_pos = index.tree.query(to_unit_vectors([start.lat], [start.lon])[0])
    origin_row = index.rows[int(index.ids[origin_pos])]
    origin_price = float(index.price[origin_pos])

    plans: dict[str, Plan] = {}
    for name, cost in STRATEGIES.items():
        plans[name] = optimize(geom.total, cands, origin_price, vehicle,
                               stop_cost=stop_cost if cost is None else cost,
                               start_fuel=req.start_fuel_gallons)
    baseline = naive_plan(geom.total, cands, origin_price, vehicle, start_fuel=req.start_fuel_gallons)
    t_plan = time.perf_counter()

    chosen = plans[req.strategy]
    stops, fuel_at_start = [], None
    for pu in chosen.purchases:
        if pu.is_origin:
            fuel_at_start = {
                "gallons": _round(pu.gallons), "price_per_gallon": _round(pu.price, 3), "cost": _round(pu.cost),
                "priced_at": f"{origin_row['name']} ({origin_row['city']}, {origin_row['state']})",
            }
        else:
            stops.append(_stop_json(len(stops) + 1, pu, index.rows[pu.key], vehicle))

    total_miles = geom.total + chosen.detour_miles
    gallons_used = total_miles / vehicle.mpg

    # Geometry for the response
    if req.geometry == "full":
        keep = np.arange(len(geom.lats))
    else:
        keep = thin(geom.lats, geom.lons, every_mi=1.0 if geom.total > 300 else 0.25)
    line = [[round(float(geom.lons[k]), 5), round(float(geom.lats[k]), 5)] for k in keep]
    features = [] if req.geometry == "none" else [
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": line},
         "properties": {"kind": "route", "distance_miles": _round(geom.total, 1)}}]
    features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [start.lon, start.lat]},
                     "properties": {"kind": "start", "name": start.label}})
    for s in stops:
        features.append({"type": "Feature",
                         "geometry": {"type": "Point", "coordinates": [s["location"]["lng"], s["location"]["lat"]]},
                         "properties": {"kind": "fuel_stop", **{k: s[k] for k in (
                             "order", "name", "city", "state", "price_per_gallon", "gallons", "cost", "mile_marker")}}})
    features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [finish.lon, finish.lat]},
                     "properties": {"kind": "finish", "name": finish.label}})

    saving = baseline.fuel_cost - chosen.fuel_cost
    return {
        "start": {"query": str(req.start), "resolved": start.label, "lat": start.lat, "lng": start.lon},
        "finish": {"query": str(req.finish), "resolved": finish.label, "lat": finish.lat, "lng": finish.lon},
        "vehicle": {"range_miles": vehicle.range_miles, "mpg": vehicle.mpg, "tank_gallons": vehicle.tank_gallons},
        "strategy": req.strategy,
        "stop_cost": stop_cost,
        "route_miles": _round(geom.total, 1),
        "duration_hours": _round(routed.route.duration_hours, 1),
        "total_fuel_cost": _round(chosen.fuel_cost),
        "total_gallons": _round(gallons_used),
        "average_price_per_gallon": _round(chosen.fuel_cost / gallons_used, 3) if gallons_used else None,
        "detour_miles": _round(chosen.detour_miles, 1),
        "fuel_at_start": fuel_at_start,
        "fuel_stops": stops,
        "comparison": {name: _summary(p) for name, p in plans.items()} | {"naive_baseline": _summary(baseline)},
        "savings_vs_naive": {"dollars": _round(saving),
                             "percent": _round(100 * saving / baseline.fuel_cost, 1) if baseline.fuel_cost else 0.0},
        "route": {"type": "FeatureCollection", "features": features},
        "polyline": encode_polyline([p[1] for p in line], [p[0] for p in line]) if req.geometry != "none" else None,
        "meta": {
            "routing_provider": routed.route.provider,
            "routing_profile": routed.route.profile,
            "routing_calls": routed.calls,
            "cache_hit": routed.cache_hit,
            "geocoding_calls": 0,
            "stations_in_corridor": len(cands),
            "corridor_miles": corridor_miles,
            "timing_ms": {
                "resolve_places": _round((t_resolve - t0) * 1000, 1),
                "routing": _round((t_route - t_resolve) * 1000, 1),
                "planning": _round((t_plan - t_route) * 1000, 1),
                "total": _round((time.perf_counter() - t0) * 1000, 1),
            },
        },
    }
