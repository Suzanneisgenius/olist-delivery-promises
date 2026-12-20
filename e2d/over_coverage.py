"""
E2d. Why do E1's calibrated promises cover 96-97% of test orders when they aim at 90%?

Exploratory study, not registered, run after E1's results were known. E1 stays sealed: this script reads
E1's saved per-order promises (outputs/e1/score/e_promises_per_order.csv.gz), rebuilds the order population
with the project's own code (the same loader as E2c), and writes only under outputs/e2d/.
Write-up: docs/E2D_OVER_COVERAGE.md.

The README lists three candidate causes:
  (a) delivery times changed between the calibration quarter and the test period;
  (b) the test cohort keeps only orders whose Olist estimated date falls by 2018-07-23;
  (c) the order mix changed.

The state rule makes these separable. It promises one fixed number of days per customer state
(B1c = the state's 90% quantile on the fitting rows plus the 6-day shift set on the calibration
quarter), so the frozen promises can be laid over every purchase month, with every delivery known.

Steps
  1. Rebuild the population. Check that the test orders, their waiting days and the per-state
     promises match E1's saved file order for order, and that E1's shift formula gives 6 days again.
  2. Coverage of the frozen promises by purchase month, January 2017 to July 2018, and the shift
     each month would have needed to land on 90%.
  3. Split the coverage change from the calibration quarter to the test period into a mix part and
     a within part: first over customer states, then over customer x seller states. Paired
     bootstrap ranges.
  4. Recompute the shift on other calibration windows with E1's formula and score each on the
     test orders.

Usage, from the repository root, with the nine Kaggle CSVs in data/raw/ (as for docs/REPRODUCE_E1.md):
  python e2d/over_coverage.py                      # writes outputs/e2d/
  python e2d/over_coverage.py --raw <folder> --out <folder>
Needs the project's dependencies; matplotlib is optional and only draws the figure.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from e2c.cost_ratio import load_population  # noqa: E402  (same population as E2c and stage 7)

# ---------------------------------------------------------------- settings (from config/date_model_e1.yaml)
Q = 0.90
FREEZE = pd.Timestamp("2018-04-01")      # E1's decision time; C rows count only if delivered before it
C_FROM, C_TO = pd.Timestamp("2017-10-01"), pd.Timestamp("2018-01-01")
E1_SHIFT = 6.0                           # the shift E1 froze for B1c (outputs/e1/posthoc_m4/rounding_rules.csv)
STATE_MIN_ORDERS = 300                   # large states: at least this many test orders
N_BOOT = 1000
SEED = 0
E_FILE = "outputs/e1/score/e_promises_per_order.csv.gz"


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--repo", type=Path, default=ROOT, help="repository root (default: this checkout)")
    p.add_argument("--raw", type=Path, default=ROOT / "data/raw", help="folder with the nine Olist CSVs")
    p.add_argument("--out", type=Path, default=ROOT / "outputs/e2d", help="where the results go")
    return p.parse_args()


# ---------------------------------------------------------------- E1's calibration formula
def e1_shift(wait: np.ndarray, pred: np.ndarray, q: float = Q) -> float:
    """config/date_model_e1.yaml: s_i = y_i - yhat_i, k = ceil((n + 1) q), shift = s_(k)."""
    s = np.sort(np.asarray(wait, float) - np.asarray(pred, float))
    k = math.ceil((len(s) + 1) * q)
    if k > len(s):
        raise ValueError("k > n: too few rows to calibrate")
    return float(s[k - 1])


def e1_promise(pred: np.ndarray, shift: float) -> np.ndarray:
    """Shift first, round last: max(1, ceil(yhat + shift)), with E1's 1e-9 guard."""
    return np.maximum(1, np.ceil(np.asarray(pred, float) + shift - 1e-9)).astype(int)


# ---------------------------------------------------------------- mix / within split
def split(cov_a: np.ndarray, cell_a: np.ndarray, cov_b: np.ndarray, cell_b: np.ndarray) -> dict:
    """Change in coverage from period a to period b, split over cells (symmetric shift-share).

    Only cells seen in both periods enter the split; `outside` is the part of the change carried by the
    other orders. mix + within + outside = total change.
    """
    cells = np.intersect1d(np.unique(cell_a), np.unique(cell_b))
    ia, ib = np.isin(cell_a, cells), np.isin(cell_b, cells)
    idx_a, idx_b = np.searchsorted(cells, cell_a[ia]), np.searchsorted(cells, cell_b[ib])
    n_a, n_b = np.bincount(idx_a, minlength=len(cells)), np.bincount(idx_b, minlength=len(cells))
    r_a = np.bincount(idx_a, cov_a[ia], len(cells)) / n_a
    r_b = np.bincount(idx_b, cov_b[ib], len(cells)) / n_b
    w_a, w_b = n_a / n_a.sum(), n_b / n_b.sum()
    mix = float(((w_b - w_a) * (r_a + r_b) / 2).sum())
    within = float(((r_b - r_a) * (w_a + w_b) / 2).sum())
    total = float(cov_b.mean() - cov_a.mean())
    return {"total": total, "mix": mix, "within": within, "outside": total - mix - within,
            "share_of_orders_in_common_cells_a": float(ia.mean()), "share_of_orders_in_common_cells_b": float(ib.mean())}


