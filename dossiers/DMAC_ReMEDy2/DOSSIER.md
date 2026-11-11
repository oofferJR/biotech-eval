# DiaMedica (DMAC): DM199 in acute ischemic stroke, ReMEDy2

*Research notes as of 2026-11-10, built only from public sources (listed at the end). Not investment advice.*

## Bottom line

- **The next event is not the result.** It is the interim analysis: an independent board looks at the first 200
  patients and either stops for futility or sets the final size at 300 to 728. Enrollment was at 85% of those 200
  on Aug 1, 2026. My estimate is that the decision lands around Q2 2027 (range Q1 to Q3 2027). The registry's
  "primary completion December 2026" is stale.
- **My probability that ReMEDy2 eventually meets its primary endpoint: about 15% (range 10 to 25%).**
  - Acute-stroke drugs have one of the worst records in medicine.
  - The trial is designed around a post-hoc subgroup of a 92-patient study that missed on efficacy.
  - The dose was changed after a safety hold.
  - The headline signal was on a different scale from the one this trial must hit.
- **The money problem comes first.**
  - Cash was $43.5M on June 30, 2026, against a burn of about $34M a year.
  - At 300 patients the trial has only about 42% power to detect a 10-point benefit. So a sample-size
    increase toward 728 is the likely interim outcome unless the early effect is large, and that size needs new
    money, most likely selling more stock and diluting holders.
- **The stock (about $9.70, roughly $520M market cap) is not only the stroke trial.** It rose nearly 3x from its
  March 2025 low alongside preeclampsia updates. This dossier does not assess preeclampsia.

## The trial

| | ReMEDy2 (NCT05065216) |
|---|---|
| Design | Phase 2/3 adaptive, randomized 1:1, double-blind, placebo-controlled |
| Patients | Acute ischemic stroke within 24 h, NIHSS 5-15, no large-vessel occlusion, no thrombectomy, pre-stroke mRS 0-1 |
| Drug | DM199 (rinvecalinase alfa, recombinant tissue kallikrein-1): IV 0.5 µg/kg (max 50 µg), then subcutaneous twice weekly to Day 21 |
| Primary endpoint | Excellent outcome, mRS 0-1 at Day 90 (dichotomized) |
| Size | Interim at 200 completers; final 300 to 728 by a pre-set rule |
| Started | Nov 2021; FDA clinical hold mid-2022 to June 2023 (hypotension) |
| Enrollment | About 170 by Aug 1, 2026 (85% of 200), after almost 5 years |

## What the earlier evidence actually shows

**ReMEDy1** was a Phase 2 with 92 patients in Australia, run 2018-2019. It was published in the
International Journal of Stroke in 2025.

- **Primary endpoint was safety.** Serious adverse events were *more* common on drug: 43.5% vs 31.1%. The 10-K
  calls the drug "generally safe and well tolerated".
- **Efficacy missed.** The paper reports no significant differences in mRS, NIHSS or Barthel at Day 90.
- **The rescue was a subgroup.** After excluding thrombectomy patients (46 of 91), the 10-K shows NIHSS 0-1 in 36% on drug vs
  14% on placebo (n = 25 vs 21). The company itself notes this is too small for statistical significance. The paper
  calls it a "tendency" in post hoc analyses.
- **The p = 0.012 signal has two names.** The company calls it "recurrent ischemic stroke": 0 of 46 vs 6 of 45. The paper
  calls the same six events "stroke-in-evolution", and four of the six placebo patients died. It is a small count, a
  secondary or post hoc measure, and labelled differently in different places.

**Chinese urinary kallikrein (Kailikang)** has been approved for stroke in China since 2005.

- Meta-analyses of Chinese RCTs report benefit:
  - 24 trials, 2,433 patients (J Evid Based Med 2012);
  - 16 trials, 1,326 patients (J Int Med Res 2020).
