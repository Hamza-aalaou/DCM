"""Known-answer tests for src/income.py.

Every expected value below was worked out by hand from the published rates and
tariff (the arithmetic is written next to it), not by running the code.
"""

from __future__ import annotations

import math

import pytest

from src.income import (
    MonthlyBudget,
    disposable_income,
    federal_income_tax,
    income_tax,
    lpp_coordinated_salary,
    premium,
    social_contributions,
)

# ---------------------------------------------------------------------------
# Social contributions (rates 2026: AVS/AI/APG 5.3 %, AC 1.1 % up to 148,200,
# LPP 3.5 % of coordinated salary, NBU 0.4 % up to 148,200)
# ---------------------------------------------------------------------------


def test_social_contributions_80k():
    s = social_contributions(80_000)
    assert s.avs_ai_apg == pytest.approx(4_240.00)   # 80,000 x 5.3 %
    assert s.ac == pytest.approx(880.00)             # 80,000 x 1.1 %
    assert s.lpp == pytest.approx(1_873.90)          # (80,000 - 26,460) x 3.5 %
    assert s.nbu == pytest.approx(320.00)            # 80,000 x 0.4 %
    assert s.total == pytest.approx(7_313.90)


def test_social_contributions_above_ceilings():
    s = social_contributions(200_000)
    assert s.avs_ai_apg == pytest.approx(10_600.00)  # AVS has no ceiling
    assert s.ac == pytest.approx(1_630.20)           # 148,200 x 1.1 %
    assert s.lpp == pytest.approx(6_073.90)          # (200,000 - 26,460) x 3.5 %, no cap (as FTA)
    assert s.nbu == pytest.approx(592.80)            # 148,200 x 0.4 %
    assert s.total == pytest.approx(18_896.90)       # 10,600 + 1,630.20 + 6,073.90 + 592.80


def test_lpp_legal_cap_option():
    from dataclasses import replace
    from src.income import SOCIAL_RATES_2026
    capped = replace(SOCIAL_RATES_2026, lpp_cap_at_upper_limit=True)
    assert social_contributions(200_000, capped).lpp == pytest.approx(2_249.10)  # (90,720 - 26,460) x 3.5 %


def test_lpp_below_entry_threshold_is_zero():
    assert lpp_coordinated_salary(20_000) == 0.0     # below 22,680
    assert social_contributions(20_000).lpp == 0.0


def test_lpp_minimum_coordinated_salary():
    # 25,000 - 26,460 is negative, so the legal minimum of 3,780 applies
    assert lpp_coordinated_salary(25_000) == pytest.approx(3_780)
    assert social_contributions(25_000).lpp == pytest.approx(132.30)


# ---------------------------------------------------------------------------
# Federal tax, single person, tariff 2026 (OPFr, in force 1.1.2026)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("taxable, expected", [
    (50_000, 400.80),     # 229.20 + (50,000 - 43,500) x 2.64 %
    (100_000, 2_684.35),  # 1,502.95 + (100,000 - 82,100) x 6.60 %
    (150_000, 7_075.55),  # 6,140.55 + (150,000 - 141,500) x 11.00 %
])
def test_federal_tax_hand_calculated(taxable, expected):
    assert federal_income_tax(taxable) == pytest.approx(expected, abs=0.005)


def test_federal_tax_zero_below_threshold():
    assert federal_income_tax(0) == 0.0
    assert federal_income_tax(15_200) == 0.0


def test_federal_tax_under_25_francs_not_collected():
    assert federal_income_tax(17_000) == 0.0                         # 1,800 x 0.77 % = 13.86
    assert federal_income_tax(20_000) == pytest.approx(36.96)        # 4,800 x 0.77 %


def test_federal_tax_rounds_income_down_to_100():
    assert federal_income_tax(50_099) == federal_income_tax(50_000)


def test_federal_tax_flat_rate_at_top():
    assert federal_income_tax(1_000_000) == pytest.approx(115_000)   # 11.5 % of everything


def test_federal_tariff_is_continuous_at_thresholds():
    # The base amount of each bracket equals the end of the bracket below (to 5 cents).
    for income in [33_200, 43_500, 58_000, 76_200, 82_100, 108_900, 141_500, 185_100]:
        below = federal_income_tax(income - 100)
        at = federal_income_tax(income)
        assert 0 <= at - below <= 15  # one step of 100 CHF at the highest rate below 13.2 %


# ---------------------------------------------------------------------------
# Tax from the commune grid (linear interpolation)
# ---------------------------------------------------------------------------

GRID_X = [40_000, 60_000, 80_000, 100_000]
GRID_Y = [4_000, 8_000, 13_000, 19_000]


def test_income_tax_on_grid_point_is_exact():
    assert income_tax(60_000, GRID_X, GRID_Y) == 8_000


def test_income_tax_between_points_is_linear():
    assert income_tax(70_000, GRID_X, GRID_Y) == pytest.approx(10_500)  # halfway 8,000 -> 13,000


