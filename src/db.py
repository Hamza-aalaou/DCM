"""Read income.db through the named queries in sql/queries.sql, and combine the data
with the pure functions of income.py. The app imports from here; it never writes SQL.
"""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache
from pathlib import Path

import pandas as pd

try:  # works both as `src.db` (tests) and as a script next to income.py (app)
    from . import income
except ImportError:  # pragma: no cover
    import income  # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "processed" / "income.db"
QUERIES_PATH = ROOT / "sql" / "queries.sql"


@lru_cache(maxsize=1)
def _queries(path: Path = QUERIES_PATH) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^--\s*name:\s*(\w+)\s*$", text, flags=re.MULTILINE)
    return {name: sql.strip() for name, sql in zip(parts[1::2], parts[2::2])}


def query(con: sqlite3.Connection, name: str, **params) -> pd.DataFrame:
    """Run one named query from sql/queries.sql."""
    try:
        sql = _queries()[name]
    except KeyError:
        raise KeyError(f"no query named {name!r} in {QUERIES_PATH.name}") from None
    return pd.read_sql_query(sql, con, params=params)


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Build it first: python src/build_db.py")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)  # the app only reads


def rank_communes(con: sqlite3.Connection, gross_annual: float, rent_monthly: float,
                  age_class: str = "AKL-ERW", franchise: int = 2500,
                  stat: str = "median", accident: str = "OHN-UNF",
                  model: str = "TAR-BASE") -> pd.DataFrame:
    """One row per commune with the monthly budget, best disposable income first.

    Defaults: adult, standard model, no accident cover (employees working 8+ hours
    a week are covered by their employer).
    """
    if stat not in ("min", "median"):
        raise ValueError(f"stat must be 'min' or 'median', got {stat!r}")
    communes = query(con, "communes")
    prem = query(con, "premium_per_commune", age_class=age_class, accident=accident,
                 model=model, franchise=int(franchise))
    grid = query(con, "tax_grid_all")
    if grid.empty:
        raise RuntimeError("income.db has no tax data (built with --skip-tax)")

    prem_col = "chf_min" if stat == "min" else "chf_median"
    prem_by_commune = prem.set_index("bfs_nr")[prem_col]
    rows = []
    for bfs, g in grid.groupby("bfs_nr"):
        if bfs not in prem_by_commune.index:
            continue  # no offer for this tariff cell; reported below
        tax = income.income_tax(gross_annual, g["gross_chf"].tolist(), g["tax_total"].tolist())
        b = income.disposable_income(gross_annual, tax, float(prem_by_commune[bfs]), rent_monthly)
        rows.append({"bfs_nr": bfs, "social": b.social, "tax": b.tax, "premium": b.premium,
                     "rent": b.rent, "net_salary": b.net_salary, "disposable": b.disposable,
                     "rent_exceeds_net": b.rent_exceeds_net})
    out = communes.merge(pd.DataFrame(rows), on="bfs_nr", how="inner")
    out = out.sort_values("disposable", ascending=False).reset_index(drop=True)
    out.insert(0, "rank", out.index + 1)
    return out
