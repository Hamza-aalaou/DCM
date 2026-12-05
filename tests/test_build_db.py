"""The build must succeed on clean data and stop loudly on each known data problem."""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from src import build_db, db
from src.build_db import DataCheckError


def _edit_csv(path, fn):
    df = pd.read_csv(path)
    fn(df).to_csv(path, index=False)


# ---------------------------------------------------------------------------
# Clean build
# ---------------------------------------------------------------------------

def test_build_succeeds_on_clean_data(raw_dir, tmp_path):
    counts = build_db.build(raw_dir, tmp_path / "income.db")
    assert counts == {"communes": 4, "premiums": 9, "premium_summary": 3, "tax_grid": 16}


def test_regions_assigned_correctly(built_db):
    con = sqlite3.connect(built_db)
    regions = dict(con.execute("SELECT bfs_nr, premium_region FROM communes"))
    assert regions == {6621: 0, 6608: 0, 5586: 1, 5401: 2}  # GE absent from annex -> 0


def test_codes_normalised(built_db):
    con = sqlite3.connect(built_db)
    row = con.execute("SELECT DISTINCT region, franchise FROM premiums WHERE canton='VD' "
                      "ORDER BY region").fetchall()
    assert row == [(1, 2500), (2, 2500)]


def test_premium_summary_values(built_db):
    con = sqlite3.connect(built_db)
    got = con.execute("SELECT n_offers, chf_min, chf_median FROM premium_summary "
                      "WHERE canton='GE'").fetchone()
    assert got == (3, 500.0, 520.0)  # offers 500, 520, 560


def test_build_meta_records_sources(built_db):
    con = sqlite3.connect(built_db)
    meta = dict(con.execute("SELECT key, value FROM build_meta"))
    assert meta["tax_status"] == "complete"
    assert len(meta["sha256_premiums"]) == 64


def test_skip_tax_build(raw_dir, tmp_path):
    (raw_dir / "fta_tax_grid_2026.csv").unlink()
    counts = build_db.build(raw_dir, tmp_path / "v0.db", skip_tax=True)
    assert counts["tax_grid"] == 0
    con = sqlite3.connect(tmp_path / "v0.db")
    assert "skipped" in con.execute(
        "SELECT value FROM build_meta WHERE key='tax_status'").fetchone()[0]


def test_failed_build_keeps_previous_database(raw_dir, tmp_path):
    target = tmp_path / "income.db"
    build_db.build(raw_dir, target)
    before = target.read_bytes()
    _edit_csv(raw_dir / "communes_romandie.csv", lambda d: pd.concat([d, d.head(1)]))
    with pytest.raises(DataCheckError):
        build_db.build(raw_dir, target)
    assert target.read_bytes() == before


def test_main_returns_1_and_lists_problems(raw_dir, tmp_path, capsys):
    (raw_dir / "fta_tax_grid_2026.csv").unlink()
    code = build_db.main(["--raw-dir", str(raw_dir), "--db", str(tmp_path / "x.db")])
    assert code == 1
    assert "fta_tax_grid_2026.csv" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Each data problem is caught, with a message that names it
# ---------------------------------------------------------------------------

def _expect_problem(raw_dir, tmp_path, pattern):
    with pytest.raises(DataCheckError) as err:
        build_db.build(raw_dir, tmp_path / "income.db")
    assert any(pattern in p for p in err.value.problems), err.value.problems


def test_duplicate_bfs_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "communes_romandie.csv", lambda d: pd.concat([d, d.head(1)]))
    _expect_problem(raw_dir, tmp_path, "duplicated BFS")


def test_commune_without_region_detected(raw_dir, tmp_path):
    # A VD commune missing from the annex (as after an unhandled merger)
    _edit_csv(raw_dir / "communes_romandie.csv",
              lambda d: pd.concat([d, pd.DataFrame([[5999, "Nowhere", "VD"]], columns=d.columns)]))
    _expect_problem(raw_dir, tmp_path, "no premium region")


def test_commune_without_tax_rows_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv", lambda d: d[d.bfs_nr != 5401])
    _expect_problem(raw_dir, tmp_path, "have no tax rows")


def test_unknown_commune_in_tax_grid_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv",
              lambda d: pd.concat([d, d.tail(1).assign(bfs_nr=9999)]))
    _expect_problem(raw_dir, tmp_path, "not in the commune list")


def test_falling_tax_detected(raw_dir, tmp_path):
    def break_it(d):
        mask = (d.bfs_nr == 6621) & (d.gross_chf == 80_000)
        d.loc[mask, ["tax_federal", "tax_cantonal_communal", "tax_total"]] = [100, 400, 500]
        return d
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv", break_it)
    _expect_problem(raw_dir, tmp_path, "tax falls when salary rises")


def test_tax_parts_not_adding_up_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv",
              lambda d: d.assign(tax_total=d.tax_total + 50))
    _expect_problem(raw_dir, tmp_path, "!= total")


