"""Offline US town lookup: "Chicago, IL" -> (lat, lon), with no API call."""
from __future__ import annotations

import csv
import difflib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings

US_STATES = {
    "AL": "Alabama", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # contiguous US + DC: the only places a truck can drive between
STATE_BY_NAME = {v.lower(): k for k, v in US_STATES.items()}

_ABBREV = [(r"\bst\b", "saint"), (r"\bste\b", "sainte"), (r"\bft\b", "fort"), (r"\bmt\b", "mount"),
           (r"\bmc\s+", "mc"), (r"\btwp\b", "township"), (r"&", " and ")]


def normalize(name: str) -> str:
    s = name.lower().replace(".", " ").replace("'", "").replace("-", " ")
    for pat, rep in _ABBREV:
        s = re.sub(pat, rep, s)
    return " ".join(s.split())


@dataclass(frozen=True)
class Place:
    name: str
    state: str
    lat: float
    lon: float

    @property
    def label(self) -> str:
        return f"{self.name}, {self.state}" if self.state else self.name


def _place_files() -> list[Path]:
    files = [Path(settings.PLACES_CSV)]
    extra = Path(getattr(settings, "EXTRA_PLACES_CSV", ""))
    if extra.name and extra.exists():
        files.append(extra)  # small towns added by scripts/enrich_locations.py
    return files


def _rows():
    for path in _place_files():
        with path.open(newline="", encoding="utf-8") as f:
            yield from csv.DictReader(f)


@lru_cache(maxsize=1)
def _index() -> dict[tuple[str, str], Place]:
    best: dict[tuple[str, str], tuple[int, int, Place]] = {}
    for row in _rows():
        place = Place(row["name"], row["state"], float(row["lat"]), float(row["lon"]))
        pop = int(row["population"] or 0)
        names = [(row["name"], 1)] + [(a, 0) for a in row["alt_names"].split("|") if a]
        for nm, primary in names:
            key = (normalize(nm), row["state"])
            rank = (primary, pop)  # a town's own name beats another town's alias, then size
            if key not in best or rank > best[key][:2]:
                best[key] = (primary, pop, place)
    return {k: v[2] for k, v in best.items()}


@lru_cache(maxsize=1)
def _by_name() -> dict[str, Place]:
    """Town name alone -> the biggest town of that name ("houston" -> Houston, TX)."""
    best: dict[str, tuple[int, int, Place]] = {}
    for row in _rows():
        place = Place(row["name"], row["state"], float(row["lat"]), float(row["lon"]))
        pop = int(row["population"] or 0)
        for nm, primary in [(row["name"], 1)] + [(a, 0) for a in row["alt_names"].split("|") if a]:
            key, rank = normalize(nm), (primary, pop)
            if key not in best or rank > best[key][:2]:
                best[key] = (primary, pop, place)
    return {k: v[2] for k, v in best.items()}


@lru_cache(maxsize=1)
def _names_by_state() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name, state in _index():
        out.setdefault(state, []).append(name)
    return out


def reload_places():
    _index.cache_clear()
    _by_name.cache_clear()
    _names_by_state.cache_clear()


def _close(name: str, choices) -> str | None:
    """Forgive small typos such as 'chigago'."""
    hit = difflib.get_close_matches(name, choices, n=1, cutoff=0.8)
    return hit[0] if hit else None


def find_town(city: str, state: str) -> Place | None:
    return _index().get((normalize(city), state.strip().upper()))


_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


def parse_state(token: str) -> str | None:
    t = token.strip().upper().replace(".", "")
    t = re.sub(r"\s+\d{5}(-\d{4})?$", "", t)  # drop a ZIP code
    if t in US_STATES:
        return t
    return STATE_BY_NAME.get(t.lower())


def resolve_text(text: str) -> Place | None:
    """'Chicago, IL', 'Chicago, Illinois', '123 Main St, Dallas, TX 75201' or '41.88,-87.63'."""
    m = _LATLON.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        return Place(text.strip(), "", lat, lon)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        return None
    if len(parts) == 1:  # "dallas tx" or "dallas texas" without a comma
        words = parts[0].split()
        for cut in (1, 2):
            if len(words) > cut and parse_state(" ".join(words[-cut:])):
                parts = [" ".join(words[:-cut]), " ".join(words[-cut:])]
                break
    state = parse_state(parts[-1]) if len(parts) >= 2 else None
    if len(parts) >= 2 and not state:
        return None  # something after the comma that isn't a US state
    if state:
        city = normalize(parts[-2])
        town = _index().get((city, state))
        if town is None:
            guess = _close(city, _names_by_state().get(state, []))
            town = _index().get((guess, state)) if guess else None
        return town
    # No state given: "houston" -> the biggest Houston in the country.
    city = normalize(parts[0])
    town = _by_name().get(city)
    if town is None:
        guess = _close(city, _by_name().keys())
        town = _by_name().get(guess) if guess else None
    return town


def in_contiguous_us(lat: float, lon: float) -> bool:
    return 24.0 <= lat <= 49.6 and -125.0 <= lon <= -66.5