def boot_split(cov_a, cell_a, cov_b, cell_b, rng: np.random.Generator, n: int = N_BOOT) -> pd.DataFrame:
    rows = []
    for _ in range(n):
        a = rng.integers(0, len(cov_a), len(cov_a))
        b = rng.integers(0, len(cov_b), len(cov_b))
        rows.append(split(cov_a[a], cell_a[a], cov_b[b], cell_b[b]))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- main
def main() -> None:
    a = args()
    a.out.mkdir(parents=True, exist_ok=True)
    pop, _, evaluation, _, _, checks = load_population(a.repo, a.raw)

    # Frozen per-state numbers from E1's saved file: each is one value per customer state.
    e1 = pd.read_csv(a.repo / E_FILE)
    per_state = e1.groupby("customer_state").agg(
        B1_pred=("B1@0.90|pred", "first"), B1c=("B1c@0.90|promise", "first"),
        B0=("stage7_B0_promise", "first"), n_e1=("order_id", "size"))
    for col in ["B1@0.90|pred", "B1c@0.90|promise", "stage7_B0_promise"]:
        assert (e1.groupby("customer_state")[col].nunique() == 1).all(), f"{col} is not one value per state"

    pop = pop.join(per_state[["B1_pred", "B1c", "B0"]], on="state")
    assert pop[["B1_pred", "B1c", "B0"]].notna().all().all(), "a state without a frozen promise"
    P, D = pop.order_purchase_timestamp, pop.order_delivered_customer_date

    # Step 1 checks: the rebuilt test orders carry E1's waiting days and promises, order for order.
    ev = pop[P >= FREEZE].set_index("order_id")
    e1i = e1.set_index("order_id").loc[ev.index]
    c_rows = pop[(P >= C_FROM) & (P < C_TO) & (D < FREEZE)]
    checks.update({
        "test orders identical to E1": set(ev.index) == set(e1.order_id),
        "waiting days identical to E1": bool((ev.wait.to_numpy() == e1i.actual_days.to_numpy()).all()),
        "B1c promises identical to E1": bool((ev.B1c.to_numpy() == e1i["B1c@0.90|promise"].to_numpy()).all()),
        "B1c = B1 prediction + E1 shift": bool((e1_promise(per_state.B1_pred, E1_SHIFT) == per_state.B1c).all()),
        "calibration rows: 17,056 as in E1": len(c_rows) == 17056,
        "E1 formula on calibration rows gives 6 days": e1_shift(c_rows.wait, c_rows.B1_pred) == E1_SHIFT,
    })
    assert all(checks.values()), checks

    pop["cov_B1c"] = (pop.wait <= pop.B1c).astype(float)
    pop["cov_B0"] = (pop.wait <= pop.B0).astype(float)
    pop["cov_B1"] = (pop.wait <= pop.B1_pred).astype(float)
    pop["cov_olist"] = (pop.wait <= pop.olist).astype(float)
    pop["resid"] = pop.wait - pop.B1_pred

    # Step 2: month by month, every delivery known.
    def segment(m: str) -> str:
        if m < "2017-07":
            return "F0 (fit)"
        if m < "2017-10":
            return "V (fit)"
        if m < "2018-01":
            return "C (calibration)"
        if m < "2018-04":
            return "2018 Q1 (not used by E1)"
        return "E (test)"

    monthly = pop.groupby("month").agg(
        orders=("order_id", "size"), coverage_B1c=("cov_B1c", "mean"), coverage_B0=("cov_B0", "mean"),
        coverage_B1_unshifted=("cov_B1", "mean"), coverage_olist=("cov_olist", "mean"),
        median_wait=("wait", "median"), p90_wait=("wait", lambda w: float(np.quantile(w, 0.9))),
        share_SP=("state", lambda s: float((s == "SP").mean())))
    monthly["needed_shift"] = pop.groupby("month").apply(lambda g: e1_shift(g.wait, g.B1_pred))
    monthly.insert(0, "segment", [segment(m) for m in monthly.index])
    monthly.to_csv(a.out / "monthly_coverage.csv", float_format="%.4f")

    # Step 3: calibration quarter (E1's rows) -> test period, and -> April-May (barely touched by the cohort rule).
    rng = np.random.default_rng(SEED)
    c_rows = pop[(P >= C_FROM) & (P < C_TO) & (D < FREEZE)]
    targets = {"full test period": pop[P >= FREEZE],
               "April-May 2018": pop[(P >= FREEZE) & (P < pd.Timestamp("2018-06-01"))]}
    levels = {"customer state": lambda r: r.state.to_numpy(),
              "customer x seller state": lambda r: (r.state + "|" + r.seller_state.astype(str)).to_numpy()}
    split_rows = []
    for tname, t in targets.items():
        for lname, cell in levels.items():
            args_ = (c_rows.cov_B1c.to_numpy(), cell(c_rows), t.cov_B1c.to_numpy(), cell(t))
            point, boot = split(*args_), boot_split(*args_, rng)
            row = {"from": "calibration quarter (E1 rows)", "to": tname, "cells": lname,
                   "coverage_from": float(c_rows.cov_B1c.mean()), "coverage_to": float(t.cov_B1c.mean())}
            for k in ["total", "mix", "within", "outside"]:
                row[k] = point[k]
                row[f"{k}_lo"], row[f"{k}_hi"] = (float(x) for x in np.quantile(boot[k], [0.025, 0.975]))
            row["share_in_common_cells_from"] = point["share_of_orders_in_common_cells_a"]
            row["share_in_common_cells_to"] = point["share_of_orders_in_common_cells_b"]
            split_rows.append(row)
    decomposition = pd.DataFrame(split_rows)
    decomposition.to_csv(a.out / "decomposition.csv", index=False, float_format="%.4f")

    # Within-state drift for the large states.
    test = pop[P >= FREEZE]
    big = test.state.value_counts()
    big = big[big >= STATE_MIN_ORDERS].index
    drift = []
    for s in big:
        c, t = c_rows[c_rows.state == s], test[test.state == s]
        drift.append({"state": s, "promise_B1c": int(per_state.loc[s, "B1c"]),
                      "orders_calibration": len(c), "orders_test": len(t),
                      "median_wait_calibration": float(c.wait.median()), "median_wait_test": float(t.wait.median()),
                      "p90_wait_calibration": float(np.quantile(c.wait, 0.9)), "p90_wait_test": float(np.quantile(t.wait, 0.9)),
                      "coverage_calibration": float(c.cov_B1c.mean()), "coverage_test": float(t.cov_B1c.mean())})
    drift = pd.DataFrame(drift).sort_values("orders_test", ascending=False)
    drift.to_csv(a.out / "state_drift.csv", index=False, float_format="%.4f")

    # Step 4: the same formula on other calibration windows.
    windows = {
        "Oct-Dec 2017, labels known on 2018-04-01 (E1)": (P >= C_FROM) & (P < C_TO) & (D < FREEZE),
        "Oct-Dec 2017, all labels": (P >= C_FROM) & (P < C_TO),
        "Apr-Jun 2017 (same season one year earlier)": (P >= "2017-04-01") & (P < "2017-07-01"),
        "Jul-Sep 2017": (P >= "2017-07-01") & (P < "2017-10-01"),
        "Jan-Mar 2018, labels known on 2018-04-01": (P >= "2018-01-01") & (P < FREEZE) & (D < FREEZE),
        "Jan-Mar 2018, all labels": (P >= "2018-01-01") & (P < FREEZE),
    }
    am = targets["April-May 2018"]
    recal = []
    for name, mask in windows.items():
        rows = pop[mask]
        shift = e1_shift(rows.wait, rows.B1_pred)
        promise_t = e1_promise(test.B1_pred, shift)
        promise_am = e1_promise(am.B1_pred, shift)
        recal.append({"calibration_window": name, "orders": len(rows), "shift_days": shift,
                      "test_coverage": float((test.wait.to_numpy() <= promise_t).mean()),
                      "test_mean_days": float(promise_t.mean()),
                      "april_may_coverage": float((am.wait.to_numpy() <= promise_am).mean())})
    recal = pd.DataFrame(recal)
    recal.to_csv(a.out / "recalibration.csv", index=False, float_format="%.4f")

    # Summary.
    first = decomposition[(decomposition.to == "full test period") & (decomposition.cells == "customer state")].iloc[0]
    fine = decomposition[(decomposition.to == "full test period") & (decomposition.cells == "customer x seller state")].iloc[0]
    am_row = decomposition[(decomposition.to == "April-May 2018") & (decomposition.cells == "customer x seller state")].iloc[0]
    summary = {
        "note": "exploratory, post hoc; reads E1's saved promises; no E1 file changed",
        "checks": checks,
        "coverage_B1c": {"calibration_quarter": first.coverage_from, "test": first.coverage_to,
                         "april_may": am_row.coverage_to},
        "split_to_test_by_state": {k: first[k] for k in ["total", "mix", "mix_lo", "mix_hi", "within", "within_lo", "within_hi"]},
        "split_to_test_by_state_x_seller_state": {k: fine[k] for k in ["total", "mix", "mix_lo", "mix_hi", "within",
                                                                        "within_lo", "within_hi", "outside"]},
        "split_to_april_may_by_state_x_seller_state": {k: am_row[k] for k in ["total", "mix", "within", "outside"]},
        "median_wait": {"calibration_quarter": float(c_rows.wait.median()), "test": float(test.wait.median())},
        "p90_wait": {"calibration_quarter": float(np.quantile(c_rows.wait, 0.9)), "test": float(np.quantile(test.wait, 0.9))},
        "recalibration": recal.set_index("calibration_window")[["shift_days", "test_coverage", "test_mean_days"]].to_dict("index"),
        "n_boot": N_BOOT, "seed": SEED,
    }
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2, default=float) + "\n")
    figure(monthly, a.out / "over_coverage.png")

    print(monthly.round(3).to_string())
    print(decomposition.round(4).to_string())
    print(drift.round(3).to_string())
    print(recal.round(4).to_string())


