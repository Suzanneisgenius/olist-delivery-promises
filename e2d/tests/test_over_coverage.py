"""Unit tests for the E2d helpers (no data needed)."""
import numpy as np
import pytest

from e2d.over_coverage import e1_promise, e1_shift, split


def test_shift_is_the_kth_residual():
    # 9 residuals 0..8: k = ceil(10 * 0.9) = 9, so the shift is the 9th smallest, 8.
    wait = np.arange(9) + 10.0
    assert e1_shift(wait, np.full(9, 10.0)) == 8.0
    with pytest.raises(ValueError):
        e1_shift(np.array([1.0]), np.array([0.0]))           # k = 2 > n = 1


def test_promise_shifts_first_and_rounds_last():
    assert list(e1_promise(np.array([15.0, 15.2, -8.0]), 6.0)) == [21, 22, 1]


def test_split_adds_up_and_isolates_each_part():
    cov_a = np.array([1, 1, 0, 1, 0, 0], float)
    cell_a = np.array(["x", "x", "x", "y", "y", "y"])
    # Same cells and rates, more orders in the better cell: all mix, no within.
    cov_b = np.array([1, 1, 0, 1, 1, 0, 1, 0, 0], float)
    cell_b = np.array(["x"] * 6 + ["y"] * 3)
    r = split(cov_a, cell_a, cov_b, cell_b)
    assert r["within"] == pytest.approx(0.0)
    assert r["mix"] == pytest.approx(r["total"]) and r["total"] > 0
    # Same weights, higher rates: all within, no mix.
    r = split(cov_a, cell_a, np.ones(6), cell_a)
    assert r["mix"] == pytest.approx(0.0)
    assert r["within"] + r["mix"] + r["outside"] == pytest.approx(r["total"])
    # A cell seen in only one period goes to "outside".
    r = split(cov_a, cell_a, np.array([1.0, 0.0, 1.0]), np.array(["x", "x", "z"]))
    assert r["mix"] + r["within"] + r["outside"] == pytest.approx(r["total"])
    assert r["outside"] != 0
