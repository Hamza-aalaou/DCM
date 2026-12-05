"""Fetch the tax grid from the official FTA tax calculator (swisstaxcalculator.estv.admin.ch).

Run rarely, from a normal internet connection (not needed to run the app):

    python src/fetch_taxes.py                       # full grid, resumes if interrupted
    python src/fetch_taxes.py --limit 3             # try 3 communes first
    python src/fetch_taxes.py --bfs 5586,6621       # only some communes

For each commune in data/raw/fta_tax_locations_2026.csv and each gross salary step,
it asks the calculator for the income taxes of the v1 profile:
single, no children, no church tax ("other / none"), age 30, gross salary,
no wealth, tax year 2026.

Endpoint: POST .../API_calculateDetailedTaxes, the call the calculator web page makes
for a gross salary ("Revenue type 1"). Same call as in the open-source client
github.com/devbrains-com/swisstaxcalculator (lib/taxes/estv/detailedFixtures.ts, MIT).
Check once in the browser (F12 > Network) that the website still sends it.

Writes data/raw/fta_tax_grid_2026.csv and data/raw/fta_tax_grid_2026.manifest.json.
Only the Python standard library is used. Be polite: 2 parallel requests by default,
with retries and back-off. About 600 communes x 27 steps = 16,400 calls, roughly
2 to 3 hours; the script resumes where it stopped.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LOCATIONS = RAW / "fta_tax_locations_2026.csv"
OUT = RAW / "fta_tax_grid_2026.csv"
MANIFEST = RAW / "fta_tax_grid_2026.manifest.json"

API = ("https://swisstaxcalculator.estv.admin.ch/delegate/ost-integration/v1/"
       "lg-proxy/operation/c3b67379_ESTV/API_calculateDetailedTaxes")
TAX_YEAR = 2026
AGE = 30
# 27 salary steps, CHF per year: every 5,000 up to 100,000 (where the tax curve bends most),
# then every 10,000. Validation showed 10,000 steps were too coarse in Vaud around 60,000.
STEPS = list(range(20_000, 100_000, 5_000)) + list(range(100_000, 200_001, 10_000))
RELATIONSHIP_SINGLE = 1
CONFESSION_NONE = 5
REVENUE_TYPE_GROSS = 1

COLUMNS = ["bfs_nr", "name", "canton", "gross_chf",
           "ahv_ai_apg", "ac", "nbu", "lpp", "net_income",
           "taxable_income_federal", "taxable_income_cantonal",
           "tax_federal", "tax_cantonal", "tax_communal", "tax_church", "tax_personal",
           "tax_cantonal_communal", "tax_total"]


def request_body(location_id: int, gross: int) -> dict:
    return {"SimKey": None, "TaxYear": TAX_YEAR, "TaxLocationID": location_id,
            "Relationship": RELATIONSHIP_SINGLE, "Confession1": CONFESSION_NONE,
            "Confession2": 0, "Children": [], "Age1": AGE,
            "RevenueType1": REVENUE_TYPE_GROSS, "Revenue1": gross,
            "Fortune": 0, "Age2": 0, "RevenueType2": 0, "Revenue2": 0, "Budget": []}


def post(body: dict, retries: int = 6) -> dict:
    data = json.dumps(body).encode()
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(API, data=data, method="POST", headers={
                "Content-Type": "application/json", "Accept": "application/json",
                "User-Agent": "HEC-Lausanne-DCM-student-project"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.loads(resp.read())
            if "response" not in payload:
                raise ValueError(f"unexpected answer: {str(payload)[:200]}")
            return payload["response"]
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            if attempt == retries:
                raise
            time.sleep(min(2 ** attempt, 30))
    raise RuntimeError("unreachable")


def to_row(loc: dict, gross: int, r: dict) -> dict:
    p = r["IncomeP1"]
    canton, city = r["IncomeTaxCanton"], r["IncomeTaxCity"]
    church, personal = r["IncomeTaxChurch"], r["PersonalTax"]
    cc = canton + city + church + personal
    return {"bfs_nr": loc["bfs_nr"], "name": loc["name"], "canton": loc["canton"],
            "gross_chf": gross,
            "ahv_ai_apg": p.get("AIOContribution"), "ac": p.get("ALVContribution"),
            "nbu": p.get("NBUContribution"), "lpp": p.get("BVGContribution"),
            "net_income": p.get("NetIncome"),
            "taxable_income_federal": r["TaxableIncomeFed"],
            "taxable_income_cantonal": r["TaxableIncomeCanton"],
            "tax_federal": r["IncomeTaxFed"], "tax_cantonal": canton, "tax_communal": city,
            "tax_church": church, "tax_personal": personal,
            "tax_cantonal_communal": cc, "tax_total": r["IncomeTaxFed"] + cc}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=2, help="parallel requests (keep it low)")
    ap.add_argument("--limit", type=int, help="only the first N communes (for a test)")
    ap.add_argument("--bfs", help="comma-separated BFS numbers")
    a = ap.parse_args(argv)

    with open(LOCATIONS, encoding="utf-8") as f:
        locations = list(csv.DictReader(f))
    if a.bfs:
        wanted = set(a.bfs.split(","))
        locations = [l for l in locations if l["bfs_nr"] in wanted]
    if a.limit:
        locations = locations[: a.limit]

    done: set[tuple[str, str]] = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8") as f:
            done = {(r["bfs_nr"], r["gross_chf"]) for r in csv.DictReader(f)}
    todo = [(l, g) for l in locations for g in STEPS if (l["bfs_nr"], str(g)) not in done]
    print(f"{len(done)} rows already saved, {len(todo)} to fetch")

    new_file = not OUT.exists()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    failures = []
    with open(OUT, "a", encoding="utf-8", newline="") as f, \
            ThreadPoolExecutor(max_workers=a.workers) as pool:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new_file:
            w.writeheader()
        futures = {pool.submit(post, request_body(int(l["fta_location_id"]), g)): (l, g)
                   for l, g in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            loc, gross = futures[fut]
            try:
                w.writerow(to_row(loc, gross, fut.result()))
            except Exception as e:  # keep going; failed cells are fetched on the next run
                failures.append(f"{loc['bfs_nr']} {loc['name']} {gross}: {e}")
            if i % 100 == 0:
                f.flush()
                print(f"  {i}/{len(todo)}")

    MANIFEST.write_text(json.dumps({
        "source": "FTA / ESTV tax calculator, https://swisstaxcalculator.estv.admin.ch",
        "endpoint": API, "tax_year": TAX_YEAR,
        "profile": {"relationship": "single", "children": 0, "confession": "none",
                    "age": AGE, "income_type": "gross salary", "fortune": 0},
        "salary_steps_chf": STEPS, "communes": len(locations),
        "last_run_started_utc": started,
        "last_run_finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "failed_calls_last_run": failures,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    if failures:
        print(f"{len(failures)} call(s) failed; run the script again to retry them", file=sys.stderr)
        return 1
    print(f"Done: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
