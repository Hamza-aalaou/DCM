"""Checks on the real database in data/processed/income.db.

build_db.py already refuses to build bad data; these tests re-check the result
from the outside, so a hand-edited or stale database is caught too.
Skipped when the database has not been built yet.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

DB = Path(__file__).resolve().parents[1] / "data" / "processed" / "income.db"

pytestmark = pytest.mark.skipif(not DB.exists(),
                                reason="income.db not built (run python src/build_db.py)")


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


def has_tax(con) -> bool:
    return con.execute("SELECT COUNT(*) FROM tax_grid").fetchone()[0] > 0


def test_communes_not_empty(con):
    assert con.execute("SELECT COUNT(*) FROM communes").fetchone()[0] > 0


def test_no_duplicate_or_missing_bfs(con):
    n, distinct, nulls = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT bfs_nr), SUM(bfs_nr IS NULL) FROM communes").fetchone()
    assert n == distinct and not nulls


def test_every_commune_has_premiums(con):
    orphans = con.execute("""
        SELECT c.bfs_nr, c.name FROM communes c
        WHERE NOT EXISTS (SELECT 1 FROM premiums p
                          WHERE p.canton = c.canton AND p.region = c.premium_region)
    """).fetchall()
    assert orphans == []


def test_default_tariff_cell_exists_everywhere(con):
    # The app's default: adult, no accident cover, standard model, franchise 2,500.
    missing = con.execute("""
        SELECT c.bfs_nr FROM communes c
        WHERE NOT EXISTS (SELECT 1 FROM premium_summary s
                          WHERE s.canton = c.canton AND s.region = c.premium_region
                            AND s.age_class = 'AKL-ERW' AND s.accident = 'OHN-UNF'
                            AND s.model = 'TAR-BASE' AND s.franchise = 2500)
    """).fetchall()
    assert missing == []


def test_premiums_plausible(con):
    lo, hi = con.execute("SELECT MIN(chf_month), MAX(chf_month) FROM premiums "
                         "WHERE age_class = 'AKL-ERW'").fetchone()
    assert 100 < lo and hi < 2_000  # CHF per month for an adult


def test_every_commune_has_full_tax_grid(con):
    if not has_tax(con):
        pytest.skip("built with --skip-tax")
    n_steps = con.execute("SELECT COUNT(DISTINCT gross_chf) FROM tax_grid").fetchone()[0]
    short = con.execute("""
        SELECT c.bfs_nr, COUNT(t.gross_chf) AS n FROM communes c
        LEFT JOIN tax_grid t ON t.bfs_nr = c.bfs_nr
        GROUP BY c.bfs_nr HAVING n != ?
    """, (n_steps,)).fetchall()
    assert short == []


def test_tax_never_falls_with_salary(con):
    if not has_tax(con):
        pytest.skip("built with --skip-tax")
    drops = con.execute("""
        SELECT bfs_nr, gross_chf FROM (
            SELECT bfs_nr, gross_chf, tax_total,
                   LAG(tax_total) OVER (PARTITION BY bfs_nr ORDER BY gross_chf) AS prev
            FROM tax_grid)
        WHERE tax_total < prev
    """).fetchall()
    assert drops == []


# ---------------------------------------------------------------------------
# Our own formulas against the FTA's answers (independent hand-made code vs
# the official calculator). Uses the raw snapshot, which keeps more columns.
# ---------------------------------------------------------------------------

GRID_CSV = Path(__file__).resolve().parents[1] / "data" / "raw" / "fta_tax_grid_2026.csv"


def _grid_by_salary():
    import csv
    with open(GRID_CSV, encoding="utf-8") as f:
        rows = {}
        for r in csv.DictReader(f):
            rows.setdefault(int(r["gross_chf"]), r)  # federal and social parts are the same in every commune
    return rows


@pytest.mark.skipif(not GRID_CSV.exists(), reason="tax grid not fetched")
def test_federal_tariff_matches_fta_calculator():
    from src.income import federal_income_tax
    for gross, r in _grid_by_salary().items():
        ours = federal_income_tax(float(r["taxable_income_federal"]))
        assert abs(ours - float(r["tax_federal"])) <= 1, f"gross {gross}: ours {ours}, FTA {r['tax_federal']}"


@pytest.mark.skipif(not GRID_CSV.exists(), reason="tax grid not fetched")
def test_social_contributions_match_fta_calculator():
    from src.income import social_contributions
    for gross, r in _grid_by_salary().items():
        fta = sum(float(r[c]) for c in ["ahv_ai_apg", "ac", "nbu", "lpp"])
        ours = social_contributions(gross).total
        assert abs(ours - fta) <= 3, f"gross {gross}: ours {ours:.2f}, FTA {fta}"


def test_raw_files_match_manifest():
    """Nobody edited a raw snapshot by hand: each file's hash is the one recorded in the manifest."""
    import hashlib
    import json
    raw = Path(__file__).resolve().parents[1] / "data" / "raw"
    manifest = json.loads((raw / "manifest.json").read_text(encoding="utf-8"))
    for name, meta in manifest["files"].items():
        if "sha256" not in meta:
            continue
        digest = hashlib.sha256((raw / name).read_bytes()).hexdigest()
        assert digest == meta["sha256"], f"{name} changed since the manifest was written"