- **The evidence is weak:**
  - Most trials use soft "clinical efficacy" or NIHSS-change endpoints.
  - Only 2 of the 24 reported death or dependency at three months.
  - The authors call for "high-quality, large-scale" trials.
  - One 2022 meta-analysis of Kailikang plus tPA was retracted.
- **What it does support:** the mechanism is real in humans and the drug class is safe enough for routine use. It
  does not tell you the size of a benefit on mRS 0-1 in a Western trial.

**The field.**
- O'Collins et al. (Ann Neurol 2006) catalogued 1,026 experimental stroke treatments, 114 of which reached
  human trials, with essentially nothing beyond clot removal and clot-busting drugs succeeding since.
- Recent industry examples in our trial dataset missed: nerinetide (ESCAPE-NA1, n = 1,105, mRS 0-2) and intravenous
  glibenclamide (CHARM, n = 535).

## Checklist

**Mechanical red flags, validated in the backtest below:**

| Flag | ReMEDy2 | Note |
|---|---|---|
| Placebo-prone indication | No | |
| Fewer than 100 participants | No | |
| Company had no earlier randomized win | **Yes** | In 3,839 industry trials, sponsors without a prior win met their endpoint 51% vs 61% |
| Subjective endpoint / multiple primaries | No | These two flags did not predict failure anyway |

**Deep-dive flags (judgment, not yet backtested):**

| Question | Finding | Weight |
|---|---|---|
| Is the design built on a post-hoc subgroup? | Yes: the no-thrombectomy subgroup of a trial that missed | High |
| Did the dose change between the signal and the pivotal trial? | Yes: the IV dose was cut after hypotension. The company says the IV-bag switch had delivered more drug than intended, so ReMEDy1's real exposure is a back-calculation | High |
| Is the pivotal endpoint the one that showed the signal? | No: NIHSS 0-1 in the subgroup, mRS 0-1 now | Medium |
| Do press materials match the peer-reviewed paper? | Partly: "recurrent stroke" vs "stroke-in-evolution"; "well tolerated" vs SAEs 43.5% vs 31.1% | Medium |
| Is the trial powered for a realistic effect? | Not at 300 (see below) | High |
| Can the company fund the trial to its end? | Not at 728 without raising money | High |
| Is enrollment healthy? | No: about 170 patients in almost 5 years, a protocol change, sites added abroad | Medium |
| Supporting human evidence? | Yes, but low quality (Chinese RCTs with soft endpoints) | Medium (positive) |

## Statistics

Power to detect a benefit on mRS 0-1 (two-sided alpha 0.05), assuming 40% of placebo patients reach mRS 0-1. The
answer barely moves between 35% and 45%.

| True benefit | n = 300 | n = 728 |
|---|---|---|
| +5 points | 14% | 28% |
| +8 points | 29% | 59% |
| +10 points | 42% | 78% |
| +15 points | 75% | 98% |

Successful acute-stroke therapies other than reperfusion are rare. A realistic benefit for an adjunctive drug is 5 to 10 points.

- At 300 patients the trial is set up to miss unless the effect is large.
- Adaptive rules of this kind usually raise the sample size when the interim effect is "promising but not enough".
- So the most likely interim outcomes are a size increase (financing needed) or a futility stop.

## Timeline and money