def test_uneven_salary_grid_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv",
              lambda d: d[~((d.bfs_nr == 5586) & (d.gross_chf == 60_000))])
    _expect_problem(raw_dir, tmp_path, "different salary grid")


def test_missing_premiums_for_region_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "foph_premiums_2026_romandie.csv", lambda d: d[d.region != "PR-REG CH2"])
    _expect_problem(raw_dir, tmp_path, "no premiums for canton VD, region 2")


def test_non_positive_premium_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "foph_premiums_2026_romandie.csv",
              lambda d: d.assign(chf_month=d.chf_month.where(d.index > 0, 0)))
    _expect_problem(raw_dir, tmp_path, "<= 0 CHF")


def test_missing_column_detected(raw_dir, tmp_path):
    _edit_csv(raw_dir / "foph_premiums_2026_romandie.csv", lambda d: d.drop(columns="insurer"))
    _expect_problem(raw_dir, tmp_path, "missing column")


def test_all_problems_reported_at_once(raw_dir, tmp_path):
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv", lambda d: d[d.bfs_nr != 5401])
    _edit_csv(raw_dir / "foph_premiums_2026_romandie.csv", lambda d: d[d.region != "PR-REG CH2"])
    with pytest.raises(DataCheckError) as err:
        build_db.build(raw_dir, tmp_path / "income.db")
    assert len(err.value.problems) >= 2


# ---------------------------------------------------------------------------
# Reading the built database (src/db.py)
# ---------------------------------------------------------------------------

def test_rank_communes_known_answer(built_db):
    # gross 70,000, rent 1,500, adult, franchise 2,500, median premium.
    # social = 3,710 + 770 + (70,000 - 26,460) x 3.5 % + 280 = 6,283.90
    # Aigle: tax 10,000 (halfway 7,600 -> 12,400), premium 420
    #   (70,000 - 6,283.90 - 10,000) / 12 - 420 - 1,500 = 2,556.34
    con = db.connect(built_db)
    ranked = db.rank_communes(con, 70_000, 1_500)
    assert ranked["name"].tolist() == ["Aigle", "Carouge (GE)", "Lausanne", "Genève"]
    assert ranked.iloc[0]["disposable"] == pytest.approx(2_556.34, abs=0.01)
    assert ranked["rank"].tolist() == [1, 2, 3, 4]


def test_rank_communes_min_premium(built_db):
    con = db.connect(built_db)
    ranked = db.rank_communes(con, 70_000, 1_500, stat="min").set_index("name")
    assert ranked.loc["Genève", "premium"] == 500.0


def test_rank_communes_without_tax_data_fails_clearly(raw_dir, tmp_path):
    build_db.build(raw_dir, tmp_path / "v0.db", skip_tax=True)
    with pytest.raises(RuntimeError, match="no tax data"):
        db.rank_communes(db.connect(tmp_path / "v0.db"), 70_000, 1_500)


def test_connect_missing_db_explains_how_to_build(tmp_path):
    with pytest.raises(FileNotFoundError, match="build_db.py"):
        db.connect(tmp_path / "nope.db")


def test_unknown_query_name(built_db):
    with pytest.raises(KeyError):
        db.query(db.connect(built_db), "does_not_exist")


# ---------------------------------------------------------------------------
# Mergers the FOPH annex does not know yet
# ---------------------------------------------------------------------------

def _add_merged_commune(raw_dir, mergers_rows):
    _edit_csv(raw_dir / "communes_romandie.csv",
              lambda d: pd.concat([d, pd.DataFrame([[5999, "Newtown", "VD"]], columns=d.columns)]))
    pd.DataFrame(mergers_rows, columns=["new_bfs_nr", "new_name", "old_bfs_nr", "old_name",
                                        "source"]).to_csv(raw_dir / "commune_mergers.csv", index=False)
    _edit_csv(raw_dir / "fta_tax_grid_2026.csv",
              lambda d: pd.concat([d, d[d.bfs_nr == 5401].assign(bfs_nr=5999)]))


def test_merged_commune_gets_region_of_old_communes(raw_dir, tmp_path):
    # Aigle (region 2) "merged" into a new commune 5999
    _add_merged_commune(raw_dir, [[5999, "Newtown", 5401, "Aigle", "test"]])
    build_db.build(raw_dir, tmp_path / "income.db")
    con = sqlite3.connect(tmp_path / "income.db")
    assert con.execute("SELECT premium_region FROM communes WHERE bfs_nr=5999").fetchone() == (2,)


def test_merger_of_communes_in_different_regions_is_refused(raw_dir, tmp_path):
    _add_merged_commune(raw_dir, [[5999, "Newtown", 5401, "Aigle", "test"],
                                  [5999, "Newtown", 5586, "Lausanne", "test"]])
    _expect_problem(raw_dir, tmp_path, "different premium regions")
