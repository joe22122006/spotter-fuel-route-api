"""Plan a trip from the command line: python manage.py plan "Chicago, IL" "Houston, TX" """
import json

from django.core.management.base import BaseCommand, CommandError

from planner.optimizer import STRATEGIES, InfeasibleRoute
from planner.service import LocationError, RoutingError, TripRequest, plan_trip


class Command(BaseCommand):
    help = "Plan fuel stops between two US places and print a summary (or --json)."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")
        parser.add_argument("--strategy", default="balanced", choices=list(STRATEGIES))
        parser.add_argument("--json", action="store_true")

    def handle(self, start, finish, strategy, json=False, **_):
        try:
            d = plan_trip(TripRequest(start, finish, strategy=strategy, geometry="none" if not json else "simplified"))
        except (LocationError, InfeasibleRoute, RoutingError) as e:
            raise CommandError(str(e)) from e
        if json:
            self.stdout.write(__import__("json").dumps(d, indent=2))
            return
        w = self.stdout.write
        w(f"{d['start']['resolved']} -> {d['finish']['resolved']}: {d['route_miles']} mi, "
          f"${d['total_fuel_cost']} ({strategy}), {len(d['fuel_stops'])} stops")
        for s in d["fuel_stops"]:
            w(f"  {s['order']}. mile {s['mile_marker']:>7}  {s['name']} ({s['city']}, {s['state']})  "
              f"{s['gallons']} gal @ ${s['price_per_gallon']}")
        for name, c in d["comparison"].items():
            w(f"  {name:<15} ${c['fuel_cost']:>8}  {c['stops']} stops")
        m = d["meta"]
        w(f"  routing calls: {m['routing_calls']} ({m['routing_provider']}), total {m['timing_ms']['total']} ms")