| Item | Value |
|---|---|
| Cash, June 30, 2026 | $43.5M (down from $59.9M at Dec 31, 2025) |
| Operating burn, H1 2026 | $17.2M |
| Recent financing | Dec 2025: 1.5M shares at $8.10 to one healthcare fund via the ATM ($12.2M) |
| Shares outstanding | 53.9M (Mar 27, 2026) |
| Interim analysis (my estimate) | Q2 2027 (200th patient around Q4 2026 to Q1 2027, plus 90-day follow-up and the board's review) |
| Company's runway statement | "at least the next 12 months" from August 2026 |

## What would change my mind

- **Interim continues at or near 300 patients.** Under a pre-set rule that implies a large observed effect. That
  is the bull case and would raise my estimate a lot.
- **A blinded aggregate update** showing a pooled mRS 0-1 rate well above what placebo-only trials in this
  population see. That would be weak evidence, but evidence.
- **A partner or non-dilutive funding** for stroke. That removes the financing overhang and signals an outside
  party's diligence.
- **Independent replication of the stroke-progression signal** in a well-run trial.

## Why trust this checklist: the backtest

`python -m analysis.readout_backtest --all-industry` covers every industry-led randomized Phase 2/3 trial on
ClinicalTrials.gov from 2012 to 2024 with a posted primary p-value or a futility stop: 3,839 trials from 810
sponsors. The red flags were fixed before looking at outcomes.

| Red flag | Met endpoint with it | Without | Fisher p |
|---|---|---|---|
| Placebo-prone indication | 52% | 59% | 0.002 |
| Fewer than 100 participants | 42% | 61% | <0.001 |
| Company had no earlier win | 51% | 61% | <0.001 |
| Subjective endpoint | 59% | 57% | 0.22 (not predictive) |
| Two or more primary outcomes | 61% | 56% | 0.007 (opposite of the hypothesis) |

**Does the market price these flags?** On the 2022 survivorship-free universe (166 readouts from 45 companies
with prices):

- Trials with 2 or more pre-registered flags returned a median **−13.5% vs XBI** from 10 days before to 120 days
  after primary completion. Trials with fewer flags returned **+5.2%**.
- The company-clustered bootstrap 90% interval for the gap is −26% to −10%.
- After subtracting each company's normal drift, the gap is still −7.3% vs +8.5% (Mann-Whitney p = 0.0003).

Small, unproven sponsors underperform around readouts by more than their usual drift. That is consistent with the
market not fully pricing the design flags.

**Limits:**
- Labels come from posted results (failures are posted less).
- The price window is around the completion date, not the exact press-release date.
- Prices exist only for companies that still trade, which likely understates the effect.
- The deep-dive flags above (post-hoc design, dose change, endpoint shift, financing) are not in the backtest yet.
  The dossier pipeline is meant to collect them so they can be tested.

## Sources

**Registry**
- ClinicalTrials.gov NCT05065216 (ReMEDy2) and NCT03290560 (ReMEDy1). Copies are in `sources/`.

**SEC filings (DiaMedica, CIK 1401040)**
- 10-Q for Q2 2026 (filed 2026-08-10)
- 10-K for FY2025 (filed 2026-03-30)
- 10-Q for Q1 2026
- 10-Q for Q3 2025
- 8-Ks of 2025-12-18 and 2026-01-05

**Papers**
- Campbell BCV et al. Safety and tolerability of rinvecalinase alfa (DM199) for acute ischemic stroke (ReMEDy1).
  Int J Stroke 2026;21(6):861-870. PMID 41195862.
- Kasner SE et al. Recombinant human tissue kallikrein-1 for treating acute ischemic stroke and preventing
  recurrence. Stroke 2025;56(3):745-753. PMID 39758014 (authors include company employees and consultants).
- Zhang C et al. Efficacy and safety of human urinary kallidinogenase injection for acute ischemic stroke: a
  systematic review. J Evid Based Med 2012;5(1):31-39. PMID 23528118.
- Huang Y et al. Efficacy and safety of human urinary kallidinogenase for acute ischemic stroke: a meta-analysis.
  J Int Med Res 2020. PMID 32954870.
- Wu J et al. Urinary kallidinogenase plus rt-PA ... meta-analysis. Comput Math Methods Med 2022, **retracted**.
  PMID 35620206.
- O'Collins VE et al. 1,026 experimental treatments in acute stroke. Ann Neurol 2006;59(3):467-77. PMID 16453316.

**Prices**
- Yahoo Finance daily closes (personal research use).
