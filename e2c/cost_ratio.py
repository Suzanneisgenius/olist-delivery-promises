"""
E2c. How much worse is a late day than a spare day? Reading the cost ratio off Olist's review scores.

Exploratory study, not registered, run after E1's results were known. E1 stays sealed: this script reads the
project's code, outputs/qa/stage1_facts.json and outputs/stage7/orders/evaluation_promises.csv, and writes only
under outputs/e2c/. Write-up: docs/E2C_COST_RATIO.md.

E1 aims every promise at 90% coverage. Under the simplified loss on the diagnostics page (view 04),
that target means a late day costs as much as nine spare days (9:1), because 9 / (9 + 1) = 0.90.
The 9 was set, not measured. This script measures it, using what buyers actually did: the star
rating they left.

The idea in four steps
  1. Rebuild the stage-3/stage-7 order population with the project's own code, so every order,
     delivery time and state-rule promise here is identical to stage 7 (checked below).
  2. Regress each order's star rating on
       - waiting days        (the order took one day longer AND was promised one day longer),
       - spare days          (same delivery time, but promised one day longer than needed),
       - one flag per day late (1, 2, ..., 14, 15+),
     with purchase-month and customer-state effects so that slow regions or busy months do not
     pass for lateness.
     This gives two prices in stars:
       c    = stars lost per extra day of waiting  -> the price of promising one more day
       L(k) = stars lost when an order is k days late
  3. With those prices, every promise has a cost in stars. Try the state rule at every coverage
     level from 70% to 99.5% and find the level that costs least. A coverage level q matches a
     late:spare ratio of q / (1 - q), so the cheapest level IS the ratio the data imply.
  4. Two cross-checks: the ratio Olist's own promises imply (from how often Olist was on time),
     and whether the state rule still beats Olist's promise under every ratio from 3:1 to 40:1.

Why every review, not only reviews written after delivery
  Olist emails the review survey when the parcel arrives or when the promised date passes,
  whichever comes first. So most buyers of late orders answer BEFORE the parcel arrives
  (7 in 10 late orders in this population have only such a review), angry. The project's stage-1 "primary" review keeps only
  reviews answered after delivery, which would throw away most of the anger this study is about.
  Here each order uses its latest review (`review_score_latest`, also built by the project).

Key assumption, stated plainly
  Reviews only see buyers who bought. A longer promise mainly costs at checkout (some buyers walk
  away), which no rating records. So the price of one promised day is set equal to the price of one
  day of waiting, c. If a promised day actually hurts more than that, the cheapest coverage level
  is lower; if less, it is higher. The script reruns everything with c halved and doubled.

Usage, from the repository root, with the nine Kaggle CSVs in data/raw/ (as for docs/REPRODUCE_E1.md):
  python e2c/cost_ratio.py                      # writes outputs/e2c/
  python e2c/cost_ratio.py --raw <folder> --out <folder>
Needs the project's dependencies; matplotlib is optional and only draws the figure.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------- settings
FREEZE = pd.Timestamp("2018-04-01")      # stage 7: rules are fitted with what was known on this day
CAL_A_FROM = pd.Timestamp("2017-10-01")  # stage 7 calibration window A starts here
CAL_A_TO = pd.Timestamp("2018-01-01")
K_MAX = 15                               # late days 1..14 get their own flag; 15 or more share one
LEVELS = np.round(np.arange(0.70, 0.9951, 0.0025), 4)   # coverage levels tried for the state rule
RATIOS = [3, 4, 6, 9, 12, 15, 19, 24, 30, 40]           # late:spare ratios for the pinball check
N_BOOT = 200                             # bootstrap resamples for the uncertainty ranges
SEED = 0


ROOT = Path(__file__).resolve().parents[1]


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--repo", type=Path, default=ROOT, help="repository root (default: this checkout)")
    p.add_argument("--raw", type=Path, default=ROOT / "data/raw", help="folder with the nine Olist CSVs")
    p.add_argument("--out", type=Path, default=ROOT / "outputs/e2c", help="where the results go")
    return p.parse_args()


# ---------------------------------------------------------------- 1. the stage-7 population
def load_population(repo: Path, raw: Path):
    """Build the order mart exactly as stage 1 does, then keep the stage-3 model population."""
    sys.path.insert(0, str(repo / "src"))
    from olist_analytics.io import load_all
    from olist_analytics.mart import build_orders_mart
    from olist_analytics.features import model_population
    from olist_analytics.date_policy import (required_days, olist_promise_days,
                                             state_quantile_policy, apply_state_policy)

    mart, _, _ = build_orders_mart(load_all(raw))
    cohort = json.loads((repo / "outputs/qa/stage1_facts.json").read_text())["cohort_proposal"]["selected"]
    pop, _ = model_population(mart, cohort["first_week"], cohort["last_week"])

    # Whole calendar days, the project's on-time rule: on time  <=>  wait <= promise.
    pop = pop.assign(
        wait=required_days(pop),                     # purchase day -> delivery day
        olist=olist_promise_days(pop),               # purchase day -> Olist's estimated day
        state=pop.customer_state_reported,
        month=pop.order_purchase_timestamp.dt.to_period("M").astype(str),
        stars=pop.review_score_latest,               # NaN when the order has no review at all
    )
    pop["late"] = pop.wait - pop.olist               # > 0 late, <= 0 on time (minus = days early)

    # The same three row groups stage 7 uses.
    P, D = pop.order_purchase_timestamp, pop.order_delivered_customer_date
    train = pop[(P < CAL_A_TO) & (D < FREEZE)]       # fit + calibration A: what the state rule learns from
    cal_a = pop[(P >= CAL_A_FROM) & (P < CAL_A_TO) & (D < FREEZE)]
    evaluation = pop[P >= FREEZE]

    def state_rule(level: float, rows: pd.DataFrame) -> np.ndarray:
        """Stage 7's B0: each state's `level` quantile of waiting days on the training rows."""
        rule = state_quantile_policy(train.wait, train.state, level, 300)
        return apply_state_policy(rule, rows.state).to_numpy()

    # Check: the rebuilt orders and promises are stage 7's, order for order.
    s7 = pd.read_csv(repo / "outputs/stage7/orders/evaluation_promises.csv").set_index("order_id")
    olist_level = round(float((cal_a.wait <= cal_a.olist).mean()), 4)      # 0.9126 in stage 7
    s7 = s7.loc[evaluation.order_id]
    checks = {
        "evaluation orders identical to stage 7": set(s7.index) == set(evaluation.order_id),
        "waiting days identical to stage 7": bool((s7.required_days.to_numpy() == evaluation.wait.to_numpy()).all()),
        "Olist promise identical to stage 7": bool((s7.Olist_promise.to_numpy() == evaluation.olist.to_numpy()).all()),
    }
    for name, lvl in [("0.90", 0.90), ("0.95", 0.95), ("olist_matched", olist_level)]:
        checks[f"state rule at {name} identical to stage 7"] = bool(
            (state_rule(lvl, evaluation) == s7[f"B0_state_quantile_{name}"].to_numpy()).all())
    assert all(checks.values()), checks
    return pop, train, evaluation, state_rule, olist_level, checks


# ---------------------------------------------------------------- 2. prices from the reviews
def design(r: pd.DataFrame, controls: bool = False) -> pd.DataFrame:
    """Columns of the regression. Holding the others fixed:
         wait   +1 = delivered one day later and promised one day later (no surprise either way)
         spare  +1 = same delivery, promised one day longer than needed
         lateK     = the order arrived K days after the promise (compared with arriving on the day)
    Month and state columns soak up slow regions and busy months."""
    late = r.late.to_numpy()
    cols = {"const": np.ones(len(r)), "wait": r.wait.to_numpy(float), "spare": np.clip(-late, 0, None).astype(float)}
    for k in range(1, K_MAX):
        cols[f"late{k}"] = (late == k).astype(float)
    cols[f"late{K_MAX}+"] = (late >= K_MAX).astype(float)
    if controls:   # robustness: what is in the box (bulky or pricey orders may both ship slowly and rate differently)
        for col in ["items_price_sum", "items_freight_sum", "weight_g_sum"]:
            cols[f"log_{col}"] = np.log1p(r[col].fillna(r[col].median()).to_numpy(float))
        cols["n_item_lines"] = r.n_item_lines.to_numpy(float)
    fixed = pd.get_dummies(r[["month", "state"]], drop_first=True, dtype=float)
    return pd.concat([pd.DataFrame(cols, index=r.index), fixed], axis=1)


def prices(X: np.ndarray, y: np.ndarray, names: list[str]) -> dict:
    """Least squares, then read off c (cost of a waiting day) and L(k) (cost of k days late).
    L is made non-decreasing: once an order is late, being later never makes a buyer happier,
    so a dip in L (a few dozen noisy orders at 15+ days) is flattened to the level before it."""
    b = pd.Series(np.linalg.lstsq(X, y, rcond=None)[0], index=names)
    L = np.r_[0.0, [-b[f"late{k}"] for k in range(1, K_MAX)], -b[f"late{K_MAX}+"]]
    return {"c": -b["wait"], "spare": b["spare"], "L_raw": L, "L": np.maximum.accumulate(L)}


# ---------------------------------------------------------------- 3. the cheapest coverage level
def lateness_table(promise: np.ndarray, wait: np.ndarray) -> tuple[float, np.ndarray]:
    """Mean promised days, and the share of orders that are 0, 1, ..., 15+ days late."""
    k = np.clip(wait - promise, 0, K_MAX)
    return float(promise.mean()), np.bincount(k, minlength=K_MAX + 1) / len(k)


def star_cost(mean_days: float, late_shares: np.ndarray, c: float, L: np.ndarray) -> float:
    """Cost per order in stars: c for every promised day, plus L(k) when the order is k days late.
    (Dividing by c turns it into 'equivalent days of waiting', which is easier to read.)"""
    return c * mean_days + float(late_shares @ L)


def cheapest_level(tables: dict, c: float, L: np.ndarray) -> float:
    costs = {lvl: star_cost(d, s, c, L) for lvl, (d, s) in tables.items()}
    return min(costs, key=costs.get)


# ---------------------------------------------------------------- main
def main() -> None:
    a = args()
    a.out.mkdir(parents=True, exist_ok=True)
    pop, train, evaluation, state_rule, olist_level, checks = load_population(a.repo, a.raw)
    reviewed = pop[pop.stars.notna()]
    late_orders = pop[pop.late > 0]

    # How the survey timing hides late anger from post-delivery-only reviews.
    before = late_orders.review_score_latest.notna() & late_orders.review_score_primary.isna()
    facts = {"population_orders": len(pop), "orders_with_a_review": len(reviewed),
             "late_orders": len(late_orders),
             "late_orders_reviewed_only_before_delivery": int(before.sum()),
             "train_orders": len(train), "evaluation_orders": len(evaluation), "checks": checks}

    # Stars by days relative to the promise (the picture behind the regression).
    bins = [-999, -15, -8, -4, -1, 0, 1, 2, 3, 4, 5, 6, 7, 14, 999]
    labels = ["15+ early", "8-14 early", "4-7 early", "1-3 early", "on the day", "1 late", "2 late", "3 late",
              "4 late", "5 late", "6 late", "7 late", "8-14 late", "15+ late"]
    by_late = (reviewed.groupby(pd.cut(reviewed.late, bins, labels=labels), observed=True).stars
               .agg(orders="size", mean_stars="mean", share_1_2_stars=lambda s: (s <= 2).mean()).reset_index())
    by_late.to_csv(a.out / "stars_by_days_late.csv", index=False)

    # Main prices, then the same model on variations (robustness).
    X = design(reviewed)
    main = prices(X.to_numpy(), reviewed.stars.to_numpy(float), list(X.columns))

    # Promise tables for every level, on training rows (to choose) and evaluation rows (to check).
    tab_train = {lvl: lateness_table(state_rule(lvl, train), train.wait.to_numpy()) for lvl in LEVELS}
    tab_eval = {lvl: lateness_table(state_rule(lvl, evaluation), evaluation.wait.to_numpy()) for lvl in LEVELS}
    olist_eval = lateness_table(evaluation.olist.to_numpy(), evaluation.wait.to_numpy())

    def summarise(p: dict, c_scale: float = 1.0) -> dict:
        c = p["c"] * c_scale
        q_train, q_eval = cheapest_level(tab_train, c, p["L"]), cheapest_level(tab_eval, c, p["L"])
        return {"c_stars_per_waiting_day": c, "spare_day_stars": p["spare"],
                "L1_first_late_day": p["L"][1], "L_plateau_7plus": float(p["L"][7:].mean()),
                "first_late_day_vs_waiting_day": p["L"][1] / c,
                "cheapest_level_train": q_train, "implied_ratio_train": q_train / (1 - q_train),
                "cheapest_level_eval": q_eval, "implied_ratio_eval": q_eval / (1 - q_eval)}

    rob = [{"variant": "main: latest review, month + state effects", **summarise(main)},
           {"variant": "promised day priced at half a waiting day", **summarise(main, 0.5)},
           {"variant": "promised day priced at twice a waiting day", **summarise(main, 2.0)}]
    variants = {
        "only reviews answered after delivery (stage-1 primary)":
            pop[pop.review_score_primary.notna()].assign(stars=lambda d: d.review_score_primary),
        "orders bought before 2018-04-01 only": reviewed[reviewed.order_purchase_timestamp < FREEZE],
        "plus price, freight, weight and item count": reviewed,
    }
    for name, r in variants.items():
        Xv = design(r, controls=name.startswith("plus"))
        rob.append({"variant": name, **summarise(prices(Xv.to_numpy(), r.stars.to_numpy(float), list(Xv.columns)))})
    pd.DataFrame(rob).to_csv(a.out / "robustness.csv", index=False)

    # Bootstrap: resample reviewed orders, refit, recompute. 2.5% and 97.5% points = 95% range.
    rng = np.random.default_rng(SEED)
    Xa, ya, names, boot = X.to_numpy(), reviewed.stars.to_numpy(float), list(X.columns), []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(ya), len(ya))
        boot.append(summarise(prices(Xa[i], ya[i], names)))
    boot = pd.DataFrame(boot)
    boot.to_csv(a.out / "bootstrap_draws.csv", index=False)
    ci = lambda col: [float(boot[col].quantile(0.025)), float(boot[col].quantile(0.975))]

    # Cost of each policy on the evaluation orders, under the prices from the reviews.
    c, L = main["c"], main["L"]
    q_star = rob[0]["cheapest_level_train"]
    rows = [("Olist promise", olist_eval), ("State rule at 0.90 (E1's 9:1)", tab_eval[0.90]),
            (f"State rule at {q_star:.4f} (cheapest by the reviews)", tab_eval[q_star])]
    rows.append(("State rule at Olist's level (0.9126)", lateness_table(state_rule(olist_level, evaluation),
                                                                          evaluation.wait.to_numpy())))
    policy = pd.DataFrame([{"policy": n, "mean_promised_days": d, "on_time": s[0],
                            "stars_lost_per_order": star_cost(d, s, c, L),
                            "cost_in_waiting_days": star_cost(d, s, c, L) / c} for n, (d, s) in rows])
    policy.to_csv(a.out / "policy_costs_evaluation.csv", index=False)

    # Cost curve over levels (for the figure).
    curve = pd.DataFrame([{"level": lvl, "train_cost_waiting_days": star_cost(*tab_train[lvl], c, L) / c,
                           "eval_cost_waiting_days": star_cost(*tab_eval[lvl], c, L) / c,
                           "eval_mean_days": tab_eval[lvl][0], "eval_on_time": tab_eval[lvl][1][0]} for lvl in LEVELS])
    curve.to_csv(a.out / "cost_by_level.csv", index=False)

    # Cross-check 1: the ratio Olist's own promises imply, by purchase quarter.
    q = pop.assign(quarter=pop.order_purchase_timestamp.dt.to_period("Q").astype(str))
    olist_q = (q.groupby("quarter").apply(lambda g: pd.Series({"orders": len(g), "on_time": (g.late <= 0).mean()}),
                                          include_groups=False).reset_index())
    olist_q["implied_ratio"] = olist_q.on_time / (1 - olist_q.on_time)
    olist_q.to_csv(a.out / "olist_implied_ratio_by_quarter.csv", index=False)

    # Cross-check 2: pinball cost (ratio:1 per late day vs spare day) of the state rule tuned to each
    # ratio, against Olist's fixed promise, on the evaluation orders. Same scoring rule as E1 at 9:1.
    w = evaluation.wait.to_numpy()
    pin = lambda p, r: float(np.mean(r * np.clip(w - p, 0, None) + np.clip(p - w, 0, None)))
    sens = []
    for r in RATIOS:
        lvl = r / (r + 1)
        p = state_rule(lvl, evaluation)
        sens.append({"ratio": r, "level": lvl, "state_rule_days": p.mean(), "state_rule_on_time": (w <= p).mean(),
                     "state_rule_cost": pin(p, r), "olist_cost": pin(evaluation.olist.to_numpy(), r),
                     "state_rule_cheaper": pin(p, r) < pin(evaluation.olist.to_numpy(), r)})
    pd.DataFrame(sens).to_csv(a.out / "ratio_sensitivity.csv", index=False)

    summary = {**facts,
               "c_stars_per_waiting_day": c, "c_95": ci("c_stars_per_waiting_day"),
               "spare_day_stars": main["spare"], "spare_95": ci("spare_day_stars"),
               "L_stars_by_days_late": dict(enumerate(np.round(L, 4).tolist())),
               "first_late_day_vs_waiting_day": rob[0]["first_late_day_vs_waiting_day"],
               "first_late_day_ratio_95": ci("first_late_day_vs_waiting_day"),
               "cheapest_level_train": q_star, "cheapest_level_train_95": ci("cheapest_level_train"),
               "implied_ratio_train": rob[0]["implied_ratio_train"], "implied_ratio_train_95": ci("implied_ratio_train"),
               "cheapest_level_eval": rob[0]["cheapest_level_eval"], "implied_ratio_eval": rob[0]["implied_ratio_eval"],
               "olist_level_cal_a": olist_level, "olist_implied_ratio_cal_a": olist_level / (1 - olist_level)}
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2, default=float))
    figure(by_late, curve, policy, q_star, a.out / "cost_ratio.png")
    print(json.dumps(summary, indent=2, default=float))


def figure(by_late: pd.DataFrame, curve: pd.DataFrame, policy: pd.DataFrame, q_star: float, path: Path) -> None:
    """Left: average stars by days relative to the promise. Right: cost of the state rule by coverage level."""
    try:
        import matplotlib
    except ImportError:
        print("matplotlib is not installed: tables written, figure skipped")
        return
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, muted, line, accent = "#1f2328", "#59636e", "#d0d7de", "#0b5cad"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": line, "axes.labelcolor": muted, "xtick.color": muted,
                         "ytick.color": muted, "axes.spines.top": False, "axes.spines.right": False})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.6), gridspec_kw={"width_ratios": [1.25, 1]})

    x = np.arange(len(by_late))
    ax1.plot(x, by_late.mean_stars, color=accent, lw=2, marker="o", ms=4)
    ax1.axvline(4.5, color=line, lw=1)
    ax1.text(4.4, 1.55, "early", ha="right", color=muted)
    ax1.text(4.6, 1.55, "late", ha="left", color=muted)
    ticks = ["-15+", "-14..-8", "-7..-4", "-3..-1", "0", "1", "2", "3", "4", "5", "6", "7", "8..14", "15+"]
    ax1.set_xticks(x, ticks, fontsize=7, rotation=45)
    ax1.set_xlabel("days after the promised date (minus = early)")
    ax1.set_ylim(1.4, 4.6)
    ax1.set_ylabel("average stars")
    ax1.set_title("Stars by arrival vs. promised date", loc="left", color=ink, fontsize=10)
    ax1.grid(axis="y", color=line, lw=0.5)

    shown = curve[(curve.level >= 0.80) & (curve.level <= 0.99)]          # the region that matters
    ax2.plot(shown.level * 100, shown.train_cost_waiting_days, color=accent, lw=2)
    best = curve.loc[curve.level == q_star].iloc[0]
    ax2.plot([q_star * 100], [best.train_cost_waiting_days], "o", color=accent, ms=6)
    ax2.annotate(f"cheapest: {q_star * 100:.1f}%", (q_star * 100, best.train_cost_waiting_days),
                 xytext=(0, -10), textcoords="offset points", ha="center", va="top", color=ink)
    ax2.set_ylim(best.train_cost_waiting_days - 1.5, shown.train_cost_waiting_days.max() + 0.5)
    ax2.axvline(90, color=line, lw=1, ls="--")
    ax2.text(90.2, ax2.get_ylim()[1], "E1 9:1 (90%)", va="top", color=muted, fontsize=8)
    ax2.set_xlabel("coverage level the state rule aims for (%)")
    ax2.set_ylabel("cost per order, in days of waiting")
    ax2.set_title("Cost of the state rule, orders before April 2018", loc="left", color=ink, fontsize=10)
    ax2.grid(axis="y", color=line, lw=0.5)
    fig.tight_layout()
    fig.savefig(path, dpi=200)


if __name__ == "__main__":
    main()
