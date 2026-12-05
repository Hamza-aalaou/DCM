"""Build data/processed/income.db from the committed snapshots in data/raw/.

Usage (from the repository root):

    python src/build_db.py               # full build, fails if the tax grid is missing
    python src/build_db.py --skip-tax    # v0 build: communes + premiums only

The script never downloads anything. It reads four files, checks them, and writes
one SQLite database. Every check that fails is collected, and the build stops with
the full list, so one run shows every problem at once.

Input contract (column names the other scripts must produce):

    data/raw/communes_romandie.csv            bfs_nr, name, canton
    data/raw/foph_premium_regions_2026.xlsx   FOPH annex, unchanged (columns Kanton, BFS-Nr., Gemeinde, Region)
    data/raw/foph_premiums_2026_romandie.csv  canton, region, age_class, accident, model,
                                              franchise, insurer, chf_month
    data/raw/fta_tax_grid_2026.csv            bfs_nr, gross_chf, tax_federal,
                                              tax_cantonal_communal, tax_total
    data/raw/commune_mergers.csv (optional)   new_bfs_nr, new_name, old_bfs_nr, old_name, source

``region`` may be written as ``PR-REG CH1`` or ``1``; ``franchise`` as ``FRA-2500``
or ``2500``. Both forms are normalised here.
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "processed" / "income.db"
SCHEMA_PATH = ROOT / "sql" / "schema.sql"

COMMUNES_FILE = "communes_romandie.csv"
REGIONS_FILE = "foph_premium_regions_2026.xlsx"
PREMIUMS_FILE = "foph_premiums_2026_romandie.csv"
TAX_FILE = "fta_tax_grid_2026.csv"
MERGERS_FILE = "commune_mergers.csv"  # optional: mergers the FOPH annex does not know yet

COMMUNE_COLS = ["bfs_nr", "name", "canton"]
PREMIUM_COLS = ["canton", "region", "age_class", "accident", "model",
                "franchise", "insurer", "chf_month"]
TAX_COLS = ["bfs_nr", "gross_chf", "tax_federal", "tax_cantonal_communal", "tax_total"]

# The FTA calculator reports federal and cantonal/communal tax separately; their
# sum must match tax_total to the franc (allows for rounding in the source).
TAX_SUM_TOLERANCE_CHF = 1.0


class DataCheckError(Exception):
    """Raised when the raw data fails one or more checks. The message lists all of them."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        lines = "\n".join(f"  - {p}" for p in problems)
        super().__init__(f"{len(problems)} data check(s) failed:\n{lines}")


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def read_communes(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"canton": str, "name": str})
    return df


def read_region_annex(path: Path) -> pd.DataFrame:
    """Read the FOPH premium-region annex. The header row is found by content,
    not by position, because the explanatory text above it can change length."""
    raw = pd.read_excel(path, sheet_name=0, header=None)
    header_rows = raw.index[raw.apply(
        lambda r: r.astype(str).str.contains("BFS", case=False).any(), axis=1)]
    if len(header_rows) == 0:
        raise DataCheckError([f"{path.name}: no header row containing 'BFS' found"])
    h = header_rows[0]
    df = raw.iloc[h + 1:, :4].copy()
    df.columns = ["canton", "bfs_nr", "name", "region"]
    df = df.dropna(how="all")
    df["bfs_nr"] = pd.to_numeric(df["bfs_nr"], errors="coerce")
    df["region"] = pd.to_numeric(df["region"], errors="coerce")
    df["canton"] = df["canton"].astype(str).str.strip()
    return df


