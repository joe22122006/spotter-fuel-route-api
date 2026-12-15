"""One-time data enrichment, run on a machine with internet access (about 10-15 minutes).

It writes two files that the app then uses offline:

  data/exit_points.csv   OpenStreetMap motorway exits (ref, lat, lon, name), so a station
                         listed at "I-44, EXIT 283" is placed at exit 283 itself, not the town centre.
  data/extra_places.csv  Coordinates for the small towns missing from data/us_places.csv,
                         from the US Census Gazetteer, then OpenStreetMap Nominatim for the rest.

Usage:
    python scripts/enrich_locations.py            # both steps
    python scripts/enrich_locations.py --exits    # exits only
    python scripts/enrich_locations.py --towns    # towns only
Then reload:  python manage.py load_stations

Standard library only. Data: OpenStreetMap contributors (ODbL), US Census Bureau (public domain).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT))
USER_AGENT = "fuel-route-planner-setup/1.0 (one-time data build)"

OVERPASS_URL = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
GAZETTEER = [
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_place_national.zip",
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_cousubs_national.zip",
]
# Contiguous US, split into tiles so each Overpass query stays small.
LAT_BANDS = [(24.0, 30.0), (30.0, 35.0), (35.0, 40.0), (40.0, 45.0), (45.0, 49.6)]
LON_STEP = 6.0
SUFFIXES = {"city", "town", "village", "cdp", "borough", "township", "municipality", "plantation",
            "charter", "comunidad", "zona", "urbana", "and", "consolidated", "government", "metropolitan",
            "unified", "urban", "county"}


def http_get(url: str, data: bytes | None = None, timeout: int = 240) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# ---------- exits ----------

def overpass_query(s, w, n, e) -> str:
    return f'[out:json][timeout:180];node["highway"="motorway_junction"]["ref"]({s},{w},{n},{e});out;'


def parse_overpass(payload: dict) -> list[tuple[str, float, float, str]]:
    out = []
    for el in payload.get("elements", []):
        tags = el.get("tags", {})
        if el.get("type") == "node" and tags.get("ref"):
            out.append((tags["ref"], el["lat"], el["lon"], tags.get("name", "")))
    return out


def fetch_exits():
    rows, tiles = [], []
    for s, n in LAT_BANDS:
        w = -125.0
        while w < -66.5:
            tiles.append((s, w, n, min(w + LON_STEP, -66.5)))
            w += LON_STEP
    for k, (s, w, n, e) in enumerate(tiles, 1):
        for attempt in range(4):
            try:
                body = urllib.parse.urlencode({"data": overpass_query(s, w, n, e)}).encode()
                got = parse_overpass(json.loads(http_get(OVERPASS_URL, body)))
                rows.extend(got)
                print(f"  tile {k}/{len(tiles)}: {len(got)} exits")
                break
            except Exception as exc:  # network hiccup or Overpass rate limit
                wait = 20 * (attempt + 1)
                print(f"  tile {k}: {exc!s:.80}; retrying in {wait}s")
                time.sleep(wait)
        else:
            print(f"  tile {k}: gave up, exits there fall back to town centres")
        time.sleep(2)
    seen, unique = set(), []
    for r in rows:
        key = (r[0], round(r[1], 5), round(r[2], 5))
        if key not in seen:
            seen.add(key)
            unique.append(r)
    with (DATA / "exit_points.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref", "lat", "lon", "name"])
        w.writerows(unique)
    print(f"wrote {len(unique)} exits to data/exit_points.csv")


# ---------- towns ----------

def clean_gazetteer_name(name: str) -> str:
    words = name.split()
    while len(words) > 1 and words[-1].lower().strip("()") in SUFFIXES:
        words.pop()
    return " ".join(words)


def parse_gazetteer(text: str) -> list[tuple[str, str, float, float]]:
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    header = [h.strip() for h in next(reader)]
    i_state, i_name = header.index("USPS"), header.index("NAME")
    i_lat, i_lon = header.index("INTPTLAT"), header.index("INTPTLONG")
    out = []
    for row in reader:
        if len(row) <= max(i_lat, i_lon):
            continue
        out.append((clean_gazetteer_name(row[i_name]), row[i_state].strip(), float(row[i_lat]), float(row[i_lon])))
    return out


def missing_towns() -> list[tuple[str, str]]:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from planner.places import US_STATES, find_town, reload_places
    reload_places()
    miss = set()
    with (DATA / "fuel-prices.csv").open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            st = r["State"].strip().upper()
            if st in US_STATES and find_town(r["City"], st) is None:
                miss.add((" ".join(r["City"].split()), st))
    return sorted(miss)


def fetch_towns():
    from planner.places import normalize
    missing = missing_towns()
    print(f"{len(missing)} towns are missing coordinates")
    found: dict[tuple[str, str], tuple[float, float]] = {}
    gaz: dict[tuple[str, str], tuple[float, float]] = {}
    for url in GAZETTEER:
        try:
            z = zipfile.ZipFile(io.BytesIO(http_get(url)))
            for member in z.namelist():
                if member.endswith(".txt"):
                    for name, st, lat, lon in parse_gazetteer(z.read(member).decode("utf-8", "replace")):
                        gaz.setdefault((normalize(name), st), (lat, lon))
            print(f"  gazetteer: {url.rsplit('/', 1)[-1]} ok")
        except Exception as exc:
            print(f"  gazetteer download failed ({exc!s:.80}); continuing with Nominatim")
    for city, st in missing:
        hit = gaz.get((normalize(city), st))
        if hit:
            found[(city, st)] = hit
    rest = [t for t in missing if t not in found]
    print(f"  gazetteer placed {len(found)}; asking Nominatim for {len(rest)} (1 per second)")
    for city, st in rest:
        q = urllib.parse.urlencode({"city": city, "state": st, "country": "USA", "format": "json", "limit": 1})
        try:
            res = json.loads(http_get(f"{NOMINATIM_URL}?{q}", timeout=30))
            if res:
                found[(city, st)] = (float(res[0]["lat"]), float(res[0]["lon"]))
        except Exception as exc:
            print(f"  {city}, {st}: {exc!s:.60}")
        time.sleep(1.1)  # Nominatim usage policy: at most 1 request per second
    with (DATA / "extra_places.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "alt_names", "state", "lat", "lon", "population"])
        for (city, st), (lat, lon) in sorted(found.items()):
            w.writerow([city, "", st, round(lat, 5), round(lon, 5), 0])
    print(f"wrote {len(found)} of {len(missing)} towns to data/extra_places.csv")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exits", action="store_true")
    ap.add_argument("--towns", action="store_true")
    args = ap.parse_args()
    both = not (args.exits or args.towns)
    if both or args.towns:
        fetch_towns()
    if both or args.exits:
        fetch_exits()
    print("Done. Now run: python manage.py load_stations")


if __name__ == "__main__":
    main()
