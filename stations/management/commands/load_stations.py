import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.places import US_STATES
from stations.index import reset_index
from stations.models import Station
from stations.placement import ExitIndex, locate


class Command(BaseCommand):
    help = "Load the fuel price CSV into the database, placing each station on the map (offline, ~2 s)."

    def add_arguments(self, parser):
        parser.add_argument("--csv", default=settings.FUEL_PRICES_CSV, help="Path to the fuel price CSV")
        parser.add_argument("--exits", default=settings.EXIT_POINTS_CSV,
                            help="OpenStreetMap exit points CSV (optional, from scripts/fetch_exit_points.py)")
        parser.add_argument("--duplicates", choices=["min", "mean"], default="min",
                            help="How to price a station listed more than once (default: lowest price)")

    def handle(self, *args, **opts):
        path = Path(opts["csv"])
        if not path.exists():
            raise CommandError(f"Price file not found: {path}")
        exits = ExitIndex.from_csv(Path(opts["exits"]))
        self.stdout.write("Exit points: " + ("loaded" if exits else "not found, using town centres only"))

        grouped: dict[int, list[dict]] = {}
        stats = Counter()
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                stats["rows"] += 1
                state = row["State"].strip().upper()
                if state not in US_STATES:
                    stats["skipped_outside_contiguous_us"] += 1
                    continue
                try:
                    grouped.setdefault(int(row["OPIS Truckstop ID"]), []).append(row)
                except ValueError:
                    stats["skipped_bad_id"] += 1

        objs = []
        for opis_id, rows in grouped.items():
            prices = [Decimal(r["Retail Price"].strip()) for r in rows]
            if opis_id and len(rows) > 1:
                stats["duplicate_ids"] += 1
            if opts["duplicates"] == "mean":
                price = sum(prices) / len(prices)
                row = rows[0]
            else:
                row = min(rows, key=lambda r: Decimal(r["Retail Price"].strip()))
                price = min(prices)
            city, state, address = row["City"].strip(), row["State"].strip().upper(), " ".join(row["Address"].split())
            loc = locate(address, city, state, exits)
            if loc is None:
                stats["unplaced"] += 1
                continue
            stats[f"placed_{loc.source}"] += 1
            objs.append(Station(
                opis_id=opis_id, name=" ".join(row["Truckstop Name"].split()), address=address,
                city=city, state=state, rack_id=int(row["Rack ID"]) if row["Rack ID"].strip().isdigit() else None,
                price=price.quantize(Decimal("0.0001")), latitude=loc.lat, longitude=loc.lon,
                location_source=loc.source, exit_ref=loc.exit_ref,
            ))

        with transaction.atomic():
            Station.objects.all().delete()
            Station.objects.bulk_create(objs, batch_size=1000)
        reset_index()
        stats["stations_saved"] = len(objs)
        for k in ("rows", "skipped_outside_contiguous_us", "duplicate_ids", "placed_exit", "placed_town",
                  "unplaced", "stations_saved"):
            self.stdout.write(f"  {k.replace('_', ' ')}: {stats[k]}")
        self.stdout.write(self.style.SUCCESS("Stations loaded."))
