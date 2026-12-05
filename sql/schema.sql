-- Schema of data/processed/income.db
-- Built by src/build_db.py from the committed snapshots in data/raw/.
-- Never edit the database by hand: change the raw files or the script and rebuild.

PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS v_commune_premium;
DROP TABLE IF EXISTS premium_summary;
DROP TABLE IF EXISTS tax_grid;
DROP TABLE IF EXISTS premiums;
DROP TABLE IF EXISTS communes;
DROP TABLE IF EXISTS build_meta;

-- One row per commune, in the 2026 commune reference (BFS / OFS numbers).
CREATE TABLE communes (
    bfs_nr          INTEGER PRIMARY KEY,           -- OFS commune number, the join key everywhere
    name            TEXT    NOT NULL,
    canton          TEXT    NOT NULL CHECK (length(canton) = 2),
    premium_region  INTEGER NOT NULL CHECK (premium_region BETWEEN 0 AND 3)  -- 0 = single-region canton
);

-- Every approved 2026 LAMal premium kept by the filter (CHF per month).
CREATE TABLE premiums (
    canton      TEXT    NOT NULL,
    region      INTEGER NOT NULL CHECK (region BETWEEN 0 AND 3),
    age_class   TEXT    NOT NULL,                  -- AKL-ERW (26+), AKL-JUG (19-25), AKL-KIN (0-18)
    accident    TEXT    NOT NULL,                  -- MIT-UNF (with) / OHN-UNF (without accident cover)
    model       TEXT    NOT NULL,                  -- TAR-BASE, TAR-HAM, TAR-HMO, TAR-DIV
    franchise   INTEGER NOT NULL CHECK (franchise >= 0),
    insurer     INTEGER NOT NULL,
    chf_month   REAL    NOT NULL CHECK (chf_month > 0)
);
CREATE INDEX idx_premiums_lookup
    ON premiums (canton, region, age_class, accident, model, franchise);

-- Saved answers of the FTA tax calculator: annual tax in CHF for a gross salary in a commune.
CREATE TABLE tax_grid (
    bfs_nr                  INTEGER NOT NULL REFERENCES communes (bfs_nr),
    gross_chf               INTEGER NOT NULL CHECK (gross_chf > 0),
    tax_federal             REAL    NOT NULL CHECK (tax_federal >= 0),
    tax_cantonal_communal   REAL    NOT NULL CHECK (tax_cantonal_communal >= 0),
    tax_total               REAL    NOT NULL CHECK (tax_total >= 0),
    PRIMARY KEY (bfs_nr, gross_chf)
);

-- Min and median premium per tariff cell. SQLite has no MEDIAN(), so build_db.py
-- computes this table with pandas instead of a view.
CREATE TABLE premium_summary (
    canton      TEXT    NOT NULL,
    region      INTEGER NOT NULL,
    age_class   TEXT    NOT NULL,
    accident    TEXT    NOT NULL,
    model       TEXT    NOT NULL,
    franchise   INTEGER NOT NULL,
    n_offers    INTEGER NOT NULL,
    chf_min     REAL    NOT NULL,
    chf_median  REAL    NOT NULL,
    PRIMARY KEY (canton, region, age_class, accident, model, franchise)
);

-- Each commune with its premium cells (join through canton + premium region).
CREATE VIEW v_commune_premium AS
SELECT c.bfs_nr, c.name, c.canton, c.premium_region,
       s.age_class, s.accident, s.model, s.franchise,
       s.n_offers, s.chf_min, s.chf_median
FROM communes c
JOIN premium_summary s
  ON s.canton = c.canton AND s.region = c.premium_region;

-- Provenance of this build: one row per key.
CREATE TABLE build_meta (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL
);
