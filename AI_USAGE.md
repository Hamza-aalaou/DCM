# Use of AI

AI tools were allowed for this project. We remain responsible for every line of code and every number. This file lists the significant help and how we checked it.

| Date | Tool | Who used it | What the AI did | How we checked it |
|---|---|---|---|---|
| 3 Dec 2026 | Claude | Mahdere | Helped draft the project plan (sources, structure, validation plan) | Discussed and adapted in the team; data sources checked by opening the files |
| 5 Dec 2026 | Claude | Hamza | Wrote `sql/schema.sql`, `sql/queries.sql`, `src/build_db.py`, `src/income.py`, `src/db.py` and the tests from the project plan | _Hamza: re-compute by hand at least the social contributions at 80,000, two federal-tax brackets and one monthly budget in `tests/test_income.py`, and write here what you checked_ |
| 5 Dec 2026 | Claude | Hamza | Built the commune list (district rule), filtered the FOPH premium file, wrote the merger table and `data/README.md` | Build checks (every commune has a region and premiums); one median premium compared with the raw FOPH file (Geneva, adult, deductible 2,500: CHF 580.60) |
| 5 Dec 2026 | Claude | Hamza | Found the FTA calculator's endpoint (from the open-source project swisstaxcalculator, MIT), wrote `src/fetch_taxes.py`, and fetched the 2026 tax grid by sending the same request from the calculator's web page in a browser | Every batch checked against the browser data (checksum of all communal taxes, sums of all 12 columns); Lausanne at 80,000 compared with the calculator website; our own federal tax and social contributions compared with the FTA's at all 27 salaries (`tests/test_data.py`); 20 off-grid profiles validated (README) |
| 5 Dec 2026 | Claude | Hamza | Wrote the first version of the Streamlit app, `README.md`, `PROJECT.md` and this file | App run headless with Streamlit's test runner; _team: try a realistic user task in the app and note any problem_ |

## What the AI got wrong, and how we noticed

- It first labelled the federal tax scale as 2025; the FTA's own data showed the values were the 2026 scale. Corrected before use.
- Its first estimates for accident insurance (1 %) and the pension cap differed from the FTA calculator's assumptions. The new comparison test caught both; we adopted the FTA's assumptions.
- Its first tax grid (steps of 10,000) failed one validation profile (Lausanne, 67,500, off by CHF 105). We made the grid denser rather than widening the tolerance.
