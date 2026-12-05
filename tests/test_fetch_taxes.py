"""Offline tests of the FTA fetch script: request body and parsing of one answer.

The sample answer has the shape of a real API_calculateDetailedTaxes response
(numbers from a recorded official case: single, gross 30,000, Aeugst am Albis 2026).
No network call is made.
"""

from src import fetch_taxes

SAMPLE = {
    "IncomeTaxFed": 67, "IncomeTaxCanton": 460, "IncomeTaxCity": 445, "IncomeTaxChurch": 0,
    "PersonalTax": 24, "TaxableIncomeFed": 23971, "TaxableIncomeCanton": 22871,
    "IncomeP1": {"GrossIncome": 30000, "AIOContribution": 1590, "ALVContribution": 330,
                 "NBUContribution": 120, "BVGContribution": 189, "NetIncome": 27771},
}
LOC = {"bfs_nr": "1", "name": "Aeugst am Albis", "canton": "ZH"}


def test_request_body_is_single_gross_no_church():
    b = fetch_taxes.request_body(891400000, 80_000)
    assert b["TaxYear"] == 2026 and b["TaxLocationID"] == 891400000
    assert b["Relationship"] == 1 and b["Confession1"] == 5 and b["Children"] == []
    assert b["RevenueType1"] == 1 and b["Revenue1"] == 80_000 and b["Fortune"] == 0


def test_row_parts_add_up():
    row = fetch_taxes.to_row(LOC, 30_000, SAMPLE)
    assert row["tax_cantonal_communal"] == 460 + 445 + 0 + 24
    assert row["tax_total"] == 67 + 929
    assert row["ahv_ai_apg"] == 1590 and row["lpp"] == 189
    assert set(row) == set(fetch_taxes.COLUMNS)


def test_salary_steps():
    assert fetch_taxes.STEPS[0] == 20_000 and fetch_taxes.STEPS[-1] == 200_000
    assert len(fetch_taxes.STEPS) == 27
    assert 95_000 in fetch_taxes.STEPS and 105_000 not in fetch_taxes.STEPS
