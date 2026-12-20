"""
E2c, part 2. Score E1's frozen policies with the cost measured in part 1.

E1 decided between policies with a registered bar: a model replaces the state rule only if it promises at least one
day less with no more than one point less coverage. Part 1 (e2c/cost_ratio.py) priced a promised day and each day of
lateness in review stars. This script puts every E1 policy on that one scale, on the same 19,950 test orders.

Two standards, both post hoc:
  1. Average cost. Cost per order, in days of waiting = promised days + stars lost to lateness / stars per waiting day.
     Each policy is compared with the retained state rule on the same orders; the 95% range comes from 2,000 paired
     bootstrap resamples of orders, with the part-1 prices held at their estimates. Halving and doubling the price of
     a promised day checks the main pricing assumption.
  2. A floor for every large state. A national average can hide a state where buyers are often late, so each policy
     also reports how many customer states with at least 300 test orders fall below 90% on time, and the lowest one.

Inputs (read only): outputs/e1/score/e_promises_per_order.csv.gz (E1's saved per-order promises) and
outputs/e2c/summary.json (part 1's prices). Outputs: outputs/e2c/e1_policies_*.csv and e1_policies_summary.json.
No raw data is needed. Usage, from the repository root:
  python e2c/e1_policies.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
K_MAX = 15            # same grouping as part 1: late days 1..14, then 15 or more
N_BOOT = 2000
SEED = 0
STATE_MIN_ORDERS = 300
FLOOR = 0.90

# E1's per-order file: column -> (name used on the diagnostics page, registered as an E1 policy?)
POLICIES = {
    "stage7_B0_promise":            ("Retained state rule", True),
    "B1c@0.90|promise":             ("State rule, calibrated", True),
    "Cstar@0.90|promise":           ("Linear quantile regression", True),
    "Dstar@0.90|promise":           ("Gradient boosting (HGB)", True),
    "olist_promise":                ("Olist's promise", True),
    "B1@0.90|promise":              ("State rule, before calibration", False),
    "Cstar@0.90|promise_unshifted": ("Linear, before calibration", False),
    "Dstar@0.90|promise_unshifted": ("HGB, before calibration", False),
}
REFERENCE = "stage7_B0_promise"


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--repo", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=ROOT / "outputs/e2c")
    return p.parse_args()


def order_cost(promise: np.ndarray, wait: np.ndarray, c: float, L: np.ndarray) -> np.ndarray:
    """Cost of each order in days of waiting: every promised day costs one day; an order k days late also costs
    L(k) stars, turned into days by dividing by c (stars lost per day of waiting)."""
    k = np.clip(wait - promise, 0, K_MAX)
    return promise + L[k] / c


def pinball(promise: np.ndarray, wait: np.ndarray, ratio: float = 9.0) -> np.ndarray:
    """E1's own scoring rule written in days: a late day costs `ratio` spare days."""
    return ratio * np.clip(wait - promise, 0, None) + np.clip(promise - wait, 0, None)


def main() -> None:
    a = args()
    a.out.mkdir(parents=True, exist_ok=True)
    e = pd.read_csv(a.repo / "outputs/e1/score/e_promises_per_order.csv.gz")
    prices = json.loads((a.repo / "outputs/e2c/summary.json").read_text())
    c = prices["c_stars_per_waiting_day"]
    L = np.array([prices["L_stars_by_days_late"][str(k)] for k in range(K_MAX + 1)])
    wait = e.actual_days.to_numpy().astype(int)
    states = e.customer_state
    large = states.value_counts()[lambda n: n >= STATE_MIN_ORDERS].index

    rng = np.random.default_rng(SEED)
    draws = rng.integers(0, len(wait), (N_BOOT, len(wait)))     # the same resamples for every policy
    ref = {s: order_cost(e[REFERENCE].to_numpy(), wait, c * s, L) for s in (0.5, 1.0, 2.0)}

    rows, by_state = [], []
    for col, (name, registered) in POLICIES.items():
        p = e[col].to_numpy().astype(int)
        cost = order_cost(p, wait, c, L)
        diff = cost - ref[1.0]
        boot = diff[draws].mean(axis=1)
        on_time = pd.Series(wait <= p).groupby(states.to_numpy()).mean().loc[large]
        rows.append({
            "policy": name, "registered_in_e1": registered, "source_column": col,
            "mean_promised_days": p.mean(), "on_time": float(np.mean(wait <= p)),
            "cost_days": cost.mean(),
            "cost_vs_retained": diff.mean(),
            "cost_vs_retained_lo95": float(np.quantile(boot, 0.025)),
            "cost_vs_retained_hi95": float(np.quantile(boot, 0.975)),
            "cost_vs_retained_half_price": (order_cost(p, wait, c * 0.5, L) - ref[0.5]).mean(),
            "cost_vs_retained_double_price": (order_cost(p, wait, c * 2.0, L) - ref[2.0]).mean(),
            "pinball_9to1_days": pinball(p, wait).mean(),
            "large_states": len(large), "large_states_below_90": int((on_time < FLOOR).sum()),
            "lowest_state": on_time.idxmin(), "lowest_state_on_time": float(on_time.min()),
        })
        by_state += [{"policy": name, "state": st, "orders": int((states == st).sum()), "on_time": float(v)}
                     for st, v in on_time.items()]

    table = pd.DataFrame(rows)
    table.to_csv(a.out / "e1_policies_cost.csv", index=False)
    pd.DataFrame(by_state).to_csv(a.out / "e1_policies_by_state.csv", index=False)

    registered = table[table.registered_in_e1].set_index("policy")
    summary = {
        "orders": int(len(wait)),
        "prices_from": "outputs/e2c/summary.json",
        "cheapest_registered_policy": registered.cost_days.idxmin(),
        "registered": registered[["mean_promised_days", "on_time", "cost_days", "cost_vs_retained",
                                  "cost_vs_retained_lo95", "cost_vs_retained_hi95",
                                  "large_states_below_90"]].round(4).to_dict(orient="index"),
        "cheapest_overall": table.set_index("policy").cost_days.idxmin(),
        "note": "post hoc; 95% ranges from paired bootstrap over orders with part-1 prices fixed",
    }
    (a.out / "e1_policies_summary.json").write_text(json.dumps(summary, indent=2, default=float))
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(table[["policy", "registered_in_e1", "mean_promised_days", "on_time", "cost_days", "cost_vs_retained",
                     "cost_vs_retained_lo95", "cost_vs_retained_hi95", "cost_vs_retained_half_price",
                     "cost_vs_retained_double_price", "pinball_9to1_days", "large_states_below_90",
                     "lowest_state", "lowest_state_on_time"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
