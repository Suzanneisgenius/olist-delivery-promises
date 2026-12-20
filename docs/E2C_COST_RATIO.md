# E2c: how much worse is a late day than a spare day?

E1 aims every promise at 90% coverage. Under the simplified loss on the diagnostics page (view 04), that target means a late day costs as much as nine spare days: 9 / (9 + 1) = 0.90. The 9 was set, not measured. E2c measures it from Olist's review scores.

**Status and scope.**
- Exploratory and not registered. Run on 2026-12-09, after E1's results were known.
- E1 stays sealed. E2c reads the project's code, `outputs/qa/stage1_facts.json` and `outputs/stage7/orders/evaluation_promises.csv`, and writes only under `outputs/e2c/`.
- Part 2 was added on 2026-12-20. It reads only E1's saved per-order promises (`outputs/e1/score/e_promises_per_order.csv.gz`) and the part-1 prices.
- Code: `e2c/cost_ratio.py` (part 1) and `e2c/e1_policies.py` (part 2), with unit tests in `e2c/tests/`.

![Stars by arrival against the promised date, and the state rule's cost by coverage level](../outputs/e2c/cost_ratio.png)

## Results

| | Estimate | 95% range |
|---|---|---|
| Stars lost per extra day of waiting (the price of promising one more day) | 0.016 | 0.014 – 0.018 |
| Stars lost when an order is 1 day late | 0.38 | |
| ... 3 days late | 1.37 | |
| ... 6 or more days late | about 2.2 (no further loss after that) | |
| First late day, in days of waiting | 24 | 16 – 33 |
| Cheapest coverage level for the state rule, orders before April 2018 | 92.25% | 90.75% – 93.75% |
| Ratio that level implies, q / (1 − q) | **12:1** | **9.8:1 – 15:1** |
| Cheapest coverage level on the 2018 test orders | 90.0%, i.e. exactly 9:1 | |

1. **A late day is not one fixed cost.** The first day late costs as much as 24 extra days of waiting. Stars keep falling until about six days late, then stop: by then the buyer is as unhappy as they will get.
2. **The reviews put the ratio close to E1's 9:1.** On the orders before April 2018, the cheapest level for the state rule is 92.25%. That is 12:1, with a 95% range of 9.8:1 to 15:1. On the 2018 test orders, the cheapest level is exactly 90%. The cost curve is flat near its minimum:
   - every level from 90.75% to 94% costs within a quarter of a day of waiting of the cheapest;
   - 90% costs 0.33 days more than the cheapest.
3. **The state rule beats Olist's promise.** On the 19,950 test orders, priced with the reviews, Olist's promise costs the equivalent of 29.0 days of waiting per order. The state rule at 90% costs 26.3, which is 2.7 days less. With a fixed ratio, the state rule tuned to that ratio is cheaper than Olist's promise at every ratio from 3:1 to 40:1.
4. **Olist's promises follow no steady ratio.** Its quarterly on-time rate implies anything from 6.7:1 (2018 Q1) to 33:1 (2018 Q3, a partial quarter of 1,085 orders).

## Part 2: E1's policies at the measured cost

E1 chose between policies with a registered bar: a model replaces the state rule only if it promises at least one day
less with no more than one point less coverage. Part 2 puts every E1 policy on the single cost scale from part 1, on
the same 19,950 test orders. It applies two post hoc standards:
- the average cost per order, in days of waiting;
- a floor of 90% on time in each customer state with at least 300 test orders (10 states).

The 95% ranges come from 2,000 paired bootstrap resamples of orders, with the part-1 prices held at their estimates.

| Policy | Days | On time | Cost, days of waiting | Against the retained rule (95% range) | Large states below 90% |
|---|---|---|---|---|---|
| Retained state rule | 20.31 | 93.9% | 26.29 | — | 1 of 10 (BA 88.2%) |
| Linear quantile regression | 22.45 | 96.2% | 26.47 | +0.18 (−0.03 to +0.39) | 0 |
| Gradient boosting (HGB) | 23.67 | 97.1% | 26.70 | +0.41 (+0.18 to +0.62) | 0 |
| State rule, calibrated | 23.99 | 96.5% | 27.63 | +1.33 (+1.15 to +1.52) | 0 |
| Olist's promise | 24.44 | 95.7% | 28.99 | +2.70 (+2.45 to +2.95) | 2 of 10 (lowest BA 84.6%) |
| *HGB before calibration (in E1's table, not a candidate)* | 17.21 | 91.1% | 25.58 | −0.72 (−0.96 to −0.47) | 4 of 10 (lowest ES 81.9%) |

1. **The decision holds on the measured cost.** The retained state rule is the cheapest policy E1 registered. Linear
   regression is within sampling noise of it. HGB, the calibrated state rule and Olist's promise each cost more, and
   their ranges exclude zero.
2. **The calibration shift, not the forecast, is what makes the models expensive.** Before E1's calibration shift, HGB costs 0.72
   days of waiting per order less than the retained rule. That uncalibrated version runs 4 of the 10 large states below
   90% on time (RJ 84.9%, ES 81.9%). An average-cost standard and a per-state floor pick different winners here, so a
   future study should register both before scoring.
3. **The ranking depends on the price of a promised day.** It holds at the estimated price and at twice that price.
   At half the price, the policies that promise more days become cheaper than the retained rule: HGB by 2.55, linear
   by 1.79 and the calibrated state rule by 1.02 days of waiting per order, while Olist's promise still costs 1.25
   more. Full figures: `outputs/e2c/e1_policies_cost.csv`.

## Method

1. **Population.** The stage-3/stage-7 order population is rebuilt with the project's own code: 83,063 orders, of which 19,950 are test orders. Orders, waiting days, Olist's promise and the state-rule promises at 0.90, 0.95 and Olist's level match stage 7 order for order. The script stops if they do not.
2. **Regression.** Each order's latest review score is regressed on:
   - waiting days: the order arrived one day later and was promised one day later;
   - spare days: same arrival, promised one day longer;
   - one flag per day late (1 to 14, and 15+);
   - purchase-month and customer-state effects.

   The late-day losses are made non-decreasing in days late.
3. **Every review counts.** Olist sends the survey once the promised date passes, so 4,180 of the 5,940 late orders (70%) were reviewed only before the parcel arrived. Stage 1's primary review keeps only reviews answered after delivery. That would hide most of the cost of lateness: that version gives 2.8:1 and is reported for comparison only.
4. **Pricing a promise.** Each promised day costs as much as one day of waiting. A late order also costs the stars lost at its number of days late. The state rule is tried at every level from 70% to 99.5% on the orders before April 2018, and the cheapest level q gives the ratio q / (1 − q). The 2018 test orders are scored the same way as a check.
5. **Uncertainty.** The 95% ranges come from 200 bootstrap resamples of the reviewed orders.

## Assumption and checks

Reviews record only buyers who placed an order. A long promise's main cost, buyers who leave at checkout, does not show up in them, so a promised day is priced like a day of waiting. The checks below vary that price and the data:

| Check | Cheapest level, orders before April 2018 | Implied ratio | Cheapest level, 2018 test orders |
|---|---|---|---|
| Main estimate | 92.25% | 12:1 | 90.0% |
| A promised day costs half a waiting day | 96.25% | 26:1 | 93.75% |
| A promised day costs twice a waiting day | 86.75% | 6.5:1 | 83.0% |
| Controls for price, freight, weight and item count | 93.0% | 13:1 | 90.0% |
| Prices estimated on orders before April 2018 only | 93.75% | 15:1 | 90.75% |
| Only reviews answered after delivery | 73.5% | 2.8:1 | 71.0% |

Two more limits:
- The late-day losses are measured against Olist's promise, the date buyers actually saw. They are applied to the state rule's promises as if buyers judged any promised date the same way.
- Like E1 and stage 7, E2c covers single-seller delivered orders inside the stage-1 cohort window.

## Files

All under `outputs/e2c/`:

| File | Contents |
|---|---|
| `summary.json` | Headline numbers and the stage-7 match checks |
| `stars_by_days_late.csv` | Average stars and share of 1–2 star reviews, by days relative to the promise |
| `robustness.csv` | The checks above |
| `policy_costs_evaluation.csv` | Olist against the state rule on the test orders, priced with the reviews |
| `cost_by_level.csv` | Cost of the state rule at every level |
| `ratio_sensitivity.csv` | Pinball cost of the state rule against Olist, at ratios from 3:1 to 40:1 |
| `olist_implied_ratio_by_quarter.csv` | The ratio Olist's on-time rate implies, by quarter |
| `bootstrap_draws.csv` | The 200 bootstrap draws |
| `cost_ratio.png` | The figure above |
| `e1_policies_cost.csv` | Part 2: every E1 policy on the measured cost, both prices, the 9:1 pinball cost and the state floor |
| `e1_policies_by_state.csv` | Part 2: on-time share by policy and large state |
| `e1_policies_summary.json` | Part 2: headline figures |

Rerun from the repository root, with the nine Kaggle CSVs in `data/raw/`. The rerun takes about 15 seconds; matplotlib is needed only for the figure.

```bash
python e2c/cost_ratio.py
python e2c/e1_policies.py    # part 2; needs no raw data
```

Run the unit tests:

```bash
python -m pytest e2c/tests -q
```
