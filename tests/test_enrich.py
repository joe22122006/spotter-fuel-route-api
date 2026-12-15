import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "enrich", Path(__file__).resolve().parent.parent / "scripts" / "enrich_locations.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)


def test_parse_overpass_keeps_refs():
    payload = {"elements": [
        {"type": "node", "lat": 37.1, "lon": -94.5, "tags": {"ref": "283", "name": "US 69"}},
        {"type": "node", "lat": 37.2, "lon": -94.6, "tags": {"name": "no ref"}},
    ]}
    rows = enrich.parse_overpass(payload)
    assert len(rows) == 1 and rows[0][0] == "283"


def test_clean_gazetteer_name():
    assert enrich.clean_gazetteer_name("Big Cabin town") == "Big Cabin"
    assert enrich.clean_gazetteer_name("Fort Mill CDP") == "Fort Mill"


def test_parse_gazetteer():
    text = "USPS\tGEOID\tANSICODE\tNAME\tLSAD\tFUNCSTAT\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG\n" \
           "OK\t4006100\t02412265\tBig Cabin town\t43\tA\t1\t0\t0\t0\t36.538\t-95.221\n"
    rows = enrich.parse_gazetteer(text)
    assert rows[0][:2] == ("Big Cabin", "OK") or rows[0][0].startswith("Big Cabin")
