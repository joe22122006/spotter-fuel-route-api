"""Run a set of real US routes and write a savings report.

    python manage.py savings_report                 # writes docs/savings_report.md and .csv
    python manage.py savings_report --pause 2       # wait 2 s between routes (kind to free APIs)

Each route makes one routing call (cached afterwards), so 20 routes stay well inside free limits.
"""
import csv
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.optimizer import InfeasibleRoute
from planner.service import LocationError, RoutingError, TripRequest, plan_trip

ROUTES = [
    ("New York, NY", "Los Angeles, CA"), ("Chicago, IL", "Houston, TX"), ("Seattle, WA", "Miami, FL"),
    ("Boston, MA", "Washington, DC"), ("Denver, CO", "Las Vegas, NV"), ("Atlanta, GA", "Dallas, TX"),
    ("San Francisco, CA", "Portland, OR"), ("Phoenix, AZ", "Salt Lake City, UT"), ("Minneapolis, MN", "St. Louis, MO"),
    ("Nashville, TN", "Charlotte, NC"), ("Kansas City, MO", "Albuquerque, NM"), ("Detroit, MI", "Philadelphia, PA"),
    ("San Diego, CA", "El Paso, TX"), ("Oklahoma City, OK", "Memphis, TN"), ("Jacksonville, FL", "New Orleans, LA"),
    ("Boise, ID", "Billings, MT"), ("Omaha, NE", "Indianapolis, IN"), ("Sacramento, CA", "Reno, NV"),
    ("Pittsburgh, PA", "Columbus, OH"), ("San Antonio, TX", "Tulsa, OK"),
]
STRATEGIES = ["cheapest", "balanced", "fewest_stops"]


class Command(BaseCommand):
    help = "Plan ~20 real US routes and write docs/savings_report.md (and .csv)."

    def add_arguments(self, parser):
        parser.add_argument("--out", default=str(Path(settings.BASE_DIR) / "docs" / "savings_report.md"))
        parser.add_argument("--pause", type=float, default=1.0, help="seconds between routes")
        parser.add_argument("--limit", type=int, default=len(ROUTES))

    def handle(self, out, pause, limit, **_):
        rows, failed = [], []
        for i, (a, b) in enumerate(ROUTES[:limit]):
            if i and pause:
                time.sleep(pause)
            try:
                d = plan_trip(TripRequest(a, b, strategy="balanced", geometry="none"))
            except (LocationError, InfeasibleRoute, RoutingError) as e:
                failed.append(f"{a} -> {b}: {e}")
                self.stderr.write(f"skip {a} -> {b}: {e}")
                continue
            c, naive = d["comparison"], d["comparison"]["naive_baseline"]["fuel_cost"]
            row = {"route": f"{a} -> {b}", "miles": d["route_miles"], "naive": naive}
            for s in STRATEGIES:
                row[f"{s}_cost"] = c[s]["fuel_cost"]
                row[f"{s}_stops"] = c[s]["stops"]
                row[f"{s}_saved_pct"] = round(100 * (naive - c[s]["fuel_cost"]) / naive, 1) if naive else 0.0
            row["planning_ms"] = d["meta"]["timing_ms"]["planning"]
            row["provider"] = d["meta"]["routing_provider"]
            rows.append(row)
            self.stdout.write(f"{row['route']}: {row['miles']} mi, balanced ${row['balanced_cost']} "
                              f"vs naive ${naive} ({row['balanced_saved_pct']}% saved)")
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        if rows:
            with out.with_suffix(".csv").open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
        out.write_text(render(rows, failed))
        self.stdout.write(self.style.SUCCESS(f"Wrote {out} ({len(rows)} routes)"))


def render(rows, failed):
    lines = ["# Savings report", "",
             "Each route is planned once (one routing call). Costs are for a 500-mile-range, 10 mpg truck "
             "using the provided fuel prices. The naive plan drives as far as it safely can and fills up at the "
             "cheapest station near that point.", ""]
    if rows:
        tot = {k: sum(r[k] for r in rows) for k in ("naive", "cheapest_cost", "balanced_cost", "fewest_stops_cost", "miles")}
        avg_ms = sum(r["planning_ms"] for r in rows) / len(rows)
        lines += [f"**{len(rows)} routes, {tot['miles']:,.0f} miles.** Total fuel: naive ${tot['naive']:,.2f}, "
                  f"cheapest ${tot['cheapest_cost']:,.2f} "
                  f"({100 * (tot['naive'] - tot['cheapest_cost']) / tot['naive']:.1f}% less), "
                  f"balanced ${tot['balanced_cost']:,.2f} "
                  f"({100 * (tot['naive'] - tot['balanced_cost']) / tot['naive']:.1f}% less). "
                  f"Average planning time {avg_ms:.0f} ms.", "",
                  "| Route | Miles | Naive | Cheapest (stops) | Balanced (stops) | Fewest stops (stops) | Balanced saves | Plan ms |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for r in rows:
            lines.append(f"| {r['route']} | {r['miles']:,.0f} | ${r['naive']:,.2f} | "
                         f"${r['cheapest_cost']:,.2f} ({r['cheapest_stops']}) | ${r['balanced_cost']:,.2f} ({r['balanced_stops']}) | "
                         f"${r['fewest_stops_cost']:,.2f} ({r['fewest_stops_stops']}) | {r['balanced_saved_pct']}% | {r['planning_ms']:.0f} |")
    if failed:
        lines += ["", "Skipped:", *[f"- {f}" for f in failed]]
    return "\n".join(lines) + "\n"
