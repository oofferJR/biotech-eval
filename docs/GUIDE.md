# Guide: set up, demo, and use

This guide takes you from a fresh clone to a working research loop. Commands are written for bash
(macOS, Linux, Git Bash on Windows). PowerShell equivalents are given where they differ.

Contents
1. [Set up](#1-set-up)
2. [Ten-minute demo](#2-ten-minute-demo)
3. [Using it for catalyst research](#3-using-it-for-catalyst-research)
4. [Other tools: scoring, calendar, API, backtests](#4-other-tools)
5. [Keys and data sources](#5-keys-and-data-sources)
6. [Troubleshooting](#6-troubleshooting)

---

## 1. Set up

You need Python 3.10 or newer and git. No API keys are needed to start.

```bash
git clone https://github.com/oofferJR/biotech_shit.git
cd biotech_shit
python -m venv .venv
source .venv/bin/activate              # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt        # everything, including yfinance and the Claude SDK
```

To install it as a package with command-line entry points instead:

```bash
pip install -e ".[personal,api,dashboard,llm,dev]"
# gives: biotech-eval, biotech-eval-backtest, biotech-eval-api, biotech-dossier
```

Leave out `personal` (yfinance) if the output will be shown to anyone else; see
[Keys and data sources](#5-keys-and-data-sources).

Tell the SEC who you are. EDGAR blocks anonymous scripts, so this one is required:

```bash
export SEC_USER_AGENT="Your Name you@example.com"
# PowerShell: $env:SEC_USER_AGENT = "Your Name you@example.com"
```

Create your config from the template (the defaults work as they are):

```bash
cp config.example.yaml config.yaml
```

Check that everything is installed:

```bash
python -m pytest -q          # fully offline, about a minute
```

---

## 2. Ten-minute demo

Each step uses live public data (SEC, ClinicalTrials.gov, FDA, PubMed). The first run of each fetches
and caches; repeat runs are fast.

**Step 1: score one company.**

```bash
python main.py --ticker BIIB
```

It prints the overall score, the five category scores (financial, pipeline, regulatory, market,
management), cash runway and a risk-adjusted pipeline value. Add `--report` for a PDF, an Excel file
and charts in `output/`.

**Step 2: rank a watchlist and get its catalyst calendar.**

```bash
python main.py --batch test_sets/biotech_10.csv --report
```

This writes a ranked table to `output/reports/batch_summary_<time>.csv`. It also writes a catalyst
calendar (PDUFA dates, FDA advisory committees, trial readouts) as a CSV and as an `.ics` file you can
import into Google, Outlook or Apple Calendar.

**Step 3: find upcoming trial readouts.**

```bash
python -m dossier scan --from 2026-12 --to 2027-06 --max-float 2000
```

This makes one registry query, so it takes a few seconds. It lists ongoing randomized Phase 2/3 trials
run by companies in the universe file whose primary completion date falls in that window.
`--max-float 2000` keeps companies with a public float of $2B or less (as of the universe date), which
drops big pharma. Pick one to study.

**Step 4: build a dossier for one readout.**

```bash
python -m dossier build --nct NCT05065216 --ticker DMAC
```

The first build takes about two minutes, because it also downloads the past readouts behind the
base rates. Later builds take seconds. It writes `dossiers/DMAC_NCT05065216/DOSSIER.md`. Open it next to the hand-written version of the same
trial, [dossiers/DMAC_ReMEDy2/DOSSIER.md](../dossiers/DMAC_ReMEDy2/DOSSIER.md), to see what the tool
collects on its own and what a careful human read adds.

**Step 5: see the evidence behind the checklist.**

```bash
python -m analysis.readout_backtest --all-industry --end 2024-12-31 --no-prices
```

This backtests the red-flag checklist on thousands of past industry readouts. The first run downloads
a few hundred MB of registry data, so expect 10 to 20 minutes. The saved results are in
[readout_backtest_all_industry.md](readout_backtest_all_industry.md) if you only want to read them.

---

## 3. Using it for catalyst research

The point of the tool is to read one trial more carefully than the market before it reads out, and to
keep an honest score of whether that works. One cycle looks like this.

### 3.1 Pick a readout

```bash
python -m dossier scan --from 2026-12 --to 2027-06 --max-float 2000
```

Good candidates are small and mid-cap companies where one trial drives the stock. Use your own
watchlist with `--universe path/to/list.csv`. It needs `ticker` and `name` columns, and the name must
match the trial sponsor ("DiaMedica Therapeutics"). The bundled universe is a 2022 list, so companies
that listed after 2022 are missing; add them to your own file.

### 3.2 Build the dossier

```bash
python -m dossier build --nct NCT05065216 --ticker DMAC --expected-readout 2027-05-31
```

`--expected-readout` is your own estimate of when results come out. The registry date is often stale.
The tool uses your date to check whether the company has cash to get there.

What the dossier contains:

| Section | Where it comes from |
|---|---|
| Trial design, endpoints, size, status | ClinicalTrials.gov record |
| The company's earlier trials of the same drug | ClinicalTrials.gov, matched on drug and sponsor |
| What management says about the trial | Excerpts from the latest 10-Q and 10-K, boilerplate removed |
| Cash, burn, runway, price, market cap | SEC XBRL facts and market data |
| Published evidence, retractions | PubMed abstracts |
| How often similar trials succeed | Past readouts in the same disease with posted results |
| Statistical power | Computed at each sample size stated in the filings |
| Red flags | Two checklists, below |

The two checklists:
- **Backtested flags.** These are a placebo-prone disease, fewer than 100 patients, and a company with
  no earlier randomized win. A model fitted on past readouts turns them into a base-rate probability.
- **Deep-dive flags (heuristics, not yet backtested).** These are:
  - an earlier trial whose primary endpoint was not efficacy;
  - reliance on post-hoc subgroups;
  - a dose change, or a primary endpoint never tested before;
  - a clinical-hold history, slow enrollment or stale registry dates;
  - cash that runs out before the readout;
  - retracted supporting papers.

Treat the base-rate model as a starting point only. It knows nothing about the disease. For DMAC it
said 71%, while similar stroke trials succeeded 42% of the time. The "similar readouts" line is usually
the better anchor.

### 3.3 Read the sources yourself

The dossier tells you where to look; it does not replace reading. In order:
1. The earlier trial's paper (PubMed links are in the dossier). Check what the primary endpoint was,
   whether it was met, and whether the signal came from a subgroup chosen afterwards.
2. The company's description of the same data in its 10-K. Note any wording that differs from the paper.
3. The current trial's design. Is the endpoint the same scale as the earlier signal? Is the dose the same?
   Is the trial big enough for a realistic effect? (Use the power table.)
4. The money. Can the company reach the readout without raising cash? Is there an interim analysis
   before the final readout? That is often the real next event.

The hand-written [DMAC dossier](../dossiers/DMAC_ReMEDy2/DOSSIER.md) shows this process end to end.

### 3.4 Optional: ask Claude for a second read

```bash
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...        # your own key; each call is billed to your account
python -m dossier build --nct NCT05065216 --ticker DMAC --llm
```

Claude (claude-opus-5-5) reads the same sources and returns a probability with a range. Every claim
must cite a source id such as `[SEC-1]` or `[PM-12345678]`. It also returns red flags, supportive
evidence, discrepancies between sources and what would change its mind. If DOSSIER.md already exists,
the new build goes to `DOSSIER_auto.md` so your notes are not overwritten.

### 3.5 Write your number down before the readout

```bash
python -m dossier log --nct NCT05065216 --ticker DMAC --probability 0.15 --low 0.10 --high 0.25 \
    --note "subgroup rescue, underpowered at 300"
```

Every build already logs the model's and Claude's estimates to `dossiers/predictions.csv` with a
timestamp. Log yours too. Once results are out, compare your forecasts against them. That record is
the only real evidence of an edge.

### 3.6 Rules

- Use public information only. Do not contact trial sites, investigators or employees for unpublished
  results. That is material non-public information.
- Registry dates slip. Confirm timing from the company's own guidance in filings and press releases.
- The market already prices obvious flags. The edge, if any, is in the details: endpoint wording,
  subgroup choice, dose history, and how management's story differs from the paper.

---

## 4. Other tools

**Single company, more options**

```bash
python main.py --ticker VRTX --report            # PDF, Excel and charts
python main.py --ticker VRTX --calendar          # this company's upcoming catalysts
python main.py --ticker VRTX --skip stock        # no market data
python main.py --ticker VRTX --dashboard         # web dashboard at http://127.0.0.1:8050
```

**HTTP API (read-only, serves what earlier runs stored)**

```bash
pip install ".[api]"
export BIOTECH_API_KEYS=change-me
python -m api --port 8000                        # docs at http://127.0.0.1:8000/docs
curl -H "X-API-Key: change-me" http://127.0.0.1:8000/v1/catalysts
```

**Score backtest**

This scores companies as of past dates using only what was known then, and compares the scores with
what happened next.

```bash
python -m analysis.backtest --batch test_sets/biotech_10.csv --start 2024-11-01 --end 2026-05-01
```

**Universe that includes companies that later failed**

```bash
python -m analysis.universe --start 2022-01-01 --end 2022-12-31 --out test_sets/my_universe.csv
python -m analysis.backtest --batch test_sets/my_universe.csv --start 2022-03-31 --end 2024-03-31
```

The universe is built from SEC filings as of that year, with each company's fate (bankrupt, delisted,
acquired, reverse merger, still active). A ready-made 2022 list is in
`test_sets/biotech_universe_2022_full.csv`.

**Readout backtest with price reactions**

```bash
python -m analysis.readout_backtest --universe test_sets/biotech_universe_2022_full.csv
```

**Docker**

```bash
docker build -t biotech-eval .
docker run -p 8000:8000 -e SEC_USER_AGENT="Your Name you@example.com" -e BIOTECH_API_KEYS=change-me \
    -v biotech-data:/data biotech-eval
```

On Windows, Docker Desktop needs WSL2 enabled first (run `wsl --install` in an admin PowerShell, then
reboot).

---

## 5. Keys and data sources

| Source | Key | What it adds | Get it |
|---|---|---|---|
| SEC EDGAR | none; set `SEC_USER_AGENT` | financials, filings, holds, PDUFA dates | required |
| ClinicalTrials.gov | none | trials, results, readout dates | built in |
| openFDA, Purple Book | optional `FDA_API_KEY` | approvals, CRLs, warning letters | open.fda.gov |
| PubMed | none | papers, retractions | built in |
| yfinance | none | prices (personal use only) | `pip install yfinance` |
| Tiingo | `TIINGO_API_KEY` | licensed prices, including delisted tickers | tiingo.com (free tier) |
| Alpha Vantage | `ALPHA_VANTAGE_API_KEY` | fallback prices | alphavantage.co |
| Anthropic | `ANTHROPIC_API_KEY` | Claude review in dossiers (`--llm`) | console.anthropic.com |
| AACT | database login | registry change history (endpoint switching) | aact.ctti-clinicaltrials.org |

Market data order: Tiingo if its key is set, then yfinance, then Alpha Vantage. Force one with
`--market-source`.

yfinance and the Alpha Vantage free tier are for personal use only. For your own research that is fine.
If output will be shown to others, set `market_data.require_licensed: true` in `config.yaml` and use
Tiingo.

Put keys in your shell profile or in a `.env` file (gitignored). Never put them in `config.yaml`.

---

## 6. Troubleshooting

| Symptom | Fix |
|---|---|
| SEC returns 403 | Set `SEC_USER_AGENT` to a real name and email. |
| `Insufficient Data` rating | Coverage is under 65%, usually because market data is missing. Check the `missing_categories` column. |
| No prices for a delisted ticker | yfinance drops delisted tickers. Set `TIINGO_API_KEY`. |
| `dossier scan` finds nothing | Widen `--from`/`--to`, or pass your own `--universe`. |
| `--llm` writes no review | Check `ANTHROPIC_API_KEY` and `pip install anthropic`. The deterministic dossier is still written. |
| Old results after a fix | Delete the matching files under `cache/`. |
| Slow first run | Normal: everything is fetched once and cached. |
