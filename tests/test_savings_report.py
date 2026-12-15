"""The savings report command runs offline with mocked routing and writes a table."""
from django.core.management import call_command

from tests.test_api import road, stations  # noqa: F401  (fixtures)


def test_savings_report_writes_table(road, tmp_path):
    out = tmp_path / "report.md"
    call_command("savings_report", out=str(out), pause=0, limit=2)
    text = out.read_text()
    assert "| Route |" in text and "New York, NY -> Los Angeles, CA" in text
    assert out.with_suffix(".csv").exists()
