# Project canvas

| | |
|---|---|
| **Question** | For a given gross salary and rent, how much money is left at the end of the month in each commune of Romandie? |
| **Intended user** | A single person without children, starting a job in French-speaking Switzerland and choosing where to live. |
| **Decision it supports** | Shortlisting communes: which ones leave the most money after income tax, social contributions, health insurance premium and rent. |
| **Data** | FOPH approved LAMal premiums 2026 and premium regions (state 1 Jan 2026); FTA tax calculator, tax year 2026, 607 communes × 27 gross salaries; FTA commune list and swisstopo boundaries 2026. All public; snapshots committed in `data/raw/`. |
| **Minimum useful product** | Enter salary and rent → ranked table of communes by monthly disposable income, with the tax and premium behind each figure. |
| **Delivered** | Streamlit app with map, ranking (CSV download), breakdown of one commune and comparison of 2-3 communes; SQLite database rebuilt by one command; 100 tests. |
| **Known example (sanity check)** | Gross CHF 80,000, Lausanne: FTA calculator gives CHF 12,044 income tax a year; the app's tax for Lausanne at 80,000 is CHF 12,044. |
| **Scope decisions** | One profile (single, no children, no church tax, no wealth). French-speaking communes only (rule in `data/README.md`). Salary range 20,000 to 200,000. Rent is a user input. |
| **Main risks and how they were handled** | No official tax tables after 2018 → saved answers of the FTA calculator, documented and re-fetchable (`src/fetch_taxes.py`). Commune mergers → BFS numbers in a 2026 reference and a documented merger table; the build refuses unresolved communes. Interpolation error → validated on 20 off-grid profiles against the calculator; grid made denser where needed. |
| **Out of scope (future work)** | Couples and families, church and wealth tax, real deductions (3rd pillar, commuting), typical rent per commune, cheaper insurance models, German-speaking communes. |

## Roles

| Area | Lead | Reviewer |
|---|---|---|
| Data and provenance (premiums, regions, mergers, commune list) | Mahdere | Rafael |
| Tax source (calculator grid, manifest) | Rafael | Hamza |
| Logic and tests (SQLite, `income.py`, validation) | Hamza | Mahdere |
| App and handover (Streamlit, map, README, environment) | Mattia | Rafael |

What each person actually did is recorded in [`CONTRIBUTIONS.md`](CONTRIBUTIONS.md).
