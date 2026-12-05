-- Named queries used by the app. src/db.py loads each block by the name after "-- name:".
-- Parameters use the :named style of sqlite3.

-- name: communes
SELECT bfs_nr, name, canton, premium_region
FROM communes
ORDER BY canton, name;

-- name: tax_grid_all
SELECT bfs_nr, gross_chf, tax_total
FROM tax_grid
ORDER BY bfs_nr, gross_chf;

-- name: tax_grid_commune
SELECT gross_chf, tax_federal, tax_cantonal_communal, tax_total
FROM tax_grid
WHERE bfs_nr = :bfs_nr
ORDER BY gross_chf;

-- name: premium_per_commune
SELECT bfs_nr, n_offers, chf_min, chf_median
FROM v_commune_premium
WHERE age_class = :age_class
  AND accident  = :accident
  AND model     = :model
  AND franchise = :franchise;

-- name: premiums_raw_cell
SELECT insurer, chf_month
FROM premiums
WHERE canton = :canton AND region = :region
  AND age_class = :age_class AND accident = :accident
  AND model = :model AND franchise = :franchise
ORDER BY chf_month;

-- name: franchise_options
SELECT DISTINCT franchise
FROM premium_summary
WHERE age_class = :age_class
ORDER BY franchise;

-- name: build_meta
SELECT key, value FROM build_meta ORDER BY key;
