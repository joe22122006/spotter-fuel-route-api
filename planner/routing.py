"""Routing providers. One request = one call to the provider (zero when cached)."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import METERS_PER_MILE

log = logging.getLogger(__name__)


@dataclass
class Route:
    coords: list[tuple[float, float]]   # (lon, lat), as GeoJSON orders them
    distance_miles: float
    duration_hours: float
    provider: str
    profile: str


@dataclass
class RouteResult:
    route: Route
    calls: int = 0               # external calls made for this request
    cache_hit: bool = False
    attempts: list[str] = field(default_factory=list)


class RoutingError(Exception):
    """The routing provider failed or found no road route."""


class Provider:
    name = "base"
    profile = ""

    def route(self, start: tuple[float, float], end: tuple[float, float]) -> Route:  # (lat, lon)
        raise NotImplementedError


class OpenRouteService(Provider):
    """OpenRouteService (HeiGIT). Free key at https://account.heigit.org. Truck profile: driving-hgv."""
    name = "openrouteservice"

    def __init__(self, api_key: str, base_url: str, profile: str, timeout: float):
        self.api_key, self.base_url, self.profile, self.timeout = api_key, base_url.rstrip("/"), profile, timeout

    def route(self, start, end) -> Route:
        url = f"{self.base_url}/v2/directions/{self.profile}/geojson"
        body = {"coordinates": [[start[1], start[0]], [end[1], end[0]]], "units": "mi",
                "instructions": False, "elevation": False}
        try:
            resp = requests.post(url, json=body, timeout=self.timeout,
                                 headers={"Authorization": self.api_key, "Accept": "application/geo+json"})
        except requests.RequestException as exc:
            raise RoutingError(f"OpenRouteService unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise RoutingError(f"OpenRouteService returned {resp.status_code}: {resp.text[:200]}")
        feat = resp.json()["features"][0]
        summary = feat["properties"].get("summary", {})
        coords = [(c[0], c[1]) for c in feat["geometry"]["coordinates"]]
        return Route(coords, float(summary.get("distance", 0.0)), float(summary.get("duration", 0.0)) / 3600,
                     self.name, self.profile)


class OSRM(Provider):
    """Open Source Routing Machine. The public server needs no key (fair use: 1 request/second)."""
    name = "osrm"
    profile = "driving"

    def __init__(self, base_url: str, timeout: float):
        self.base_url, self.timeout = base_url.rstrip("/"), timeout

    def route(self, start, end) -> Route:
        url = (f"{self.base_url}/route/v1/driving/{start[1]:.6f},{start[0]:.6f};{end[1]:.6f},{end[0]:.6f}"
               "?overview=full&geometries=geojson&alternatives=false&steps=false")
        try:
            resp = requests.get(url, timeout=self.timeout, headers={"User-Agent": "fuel-route-planner/1.0"})
        except requests.RequestException as exc:
            raise RoutingError(f"OSRM unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise RoutingError(f"OSRM returned {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        if data.get("code") != "Ok" or not data.get("routes"):
            raise RoutingError(f"OSRM found no route ({data.get('code')})")
        r = data["routes"][0]
        coords = [(c[0], c[1]) for c in r["geometry"]["coordinates"]]
        return Route(coords, r["distance"] / METERS_PER_MILE, r["duration"] / 3600, self.name, self.profile)


def providers() -> list[Provider]:
    cfg = settings.ROUTING
    ors = OpenRouteService(cfg["ORS_API_KEY"], cfg["ORS_BASE_URL"], cfg["ORS_PROFILE"], cfg["TIMEOUT_SECONDS"])
    osrm = OSRM(cfg["OSRM_BASE_URL"], cfg["TIMEOUT_SECONDS"])
    choice = cfg["PROVIDER"]
    if choice == "osrm":
        return [osrm]
    if choice == "ors" or (choice == "auto" and cfg["ORS_API_KEY"]):
        return [ors, osrm] if cfg["FALLBACK_TO_OSRM"] else [ors]
    return [osrm]


def _cache_key(start, end, chain: list[Provider]) -> str:
    raw = f"{chain[0].name}:{chain[0].profile}:{start[0]:.4f},{start[1]:.4f}:{end[0]:.4f},{end[1]:.4f}"
    return "route:" + hashlib.sha1(raw.encode()).hexdigest()


def get_route(start: tuple[float, float], end: tuple[float, float]) -> RouteResult:
    """Route between (lat, lon) points: cache first, then each provider in turn."""
    chain = providers()
    key = _cache_key(start, end, chain)
    cached = cache.get(key)
    if cached is not None:
        return RouteResult(cached, calls=0, cache_hit=True)
    result = RouteResult(route=None)  # type: ignore[arg-type]
    errors = []
    for provider in chain:
        result.calls += 1
        result.attempts.append(provider.name)
        try:
            route = provider.route(start, end)
        except RoutingError as exc:
            log.warning("routing via %s failed: %s", provider.name, exc)
            errors.append(str(exc))
            continue
        if len(route.coords) < 2:
            errors.append(f"{provider.name} returned an empty route")
            continue
        cache.set(key, route, settings.ROUTING["CACHE_SECONDS"])
        result.route = route
        return result
    raise RoutingError("; ".join(errors) or "no routing provider configured")
