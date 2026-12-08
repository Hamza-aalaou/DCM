# Contributions

Every member should be able to explain the whole path from the raw files to the app. This file records who built and who reviewed each part. Fill in the open rows as the work is merged.

## Work done

| Date | Who | What | Reviewed by |
|---|---|---|---|
| before Dec 2026 | MLBA group I (course *Machine Learning for Business Analytics*) | Starting point of this project: FOPH premium files 2026, premium-region annex, merger handling (see "Project origin" in `README.md`) | n/a (earlier course) |
| 3 Dec 2026 | Mahdere | Project plan (data sources, calculation model, repository structure, validation plan, task split); FOPH premium files and commune-merger handling from the ML project | _to fill_ |
| 5 Dec 2026 | Hamza (with AI assistance, see `AI_USAGE.md`) | `sql/schema.sql`, `sql/queries.sql`, `src/build_db.py` with data checks, `src/income.py`, `src/db.py`, test suite (`tests/`) | _Mahdere, to do_ |
| 5 Dec 2026 | Hamza (with AI assistance) | Data snapshots in `data/raw/`: commune list and rule (`scripts/make_communes.py`), filtered premiums (`scripts/filter_premiums.py`), merger table, map boundaries, `data/README.md`, manifest | _Rafael, to do_ |
| 5 Dec 2026 | Hamza (with AI assistance) | FTA tax grid 2026 (607 communes × 27 salaries), `src/fetch_taxes.py`, 20 validation profiles; grid made denser after the first validation | Rafael, 8 Dec 2026: live run of `fetch_taxes.py --bfs 5586` in a fresh clone, 27/27 rows identical to the committed grid |
| 5 Dec 2026 | Hamza (with AI assistance) | First full version of `app/streamlit_app.py` (map, ranking, breakdown, comparison), `README.md`, `PROJECT.md` | _Mattia, to do_ |
| 7-8 Dec 2026 | Rafael (with AI assistance, see `AI_USAGE.md`) | Fresh-clone test on Windows; `.gitattributes` for byte-identical raw files; fix of the Streamlit thread crash; README section "Raw data integrity"; map fix (LV95 → WGS84) and red-to-green colour scale; hand check of the AI-written social-contribution tests (added the missing `total` assertion) | Madhere|
| 8 Dec 2026 | Rafael | First end-to-end run of `src/fetch_taxes.py` against the live FTA calculator, in a throw-away clone with the grid removed: `--bfs 5586` fetched 27 rows for Lausanne, all 27 identical to the committed `fta_tax_grid_2026.csv` | Madhere |


## Reviews

No pull requests were used: changes were pushed to `main` and reviewed afterwards, as recorded in "Work done" above.

## Fresh-clone test

A member who did not write the pipeline clones the repository on their own computer and follows only the README quick start.

| Date | Who | Computer / OS | Python | Result | Problems found |
|---|---|---|---|---|---|
| 5 Dec 2026 | Automated check in a clean Linux environment (not a team member) | Linux | 3.13 | build 607 communes, 100 tests passed, app loads | did not catch the three problems found on 7–8 Dec (below): Linux has no line-ending conversion, the app was only loaded, never used with changed inputs, and the map was never looked at. |
| 7-8 Dec 2026 | Rafael | Windows 11 | 3.13.14 | after three fixes: 104 tests passed, app works when inputs change | (1) Git converted `data/raw/*` from LF to CRLF on checkout, so `test_raw_files_match_manifest` failed although the content was unchanged; fixed with `.gitattributes` (`data/raw/** -text`), manifest left untouched. (2) The app crashed on every input change (`sqlite3.ProgrammingError`: SQLite connection shared across Streamlit threads); fixed by removing `@st.cache_resource` from `connection()`. (3) The map showed no communes: the boundaries in `communes_2026.geojson` are in LV95 metres, not longitude/latitude; fixed by converting them when the app loads (`src/geo.py`, tests in `tests/test_geo.py`), raw file left untouched.|