def test_income_tax_below_grid_runs_to_zero():
    assert income_tax(20_000, GRID_X, GRID_Y) == pytest.approx(2_000)
    assert income_tax(0, GRID_X, GRID_Y) == 0


def test_income_tax_last_point():
    assert income_tax(100_000, GRID_X, GRID_Y) == 19_000


def test_income_tax_above_grid_raises():
    with pytest.raises(ValueError, match="above the highest grid step"):
        income_tax(100_001, GRID_X, GRID_Y)


def test_income_tax_accepts_unsorted_grid():
    assert income_tax(70_000, GRID_X[::-1], GRID_Y[::-1]) == pytest.approx(10_500)


@pytest.mark.parametrize("xs, ys", [([], []), ([1, 2], [1]), ([1, 1], [1, 2]), ([1], [-1])])
def test_income_tax_rejects_bad_grids(xs, ys):
    with pytest.raises(ValueError):
        income_tax(1, xs, ys)


# ---------------------------------------------------------------------------
# Premium
# ---------------------------------------------------------------------------

def test_premium_min_and_median():
    offers = [520.0, 500.0, 560.0]
    assert premium(offers, "min") == 500.0
    assert premium(offers, "median") == 520.0
    assert premium([400.0, 500.0], "median") == 450.0


def test_premium_errors():
    with pytest.raises(ValueError, match="no premiums"):
        premium([])
    with pytest.raises(ValueError, match="stat"):
        premium([1.0], "mean")


# ---------------------------------------------------------------------------
# Disposable income: two profiles worked out on paper
# ---------------------------------------------------------------------------

def test_disposable_profile_a():
    # gross 80,000/yr, tax 10,000/yr, premium 400/month, rent 1,500/month
    # social = 7,313.90 (see test above)
    # (80,000 - 7,313.90 - 10,000) / 12 = 62,686.10 / 12 = 5,223.84
    # 5,223.84 - 400 - 1,500 = 3,323.84
    b = disposable_income(80_000, 10_000, 400, 1_500)
    assert b.net_salary == pytest.approx(5_223.84, abs=0.01)
    assert b.disposable == pytest.approx(3_323.84, abs=0.01)
    assert not b.rent_exceeds_net


def test_disposable_profile_b():
    # gross 60,000, tax 8,000, premium 450, rent 2,000
    # social = 3,180 + 660 + (60,000 - 26,460) x 3.5 % + 240 = 3,180 + 660 + 1,173.90 + 240 = 5,253.90
    # (60,000 - 5,253.90 - 8,000) / 12 = 46,746.10 / 12 = 3,895.51
    # 3,895.51 - 450 - 2,000 = 1,445.51
    b = disposable_income(60_000, 8_000, 450, 2_000)
    assert b.social * 12 == pytest.approx(5_253.90)
    assert b.disposable == pytest.approx(1_445.51, abs=0.01)


def test_parts_add_up():
    b = disposable_income(95_000, 14_000, 480, 1_900)
    assert b.gross - b.social - b.tax - b.premium - b.rent == pytest.approx(b.disposable)


def test_negative_result_is_kept_and_flagged():
    b = disposable_income(40_000, 3_000, 400, 4_000)
    assert b.disposable < 0
    assert b.rent_exceeds_net


# ---------------------------------------------------------------------------
# Monotonicity and edge cases
# ---------------------------------------------------------------------------

def test_higher_salary_never_lowers_disposable_income():
    previous = -math.inf
    for gross in range(0, 100_001, 2_500):
        tax = income_tax(gross, GRID_X, GRID_Y)
        d = disposable_income(gross, tax, 400, 1_500).disposable
        assert d >= previous, f"disposable income fell at {gross}"
        previous = d


def test_higher_salary_never_lowers_federal_tax():
    taxes = [federal_income_tax(x) for x in range(0, 900_001, 500)]
    assert all(a <= b for a, b in zip(taxes, taxes[1:]))


def test_more_rent_lowers_result_by_same_amount():
    a = disposable_income(80_000, 10_000, 400, 1_500).disposable
    b = disposable_income(80_000, 10_000, 400, 1_750).disposable
    assert a - b == pytest.approx(250)


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf")])
def test_invalid_salary_rejected(bad):
    with pytest.raises(ValueError):
        disposable_income(bad, 0, 400, 1_500)
    with pytest.raises(ValueError):
        social_contributions(bad)


@pytest.mark.parametrize("bad", [None, "80000", True])
def test_non_numeric_salary_rejected(bad):
    with pytest.raises(TypeError):
        social_contributions(bad)


def test_negative_rent_or_premium_rejected():
    with pytest.raises(ValueError, match="rent"):
        disposable_income(80_000, 10_000, 400, -1)
    with pytest.raises(ValueError, match="premium"):
        disposable_income(80_000, 10_000, -1, 1_500)


def test_zero_salary_gives_zero_social_and_tax():
    b = disposable_income(0, income_tax(0, GRID_X, GRID_Y), 400, 0)
    assert b.social == 0 and b.tax == 0
    assert isinstance(b, MonthlyBudget)
