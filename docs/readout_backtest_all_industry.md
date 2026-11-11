# Trial-readout checklist backtest

3839 randomized Phase 2/3 readouts from 810 companies with a known outcome (3839 candidate trials, 3839 randomized, 3839 with posted p-values or stopped for futility). Base rate of meeting the primary endpoint: **58%**.

| Red flag | Trials with it | Met endpoint (with) | Met endpoint (without) | Fisher p |
|---|---|---|---|---|
| Placebo-prone indication | 660 | 52% | 59% | 0.002 |
| Subjective primary endpoint | 1616 | 59% | 57% | 0.221 |
| Fewer than 100 participants | 732 | 42% | 61% | 0.000 |
| Two or more primary outcomes | 1066 | 61% | 56% | 0.007 |
| Company had no earlier win | 1324 | 51% | 61% | 0.000 |

Red-flag count as a failure predictor: AUC **0.55** (0.5 = coin flip).

| Red flags | Trials | Met endpoint | With price data | Median excess return vs XBI | Mean |
|---|---|---|---|---|---|
| 0 | 773 | 64% | 0 | n/a | n/a |
| 1 | 1435 | 58% | 0 | n/a | n/a |
| 2 | 1047 | 55% | 0 | n/a | n/a |
| 3+ | 584 | 50% | 0 | n/a | n/a |

Exploratory (not part of the checklist, not pre-registered):

| Trait | Trials with it | Met (with) | Met (without) |
|---|---|---|---|
| oncology | 609 | 48% | 59% |
| double_blind | 3235 | 58% | 54% |
| placebo_controlled | 3034 | 58% | 57% |
| phase3 | 2404 | 67% | 42% |

Caveats: outcome labels come from posted results, and sponsors post failures less often, so the base rate is likely too high. Registry records are current versions, so endpoint switching cannot be checked (that needs AACT snapshots). Prices exist only for companies that still trade. Several trials from one company are not independent.
