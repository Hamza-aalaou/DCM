# Where in Romandie do I keep the most money each month?

**Data & Code Management, HEC Lausanne, 2026 · Group project**

A young professional moving to French-speaking Switzerland usually compares rents. Two other costs also depend on where you live: **income tax** (every commune sets its own rate) and **health insurance premiums** (they depend on the premium region). This project puts the three together:

> For a given gross salary and rent, how much is left at the end of the month in each of the 607 communes of Romandie?

**Intended user:** a single person without children who is about to take a job in Romandie and is choosing where to live.

```
monthly disposable income = (gross salary − social contributions − income tax) / 12
                            − health insurance premium − rent
```

**Example** (gross salary CHF 80,000 a year, rent CHF 1,500 a month, adult, deductible 2,500, median premium):

| | Commune | Left per month | Tax per month | Premium per month |
|---|---|---:|---:|---:|
| Best | Hérémence (VS) | CHF 3,415 | CHF 773 | CHF 369 |
| | Sion (VS) | CHF 3,325 | CHF 807 | CHF 425 |
| | Genève (GE) | CHF 3,088 | CHF 889 | CHF 581 |
| | Lausanne (VD) | CHF 3,023 | CHF 1,004 | CHF 531 |
| Lowest | Les Verrières (NE) | CHF 2,860 | CHF 1,166 | CHF 531 |

With the same salary and the same rent, the choice of commune is worth up to **CHF 6,660 a year**.

### Project origin

This project starts from our group project for the course *Machine Learning for Business Analytics* (MLBA, group I), which classified Swiss communes by health insurance premium region. From it we reused:

- the FOPH premium file for 2026 and the annex of premium regions (public data, re-downloadable; see `data/README.md`);
- the idea of handling commune mergers with the FOPH "Mutationen" sheet;
- the starting question: how much do health insurance costs differ between places in Switzerland?

Everything else was built for this course: the FTA tax grid, the commune list and map, the SQLite database and its checks, the calculation (`src/income.py`), the tests, the app and the documentation. The MLBA project contained no tax data, database or app. How AI was used for this part is documented in [`AI_USAGE.md`](AI_USAGE.md).

---

## Quick start

Python 3.13 (3.11 or newer should work). From the repository root:

| Step | Command | What you should see |
|---|---|---|
| 1. Environment | `python -m venv .venv` then `source .venv/bin/activate` (Windows: `.venv\Scripts\activate`) | a `(.venv)` prompt |
| 2. Packages | `pip install -r requirements.txt` | pandas, openpyxl, streamlit, plotly, pytest installed |
| 3. Database | `python src/build_db.py` | `communes 607 rows`, `premiums 32816 rows`, `tax_grid 16389 rows` |
| 4. Checks | `pytest` | `104 passed` (on Windows, see Raw data integrity if the hash test fails) |
| 5. App | `streamlit run app/streamlit_app.py` | the app opens at http://localhost:8501 |

The app needs internet only for the background map tiles. Everything else is read from `data/processed/income.db`, which step 3 rebuilds from the committed files in `data/raw/`.

---

## How it works

```
data/raw/  (committed snapshots, never edited by hand)          src/build_db.py               app/
  communes_romandie.csv      607 communes, 2026 ─┐               checks every input,          streamlit_app.py
  foph_premium_regions_2026.xlsx  premium regions ├──▶  stops on any problem,  ──▶ income.db ──▶ map, ranking,
  commune_mergers.csv        mergers the FOPH     │               writes SQLite                   breakdown, compare
                             annex lacks         │                                    ▲
  foph_premiums_2026_romandie.csv  32,816 premiums┤                                    │
  fta_tax_grid_2026.csv      607 × 27 salaries ──┘                     src/income.py (pure functions)
  communes_2026.geojson      map boundaries                           src/db.py (named SQL queries)
```

