# Fuel route planner API

Give it a start and a finish anywhere in the contiguous USA. It returns the driving route, where to buy fuel so the trip costs the least, the total fuel bill, and a map.

- Vehicle: 500-mile range, 10 miles per gallon (so a 50-gallon tank).
- Prices: the provided OPIS truck-stop price file (8,151 rows).
- Routing: **one** call to a free routing API per new trip, **zero** for a repeated trip (cached). The response proves it in `meta.routing_calls`.
- Planning time after the route arrives: about 30 ms for 1,000 miles, about 110 ms coast to coast.

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                 # local settings (debug on); add a free OpenRouteService key
python manage.py migrate
python manage.py load_stations                       # reads data/fuel-prices.csv, about 2 seconds
python manage.py runserver
```

- Map and form: http://localhost:8000/
- API docs (Swagger): http://localhost:8000/api/docs/
- Try it: `python manage.py plan "Chicago, IL" "Houston, TX"`
- Tests: `pytest` (44 tests, no network needed)
- Docker: `docker compose up --build`

## The API

`POST /api/v1/route/` (or `GET` with the same fields as query parameters)

```json
{ "start": "Chicago, IL", "finish": "Houston, TX" }
```

| Field | Default | Meaning |
|---|---|---|
| `start`, `finish` | required | `"City, ST"`, just `"houston"` (biggest town of that name), `"lat,lng"` or `{"lat": .., "lng": ..}`. Small typos are forgiven (`"chigago"`). |
| `strategy` | `balanced` | `cheapest`, `balanced` or `fewest_stops` (see below) |
| `stop_cost` | 15 | Dollar value of one stop's time, used by `balanced` |
| `start_fuel_gallons` | 0 | Fuel already in the tank |
| `corridor_miles` | 10 | How far off the road a station may be |
| `geometry` | `simplified` | `full`, `simplified` or `none` |

The response (shortened). These numbers come from an early run on a straight-line test route. The live run on real roads gives 1,088 miles and $340.29 with 2 stops (cheapest $324.81 with 6, naive $352.63); see the savings report below.

```json
{
  "route_miles": 1232.7,
  "total_fuel_cost": 378.87,
  "total_gallons": 123.72,
  "fuel_at_start": { "gallons": 30.2, "price_per_gallon": 3.599, "cost": 108.62 },
  "fuel_stops": [
    { "order": 1, "name": "QUIKTRIP #605", "city": "Saint Louis", "state": "MO",
      "location": { "lat": 38.627, "lng": -90.198 }, "mile_marker": 301.6, "off_route_miles": 0.2,
      "price_per_gallon": 2.899, "fuel_on_arrival_gallons": 0.0, "gallons": 50.0, "cost": 144.95 }
  ],
  "comparison": {
    "cheapest":       { "fuel_cost": 367.48, "stops": 6 },
    "balanced":       { "fuel_cost": 378.87, "stops": 3 },
    "fewest_stops":   { "fuel_cost": 404.97, "stops": 2 },
    "naive_baseline": { "fuel_cost": 399.75, "stops": 6 }
  },
  "savings_vs_naive": { "dollars": 20.88, "percent": 5.2 },
  "route": { "type": "FeatureCollection", "features": ["route line, start, stops, finish"] },
  "polyline": "encoded polyline for Google or Mapbox",
  "map_url": "http://localhost:8000/map/?start=Chicago%2C+IL&finish=Houston%2C+TX",
  "meta": { "routing_provider": "openrouteservice", "routing_calls": 1, "cache_hit": false,
            "stations_in_corridor": 152, "timing_ms": { "routing": 0.2, "planning": 31.0, "total": 32.8 } }
}
```

Errors are JSON with a code: `400 invalid_location`, `422 no_fuel_in_range` (a stretch of road longer than 500 miles has no station, with where it starts), `502 routing_unavailable`.

## How it works

```
"Chicago, IL" ─► 1. place lookup (local list of 21,000+ US towns, no API call)
                 2. ONE routing call (OpenRouteService truck profile, OSRM as backup) ─► cached 24 h
                 3. corridor search: stations within 10 miles of the road (KD-tree on the sphere)
                 4. optimizer: exact cheapest plan, three strategies, plus a naive baseline
                 5. JSON + GeoJSON + map page
