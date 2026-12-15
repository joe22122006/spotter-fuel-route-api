"""Turn the price file's highway-style addresses into map coordinates.

The file has no coordinates. Addresses look like "I-44, EXIT 283 & US-69".
1. If the address names an exit and we have OpenStreetMap exit points
   (data/exit_points.csv, made by scripts/enrich_locations.py --exits), use the
   exit with that number closest to the station's town.
2. Otherwise use the town's centre from the bundled US places file.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from planner.geo import chord_to_miles, miles_to_chord, to_unit_vectors
from planner.places import find_town

EXIT_RE = re.compile(r"\bEXIT\s*#?\s*(\d+)\s*([A-Z])?\b", re.I)
HIGHWAY_RE = re.compile(r"\b(I|US|SR|HWY)[-\s]?(\d+)", re.I)
MAX_EXIT_MILES = 25.0  # an exit farther than this from the town is not trusted


def parse_exit(address: str) -> str | None:
    m = EXIT_RE.search(address or "")
    if not m:
        return None
    return m.group(1) + (m.group(2) or "").upper()


def parse_highway(address: str) -> str | None:
    m = HIGHWAY_RE.search(address or "")
    return f"{m.group(1).upper()}-{m.group(2)}" if m else None


@dataclass
class Location:
    lat: float
    lon: float
    source: str           # "exit" | "town"
    exit_ref: str = ""


class ExitIndex:
    """OpenStreetMap motorway exits, grouped by exit number."""

    def __init__(self, rows):
        groups = defaultdict(list)
        for ref, lat, lon in rows:
            for r in re.split(r"[;/]", ref):
                r = r.strip().upper().replace(" ", "")
                if r:
                    groups[r].append((lat, lon))
                    num = re.match(r"\d+", r)
                    if num and num.group(0) != r:
                        groups[num.group(0)].append((lat, lon))
        self.groups = {}
        for ref, pts in groups.items():
            arr = np.array(pts)
            self.groups[ref] = (arr, cKDTree(to_unit_vectors(arr[:, 0], arr[:, 1])))

    @classmethod
    def from_csv(cls, path: Path) -> "ExitIndex | None":
        if not path.exists():
            return None
        with path.open(newline="", encoding="utf-8") as f:
            rows = [(r["ref"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)]
        return cls(rows) if rows else None

    def nearest(self, exit_ref: str, lat: float, lon: float) -> tuple[float, float, float] | None:
        for ref in (exit_ref, re.match(r"\d+", exit_ref).group(0)):
            g = self.groups.get(ref)
            if g is None:
                continue
            pts, tree = g
            dist, idx = tree.query(to_unit_vectors([lat], [lon])[0],
                                   distance_upper_bound=miles_to_chord(MAX_EXIT_MILES))
            if np.isfinite(dist):
                return float(pts[idx, 0]), float(pts[idx, 1]), float(chord_to_miles(dist))
        return None


def locate(address: str, city: str, state: str, exits: ExitIndex | None) -> Location | None:
    town = find_town(city, state)
    if town is None:
        return None
    exit_ref = parse_exit(address)
    if exits is not None and exit_ref:
        hit = exits.nearest(exit_ref, town.lat, town.lon)
        if hit:
            return Location(hit[0], hit[1], "exit", exit_ref)
    return Location(town.lat, town.lon, "town", exit_ref or "")