def read_premiums(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def read_tax_grid(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


# ---------------------------------------------------------------------------
# Pure transformations and checks (no file access: easy to test)
# ---------------------------------------------------------------------------

def missing_columns(df: pd.DataFrame, required: list[str], label: str) -> list[str]:
    missing = [c for c in required if c not in df.columns]
    return [f"{label}: missing column(s) {missing}"] if missing else []


def normalise_premiums(df: pd.DataFrame) -> pd.DataFrame:
    """Turn FOPH codes into plain values: 'PR-REG CH2' -> 2, 'FRA-2500' -> 2500."""
    out = df[PREMIUM_COLS].copy()
    out["region"] = pd.to_numeric(
        out["region"].astype(str).str.extract(r"(\d+)\s*$")[0], errors="coerce")
    out["franchise"] = pd.to_numeric(
        out["franchise"].astype(str).str.extract(r"(\d+)\s*$")[0], errors="coerce")
    out["insurer"] = pd.to_numeric(out["insurer"], errors="coerce")
    out["chf_month"] = pd.to_numeric(out["chf_month"], errors="coerce")
    for col in ["canton", "age_class", "accident", "model"]:
        out[col] = out[col].astype(str).str.strip()
    return out


def apply_mergers(annex: pd.DataFrame, mergers: pd.DataFrame | None) -> tuple[pd.DataFrame, list[str]]:
    """Add merged communes the FOPH annex does not know yet.

    A row (new_bfs_nr, old_bfs_nr) says the old commune is now part of the new one.
    The new commune gets the region of its old communes, which must all agree.
    """
    if mergers is None or mergers.empty:
        return annex, []
    problems: list[str] = []
    added = []
    for new_bfs, group in mergers.groupby("new_bfs_nr"):
        if new_bfs in set(annex["bfs_nr"]):
            continue  # the annex already has it
        old = annex[annex["bfs_nr"].isin(group["old_bfs_nr"])]
        if len(old) != len(group):
            missing = sorted(set(group["old_bfs_nr"]) - set(old["bfs_nr"]))
            problems.append(f"merger into {new_bfs}: old commune(s) {missing} not in the FOPH annex")
            continue
        if old["region"].nunique() != 1 or old["canton"].nunique() != 1:
            problems.append(f"merger into {new_bfs}: old communes are in different premium "
                            f"regions {sorted(old['region'].unique())}; decide by hand")
            continue
        added.append({"canton": old["canton"].iloc[0], "bfs_nr": new_bfs,
                      "name": group["new_name"].iloc[0], "region": old["region"].iloc[0]})
    return pd.concat([annex, pd.DataFrame(added)], ignore_index=True), problems


def assign_premium_regions(communes: pd.DataFrame, annex: pd.DataFrame,
                           premiums: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Give every commune its premium region.

    The FOPH annex lists only communes of cantons with several premium regions.
    Cantons with one region (GE, NE, JU, ...) appear in the premium file only with
    region 0, so their communes get region 0. Which cantons are single-region is
    read from the premium data, not hard-coded.
    """
    problems: list[str] = []
    regions_by_canton = premiums.groupby("canton")["region"].agg(lambda s: set(s.dropna()))
    single_region = {c for c, r in regions_by_canton.items() if r == {0}}

    merged = communes.merge(annex[["bfs_nr", "region", "canton"]],
                            on="bfs_nr", how="left", suffixes=("", "_annex"))

    wrong_canton = merged[merged["canton_annex"].notna()
                          & (merged["canton_annex"] != merged["canton"])]
    for _, r in wrong_canton.iterrows():
        problems.append(f"commune {r.bfs_nr} ({r['name']}): canton {r.canton} in commune list "
                        f"but {r.canton_annex} in the FOPH annex")

    in_single = merged["canton"].isin(single_region)
    merged.loc[in_single & merged["region"].isna(), "region"] = 0

    no_region = merged[merged["region"].isna()]
    for _, r in no_region.iterrows():
        problems.append(f"commune {r.bfs_nr} ({r['name']}, {r.canton}): no premium region "
                        "(not in the FOPH annex; check for a merger or a typo in the BFS number)")

    unknown_canton = sorted(set(communes["canton"]) - set(regions_by_canton.index))
    if unknown_canton:
        problems.append(f"cantons {unknown_canton} have communes but no premiums")

    out = merged[["bfs_nr", "name", "canton", "region"]].rename(
        columns={"region": "premium_region"})
    return out, problems


def check_communes(communes: pd.DataFrame) -> list[str]:
    problems = missing_columns(communes, COMMUNE_COLS, COMMUNES_FILE)
    if problems:
        return problems
    dup = communes.loc[communes["bfs_nr"].duplicated(keep=False), "bfs_nr"].unique()
    if len(dup):
        problems.append(f"{COMMUNES_FILE}: duplicated BFS number(s) {sorted(dup.tolist())}")
    nan_rows = communes[COMMUNE_COLS].isna().any(axis=1).sum()
    if nan_rows:
        problems.append(f"{COMMUNES_FILE}: {nan_rows} row(s) with an empty value")
    return problems


def check_premiums(premiums: pd.DataFrame, communes: pd.DataFrame) -> list[str]:
    """premiums is the normalised table; communes already carry premium_region."""
    problems: list[str] = []
    nan_rows = premiums.isna().any(axis=1).sum()
    if nan_rows:
        problems.append(f"{PREMIUMS_FILE}: {nan_rows} row(s) with an empty or unreadable value")
    bad = (premiums["chf_month"] <= 0).sum()
    if bad:
        problems.append(f"{PREMIUMS_FILE}: {bad} premium(s) <= 0 CHF")
    have = set(map(tuple, premiums[["canton", "region"]].dropna().drop_duplicates().values))
    need = set(map(tuple, communes[["canton", "premium_region"]].dropna().drop_duplicates().values))
    for canton, region in sorted(need - have):
        problems.append(f"no premiums for canton {canton}, region {int(region)}")
    return problems


def check_tax_grid(tax: pd.DataFrame, communes: pd.DataFrame) -> list[str]:
    problems = missing_columns(tax, TAX_COLS, TAX_FILE)
    if problems:
        return problems
    nan_rows = tax[TAX_COLS].isna().any(axis=1).sum()
    if nan_rows:
        problems.append(f"{TAX_FILE}: {nan_rows} row(s) with an empty value")
    neg = (tax[["tax_federal", "tax_cantonal_communal", "tax_total"]] < 0).any(axis=1).sum()
    if neg:
        problems.append(f"{TAX_FILE}: {neg} row(s) with a negative tax")
    dup = tax.duplicated(["bfs_nr", "gross_chf"]).sum()
    if dup:
        problems.append(f"{TAX_FILE}: {dup} duplicated (bfs_nr, gross_chf) row(s)")

    gap = (tax["tax_federal"] + tax["tax_cantonal_communal"] - tax["tax_total"]).abs()
    off = tax[gap > TAX_SUM_TOLERANCE_CHF]
    if len(off):
        problems.append(f"{TAX_FILE}: {len(off)} row(s) where federal + cantonal/communal "
                        f"!= total (first: bfs {off.iloc[0].bfs_nr}, gross {off.iloc[0].gross_chf})")

    known = set(communes["bfs_nr"])
    unknown = sorted(set(tax["bfs_nr"]) - known)
    if unknown:
        problems.append(f"{TAX_FILE}: BFS number(s) not in the commune list {unknown[:10]}"
                        + (" ..." if len(unknown) > 10 else ""))

    missing = sorted(known - set(tax["bfs_nr"]))
    if missing:
        problems.append(f"{TAX_FILE}: {len(missing)} commune(s) have no tax rows, "
                        f"e.g. {missing[:10]}")

    # Every commune must be priced at the same salary steps.
    steps = tax.groupby("bfs_nr")["gross_chf"].apply(lambda s: tuple(sorted(s)))
    if steps.nunique() > 1:
        ref = steps.mode().iloc[0]
        odd = steps[steps != ref].index.tolist()
        problems.append(f"{TAX_FILE}: {len(odd)} commune(s) have a different salary grid "
                        f"than the others, e.g. {odd[:10]}")

    # A higher salary must never give a lower tax.
    ordered = tax.sort_values(["bfs_nr", "gross_chf"])
    drops = ordered.groupby("bfs_nr")["tax_total"].diff() < 0
    if drops.any():
        bad = ordered.loc[drops, "bfs_nr"].unique().tolist()
        problems.append(f"{TAX_FILE}: tax falls when salary rises in commune(s) {bad[:10]}")
    return problems


def premium_summary(premiums: pd.DataFrame) -> pd.DataFrame:
    keys = ["canton", "region", "age_class", "accident", "model", "franchise"]
    return (premiums.groupby(keys)["chf_month"]
            .agg(n_offers="count", chf_min="min", chf_median="median")
            .reset_index())


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH,
          schema_path: Path = SCHEMA_PATH, skip_tax: bool = False) -> dict[str, int]:
    """Run all checks, then write the database. Returns row counts per table."""
    files = {"communes": raw_dir / COMMUNES_FILE, "regions": raw_dir / REGIONS_FILE,
             "premiums": raw_dir / PREMIUMS_FILE}
    if not skip_tax:
        files["tax"] = raw_dir / TAX_FILE
    absent = [str(p.relative_to(raw_dir)) for p in files.values() if not p.exists()]
    if absent:
        raise DataCheckError([f"missing input file data/raw/{a}" for a in absent])

    communes = read_communes(files["communes"])
    problems = check_communes(communes)
    if problems:
        raise DataCheckError(problems)

    raw_prem = read_premiums(files["premiums"])
    problems = missing_columns(raw_prem, PREMIUM_COLS, PREMIUMS_FILE)
    if problems:
        raise DataCheckError(problems)
    premiums = normalise_premiums(raw_prem)
    annex = read_region_annex(files["regions"])
    mergers_path = raw_dir / MERGERS_FILE
    mergers = pd.read_csv(mergers_path) if mergers_path.exists() else None
    if mergers is not None:
        files["mergers"] = mergers_path
    annex, problems = apply_mergers(annex, mergers)

    communes, more = assign_premium_regions(communes, annex, premiums)
    problems += more
    problems += check_premiums(premiums, communes)

    tax = None
    if not skip_tax:
        tax = read_tax_grid(files["tax"])
        problems += check_tax_grid(tax, communes)

    if problems:
        raise DataCheckError(problems)

    summary = premium_summary(premiums)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    try:
        con.executescript(schema_path.read_text(encoding="utf-8"))
        communes.astype({"bfs_nr": int, "premium_region": int}).to_sql(
            "communes", con, if_exists="append", index=False)
        premiums.astype({"region": int, "franchise": int, "insurer": int}).to_sql(
            "premiums", con, if_exists="append", index=False)
        summary.to_sql("premium_summary", con, if_exists="append", index=False)
        if tax is not None:
            tax[TAX_COLS].to_sql("tax_grid", con, if_exists="append", index=False)

        meta = {"built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "tax_status": "skipped (--skip-tax): no tax data" if tax is None else "complete"}
        for name, path in files.items():
            meta[f"sha256_{name}"] = sha256(path)
            meta[f"file_{name}"] = path.name
        con.executemany("INSERT INTO build_meta VALUES (?, ?)", meta.items())
        con.commit()
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ["communes", "premiums", "premium_summary", "tax_grid"]}
    finally:
        con.close()
    tmp.replace(db_path)  # only replace the old database once everything worked
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--skip-tax", action="store_true",
                        help="build without the tax grid (v0 only; the app must say so)")
    args = parser.parse_args(argv)
    try:
        counts = build(args.raw_dir, args.db, skip_tax=args.skip_tax)
    except DataCheckError as e:
        print(f"BUILD FAILED\n{e}", file=sys.stderr)
        return 1
    print(f"Built {args.db}")
    for table, n in counts.items():
        print(f"  {table:<16}{n:>8} rows")
    if args.skip_tax:
        print("  WARNING: no tax data, built with --skip-tax")
    return 0


if __name__ == "__main__":
    sys.exit(main())
