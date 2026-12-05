"""Validation against the official FTA calculator, on salaries that are NOT grid steps.

tests/fixtures/fta_validation_profiles.csv holds 20 profiles. A teammate types each
one into the FTA calculator website by hand (single, no children, no church tax,
tax year 2026), writes the official total tax in `official_tax_total`, and saves a
screenshot under tests/fixtures/screenshots/ named in the `screenshot` column.

What this checks: the linear interpolation between grid steps. It does not check
the calculator itself (same source). The independent checks are the hand-computed
federal tax and the worked profiles in test_income.py.

Profiles without an official value yet are skipped, so the test suite stays green
while the table is being filled in.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

import pytest

from src.income import income_tax

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "income.db"
PROFILES = ROOT / "tests" / "fixtures" / "fta_validation_profiles.csv"

# Agreed tolerance: CHF 100 or 1 % of the official figure, whichever is larger.
ABS_TOL_CHF = 100.0
REL_TOL = 0.01


def load_profiles() -> list[dict]:
    with open(PROFILES, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


PROFILE_ROWS = load_profiles()


def test_profile_file_is_well_formed():
    assert len(PROFILE_ROWS) == 20
    ids = [r["profile_id"] for r in PROFILE_ROWS]
    assert len(set(ids)) == len(ids)
    for r in PROFILE_ROWS:
        assert int(r["gross_chf"]) % 5_000 != 0, f"{r['profile_id']} is on a grid step"


@pytest.mark.skipif(not DB.exists(), reason="income.db not built")
@pytest.mark.parametrize("row", PROFILE_ROWS, ids=[r["profile_id"] for r in PROFILE_ROWS])
def test_app_tax_matches_official_calculator(row):
    if not row["official_tax_total"].strip():
        pytest.skip("official value not entered yet")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    grid = con.execute("SELECT gross_chf, tax_total FROM tax_grid WHERE bfs_nr = ? "
                       "ORDER BY gross_chf", (int(row["bfs_nr"]),)).fetchall()
    con.close()
    if not grid:
        pytest.skip("no tax grid in income.db (built with --skip-tax?)")
    official = float(row["official_tax_total"])
    app = income_tax(float(row["gross_chf"]), [g for g, _ in grid], [t for _, t in grid])
    tol = max(ABS_TOL_CHF, REL_TOL * official)
    assert abs(app - official) <= tol, (
        f"{row['commune']} at CHF {row['gross_chf']}: app {app:,.0f} vs official "
        f"{official:,.0f} (difference {app - official:+,.0f}, tolerance {tol:,.0f})")
