# Backtest on the 2022 biotech universe (run 2026-11-10)

Universe: the 192 Nasdaq/NYSE companies with SIC 2834/2836 that filed a 10-K in Jan-Mar 2022 with public
float of at least $25M and mentioned clinical trials (`test_sets/biotech_universe_2022_full.csv`, built by `python -m analysis.universe`).
By Nov 2026: 107 active, 46 acquired, 24 reverse mergers, 9 bankrupt, 6 delisted.
Scored quarterly from 2022-04 to 2025-10 using only data public at each date; model weights were not
fitted to this data.

## Findings

Score quintiles, re-ranked at each date (score_ex_market):

| Quintile | Median 180-day excess return vs SPY | Beat SPY | Failed within 1 year |
|---|---|---|---|
| Bottom 20% | -38% | 24% | 13.3% |
| 2nd | -24% | 33% | 7.7% |
| Middle | -14% | 39% | 3.1% |
| 4th | -15% | 37% | 1.3% |
| Top 20% | -10% | 38% | 2.5% |

- The score separates likely losers well (bottom quintile: worst returns, 5x the failure rate of the top)
  but does not tell the top three quintiles apart. Use it as a risk screen, not a stock picker.
- By category (rank correlation with excess return): financial +0.14, pipeline +0.13, market +0.09,
  regulatory -0.02 (no signal). Management is a constant placeholder.
- Acquisitions are not predicted (AUC 0.46).
- Returns cover only the 129 companies with a Yahoo price history; acquired and failed companies have no
  prices without a Tiingo key, so the return figures still lean toward survivors.

---

## Full report: backtest calibration (180-day horizon)

Observations: 2410 (with complete forward returns: 1784)

- Rank correlation of score vs excess return (pooled): **+0.18**
- Top-half minus bottom-half excess return, mean over dates: **+3.3%** (positive on 73.3% of 15 dates)

| As of | Spearman |
|---|---|
| 2022-04-01 | +0.19 |
| 2022-07-01 | +0.19 |
| 2022-10-01 | +0.16 |
| 2023-01-01 | +0.02 |
| 2023-04-01 | +0.14 |
| 2023-07-01 | +0.20 |
| 2023-10-01 | +0.11 |
| 2024-01-01 | +0.24 |
| 2024-04-01 | +0.36 |
| 2024-07-01 | +0.26 |
| 2024-10-01 | +0.27 |
| 2025-01-01 | +0.15 |
| 2025-04-01 | +0.07 |
| 2025-07-01 | +0.33 |
| 2025-10-01 | +0.25 |

| Score bucket | n | Mean excess return | Beat SPY | Approval next | CRL/hold next |
|---|---|---|---|---|---|
| <45 | 1025 | -4.9% | 30.7% | 1.4% | 1.7% |
| 45-55 | 640 | +0.5% | 37.4% | 3.0% | 1.7% |
| 55-70 | 591 | -4.1% | 36.0% | 5.9% | 4.6% |
| 70-85 | 153 | -7.6% | 34.4% | 21.6% | 4.6% |
| 85+ | 1 | +38.7% | 100.0% | 0.0% | 0.0% |

## Company fates within the window (score_ex_market)

191 companies, 2410 observations; 135 failures (bankrupt, delisted, reverse merger) and 160 acquisitions followed an observation.

- Failure AUC (low score -> failed; 0.5 = coin flip): **0.73** (first date only, one row per company: 0.70)
- Acquisition AUC (high score -> acquired): **0.46**

| Score bucket | Observations | Companies | Failed next | Acquired next |
|---|---|---|---|---|
| <45 | 904 | 132 | 10.6% | 8.3% |
| 45-55 | 674 | 130 | 3.7% | 4.3% |
| 55-70 | 683 | 108 | 1.6% | 6.6% |
| 70-85 | 149 | 28 | 2.0% | 7.4% |

Caveats: ClinicalTrials.gov records are current versions, not historical snapshots; price returns only cover companies with a price history (delisted names need a Tiingo key); observations of one company at several dates are not independent. This is a sanity check, not proof of predictive power.
