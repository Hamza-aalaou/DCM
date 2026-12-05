"""Shared fixtures. The tiny raw dataset below is written to a temporary folder for
each test, so a test can break one file without affecting the others.

The communes, BFS numbers and premium regions are real (FOPH annex 2026).
The premium and tax NUMBERS are invented, round values chosen to make the expected
results easy to compute by hand. They are not real data.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# bfs_nr, name, canton, premium region in the 2026 FOPH annex (GE is single-region -> 0)
FIXTURE_COMMUNES = [
    (6621, "Genève", "GE", 0),
    (6608, "Carouge (GE)", "GE", 0),
    (5586, "Lausanne", "VD", 1),
    (5401, "Aigle", "VD", 2),
]
GRID_STEPS = [40_000, 60_000, 80_000, 100_000]

# Invented total tax per commune at each grid step (CHF/year), increasing with salary.
FIXTURE_TAX = {
    6621: [4_000, 8_000, 13_000, 19_000],
    6608: [3_900, 7_800, 12_700, 18_600],
    5586: [4_200, 8_400, 13_600, 19_800],
    5401: [3_800, 7_600, 12_400, 18_200],
}


def write_fixture_raw(raw: Path) -> Path:
    raw.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([(b, n, c) for b, n, c, _ in FIXTURE_COMMUNES],
                 columns=["bfs_nr", "name", "canton"]).to_csv(raw / "communes_romandie.csv",
                                                              index=False)

    # Same layout as the FOPH annex: explanatory text, then a header row, then data.
    # Only multi-region cantons (here VD) are listed, as in the real file.
    annex_rows = [["Anhang der EDI Verordnung über die Prämienregionen", None, None, None],
                  ["(Stand am 1. Januar 2026)", None, None, None],
                  [None, None, None, None],
                  ["Kanton\nCanton", "BFS-Nr.\nNo OFS", "Gemeinde\nCommune", "Region\nRégion"]]
    annex_rows += [[c, b, n, r] for b, n, c, r in FIXTURE_COMMUNES if c == "VD"]
    pd.DataFrame(annex_rows).to_excel(raw / "foph_premium_regions_2026.xlsx",
                                      header=False, index=False)

    # Raw FOPH codes on purpose, to test the normalisation.
    prem = []
    cells = [("GE", "PR-REG CH0", 500.0), ("VD", "PR-REG CH1", 450.0), ("VD", "PR-REG CH2", 400.0)]
    for canton, region, base in cells:
        for insurer, extra in [(8, 0.0), (32, 20.0), (1560, 60.0)]:
            prem.append([canton, region, "AKL-ERW", "OHN-UNF", "TAR-BASE",
                         "FRA-2500", insurer, base + extra])
    pd.DataFrame(prem, columns=["canton", "region", "age_class", "accident", "model",
                                "franchise", "insurer", "chf_month"]
                 ).to_csv(raw / "foph_premiums_2026_romandie.csv", index=False)

    tax = []
    for bfs, totals in FIXTURE_TAX.items():
        for gross, total in zip(GRID_STEPS, totals):
            federal = round(total * 0.2, 2)
            tax.append([bfs, gross, federal, round(total - federal, 2), float(total)])
    pd.DataFrame(tax, columns=["bfs_nr", "gross_chf", "tax_federal",
                               "tax_cantonal_communal", "tax_total"]
                 ).to_csv(raw / "fta_tax_grid_2026.csv", index=False)
    return raw


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    return write_fixture_raw(tmp_path / "raw")


@pytest.fixture
def built_db(raw_dir: Path, tmp_path: Path) -> Path:
    from src import build_db
    db = tmp_path / "income.db"
    build_db.build(raw_dir, db)
    return db
