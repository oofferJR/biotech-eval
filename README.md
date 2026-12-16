# Biotech Evaluation Tool

Research tools for biotech catalysts, built on public data only (SEC EDGAR, ClinicalTrials.gov, FDA,
PubMed, market prices):

- **Catalyst dossiers.** Pick an upcoming trial readout and collect everything public about it: the
  registry record, the company's earlier trials, filing excerpts, cash runway, papers, base rates and
  statistical power. A red-flag checklist backtested on 3,839 past readouts runs on top, and a Claude
  second read is optional. Every forecast is logged with a timestamp so you can score yourself later.
- **Company scoring.** Financial, pipeline, regulatory, market and management scores, a risk-adjusted
  pipeline value, and a catalyst calendar (PDUFA dates, FDA advisory committees, trial readouts).
- **Backtests.** Backtests of the scores and the checklist that include companies that later went
  bankrupt or were delisted, so results aren't flattered by survivors.

**New here? Read [docs/GUIDE.md](docs/GUIDE.md).** It covers setup, a ten-minute demo and the full
research workflow.

## Setup in four commands

```bash
git clone https://github.com/oofferJR/biotech-eval.git && cd biotech-eval
python -m venv .venv && source .venv/bin/activate      # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name you@example.com"       # PowerShell: $env:SEC_USER_AGENT = "..."
```

Then try it:

```bash
python -m pytest -q                                              # offline test suite
python -m dossier scan --from 2026-12 --to 2027-06 --max-float 2000   # upcoming small-cap readouts
python -m dossier build --nct NCT05065216 --ticker DMAC          # a full dossier for one trial
python main.py --ticker BIIB --report                            # score one company
```

## Company scoring

```bash
# Optional: Tiingo = licensed market data (use this for anything commercial)
export TIINGO_API_KEY=your_token
# Optional: Alpha Vantage as a fallback market-data source
export ALPHA_VANTAGE_API_KEY=your_key

python main.py --ticker BIIB                    # company name is looked up from SEC
python main.py --ticker BIIB --report           # + charts, PDF and Excel in output/
python main.py --ticker BIIB --skip stock       # run without market data
python main.py --batch test_sets/biotech_10.csv --report   # 10-company test set
```

A batch run also writes a **catalyst calendar** for the watchlist: `catalysts_<ts>.csv`, an
`.ics` file you can subscribe to or import into Google/Outlook/Apple Calendar, and a timeline chart.
It covers PDUFA goal dates, FDA advisory-committee meetings and Phase 2+ trial readouts (sponsor-estimated
primary completion dates, marked approximate) over the next 12 months. The web dashboard (`--dashboard`)
shows the same calendar as a sortable table. Use `--calendar` to get it for a single company.

A batch run prints a ranked comparison table and writes
`output/reports/batch_summary_<timestamp>.csv` (scores per category, data coverage,
market cap, rNPV / market cap, runway, next trial readout, missing sources).

Missing data sources are left out of the overall score (weights are re-normalized)
and reported as `missing_categories` / `data_coverage`. Below 65% coverage the
rating is `Insufficient Data` instead of Buy/Hold/Sell.

### Data source notes
- **ClinicalTrials.gov** (v2 API). Sponsor-name variants are discovered automatically
  ("Moderna" -> "ModernaTX, Inc."); up to 300 trials per company. Drug candidates come only from
  trials the company leads. Dose/formulation variants and synonyms are merged (a trial's
  "other names" and bracketed codes: "Tofersen (BIIB067)", "NVX-CoV2373" = "SARS-CoV-2 rS/Matrix-M");
  background medications and other companies' comparators are skipped. A program with no ongoing
  trial and none completed in the last 18 months is inactive and left out of pipeline strength and rNPV.
- **Pipeline score** = maturity (25) + depth (45, log of expected approvals = sum of phase
  likelihood-of-approval) + diversity (15) + lead asset (10) + execution (5), minus concentration
  penalties. It keeps separating companies up to ~8 expected approvals instead of saturating.
- **FDA approvals**: openFDA drugsfda (original approval date, not the latest supplement) plus the
  FDA **Purple Book** monthly file, which adds CBER biologics (vaccines, gene and cell therapies).
- **FDA warning letters**: the spreadsheet export behind fda.gov's warning-letter search, filtered
  to letters addressed to the company. Close-out letters count less.
