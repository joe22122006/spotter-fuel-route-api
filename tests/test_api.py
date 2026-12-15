"""API tests. Routing is mocked, so they run offline and prove the one-call promise."""
from decimal import Decimal
from unittest import mock

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from planner import routing
from stations.index import reset_index
from stations.models import Station

# Straight-ish road from Chicago to Houston through St. Louis, Little Rock and Dallas.
ROAD = [(-87.63, 41.88), (-90.20, 38.63), (-92.29, 34.75), (-96.80, 32.78), (-95.37, 29.76)]
STATIONS = [  # (city, state, lat, lon, price)
    ("Chicago", "IL", 41.88, -87.64, "3.599"),
    ("Springfield", "IL", 39.80, -89.64, "3.399"),   # off this road: not in the corridor
    ("Saint Louis", "MO", 38.63, -90.21, "2.899"),
    ("Little Rock", "AR", 34.75, -92.30, "3.150"),
    ("Texarkana", "TX", 33.43, -94.05, "3.050"),
    ("Dallas", "TX", 32.78, -96.79, "2.999"),
    ("Corsicana", "TX", 32.10, -96.47, "3.299"),
]


@pytest.fixture(autouse=True)
def stations(db):
    for i, (city, state, lat, lon, price) in enumerate(STATIONS):
        Station.objects.create(opis_id=1000 + i, name=f"STOP {city.upper()}", address="I-00, EXIT 1",
                               city=city, state=state, rack_id=1, price=Decimal(price),
                               latitude=lat, longitude=lon, location_source="town")
    reset_index()
    cache.clear()
    yield
    reset_index()


@pytest.fixture
def road(settings):
    settings.ROUTING = {**settings.ROUTING, "PROVIDER": "osrm"}
    calls = []

    def fake(self, start, end):
        calls.append((start, end))
        return routing.Route(ROAD, 1080.0, 17.5, "osrm", "driving")

    with mock.patch.object(routing.OSRM, "route", fake):
        yield calls


def post(body):
    return APIClient().post("/api/v1/route/", body, format="json")


def test_route_plan_and_single_routing_call(road):
    r = post({"start": "Chicago, IL", "finish": "Houston, TX"})
    assert r.status_code == 200, r.content
    d = r.json()
    assert d["route_miles"] == pytest.approx(1080, abs=1)
    assert d["meta"]["routing_calls"] == 1 and len(road) == 1
    assert d["fuel_stops"], "expected at least one stop on a 1,080-mile trip"
    assert all(s["city"] != "Springfield" for s in d["fuel_stops"])
    assert d["total_fuel_cost"] == pytest.approx(d["comparison"]["balanced"]["fuel_cost"])
    assert d["comparison"]["cheapest"]["fuel_cost"] <= d["comparison"]["naive_baseline"]["fuel_cost"]
    assert d["route"]["type"] == "FeatureCollection"
    kinds = [f["properties"]["kind"] for f in d["route"]["features"]]
    assert kinds[0] == "route" and kinds.count("fuel_stop") == len(d["fuel_stops"])
    assert d["polyline"] and d["map_url"].startswith("http://testserver/map/?")


def test_repeat_request_uses_cache(road):
    post({"start": "Chicago, IL", "finish": "Houston, TX"})
    d = post({"start": "Chicago, IL", "finish": "Houston, TX"}).json()
    assert d["meta"]["routing_calls"] == 0 and d["meta"]["cache_hit"] is True
    assert len(road) == 1


def test_get_and_coordinates_work(road):
    r = APIClient().get("/api/v1/route/", {"start": "41.88,-87.63", "finish": "29.76,-95.37",
                                          "strategy": "cheapest"})
    assert r.status_code == 200
    r = post({"start": {"lat": 41.88, "lng": -87.63}, "finish": "Houston, TX"})
    assert r.status_code == 200


def test_cheapest_never_costs_more_than_balanced(road):
    c = post({"start": "Chicago, IL", "finish": "Houston, TX", "strategy": "cheapest"}).json()
    b = post({"start": "Chicago, IL", "finish": "Houston, TX", "strategy": "balanced"}).json()
    assert c["total_fuel_cost"] <= b["total_fuel_cost"] + 1e-6
    assert len(c["fuel_stops"]) >= len(b["fuel_stops"])


@pytest.mark.parametrize("body,code", [
    ({"start": "Atlantis, ZZ", "finish": "Houston, TX"}, "invalid_location"),
    ({"start": "Toronto, ON", "finish": "Houston, TX"}, "invalid_location"),
    ({"start": "51.5,-0.12", "finish": "Houston, TX"}, "invalid_location"),
])
def test_bad_locations(road, body, code):
    r = post(body)
    assert r.status_code == 400 and r.json()["error"]["code"] == code


def test_validation_errors(road):
    assert post({"start": "Chicago, IL"}).status_code == 400
    assert post({"start": "Chicago, IL", "finish": "Houston, TX", "strategy": "fastest"}).status_code == 400


def test_no_station_in_range_is_422(road):
    Station.objects.exclude(city="Chicago").delete()
    reset_index()
    r = post({"start": "Chicago, IL", "finish": "Houston, TX"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_fuel_in_range"


def test_routing_failure_is_502(settings):
    settings.ROUTING = {**settings.ROUTING, "PROVIDER": "osrm"}
    with mock.patch.object(routing.OSRM, "route", side_effect=routing.RoutingError("down")):
        r = post({"start": "Chicago, IL", "finish": "Houston, TX"})
    assert r.status_code == 502


def test_ors_falls_back_to_osrm(settings):
    settings.ROUTING = {**settings.ROUTING, "PROVIDER": "auto", "ORS_API_KEY": "k", "FALLBACK_TO_OSRM": True}
    with mock.patch.object(routing.OpenRouteService, "route", side_effect=routing.RoutingError("quota")), \
         mock.patch.object(routing.OSRM, "route", return_value=routing.Route(ROAD, 1080.0, 17.5, "osrm", "driving")):
        d = post({"start": "Chicago, IL", "finish": "Houston, TX"}).json()
    assert d["meta"]["routing_provider"] == "osrm" and d["meta"]["routing_calls"] == 2


def test_map_page_and_docs(road):
    c = APIClient()
    assert c.get("/").status_code == 200
    r = c.get("/map/", {"start": "Chicago, IL", "finish": "Houston, TX"})
    assert r.status_code == 200 and b"route-data" in r.content and b"STOP" in r.content
    assert c.get("/api/schema/").status_code == 200
    assert c.get("/api/docs/").status_code == 200
    assert c.get("/api/v1/health/").json()["status"] == "ok"
