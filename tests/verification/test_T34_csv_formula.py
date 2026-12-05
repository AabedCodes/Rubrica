"""Verify spreadsheet formulas are exported as quoted text."""

import csv
from io import StringIO

from backend.sinks.csv_export import render_csv
from tests.verification.framework import verification

CANARY = "CANARY-T34-3e40"


@verification(
    threat="T-34",
    control="C09",
    location="backend/sinks/csv_export.py:render_csv",
    canary=CANARY,
    expected="Every formula-prefixed field is single-quote escaped before CSV quoting.",
)
def test_t34_export_neutralizes_all_formula_prefixes(observed, evidence):
    fields = [prefix + CANARY for prefix in ("=", "+", "-", "@", "\t", "\r")]
    raw = render_csv(["name"], [[entry] for entry in fields])
    rows = list(csv.reader(StringIO(raw, newline="")))
    protected = sum(row[0].startswith("'") for row in rows[1:])
    evidence("protected_cells", protected)
    observed(f"Protected {protected} of {len(fields)} formula-prefixed fields.")
    assert rows == [["name"], *[["'" + entry] for entry in fields]]
    assert raw.startswith('"name"\r\n"\'=')