def figure(monthly: pd.DataFrame, path: Path) -> None:
    """Left: coverage of the frozen promises by purchase month. Right: the shift each month needed."""
    try:
        import matplotlib
    except ImportError:
        print("matplotlib is not installed: tables written, figure skipped")
        return
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, muted, line, accent, second = "#1f2328", "#59636e", "#d0d7de", "#0b5cad", "#8c959f"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": line, "axes.labelcolor": muted, "xtick.color": muted,
                         "ytick.color": muted, "axes.spines.top": False, "axes.spines.right": False})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.6))
    x = np.arange(len(monthly))
    labels = [m[2:] for m in monthly.index]                     # "17-01"
    for ax in (ax1, ax2):
        for seg, colour in [("C (calibration)", "#eef3f9"), ("E (test)", "#f3f4f6")]:
            idx = np.flatnonzero(monthly.segment.to_numpy() == seg)
            ax.axvspan(idx[0] - 0.5, idx[-1] + 0.5, color=colour, lw=0)
        ax.set_xticks(x[::2], labels[::2], fontsize=7, rotation=45)
        ax.set_xlabel("purchase month")
        ax.grid(axis="y", color=line, lw=0.5)

    ax1.plot(x, monthly.coverage_B1c * 100, color=accent, lw=2, marker="o", ms=3)
    ax1.plot(x, monthly.coverage_olist * 100, color=second, lw=1.5)
    ax1.axhline(90, color=muted, lw=1, ls="--")
    ax1.text(x[-1] + 0.3, monthly.coverage_B1c.iloc[-1] * 100 + 0.3, "state rule\n(frozen)", color=accent, fontsize=8, va="bottom")
    ax1.text(x[-1] + 0.3, monthly.coverage_olist.iloc[-1] * 100 - 0.3, "Olist", color=second, fontsize=8, va="top")
    ax1.set_xlim(-0.5, len(x) + 2.5)
    ax1.set_ylabel("share delivered by the promised day (%)")
    ax1.set_title("Frozen promises, laid over every month", loc="left", color=ink, fontsize=10)

    ax2.plot(x, monthly.needed_shift, color=accent, lw=2, marker="o", ms=3)
    ax2.axhline(E1_SHIFT, color=muted, lw=1, ls="--")
    ax2.text(0, E1_SHIFT + 0.4, f"E1's shift: {E1_SHIFT:.0f} days", color=muted, fontsize=8)
    ax2.set_ylabel("days added to reach 90% that month")
    for ax in (ax1, ax2):                                      # name the two shaded periods
        top = ax.get_ylim()[1]
        for seg, name in [("C (calibration)", "calibration"), ("E (test)", "test")]:
            idx = np.flatnonzero(monthly.segment.to_numpy() == seg)
            ax.text((idx[0] + idx[-1]) / 2, top, name, ha="center", va="top", color=muted, fontsize=7)
    ax2.set_title("The shift each month would have needed", loc="left", color=ink, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=200)


if __name__ == "__main__":
    main()