- **Clinical holds**: FDA doesn't publish them, so they come from the company's own disclosures:
  SEC EDGAR full-text search of 8-Ks (placed / lifted / "remains on hold"), 10-Q/10-K follow-ups for
  lifts, and ClinicalTrials.gov "why stopped". A hold not mentioned for 18 months is "stale".
- **PDUFA dates**: from 8-K press releases (FDA doesn't publish goal dates). Each product keeps the
  date from its most recent filing; unnamed ones are matched to the company's known products.
- **FDA CRLs** from openFDA's CRL transparency dataset; recent CRLs on still-unapproved applications
  weigh much more than old ones that were later approved.
- **SEC**: runway = (cash + short-term marketable securities) / monthly operating cash burn.
- **Market data**: Tiingo when `TIINGO_API_KEY` is set, else yfinance, else Alpha Vantage.
- Cache freshness is tracked with `.fetched` marker files (a git clone makes every file look new).
- Known gaps: a few CBER vaccines are missing from the Purple Book; PDUFA and hold extraction is
  text-based, so unusual wording can be missed.

## Install and deploy

```bash
pip install ".[api,dashboard]"            # add ",personal" for yfinance (non-commercial use only)
cp config.example.yaml config.yaml        # template: licensed data only, no secrets
biotech-eval --batch test_sets/biotech_10.csv --report
biotech-eval-backtest --batch test_sets/biotech_10.csv --start 2024-11-01 --end 2026-05-01
biotech-eval-api --port 8000
```

Docker (API by default; data, caches and outputs live in the `/data` volume):

```bash
docker build -t biotech-eval .
docker run --rm -e SEC_USER_AGENT="Acme Research ops@acme.com" -e TIINGO_API_KEY=...     -v biotech-data:/data biotech-eval biotech-eval --batch test_sets/biotech_10.csv --report
docker run -p 8000:8000 -e BIOTECH_API_KEYS=change-me -v biotech-data:/data biotech-eval
```

Settings come from `config.yaml`, found via `BIOTECH_CONFIG`, then the working directory, then the
install folder. Secrets and paths come from environment variables: `SEC_USER_AGENT`, `TIINGO_API_KEY`,
`ALPHA_VANTAGE_API_KEY`, `FDA_API_KEY`, `BIOTECH_API_KEYS`, `BIOTECH_DB_PATH`, `BIOTECH_CACHE_DIR`,
`BIOTECH_OUTPUT_DIR`. The image doesn't include yfinance and its config refuses personal-use sources.

## HTTP API

```bash
export BIOTECH_API_KEYS="change-me"      # required before exposing it beyond localhost
python -m api --port 8000                # interactive docs at http://127.0.0.1:8000/docs
curl -H "X-API-Key: change-me" http://127.0.0.1:8000/v1/companies
```

Read-only, serving what the last runs stored in the database:
`/v1/companies` (ranked), `/v1/companies/{ticker}` (summary, metrics, sources),
`/v1/companies/{ticker}/scores` (factors and SWOT), `/v1/companies/{ticker}/catalysts`,
`/v1/catalysts?days=&event_type=&ticker=` and `/v1/catalysts.ics` (calendar feed).
Every response carries the disclaimer and model version. With `market_data.require_licensed: true`,
market data that came from a personal-use source is withheld. Rate limiting and TLS are expected
from the reverse proxy in front of it.

## Backtest

```bash
python -m analysis.backtest --batch test_sets/biotech_10.csv --start 2024-11-01 --end 2026-05-01 --horizon 180
```

Scores each company as of every quarter between the dates using only what was known then
(SEC facts by filing date, trials started by then, FDA events dated by then, prices up to then),
then compares the score with the next `--horizon` days: return vs SPY, approvals, CRLs and holds.
Writes `output/backtests/backtest_<ts>.csv` (one row per company and date) and a `.md` calibration
report (rank correlation, top-half vs bottom-half spread, outcomes by score bucket).

### Survivorship-free universe

A list of companies that still trade today leaves out every biotech that went bust, so any score
looks better than it is. `analysis.universe` rebuilds the list as it was on a past date from SEC EDGAR:

```bash
python -m analysis.universe --start 2022-01-01 --end 2022-03-31 --min-float 25     --out test_sets/biotech_universe_2022_full.csv
python -m analysis.backtest --batch test_sets/biotech_universe_2022_full.csv     --start 2022-04-01 --end 2025-10-01 --horizon 180 --fate-horizon 365 --workers 4
```

- Universe: every company that filed a 10-K in the window under SIC 2834/2836, listed on
  Nasdaq/NYSE, with public float at least `--min-float` $M, all read from the 10-K cover page,
  so delisted companies keep the ticker they had then.
- Fate after the window, from later filings: `acquired` (merger proxy / tender offer, then
  deregistered), `bankrupt` (8-K item 1.03), `delisted` (deregistered with neither), `reverse_merger`
  (merged and renamed), or `active`. Companies that still have a listed ticker count as active, so
  a Form 25 for a note or warrant class does not count as a delisting.
- The backtest then reports how often each score bucket failed or was acquired within
  `--fate-horizon` days, plus AUCs (0.5 = coin flip). It uses `score_ex_market` (no market category)
  for this, because delisted companies usually have no price history here. Set `TIINGO_API_KEY`
  (Tiingo's free tier includes delisted tickers) to get their returns too.

Prices are split-adjusted: small biotechs reverse-split often, and raw closes would show fake
+900% / -90% returns. ClinicalTrials.gov only serves current records, so pipeline history is
approximate. Use the results as a sanity check, not proof.

## Catalyst dossiers (reading the study)

The edge in biotech is usually not in the score: it is in reading one trial carefully before it reads out.
`dossier` collects everything public about one upcoming readout and runs a red-flag checklist on it.

```bash
python -m dossier scan --from 2026-11 --to 2027-06 --max-float 2000   # upcoming randomized Phase 2/3 readouts
python -m dossier build --nct NCT05065216 --ticker DMAC     # writes dossiers/DMAC_NCT05065216/DOSSIER.md
python -m dossier build --nct NCT05065216 --ticker DMAC --llm --expected-readout 2027-05-31
python -m dossier log --nct NCT05065216 --ticker DMAC --probability 0.15 --note "manual review"
```

What a dossier contains:
- the registry record and the sponsor's earlier trials of the same drug;
- excerpts from the latest 10-Q/10-K (boilerplate removed);
- cash, burn and runway, and the price and market cap;
- PubMed abstracts, with retractions flagged;
- base rates from similar past readouts;
- statistical power at the sample sizes stated in the filings.

It then runs two kinds of checks:

- **Mechanical flags (backtested).** These are placebo-prone indication, fewer than 100 participants, and a company with
  no earlier randomized win. A logistic model fitted on past industry readouts turns them into a base-rate probability.
- **Deep-dive flags (heuristics).** These are an earlier trial with no efficacy primary, reliance on post-hoc subgroups,
  a dose change, a primary endpoint never tested before, a clinical-hold history, slow enrollment, stale registry
  dates, a cash runway shorter than the readout, and retracted support.

`--llm` adds a Claude review (claude-opus-5-5, structured output, cited by source id). It needs Anthropic
credentials and `pip install anthropic`. Every build appends its probabilities to `dossiers/predictions.csv` with a
timestamp, so forecasts can later be scored against outcomes. That record is the only real proof of an edge.
A hand-written example is in [dossiers/DMAC_ReMEDy2/DOSSIER.md](dossiers/DMAC_ReMEDy2/DOSSIER.md).

### Does the checklist work? `analysis.readout_backtest`

```bash
python -m analysis.readout_backtest --all-industry --end 2024-12-31   # every industry trial with posted results
python -m analysis.readout_backtest --universe test_sets/biotech_universe_2022_full.csv   # with price reactions
```

The outcome label is the posted primary-endpoint p-value (or a stop for futility). The red flags were fixed before
looking at outcomes. On 3,839 industry readouts (2016-2024):
- placebo-prone indications met their endpoint 52% vs 59% (p = 0.002);
- trials under 100 participants 42% vs 61% (p < 0.001);
- sponsors with no earlier win 51% vs 61% (p < 0.001);
- a subjective endpoint did not predict failure, and two or more primary outcomes went the opposite way.

On the 2022 survivorship-free universe, readouts with 2+ flags returned a median −13.5% vs XBI around the primary
completion date, against +5.2% for the rest (company-clustered 90% CI of the gap: −26% to −10%; still −7.3% vs
+8.5% after removing each company's drift). Reports are in `docs/readout_backtest_*.md`.

Limits:
- Sponsors post failures less often, so success rates are overstated.
- The registry's change history (endpoint switching) is not available to scripts; AACT snapshots would add it.
- Prices exist only for companies that still trade.

## Commercial use

Before selling reports or running this as a service:

- **Market data license.** yfinance (Yahoo) and the Alpha Vantage free tier are personal-use only.
  Use a licensed vendor (Tiingo is wired in; its redistribution tier is needed to show prices to
  customers) and set `market_data.require_licensed: true` so personal-use sources are never used.
  Reports built on personal-use data are stamped "do not redistribute".
- **Attribution.** Every PDF/Excel report has a "Data Sources and Attribution" section: ClinicalTrials.gov
  credit with retrieval date and a note that records were modified, the FDA no-endorsement notice, and
  the market-data license. Keep it.
- **SEC fair access.** Set `SEC_USER_AGENT` to your company name and contact email, cache server-side,
  and never pass end-user traffic through to SEC (limit: 10 requests/second for all your machines).
- **Investment-adviser rules.** Publishing the same impersonal research to all subscribers on a regular
  schedule generally falls under the US publisher's exclusion (*Lowe v. SEC*). Portfolio-specific
  advice, alerts timed to trade around events, or trading the names you rate can break it. In the UK/EU,
  buy/sell calls on named stocks are regulated: set `reporting.rating_style: "neutral"` to show
  descriptive tiers (Very Strong ... Very Weak) instead. Get securities counsel to review before launch.
- **Validation.** `analysis.backtest` gives a first sanity check (see above), but a 10-company sample proves
  nothing. Publish a timestamped track record and test
  against point-in-time data (e.g. AACT snapshots for ClinicalTrials.gov) before marketing performance.

## Tests

```bash
python -m pytest
```

The suite is fully offline (network calls are mocked). The older scripts that hit
live APIs (`tests/test_fda_fetcher.py`, `tests/test_sec_fetcher.py`) are excluded
from collection; run them directly with `python tests/test_fda_fetcher.py`.

---

## Design notes (original)

Enhanced Biotech Evaluation Tool - File Structure
Current Missing Components

Clinical Trial Analysis

No endpoint switching detection
No statistical significance validation
No placebo response analysis


Side Effect Prediction

No mechanism of action (MOA) analysis
No patient dropout tracking
No biochemistry data integration


Market Signal Integration

No insider trading monitoring
No options flow analysis
No hedge fund position tracking


Advanced Risk Scoring

Basic scoring model exists but lacks scenario analysis
No integration of all data sources for comprehensive scoring


Real-time Alerts

No notification system for FDA decisions, trial updates, etc.
No automated trading signal generation



Updated File Structure
CopyMODELING/
│
├── analysis/
│   ├── __pycache__/
│   ├── scoring_model.py                  # Existing
│   ├── visualization.py                  # Existing
│   ├── trial_statistical_analysis.py     # NEW - Analyzes trial design quality
│   ├── side_effect_predictor.py          # NEW - Predicts potential side effects
│   ├── market_signal_analyzer.py         # NEW - Analyzes market signals
│   └── scenario_analysis.py              # NEW - Runs different outcome scenarios
│
├── cache/
│
├── data_pipeline/
│   ├── __pycache__/
│   ├── __init__.py
│   ├── fetch_clinical_trials.py          # Existing
│   ├── fetch_fda_data.py                 # Existing
│   ├── fetch_sec_data.py                 # Existing
│   ├── fetch_stock_data.py               # Existing
│   ├── fetch_insider_trading.py          # NEW - Gets insider trading data
│   ├── fetch_options_flow.py             # NEW - Gets unusual options activity
│   ├── fetch_drug_chemistry.py           # NEW - Gets drug MOA and target data
│   ├── fetch_patent_data.py              # NEW - Gets patent expiration data
│   └── utils.py                          # Existing
│
├── output/
│   ├── __pycache__/
│   ├── dashboard.py                      # Existing
│   ├── generate_report.py                # Existing
│   ├── alert_system.py                   # NEW - Sends alerts on key events
│   └── trading_signals.py                # NEW - Generates buy/sell signals
│
├── processing/
│   ├── __pycache__/
│   ├── clean_transform.py                # Existing
│   ├── feature_engineering.py            # Existing
│   ├── risk_adjusted_npv.py              # Existing
│   ├── endpoint_analysis.py              # NEW - Detects endpoint switching
│   ├── placebo_response_analyzer.py      # NEW - Analyzes placebo effect strength
│   ├── moa_analyzer.py                   # NEW - Analyzes mechanism of action
│   └── patient_dropout_analyzer.py       # NEW - Analyzes trial dropout patterns
│
├── storage/
│   ├── __pycache__/
│   ├── data_store.py                     # Existing
│   ├── file_handler.py                   # Existing
│   └── model_storage.py                  # NEW - Stores trained ML models
│
├── tests/
│   ├── test_analysis.py                  # Existing
│   ├── test_fda_fetcher.py               # Existing
│   ├── test_sec_fetcher.py               # Existing
│   ├── test_trial_analysis.py            # NEW - Tests trial analysis
│   ├── test_side_effect_predictor.py     # NEW - Tests side effect prediction
│   └── test_market_signals.py            # NEW - Tests market signal analysis
│
├── ml_models/                            # NEW directory
│   ├── trial_success_predictor.py        # NEW - ML model for trial outcomes
│   ├── side_effect_classifier.py         # NEW - ML model for side effect prediction
│   └── market_movement_predictor.py      # NEW - ML model for stock movement
│
├── config.yaml                           # Existing
├── main.py                               # Existing
├── README.md                             # Existing
├── requirements.txt                      # Existing
└── test_fda_api_shit.py                  # Existing
Key New Files and Their Functions
Data Pipeline

fetch_insider_trading.py

Scrapes SEC Form 4 filings for executive stock transactions
Flags unusual insider selling before FDA decisions
Data sources: SEC EDGAR, OpenInsider


fetch_options_flow.py

Tracks unusual options activity for biotech stocks
Monitors open interest changes before clinical trial results
Data sources: Options data from free providers or paid services


fetch_drug_chemistry.py

Gets drug target and mechanism of action data
Retrieves pathway information for side effect prediction
Data sources: PubChem, ChEMBL, DrugBank


fetch_patent_data.py

Retrieves patent expiration dates for drugs
Analyzes IP protection strength
Data sources: USPTO, DrugPatentWatch



Processing

endpoint_analysis.py

Detects if endpoints changed between original protocol and results
Flags potential p-hacking or statistical manipulation
Uses NLP to compare original and final endpoints


placebo_response_analyzer.py

Analyzes strength of placebo effect in trials
Flags trials where placebo response may undermine efficacy claims
Compares placebo response to historical averages for indication


moa_analyzer.py

Maps drug mechanism to potential off-target effects
Compares to similar drugs that failed for side effects
Uses biochemistry databases to predict toxicity


patient_dropout_analyzer.py

Analyzes patterns in patient dropouts from trials
High dropout rates can signal side effect issues
Compares dropout rates to similar drugs/indications



Analysis

trial_statistical_analysis.py

Evaluates statistical robustness of clinical trials
Checks for appropriate sample size, p-values
Flags underpowered studies or questionable statistics


side_effect_predictor.py

Predicts potential side effects before FDA finds them
Uses drug target data and historical side effect profiles
Estimates probability and severity of side effects


market_signal_analyzer.py

Integrates insider trading, options flow, and institutional holdings
Detects unusual market activity before FDA decisions
Generates signals based on "smart money" movements


scenario_analysis.py

Runs multiple scenarios for drug approval, pricing, adoption
Stress-tests financial models under different outcomes
Provides probability-weighted valuation estimates



Output

alert_system.py

Sends real-time alerts for FDA decisions, trial updates
Notifies about unusual market activity
Configurable notification channels (email, SMS)


trading_signals.py

Generates actionable buy/sell/hold recommendations
Combines all analysis factors into trading signals
Includes confidence level and risk assessment



ML Models

trial_success_predictor.py

Machine learning model to predict trial success probability
Trained on historical trial data and outcomes
Features include trial design, drug class, company experience


side_effect_classifier.py

ML model to classify potential side effects by severity
Predicts which patients might experience adverse events
Trained on historical side effect data from FAERS


market_movement_predictor.py

Predicts stock price movement following FDA decisions
Forecasts magnitude of move based on historical patterns
Accounts for market expectations vs. actual outcomes
## Paper

The full paper on both backtests, with methods, results, limitations and references: [paper/biotech-failure-risk.pdf](paper/biotech-failure-risk.pdf)
