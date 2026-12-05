"""Pure functions for the disposable-income calculation.

Monthly disposable income in commune c:

    disposable = (gross - social - tax_c(gross)) / 12 - premium_r(c) - rent

No function here reads files, touches the database or imports Streamlit, so each one
can be tested alone with numbers worked out by hand.

Profile covered (v1): single, no children, salaried, no church tax, standard deductions.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass
from statistics import median
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Rates and their sources. Change them here only.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SocialRates:
    """Employee share of payroll contributions, 2026.

    Legal rates (OFAS / BSV, "tableau synoptique des taux de cotisations", état 1.1.2026):
      AVS/AI/APG 5.3 % of the whole salary; AC 1.1 % up to CHF 148,200.
    LPP thresholds (BVG 2026, unchanged since 2025): entry 22,680, coordination
      deduction 26,460, upper limit 90,720, minimum coordinated salary 3,780.

    Estimates (vary by employer, stated as assumptions in the README):
      lpp_employee_rate 3.5 %: half of the legal 7 % age credit for ages 25-34.
      lpp_cap_at_upper_limit False: like the FTA tax calculator, contributions are
        charged on the whole salary above the coordination deduction (most pension
        plans insure more than the legal maximum). True gives the legal minimum,
        capped at 90,720 - 26,460.
      nbu_rate 0.4 %: non-occupational accident insurance, on salary up to the LAA
        ceiling of 148,200. Same assumption as the FTA tax calculator (its answers
        give 320 at 80,000 and 593 above the ceiling); real rates vary by employer.
    """

    avs_ai_apg: float = 0.053
    ac: float = 0.011
    ac_ceiling: float = 148_200.0
    lpp_entry_threshold: float = 22_680.0
    lpp_coordination_deduction: float = 26_460.0
    lpp_upper_limit: float = 90_720.0
    lpp_min_coordinated: float = 3_780.0
    lpp_employee_rate: float = 0.035
    lpp_cap_at_upper_limit: bool = False
    nbu_rate: float = 0.004
    nbu_ceiling: float = 148_200.0


SOCIAL_RATES_2026 = SocialRates()

# Federal direct tax, tariff for single persons (art. 36 al. 1 LIFD), tax year 2026,
# as adjusted by the DFF cold-progression ordinance (OPFr, RS 642.119.2, amended
# 10 Sept 2025, in force 1.1.2026). Same values as the FTA tax data for 2026.
# Each row: (income threshold, tax at threshold, CHF per 100 CHF above threshold).
FEDERAL_TARIFF_SINGLE_2026: tuple[tuple[float, float, float], ...] = (
    (15_200, 0.00, 0.77),
    (33_200, 138.60, 0.88),
    (43_500, 229.20, 2.64),
    (58_000, 612.00, 2.97),
    (76_200, 1_152.50, 5.94),
    (82_100, 1_502.95, 6.60),
    (108_900, 3_271.75, 8.80),
    (141_500, 6_140.55, 11.00),
    (185_100, 10_936.55, 13.20),
)
FEDERAL_FLAT_FROM_2026 = 794_000      # from here: 11.5 % of the whole taxable income
FEDERAL_FLAT_RATE = 0.115
FEDERAL_MIN_TAX = 25.0                # art. 36 al. 3 LIFD: amounts below CHF 25 are not collected


# ---------------------------------------------------------------------------
# Input checks
# ---------------------------------------------------------------------------

def _check_amount(value: float, name: str) -> float:
    """Reject negative, NaN, infinite and non-numeric inputs with a clear message."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} must be a finite number, got {value}")
    if value < 0:
        raise ValueError(f"{name} cannot be negative, got {value}")
    return float(value)


# ---------------------------------------------------------------------------
# Social contributions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SocialContributions:
    avs_ai_apg: float
    ac: float
    lpp: float
    nbu: float

    @property
    def total(self) -> float:
        return self.avs_ai_apg + self.ac + self.lpp + self.nbu


def lpp_coordinated_salary(gross: float, rates: SocialRates = SOCIAL_RATES_2026) -> float:
    """Salary insured under the mandatory LPP (BVG) minimum, per year."""
    gross = _check_amount(gross, "gross")
    if gross < rates.lpp_entry_threshold:
        return 0.0
    insured = min(gross, rates.lpp_upper_limit) if rates.lpp_cap_at_upper_limit else gross
    return max(insured - rates.lpp_coordination_deduction, rates.lpp_min_coordinated)


def social_contributions(gross: float,
                         rates: SocialRates = SOCIAL_RATES_2026) -> SocialContributions:
    """Annual employee contributions on an annual gross salary (CHF)."""
    gross = _check_amount(gross, "gross")
    return SocialContributions(
        avs_ai_apg=gross * rates.avs_ai_apg,
        ac=min(gross, rates.ac_ceiling) * rates.ac,
        lpp=lpp_coordinated_salary(gross, rates) * rates.lpp_employee_rate,
        nbu=min(gross, rates.nbu_ceiling) * rates.nbu_rate,
    )


