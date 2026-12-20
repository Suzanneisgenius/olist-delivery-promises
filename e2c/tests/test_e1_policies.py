"""Unit tests for E2c part 2 on small made-up inputs. Run from the repository root:  python -m pytest e2c/tests -q"""
import numpy as np
import pytest

from e2c.e1_policies import K_MAX, order_cost, pinball


def test_order_cost_adds_promised_days_and_lateness_in_days_of_waiting():
    L = np.zeros(K_MAX + 1)
    L[2], L[K_MAX] = 1.0, 3.0
    promise, wait = np.array([10, 10, 10]), np.array([8, 12, 40])   # early, 2 days late, 30 days late (15+)
    got = order_cost(promise, wait, c=0.5, L=L)
    assert got.tolist() == pytest.approx([10.0, 10.0 + 1.0 / 0.5, 10.0 + 3.0 / 0.5])


def test_pinball_counts_late_days_nine_times():
    promise, wait = np.array([10, 10]), np.array([7, 12])
    assert pinball(promise, wait).tolist() == [3, 18]
    assert pinball(promise, wait, ratio=1).tolist() == [3, 2]
