# Trial-readout checklist backtest

214 randomized Phase 2/3 readouts from 62 companies with a known outcome (864 candidate trials, 575 randomized, 214 with posted p-values or stopped for futility). Base rate of meeting the primary endpoint: **58%**.

| Red flag | Trials with it | Met endpoint (with) | Met endpoint (without) | Fisher p |
|---|---|---|---|---|
| Placebo-prone indication | 36 | 58% | 58% | 1.000 |
| Subjective primary endpoint | 83 | 60% | 56% | 0.670 |
| Fewer than 100 participants | 54 | 50% | 61% | 0.203 |
| Two or more primary outcomes | 65 | 55% | 59% | 0.653 |
| Company had no earlier win | 112 | 51% | 66% | 0.037 |

Red-flag count as a failure predictor: AUC **0.57** (0.5 = coin flip).

| Red flags | Trials | Met endpoint | With price data | Median excess return vs XBI | Mean |
|---|---|---|---|---|---|
| 0 | 26 | 69% | 20 | +5.3% | +11.0% |
| 1 | 81 | 62% | 67 | +5.2% | +17.2% |
| 2 | 61 | 54% | 46 | -15.3% | -15.3% |
| 3+ | 46 | 50% | 33 | -7.5% | -7.3% |

Stock move from 10 days before to 120 days after primary completion, vs XBI (166 readouts with prices): median **-0.4%** when the trial met its endpoint, **-9.2%** when it missed.

Caveats: outcome labels come from posted results, and sponsors post failures less often, so the base rate is likely too high. Registry records are current versions, so endpoint switching cannot be checked (that needs AACT snapshots). Prices exist only for companies that still trade. Several trials from one company are not independent.