```

1. **Places.** Towns come from a bundled GeoNames file, so turning "Houston, TX" into coordinates costs no API call. That keeps the routing API to exactly one call.
2. **Route.** One request to OpenRouteService with the `driving-hgv` (truck) profile. If it fails or no key is set, the public OSRM server is used. Routes are cached for a day, so a repeated trip makes no calls.
3. **Stations near the road.** The station file has no coordinates, only highway addresses such as `I-44, EXIT 283 & US-69`. At load time each station is placed at that exact exit (matched against OpenStreetMap exit points) or, failing that, at its town's centre. All stations sit in a KD-tree in memory. The route is split into half-mile points, and each station's nearest point gives its **mile marker** and how far it is **off the road**.
4. **Optimizer.** This is the classic "gas station problem" on a fixed path. The cheapest plan only ever arrives at a station either empty or having filled up at an earlier one, so the search is exact and small: a dynamic program over stations and those few fuel levels. Detours count as extra miles both ways. Each stop can carry a cost, which gives the three strategies:
   - `cheapest`: lowest fuel bill, however many stops.
   - `balanced` (default): each stop "costs" $15 of time, so it drops stops that save only pennies. In tests it usually costs a few dollars more than `cheapest` with half the stops.
   - `fewest_stops`: as few stops as possible, then the cheapest of those.
   - `naive_baseline`: what most people do (fill up, drive to the cheapest station in reach, fill up again), shown only to measure the savings.
5. **Proof.** `tests/test_optimizer.py` checks the optimizer against a brute-force search over every possible set of stops on 1,200 random trips, and checks every plan never runs dry and never overfills.

## Savings report

`python manage.py savings_report` plans 20 real US routes (coast to coast down to 150-mile hops), one routing call each, and writes `docs/savings_report.md` and a CSV: miles, fuel cost for each strategy against the naive "drive far, then fill up" plan, number of stops and planning time.

Latest run (Dec 15, 2026): 19 routes, 15,976 miles. The balanced plan cost $5,080.68 against $5,447.23 for the naive plan, **$366.55 saved (6.7%)**, up to 27.7% on San Diego to El Paso. San Francisco to Portland was refused with a clear 422, because the price file has no stations in northern California. Full table: [docs/savings_report.md](docs/savings_report.md).

## Decisions and assumptions

- The trip starts with an empty tank, and fuel bought before leaving is priced at the station nearest the start. It is not counted as a stop. Use `start_fuel_gallons` if the tank isn't empty.
- The trip should end empty. Nothing is bought that isn't used.
- Only the contiguous USA (the 620 Canadian rows in the file are skipped).
- Where a station ID appears more than once with different prices, the lowest is used (`load_stations --duplicates mean` to change).
- Prices are taken as they are in the file; no taxes or fees added.
- Security: debug is off and only `localhost` is allowed unless `.env` says otherwise. The secret key and the routing key come only from `.env` or the environment; `.env` is git-ignored and no key is in the repo.

## Better station locations (run once, on your own computer)

The repo works with town-centre locations. For exit-level accuracy, run:

```bash
python scripts/enrich_locations.py --exits --towns    # about 10 minutes, uses OpenStreetMap and the US Census
python manage.py load_stations
```

This writes `data/exit_points.csv` (motorway exits from OpenStreetMap) and `data/extra_places.csv` (small towns missing from the bundled list, from the 2025 Census Gazetteer). `load_stations` prints how many stations were placed at an exit and how many at a town.

## Project layout

```
config/            settings and URLs
stations/          Station model, CSV loader, exit matching, in-memory KD-tree
planner/
  routing.py       OpenRouteService and OSRM clients, cache, fallback
  corridor.py      stations near the route, mile markers
  optimizer.py     exact dynamic program, strategies, naive baseline
  service.py       glues it together and builds the response
  views.py         API, health check, map page
scripts/           data build scripts
tests/             44 tests, routing mocked
postman/           Postman collection
```

## Data sources

- Fuel prices: provided by Spotter for this assessment.
- Towns: GeoNames (CC BY 4.0), via `geonamescache`.
- Exits: OpenStreetMap contributors (ODbL), via Overpass.
- Small towns: US Census Bureau Gazetteer (public domain).
- Map tiles: OpenStreetMap. Routing: OpenRouteService (HeiGIT) and OSRM.