| Part | File | What it does |
|---|---|---|
| Data sources | `data/README.md`, `data/raw/manifest.json` | One row per source: publisher, year, units, how it was made; hash and row count of every file |
| Snapshots | `scripts/make_communes.py`, `scripts/filter_premiums.py`, `src/fetch_taxes.py` | Rebuild each raw file from its public source (run rarely) |
| Database | `sql/schema.sql`, `src/build_db.py` | Builds `income.db`; refuses to build on a duplicated BFS number, a commune without premium region or tax data, a tax that falls when salary rises, etc. |
| Calculation | `src/income.py` | `social_contributions`, `income_tax` (interpolation in the commune's tax grid), `premium`, `disposable_income`, plus `federal_income_tax` as an independent check |
| Queries | `sql/queries.sql`, `src/db.py` | Named queries; `rank_communes()` returns the table the app shows |
| Map | `src/geo.py` | Converts the commune boundaries from Swiss LV95 coordinates to longitude/latitude for the map (swisstopo approximate formulas) |
| App | `app/streamlit_app.py` | Inputs in the sidebar; map, ranking (downloadable), one commune in detail, comparison of 2-3 communes |
| Tests | `tests/` | 104 tests, see below |

Every join uses the **BFS commune number**, never the name.

---

## Data

| Source | Publisher | Year | Used for |
|---|---|---|---|
| Approved LAMal premiums (`Prämien_CH_2026.xlsx`) | FOPH / BAG / OFSP, opendata.swiss | 2026 | Monthly premium per canton, premium region, age class, deductible, insurer |
| Premium regions (annex of the DFI ordinance) | FOPH | state 1 Jan 2026 | Which premium region each commune is in |
| Tax calculator, `API_calculateDetailedTaxes` | Federal Tax Administration (FTA / ESTV / AFC) | tax year 2026 | Federal, cantonal and communal income tax at 27 gross salaries (20,000 to 200,000) for every commune |
| Tax locations | FTA (via the MIT-licensed project swisstaxcalculator) | 2026 | Commune list and the FTA's location IDs |
| Commune boundaries | swisstopo swissBOUNDARIES3D (npm package `swiss-maps`) | 2026 | Map, and the language-district rule for the commune list |

Details, the "Romandie" rule (all of GE, VD, NE, JU; the French-speaking districts of FR and VS; the Bernese Jura) and known issues such as the Fétigny-Ménières merger are in [`data/README.md`](data/README.md).

The FTA publishes no commune tax tables after 2018, only its online calculator. The tax grid is therefore a saved set of calculator answers (single, no children, no church tax, age 30, gross salary, no wealth). `src/fetch_taxes.py` makes exactly these calls.

---

## Verification

`pytest` runs 104 tests in five files:

| File | What is checked | Where the expected value comes from |
|---|---|---|
| `test_income.py` | Social contributions, federal tax brackets, interpolation, two complete monthly budgets, edge cases (negative or empty salary, salary above the grid), monotonicity | Worked out by hand from the 2026 rates; the arithmetic is written next to each test |
| `test_build_db.py` | The build succeeds on clean data and stops on each known problem (duplicate BFS, missing region, missing tax rows, falling tax, parts not adding up, uneven grid, mergers across regions…); `rank_communes()` on a hand-computed example | Small fixture dataset with round numbers |
| `test_data.py` | The real database: every commune has premiums and a full tax grid, tax never falls with salary, every raw file still has the hash recorded in the manifest. **Our federal tax and social contributions match the FTA's at all 27 salaries** | The FTA snapshot (independent of our code) |
| `test_validation.py` | 20 profiles at salaries *between* grid steps against the official calculator | Separate FTA calls, `tests/fixtures/fta_validation_profiles.csv` |
| `test_fetch_taxes.py` | The fetch script's request and parsing, offline | A recorded official answer |
| `test_geo.py` | LV95 → WGS84 conversion of a point and of a whole GeoJSON; unknown geometry types are refused | A worked example published by swisstopo; Lausanne must land in Lausanne |

### Raw data integrity

`test_data.py` compares each file in `data/raw/` with the SHA-256 hash in `manifest.json`.
`.gitattributes` marks `data/raw/**` as `-text`, so Git never converts line endings.
Without this rule, a clone on Windows turned LF into CRLF and the hash check failed
although the content was unchanged. If you cloned before the rule was added, refresh
the raw files once (PowerShell):

    git ls-files data/raw | ForEach-Object { Remove-Item $_ }
    git checkout -- data/raw

### Validation against the official calculator

Tolerance agreed beforehand: CHF 100 or 1 %, whichever is larger. The app's tax comes from linear interpolation in the saved grid; the official figure comes from a separate call to the FTA calculator at exactly that salary.

| Profile | Commune | Gross salary | Official tax | App tax | Difference |
|---|---|---:|---:|---:|---:|
| P01 | Lausanne | 42,500 | 2,276 | 2,276 | +0 (+0.02 %) |
| P02 | Lausanne | 67,500 | 9,243 | 9,227 | -16 (-0.17 %) |
| P03 | Lausanne | 118,300 | 22,188 | 22,195 | +7 (+0.03 %) |
| P04 | Nyon | 53,800 | 4,804 | 4,820 | +16 (+0.34 %) |
| P05 | Morges | 88,700 | 13,329 | 13,351 | +22 (+0.16 %) |
| P06 | Vevey | 46,200 | 3,037 | 3,068 | +31 (+1.01 %) |
| P07 | Montreux | 74,900 | 10,311 | 10,293 | -18 (-0.18 %) |
| P08 | Yverdon-les-Bains | 61,400 | 7,506 | 7,467 | -39 (-0.52 %) |
| P09 | Renens (VD) | 97,600 | 16,251 | 16,249 | -2 (-0.01 %) |
| P10 | Pully | 143,500 | 28,070 | 28,098 | +28 (+0.10 %) |
| P11 | Aigle | 57,300 | 5,934 | 5,964 | +30 (+0.51 %) |
| P12 | Genève | 44,900 | 2,957 | 2,957 | +0 (+0.01 %) |
| P13 | Genève | 72,500 | 8,902 | 8,902 | +0 (+0.00 %) |
| P14 | Genève | 126,800 | 23,358 | 23,397 | +39 (+0.17 %) |
| P15 | Carouge (GE) | 58,600 | 5,549 | 5,552 | +3 (+0.06 %) |
| P16 | Vernier | 83,100 | 11,656 | 11,656 | -0 (-0.00 %) |
| P17 | Lancy | 49,700 | 3,859 | 3,863 | +4 (+0.10 %) |
| P18 | Meyrin | 104,200 | 16,676 | 16,680 | +4 (+0.02 %) |
| P19 | Cologny | 137,400 | 23,944 | 23,948 | +4 (+0.02 %) |
| P20 | Versoix | 65,300 | 7,225 | 7,226 | +1 (+0.01 %) |

All 20 within tolerance; largest difference CHF 39, mean CHF 13.

**What the validation changed.** With the first grid (one step every CHF 10,000), P02 Lausanne was off by CHF 105 and failed: the Vaud tax curve bends sharply between 40,000 and 70,000. We added steps every CHF 5,000 below 100,000 instead of widening the tolerance; the error for P02 fell to CHF 16. The comparison with the FTA also showed that it assumes 0.4 % accident insurance and pension contributions without an upper cap; we adopted both, so that our net salary is computed the same way as the tax figures.

---

## Assumptions and limitations

- **One profile:** single, no children, salaried, no church tax, no wealth, standard deductions. Families, couples and the self-employed are not covered.
- **Taxes** are 2026 FTA calculator figures, interpolated between salary steps (error up to about CHF 40, see above). Real deductions (3rd pillar, commuting, meals, childcare) are ignored. Taxes are paid in arrears; the app shows a monthly average.
- **Salary range:** CHF 20,000 to 200,000 a year. The app does not extrapolate outside the grid.
- **Social contributions** use 2026 rates (AVS/AI/APG 5.3 %, unemployment 1.1 % up to 148,200). Pension (3.5 % of the salary above 26,460) and accident insurance (0.4 %) follow the FTA calculator's assumptions; real employers differ.
- **Premiums** are 2026 approved premiums, standard model, without accident cover (employees working 8 hours a week or more are covered by their employer). Cheaper models (family doctor, HMO, telmed) would lower the premium.
- **Rent** is the user's own input and the same in every commune. Rents differ a lot between communes, so the ranking shows only the effect of tax and premium.
- **Commune list:** 607 French-speaking communes by a district rule. Bilingual Biel/Bienne and the Lac district are left out.

---

## Documentation

- [`data/README.md`](data/README.md): sources, the Romandie rule, joins and known issues
- [`PROJECT.md`](PROJECT.md): project canvas
- [`CONTRIBUTIONS.md`](CONTRIBUTIONS.md): who did what, reviews, the fresh-clone test
- [`AI_USAGE.md`](AI_USAGE.md): significant AI assistance and how it was checked
