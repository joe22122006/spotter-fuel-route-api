"""In-memory spatial index of all stations, built once per process from the database."""
from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from planner.geo import to_unit_vectors

from .models import Station


@dataclass
class StationIndex:
    ids: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    price: np.ndarray
    xyz: np.ndarray
    tree: cKDTree
    rows: dict  # id -> dict of display fields

    def __len__(self):
        return len(self.ids)


_lock = threading.Lock()
_cached: StationIndex | None = None


def build_index() -> StationIndex:
    qs = Station.objects.values("id", "opis_id", "name", "address", "city", "state", "price",
                                "latitude", "longitude", "location_source", "exit_ref")
    rows = {r["id"]: r for r in qs}
    if not rows:
        raise RuntimeError("No stations loaded. Run: python manage.py load_stations")
    ids = np.fromiter(rows.keys(), dtype=np.int64)
    lat = np.array([rows[i]["latitude"] for i in ids])
    lon = np.array([rows[i]["longitude"] for i in ids])
    price = np.array([float(rows[i]["price"]) for i in ids])
    xyz = to_unit_vectors(lat, lon)
    return StationIndex(ids, lat, lon, price, xyz, cKDTree(xyz), rows)


def get_index() -> StationIndex:
    global _cached
    if _cached is None:
        with _lock:
            if _cached is None:
                _cached = build_index()
    return _cached


def reset_index():
    global _cached
    with _lock:
        _cached = None
