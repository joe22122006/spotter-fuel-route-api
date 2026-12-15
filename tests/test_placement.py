import csv

import pytest

from planner.places import parse_state, resolve_text
from stations.placement import ExitIndex, locate, parse_exit, parse_highway


@pytest.mark.parametrize("address,expected", [
    ("I-44, EXIT 283 & US-69", "283"),
    ("I-80 Exit 4A", "4A"),
    ("I-10, EXIT #571", "571"),
    ("123 Main St", None),
])
def test_parse_exit(address, expected):
    assert parse_exit(address) == expected


def test_parse_highway():
    assert parse_highway("I-44, EXIT 283 & US-69") == "I-44"
    assert parse_highway("US 287 & SR-114") == "US-287"


def test_parse_state():
    assert parse_state("TX") == "TX"
    assert parse_state("Texas") == "TX"
    assert parse_state("TX 75201") == "TX"
    assert parse_state("ZZ") is None


def test_resolve_text_city_and_coords():
    p = resolve_text("Chicago, IL")
    assert p is not None and abs(p.lat - 41.88) < 0.2
    assert resolve_text("St. Louis, Missouri").state == "MO"
    q = resolve_text("41.88, -87.63")
    assert q.lat == pytest.approx(41.88) and q.label == "41.88, -87.63"
    assert resolve_text("Atlantis, ZZ") is None


def test_exit_matching_prefers_nearest_matching_exit(tmp_path):
    f = tmp_path / "exits.csv"
    with f.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ref", "lat", "lon", "name"])
        w.writerow(["283", 36.95, -94.30, "near"])     # near Joplin, MO
        w.writerow(["283", 40.00, -80.00, "far"])      # same number, other state
        w.writerow(["12", 36.90, -94.35, "other"])
    exits = ExitIndex.from_csv(f)
    loc = locate("I-44, EXIT 283 & US-69", "Joplin", "MO", exits)
    assert loc.source == "exit" and loc.lat == pytest.approx(36.95)
    town = locate("I-44, EXIT 999", "Joplin", "MO", exits)
    assert town.source == "town"


@pytest.mark.parametrize("text,label", [
    ("chigago", "Chicago, IL"),
    ("houston", "Houston, TX"),
    ("dallas tx", "Dallas, TX"),
    ("San Fransisco, CA", "San Francisco, CA"),
])
def test_resolve_text_is_forgiving(text, label):
    assert resolve_text(text).label == label


def test_resolve_text_rejects_non_us_state():
    assert resolve_text("Toronto, ON") is None
