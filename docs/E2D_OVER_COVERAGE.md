# E2d: why do 90% promises cover 96–97% of test orders?

E1 calibrates every final policy to 90% coverage on the October–December 2017 orders, yet on the 2018 test orders every calibrated policy covers 96–97%. The README lists three candidate causes: delivery times changed, the test cohort rule (Olist's estimated date by 2018-07-23) selects fast orders, or the order mix changed. E2d separates them.

**Status and scope.**
- Exploratory and not registered. Run on 2026-12-20, after E1's results were known.
- E1 stays sealed. E2d reads E1's saved per-order promises (`outputs/e1/score/e_promises_per_order.csv.gz`), rebuilds the order population with the project's code (the E2c loader), and writes only under `outputs/e2d/`.
- Code: `e2d/over_coverage.py`, with unit tests in `e2d/tests/`.
- It uses the calibrated state rule (B1c). The rule promises one fixed number of days per customer state: the state's 90% quantile on the fitting rows plus the 6-day shift set on the calibration quarter. So the frozen promises can be laid over every purchase month, with every delivery known. The linear and HGB policies got their shifts (6.15 and 6.46 days) from the same quarter, but their predictions are saved for test orders only, so they are not traced month by month here.

![Coverage of the frozen state rule by purchase month, and the shift each month would have needed](../outputs/e2d/over_coverage.png)

## Results

1. **Most of the gap is faster delivery on the same routes.** Coverage of the calibrated state rule rises from 90.3% on the calibration quarter to 96.5% on the test orders, +6.2 points (95% range 5.7 to 6.7). Holding the mix of customer and seller states fixed, 5.6 of those points (5.1 to 6.1) remain. The median wait fell from 12 to 8 days, and the 90th percentile from 26 to 20. The 90th percentile fell in 9 of the 10 large states. Bahia is the exception (32 to 33 days).

2. **The calibration quarter was a slow one.** Month by month, the shift needed to reach 90% was 0 days in October 2017 and 8 days in each of November and December, the holiday peak. In April and May 2018 it was 1 and 2 days. E1's 6-day shift came from a quarter dominated by the holiday slowdown, and the test period did not repeat it. January to March 2018, which E1 did not use, was slower still (11 to 12 days in February and March).

3. **Order mix explains little.** Changes in the mix of customer states account for +0.6 points (0.5 to 0.7). Changes in the mix of customer × seller state pairs account for +0.8 (0.6 to 0.9).

4. **The cohort rule is not the main cause.** In April and May 2018 the estimated-date rule removes 11 of 13,812 purchases, and coverage there is already 95.5%. The rule does bite in June (5,732 of 6,167 purchases kept) and July (1,117 of 6,292). Those months reach 98.4%, and July's kept orders are 72% São Paulo against 44% in April. Without the rule, those months would be judged on the orders that happened to arrive before the data end, which favours fast orders too. So the rule's own share cannot be measured here.

| Change from the calibration quarter | Total | Mix (customer × seller state) | Within the same pairs | Other orders* |
|---|---|---|---|---|
| to the full test period | +6.2 (5.7, 6.7) | +0.8 (0.6, 0.9) | +5.6 (5.1, 6.1) | −0.1 |
| to April–May 2018 | +5.2 (4.7, 5.8) | +0.6 (0.4, 0.7) | +4.9 (4.4, 5.4) | −0.2 |

Points of coverage, 95% bootstrap ranges in brackets. *Orders in pairs seen in only one of the two periods (0.6% of calibration orders, 1.3% of test orders).

## Where the calibration window points the shift

The same formula on other windows, scored on the same test orders:

| Calibration window | Orders | Shift (days) | Test coverage | Mean promise (days) |
|---|---|---|---|---|
| Oct–Dec 2017, labels known on 2018-04-01 (E1) | 17,056 | 6 | 96.5% | 24.0 |
| Oct–Dec 2017, all labels | 17,063 | 6 | 96.5% | 24.0 |
| Apr–Jun 2017 (same season one year earlier) | 8,908 | 2 | 93.4% | 20.0 |
| Jul–Sep 2017 | 12,049 | 0 | 90.8% | 18.0 |
| Jan–Mar 2018, labels known on 2018-04-01 | 16,577 | 5 | 95.9% | 23.0 |
| Jan–Mar 2018, all labels | 20,384 | 10 | 98.0% | 28.0 |

E1's shift is not an artefact of unfinished deliveries at the freeze: with every label known, the October–December shift is still 6 days. The quarter chosen moves the shift from 0 to 10 days and test coverage from 90.8% to 98.0%. That spread is larger than any difference between the forecasting methods E1 compared. A window from the same season one year earlier would have landed at 93.4% with promises 4 days shorter.

This table is hindsight. The windows were compared after the test results were known. April–June 2017 also lies inside the rows the state quantiles were fitted on, which flatters its small shift. With one year of history, seasonality cannot be estimated properly. What the table supports is narrower: one calibration quarter can carry a seasonal shock into the next period. A rolling or season-matched calibration would need a new period to test, and the data end in 2018.

## Method

1. Rebuild the population with `e2c/cost_ratio.py`'s loader. Check, order by order, that the test orders, their waiting days and the B1c promises equal E1's saved file. Check that B1c equals the state rule's prediction plus 6 days in every state, that the calibration rows number 17,056, and that E1's formula on them gives 6 days. All checks pass (`summary.json`).
2. Lay the frozen per-state promises over every purchase month from January 2017 to July 2018. For each month, record the coverage and the shift E1's formula would have set on that month alone (`monthly_coverage.csv`). Months up to September 2017 are inside the fitting rows.
3. Split the change in coverage into mix and within parts with a symmetric shift-share over cells (customer state, then customer × seller state). Resample orders in each period 1,000 times for the ranges (`decomposition.csv`).
4. Rerun E1's formula (k = ⌈(n+1)·0.9⌉, shift = k-th smallest residual, round up after shifting) on other windows (`recalibration.csv`).

## Files

All under `outputs/e2d/`:

| File | Contents |
|---|---|
| `summary.json` | Headline numbers and the match checks |
| `monthly_coverage.csv` | By purchase month: orders, coverage of B1c, B0, B1 and Olist, median and 90th-percentile wait, São Paulo share, needed shift |
| `decomposition.csv` | Mix, within and other parts of the coverage change, with bootstrap ranges |
| `state_drift.csv` | Waiting days and coverage by large state, calibration quarter against test period |
| `recalibration.csv` | The shift and test coverage from each calibration window |
| `over_coverage.png` | The figure above |

Rerun from the repository root, with the nine Kaggle CSVs in `data/raw/` (about two minutes):

```bash
python e2d/over_coverage.py
```
