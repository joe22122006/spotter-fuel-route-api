"""Small, dependency-light geometry helpers. All distances are in miles."""
from __future__ import annotations

import math

import numpy as np

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344


def to_unit_vectors(lat_deg, lon_deg) -> np.ndarray:
    """Lat/lon (degrees) to points on the unit sphere, so a KD-tree can use straight-line distance."""
    lat = np.radians(np.asarray(lat_deg, dtype=float))
    lon = np.radians(np.asarray(lon_deg, dtype=float))
    cos_lat = np.cos(lat)
    return np.column_stack((cos_lat * np.cos(lon), cos_lat * np.sin(lon), np.sin(lat)))


def miles_to_chord(miles: float) -> float:
    """Great-circle distance in miles to straight-line distance between unit vectors."""
    return 2.0 * math.sin(miles / (2.0 * EARTH_RADIUS_MI))


def chord_to_miles(chord):
    return 2.0 * EARTH_RADIUS_MI * np.arcsin(np.clip(np.asarray(chord) / 2.0, 0.0, 1.0))


def haversine_miles(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * np.arcsin(np.sqrt(a))


def cumulative_miles(lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    return np.concatenate(([0.0], np.cumsum(seg)))


def densify(lats: np.ndarray, lons: np.ndarray, max_step_mi: float = 0.5):
    """Insert points so no segment is longer than max_step_mi.

    Station-to-route distance is measured to the nearest route vertex, so dense
    vertices keep that error under max_step_mi / 2.
    """
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    parts = np.maximum(1, np.ceil(seg / max_step_mi).astype(int))
    if parts.max() == 1:
        return lats, lons
    out_lat, out_lon = [], []
    for i, n in enumerate(parts):
        f = np.arange(n) / n
        out_lat.append(lats[i] + (lats[i + 1] - lats[i]) * f)
        out_lon.append(lons[i] + (lons[i + 1] - lons[i]) * f)
    out_lat.append(lats[-1:])
    out_lon.append(lons[-1:])
    return np.concatenate(out_lat), np.concatenate(out_lon)


def thin(lats: np.ndarray, lons: np.ndarray, every_mi: float) -> np.ndarray:
    """Indexes of points kept so consecutive kept points are about every_mi apart (for the response)."""
    miles = cumulative_miles(lats, lons)
    keep = [0]
    for i in range(1, len(miles) - 1):
        if miles[i] - miles[keep[-1]] >= every_mi:
            keep.append(i)
    keep.append(len(miles) - 1)
    return np.array(keep)


def encode_polyline(lats, lons, precision: int = 5) -> str:
    """Google encoded polyline (precision 5), readable by Leaflet, Mapbox and Google tools."""
    factor = 10 ** precision
    out, prev_lat, prev_lon = [], 0, 0
    for lat, lon in zip(lats, lons):
        ilat, ilon = int(round(lat * factor)), int(round(lon * factor))
        for delta in (ilat - prev_lat, ilon - prev_lon):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)
