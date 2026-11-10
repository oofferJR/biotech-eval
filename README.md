# Biotech Evaluation Tool

Pulls SEC financials, ClinicalTrials.gov pipeline data, FDA regulatory history and
market data for a biotech company, then scores it (financial / pipeline /
regulatory / market / management) and estimates a risk-adjusted pipeline NPV.

## Quick start

```bash
pip install -r requirements.txt

# No API keys are required. SEC asks for a real contact in the User-Agent:
export SEC_USER_AGENT="Your Name you@email.com"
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
- Known gaps: advisory-committee dates aren't fetched yet; a few CBER vaccines are missing from the
  Purple Book; PDUFA and hold extraction is text-based, so unusual wording can be missed.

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
Caveats: the company list is chosen today (survivorship bias) and ClinicalTrials.gov only serves
current records, so pipeline history is approximate. Use it as a sanity check.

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