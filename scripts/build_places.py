"""Regenerate data/us_places.csv (US towns with coordinates) from GeoNames.

Data: GeoNames (https://www.geonames.org), CC BY 4.0, via the geonamescache package.
Run once:  pip install geonamescache && python scripts/build_places.py
"""
import csv
from pathlib import Path

import geonamescache

OUT = Path(__file__).resolve().parent.parent / "data" / "us_places.csv"


def main():
    cities = geonamescache.GeonamesCache(min_city_population=500).get_cities()
    rows = []
    for c in cities.values():
        if c["countrycode"] != "US":
            continue
        names = {c["name"]}
        names.update(a for a in c.get("alternatenames", []) if a.isascii() and 2 < len(a) < 40)
        rows.append((c["name"], "|".join(sorted(names - {c["name"]})), c["admin1code"],
                     round(c["latitude"], 5), round(c["longitude"], 5), c["population"]))
    rows.sort(key=lambda r: (r[2], r[0]))
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "alt_names", "state", "lat", "lon", "population"])
        w.writerows(rows)
    print(f"wrote {len(rows)} places to {OUT}")


if __name__ == "__main__":
    main()
