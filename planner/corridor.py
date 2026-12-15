"""Find the stations close to a route and where along it they sit."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from stations.index import StationIndex

from .geo import chord_to_miles, cumulative_miles, densify, miles_to_chord, to_unit_vectors


@dataclass
class RouteGeometry:
    lats: np.ndarray
    lons: np.ndarray
    miles: np.ndarray       # cumulative miles at each point (scaled to the provider's distance)

    @property
    def total(self) -> float:
        return float(self.miles[-1])


def prepare(coords: list[tuple[float, float]], provider_miles: float | None = None) -> RouteGeometry:
    arr = np.asarray(coords, dtype=float)
    lats, lons = densify(arr[:, 1], arr[:, 0], max_step_mi=0.5)
    miles = cumulative_miles(lats, lons)
    if provider_miles and miles[-1] > 0:
        miles = miles * (provider_miles / miles[-1])  # trust the provider's road distance
    return RouteGeometry(lats, lons, miles)


def stations_near(route: RouteGeometry, index: StationIndex, corridor_miles: float):
    """Return (station positions in the index, mile along route, miles off route), sorted by mile."""
    pad_lat = corridor_miles / 69.0 + 0.05
    pad_lon = corridor_miles / (69.0 * max(np.cos(np.radians(route.lats.max() if route.lats.size else 0)), 0.2)) + 0.05
    box = ((index.lat >= route.lats.min() - pad_lat) & (index.lat <= route.lats.max() + pad_lat) &
           (index.lon >= route.lons.min() - pad_lon) & (index.lon <= route.lons.max() + pad_lon))
    cand = np.nonzero(box)[0]
    if cand.size == 0:
        return cand, np.array([]), np.array([])
    tree = cKDTree(to_unit_vectors(route.lats, route.lons))
    dist, nearest = tree.query(index.xyz[cand], distance_upper_bound=miles_to_chord(corridor_miles))
    ok = np.isfinite(dist)
    cand, dist, nearest = cand[ok], dist[ok], nearest[ok]
    mile = route.miles[nearest]
    off = chord_to_miles(dist)
    order = np.argsort(mile, kind="stable")
    return cand[order], mile[order], off[order]