# ---------------------------------------------------------------------------
# Income tax
# ---------------------------------------------------------------------------

def federal_income_tax(taxable_income: float) -> float:
    """Federal direct tax for a single person, tax year 2026 (CHF per year).

    Takes TAXABLE income (after deductions), not gross salary. Used as an
    independent check of the FTA calculator's federal column, not by the app.
    Taxable income is rounded down to the 100 francs, as the tariff is defined
    per full 100 francs.
    """
    income = _check_amount(taxable_income, "taxable_income")
    income = math.floor(income / 100) * 100
    if income >= FEDERAL_FLAT_FROM_2026:
        tax = income * FEDERAL_FLAT_RATE
    elif income <= FEDERAL_TARIFF_SINGLE_2026[0][0]:
        tax = 0.0
    else:
        thresholds = [row[0] for row in FEDERAL_TARIFF_SINGLE_2026]
        i = bisect_right(thresholds, income) - 1
        start, base, rate_per_100 = FEDERAL_TARIFF_SINGLE_2026[i]
        tax = base + (income - start) * rate_per_100 / 100
    tax = round(tax, 2)
    return 0.0 if tax < FEDERAL_MIN_TAX else tax


def income_tax(gross: float, grid_gross: Sequence[float], grid_tax: Sequence[float]) -> float:
    """Annual tax for a gross salary, read from a commune's saved tax grid.

    The grid holds the FTA calculator's answer at fixed salary steps. Between two
    steps the tax is interpolated linearly. Below the lowest step, the line runs to
    (0, 0): no salary, no tax. Above the highest step there is no data, so this
    raises instead of guessing.
    """
    gross = _check_amount(gross, "gross")
    if len(grid_gross) != len(grid_tax):
        raise ValueError("grid_gross and grid_tax must have the same length")
    if len(grid_gross) == 0:
        raise ValueError("empty tax grid")
    points = sorted(zip(map(float, grid_gross), map(float, grid_tax)))
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if len(set(xs)) != len(xs):
        raise ValueError("tax grid has duplicated salary steps")
    if any(y < 0 for y in ys):
        raise ValueError("tax grid has a negative tax")
    if xs[0] > 0:
        xs.insert(0, 0.0)
        ys.insert(0, 0.0)
    if gross > xs[-1]:
        raise ValueError(f"gross salary {gross:,.0f} is above the highest grid step "
                         f"{xs[-1]:,.0f}; the tax there is unknown")
    i = bisect_right(xs, gross)
    if i >= len(xs):              # gross equals the last step exactly
        return ys[-1]
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) * (gross - x0) / (x1 - x0)


# ---------------------------------------------------------------------------
# Premium
# ---------------------------------------------------------------------------

def premium(monthly_premiums: Iterable[float], stat: str = "median") -> float:
    """Pick one monthly premium (CHF) out of all insurers' offers for one tariff cell.

    stat="min" is the cheapest insurer, stat="median" a typical one.
    """
    values = [_check_amount(v, "premium") for v in monthly_premiums]
    if not values:
        raise ValueError("no premiums for this commune and tariff")
    if stat == "min":
        return min(values)
    if stat == "median":
        return float(median(values))
    raise ValueError(f"stat must be 'min' or 'median', got {stat!r}")


# ---------------------------------------------------------------------------
# Disposable income
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MonthlyBudget:
    """All amounts in CHF per month."""

    gross: float
    social: float
    tax: float
    premium: float
    rent: float

    @property
    def net_salary(self) -> float:
        return self.gross - self.social - self.tax

    @property
    def disposable(self) -> float:
        return self.net_salary - self.premium - self.rent

    @property
    def rent_exceeds_net(self) -> bool:
        """True when rent alone eats the whole net salary; the app should warn."""
        return self.rent > self.net_salary


def disposable_income(gross_annual: float, tax_annual: float,
                      premium_monthly: float, rent_monthly: float,
                      rates: SocialRates = SOCIAL_RATES_2026) -> MonthlyBudget:
    """Monthly budget for one commune.

    Taxes are annual and paid in arrears; they are shown as a monthly average.
    The result can be negative: the caller decides how to display that.
    """
    gross = _check_amount(gross_annual, "gross_annual")
    tax = _check_amount(tax_annual, "tax_annual")
    prem = _check_amount(premium_monthly, "premium_monthly")
    rent = _check_amount(rent_monthly, "rent_monthly")
    social = social_contributions(gross, rates).total
    return MonthlyBudget(gross=gross / 12, social=social / 12, tax=tax / 12,
                         premium=prem, rent=rent)
