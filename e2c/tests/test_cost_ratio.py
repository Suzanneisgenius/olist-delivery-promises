"""Unit tests for the E2c helpers on small made-up inputs (no Olist data needed).
Run from the repository root:  python -m pytest e2c/tests -q"""
import numpy as np
import pandas as pd
import pytest

from e2c.cost_ratio import K_MAX, cheapest_level, design, lateness_table, prices, star_cost


def test_lateness_table_counts_days_late_and_caps_them():
    # Order 1 is 1 day late, order 2 arrives on the promised day, order 3 is 20 days late (counted as 15+).
    mean_days, shares = lateness_table(np.array([3, 5, 10]), np.array([4, 5, 30]))
    assert mean_days == pytest.approx(6.0)
    assert len(shares) == K_MAX + 1
    assert shares[0] == shares[1] == shares[K_MAX] == pytest.approx(1 / 3)
    assert shares.sum() == pytest.approx(1.0)


def test_star_cost_adds_promised_days_and_late_penalty():
    L = np.zeros(K_MAX + 1)
    L[1], L[2] = 0.5, 1.0
    shares = np.zeros(K_MAX + 1)
    shares[0], shares[2] = 0.75, 0.25            # a quarter of orders are two days late
    assert star_cost(20.0, shares, 0.01, L) == pytest.approx(0.01 * 20 + 0.25 * 1.0)


def test_cheapest_level_picks_the_lowest_cost():
    L = np.r_[0.0, np.full(K_MAX, 2.0)]
    on_time = lambda p: np.r_[p, 1 - p, np.zeros(K_MAX - 1)]   # share on time, rest one day late
    tables = {0.80: (10.0, on_time(0.80)), 0.90: (12.0, on_time(0.90)), 0.99: (30.0, on_time(0.99))}
    # cost = 0.12 * days + 2 * share late: 1.6, 1.64, 3.62
    assert cheapest_level(tables, 0.12, L) == 0.80
    assert cheapest_level(tables, 0.05, L) == 0.90  # cheaper days favour the longer promise: 0.9, 0.8, 1.52


def test_design_builds_spare_and_late_columns():
    r = pd.DataFrame({"wait": [10, 12, 30], "late": [-3, 2, 18],
                      "month": ["2017-01", "2017-01", "2017-02"], "state": ["SP", "RJ", "SP"]})
    X = design(r)
    assert X.spare.tolist() == [3.0, 0.0, 0.0]
    assert X.late2.tolist() == [0.0, 1.0, 0.0]
    assert X[f"late{K_MAX}+"].tolist() == [0.0, 0.0, 1.0]
    assert X.const.tolist() == [1.0, 1.0, 1.0]


def test_prices_recovers_costs_and_flattens_dips():
    rng = np.random.default_rng(1)
    n = 5000
    late = rng.integers(-20, 25, n)
    r = pd.DataFrame({"wait": rng.integers(1, 40, n), "late": late, "month": "2017-01", "state": "SP"})
    X = design(r)
    true_L = np.r_[0.0, np.linspace(0.4, 2.0, K_MAX - 1), 1.8]   # the 15+ group dips below day 14
    beta = {"const": 4.5, "wait": -0.02, "spare": 0.005,
            **{f"late{k}": -true_L[k] for k in range(1, K_MAX)}, f"late{K_MAX}+": -true_L[K_MAX]}
    y = X[list(beta)].to_numpy() @ np.array(list(beta.values()))
    p = prices(X.to_numpy(), y, list(X.columns))
    assert p["c"] == pytest.approx(0.02)
    assert p["spare"] == pytest.approx(0.005)
    assert p["L_raw"][K_MAX] == pytest.approx(1.8)
    assert p["L"][K_MAX] == pytest.approx(2.0)            # flattened to the day-14 level
    assert np.all(np.diff(p["L"]) >= 0)
