#!/usr/bin/env python3
"""
Biotech Company Evaluation Tool - Main Entry Point
This script runs the complete biotech evaluation pipeline from data collection to report generation.

API keys are read from environment variables first, then config.yaml:
    ALPHA_VANTAGE_API_KEY   stock prices / fundamentals (https://www.alphavantage.co)
    FDA_API_KEY             optional OpenFDA key
    SEC_USER_AGENT          "Your Name your@email.com" - SEC asks for a real contact
"""

import os
import sys
import logging
import argparse
import traceback
import yaml
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Add the project root to the Python path
sys.path.insert(0, PROJECT_ROOT)

from data_pipeline.fetch_sec_data import SECDataFetcher
from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
from data_pipeline.fetch_sec_events import relabel_unnamed
from output.attribution import build_provenance
from data_pipeline.fetch_fda_data import FDADataFetcher
from data_pipeline.fetch_stock_data import StockDataFetcher
from processing.clean_transform import DataCleaner
from processing.feature_engineering import FeatureEngineer
from processing.risk_adjusted_npv import NPVCalculator
from storage.data_store import DataStore
from analysis.scoring_model import BiotechScorer

logger = logging.getLogger("biotech_eval")

ENV_KEYS = {
    'alpha_vantage': 'ALPHA_VANTAGE_API_KEY',
    'tiingo': 'TIINGO_API_KEY',
    'fda': 'FDA_API_KEY',
    'sec_edgar': 'SEC_API_KEY',
}


def setup_logging(config):
    """Configure logging based on the config settings."""
    log_level = getattr(logging, config.get('logging', {}).get('level', 'INFO'))
    log_file = config.get('logging', {}).get('file', 'biotech_eval.log')
    if not os.path.isabs(log_file):
        log_file = os.path.join(PROJECT_ROOT, log_file)

    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )
    return logger


def resolve_config_path(path=None):
    """Explicit path > $BIOTECH_CONFIG > ./config.yaml > config.yaml next to this file."""
    for candidate in (path, os.environ.get('BIOTECH_CONFIG'), os.path.join(os.getcwd(), 'config.yaml'),
                      os.path.join(PROJECT_ROOT, 'config.yaml')):
        if candidate and os.path.exists(candidate):
            return candidate
    raise FileNotFoundError("No config.yaml found. Copy config.example.yaml to config.yaml or set BIOTECH_CONFIG.")


def load_config(path=None):
    """
    Load configuration from YAML, then apply environment overrides:
    API keys (see ENV_KEYS), BIOTECH_DB_PATH, BIOTECH_OUTPUT_DIR.
    """
    path = resolve_config_path(path)
    with open(path, 'r') as file:
        config = yaml.safe_load(file) or {}

    api_keys = config.setdefault('api_keys', {})
    for name, env_var in ENV_KEYS.items():
        if os.environ.get(env_var):
            api_keys[name] = os.environ[env_var]
        api_keys.setdefault(name, '')

    db = config.setdefault('database', {'type': 'sqlite', 'path': 'biotech_data.db'})
    if os.environ.get('BIOTECH_DB_PATH'):
        db['path'] = os.environ['BIOTECH_DB_PATH']
    if db.get('type', 'sqlite') == 'sqlite' and not os.path.isabs(db.get('path', '')):
        db['path'] = os.path.join(PROJECT_ROOT, db.get('path', 'biotech_data.db'))

    # Output locations become absolute so runs don't depend on the working directory
    out = config.setdefault('output', {})
    base = os.environ.get('BIOTECH_OUTPUT_DIR')
    for key, sub in (('reports_dir', 'reports'), ('charts_dir', 'charts')):
        if base:
            out[key] = os.path.join(base, sub)
        elif not os.path.isabs(out.get(key) or ''):
            out[key] = os.path.join(PROJECT_ROOT, out.get(key) or os.path.join('output', sub))

    return config


def parse_args(argv=None):
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='Biotech Company Evaluation Tool')
    parser.add_argument('--ticker', '-t', type=str, help='Company ticker symbol')
    parser.add_argument('--company', '-c', type=str, help='Company name (used for trials / FDA lookups)')
    parser.add_argument('--report', '-r', action='store_true', help='Generate PDF report')
    parser.add_argument('--dashboard', '-d', action='store_true', help='Launch web dashboard')
    parser.add_argument('--charts', action='store_true', help='Generate PNG charts')
    parser.add_argument('--update', '-u', action='store_true', help='Update existing data')
    parser.add_argument('--calendar', action='store_true',
                        help='Write a catalyst calendar (CSV + .ics + chart); on by default for batches')
    parser.add_argument('--batch', '-b', help='Process a batch of companies from a CSV file (columns: ticker,name)')
    parser.add_argument('--market-source', choices=['auto', 'tiingo', 'yfinance', 'alphavantage'],
                        help='Where to get prices / market cap (default: auto = yfinance, then Alpha Vantage)')
    parser.add_argument('--skip', action='append', default=[],
                        choices=['sec', 'trials', 'fda', 'stock'],
                        help='Skip a data source (repeatable), e.g. --skip stock when you have no Alpha Vantage key')

    return parser.parse_args(argv)


def build_fetchers(config, skip=()):
    """Create the data fetchers. Skipped sources map to None."""
    keys = config['api_keys']
    fetchers = {
        'sec': SECDataFetcher(keys.get('sec_edgar', '')),
        'trials': ClinicalTrialsFetcher(),
        'fda': FDADataFetcher(keys.get('fda', '')),
        'stock': StockDataFetcher(keys.get('alpha_vantage', ''),
                                  source=config.get('market_data', {}).get('source', 'auto'),
                                  fetch_fundamentals=config.get('market_data', {}).get('alpha_vantage_fundamentals', False),
                                  tiingo_key=keys.get('tiingo') or None,
                                  require_licensed=config.get('market_data', {}).get('require_licensed', False)),
    }
    for name in skip:
        fetchers[name] = None
    return fetchers


_CORP_SUFFIXES = {'INC', 'INCORPORATED', 'CORP', 'CORPORATION', 'CO', 'LTD', 'PLC',
                  'LLC', 'LP', 'AG', 'SA', 'NV', 'HOLDINGS', 'GROUP', 'THE', '&'}


def short_company_name(registrant_name):
    """'BIOGEN INC.' -> 'Biogen', 'Vertex Pharmaceuticals Inc /MA' -> 'Vertex Pharmaceuticals'."""
    if not registrant_name:
        return ''
    name = registrant_name.split('/')[0].replace(',', ' ').replace('.', ' ')
    words = [w for w in name.split() if w.upper() not in _CORP_SUFFIXES]
    return ' '.join(w if not w.isupper() else w.capitalize() for w in words)


def _safe_fetch(label, fn, *args):
    """Run one fetch; a failure in one source shouldn't sink the whole evaluation."""
    try:
        return fn(*args) or {}
    except Exception as e:
        logger.error(f"{label} fetch failed: {e}")
        logger.debug(traceback.format_exc())
        return {}


def fetch_company_raw(company, fetchers, sec_periods=4, fetch_stock=True):
    """
    Fetch every source for one company (no processing).

    Args:
        sec_periods: XBRL reporting periods to keep (backtests need more history)

    Returns:
        {'ticker', 'name', 'financial', 'pipeline', 'regulatory', 'stock'} raw payloads
    """
    ticker = (company.get('ticker') or '').strip().upper()
    company_name = (company.get('name') or '').strip()

    sec, trials, fda, stock = (fetchers.get(k) for k in ('sec', 'trials', 'fda', 'stock'))

    cik = str(company.get('cik') or '').strip() or None
    financial_data = (_safe_fetch('SEC', lambda t: sec.fetch_financial_data(t, num_periods=sec_periods, cik=cik), ticker)
                      if sec and (ticker or cik) else {})

    # Trials and FDA are searched by name. If only a ticker was given, use the
    # registrant name from SEC ("BIOGEN INC." -> "Biogen").
    if not company_name:
        company_name = short_company_name(financial_data.get('company_name', '')) or ticker
        if company_name != ticker:
            logger.info(f"Resolved {ticker} -> '{company_name}' for trial/FDA lookups")

    pipeline_data = _safe_fetch('ClinicalTrials.gov', trials.fetch_trials, company_name) if trials and company_name else {}
    regulatory_data = (_safe_fetch('FDA', fda.fetch_regulatory_info, company_name, financial_data.get('cik'))
                       if fda and company_name else {})
    stock_data = (_safe_fetch('Stock', stock.fetch_stock_data, ticker)
                  if stock and ticker and fetch_stock else {})
    return {'ticker': ticker, 'name': company_name, 'financial': financial_data, 'pipeline': pipeline_data,
            'regulatory': regulatory_data, 'stock': stock_data}


def assemble_evaluation(raw, config, as_of=None):
    """
    Clean -> features -> rNPV -> score for already-fetched data.

    Args:
        raw: Output of fetch_company_raw (or a point-in-time view of it, see analysis.backtest)
        config: Loaded config dict
        as_of: Reference date for time-dependent features (defaults to now)

    Returns:
        (company_data, scores)
    """
    import copy
    raw = copy.deepcopy(raw)
    ticker, company_name = raw['ticker'], raw['name']
    financial_data, pipeline_data = raw.get('financial') or {}, raw.get('pipeline') or {}
    regulatory_data, stock_data = raw.get('regulatory') or {}, raw.get('stock') or {}
    # Clean and transform data
    cleaner = DataCleaner()
    clean_financial = cleaner.clean_financial_data(financial_data)
    clean_pipeline = cleaner.clean_pipeline_data(pipeline_data)
    if regulatory_data.get('upcoming_fda_dates'):
        known = [a.get('brand_name') for a in regulatory_data.get('drug_approvals', []) or []]
        known += [a.get('generic_name') for a in regulatory_data.get('drug_approvals', []) or []]
        for c in pipeline_data.get('drug_candidates', []) or []:
            known += [c.get('name')] + list(c.get('aliases') or [])
        regulatory_data['upcoming_fda_dates'] = relabel_unnamed(regulatory_data['upcoming_fda_dates'], known)
    clean_regulatory = cleaner.clean_regulatory_data(regulatory_data)
    # Trials the company stopped because of a clinical hold (ClinicalTrials.gov
    # "why stopped") complement the holds disclosed in 8-Ks.
    if clean_regulatory and pipeline_data.get('hold_trials'):
        clean_regulatory['clinical_holds'] = (clean_regulatory.get('clinical_holds', [])
                                              + cleaner.holds_from_trials(pipeline_data['hold_trials'], as_of=as_of))
        clean_regulatory['clinical_hold_count'] = len(clean_regulatory['clinical_holds'])
    clean_stock = cleaner.clean_stock_data(stock_data)

    # Feature engineering
    engineer = FeatureEngineer()
    financial_features = engineer.extract_financial_features(clean_financial)
    pipeline_features = engineer.extract_pipeline_features(clean_pipeline, as_of=as_of)
    regulatory_features = engineer.extract_regulatory_features(clean_regulatory, as_of=as_of)
    market_features = engineer.extract_market_features(clean_stock)

    # Market cap fallback: Alpha Vantage moved OVERVIEW to its premium tier,
    # so derive it from SEC's reported share count x latest price.
    shares = financial_data.get('shares_outstanding')
    if market_features and market_features.get('market_cap') is None and shares and market_features.get('current_price'):
        market_features['market_cap'] = shares * market_features['current_price']
        market_features['market_cap_source'] = 'sec_shares_x_price'

    # Calculate risk-adjusted NPV
    npv_calculator = NPVCalculator(config.get('model', {}).get('pipeline'))
    pipeline_npv = npv_calculator.calculate_pipeline_npv(pipeline_features)

    company_data = {
        'ticker': ticker,
        'name': company_name,
        'financial': financial_features,
        'pipeline': pipeline_features,
        'regulatory': regulatory_features,
        'market': market_features,
        'pipeline_npv': pipeline_npv,
        'data_sources': {
            'sec': bool(financial_data),
            'trials': bool(pipeline_data),
            'fda': bool(regulatory_data),
            'stock': bool(stock_data) and not stock_data.get('error'),
        },
        'last_update': datetime.now().isoformat(),
        'as_of': (as_of or datetime.now()).strftime('%Y-%m-%d'),
    }
    company_data['provenance'] = build_provenance(company_data['data_sources'],
                                                  stock_license=(stock_data or {}).get('data_license'))

    # Score the company
    scorer = BiotechScorer(dict(config.get('model', {}) or {},
                                rating_style=config.get('reporting', {}).get('rating_style', 'buy_sell')))
    scores = scorer.score_company(company_data)
    company_data['scores'] = scores
    return company_data, scores


def evaluate_company(company, config, fetchers, data_store=None):
    """
    Run the full pipeline for one company: fetch -> clean -> features -> rNPV -> score.

    Args:
        company: {'ticker': str, 'name': str}
        config: Loaded config dict
        fetchers: Dict with 'sec', 'trials', 'fda', 'stock' fetchers (any may be None)
        data_store: Optional DataStore to persist results

    Returns:
        (company_data, scores)
    """
    company_data, scores = assemble_evaluation(fetch_company_raw(company, fetchers), config)

    if data_store is not None:
        data_store.save_company_data(company_data)

    return company_data, scores


def print_summary(company_data, scores):
    """Short console summary of one evaluation."""
    name = company_data.get('name') or company_data.get('ticker')
    print("\n" + "=" * 60)
    print(f" {name} ({company_data.get('ticker') or '-'})")
    print("=" * 60)
    missing = [k for k, ok in company_data.get('data_sources', {}).items() if not ok]
    if missing:
        print(f" Missing data sources: {', '.join(missing)}")
    print(f" Overall score: {scores.get('overall_score', 0):.1f}  ->  {scores.get('rating', 'n/a')}")
    for cat, info in scores.get('category_scores', {}).items():
        value = f"{info.get('score', 0):5.1f}" if info.get('has_data', True) else "  n/a"
        print(f"   {cat:<11} {value}  {info.get('explanation', '')}")
    rnpv = company_data.get('pipeline_npv', {}).get('total_rnpv', 0)
    print(f" Pipeline rNPV (model estimate): ${rnpv / 1e6:,.0f}M")
    nxt = company_data.get('pipeline', {}).get('days_to_next_milestone')
    if nxt:
        print(f" Next trial readout: {nxt['trial']} in {nxt['days']} days ({nxt['date']})")
    print()


SUMMARY_COLUMNS = [
    'ticker', 'name', 'overall_score', 'rating', 'data_coverage',
    'financial', 'pipeline', 'regulatory', 'market', 'management',
    'market_cap_b', 'rnpv_m', 'rnpv_to_market_cap',
    'cash_runway_months', 'cash_flow_positive',
    'active_trials', 'late_stage_candidates', 'next_readout_days', 'next_readout_trial',
    'next_pdufa_date', 'next_pdufa_drug', 'next_adcomm_date', 'active_clinical_holds', 'recent_warning_letters',
    'missing_sources', 'error',
]


def summary_row(company_data, scores):
    """Flatten one evaluation into a row for the batch comparison table."""
    cats = scores.get('category_scores', {})
    fin = company_data.get('financial') or {}
    pipe = company_data.get('pipeline') or {}
    mkt = company_data.get('market') or {}
    nxt = pipe.get('days_to_next_milestone') or {}
    reg = company_data.get('regulatory') or {}
    upcoming = reg.get('upcoming_fda_dates') or []
    next_pdufa = next((u for u in upcoming if u.get('event_type') == 'PDUFA'), {})
    next_adcomm = next((u for u in upcoming if u.get('event_type') == 'Advisory Committee'), {})
    rnpv = (company_data.get('pipeline_npv') or {}).get('total_rnpv')
    mcap = mkt.get('market_cap')

    def cat(name):
        info = cats.get(name) or {}
        return round(info['score'], 1) if info.get('has_data', True) and 'score' in info else None

    return {
        'ticker': company_data.get('ticker'),
        'name': company_data.get('name'),
        'overall_score': round(scores.get('overall_score', 0), 1),
        'rating': scores.get('rating'),
        'data_coverage': round(scores.get('data_coverage', 0), 2),
        **{c: cat(c) for c in ('financial', 'pipeline', 'regulatory', 'market', 'management')},
        'market_cap_b': round(mcap / 1e9, 2) if mcap else None,
        'rnpv_m': round(rnpv / 1e6) if rnpv is not None else None,
        'rnpv_to_market_cap': round(rnpv / mcap, 2) if rnpv and mcap else None,
        'cash_runway_months': round(fin['cash_runway_months'], 1) if fin.get('cash_runway_months') is not None else None,
        'cash_flow_positive': fin.get('is_cash_flow_positive'),
        'active_trials': pipe.get('active_trials'),
        'late_stage_candidates': pipe.get('late_stage_candidate_count'),
        'next_readout_days': nxt.get('days'),
        'next_readout_trial': nxt.get('trial'),
        'next_pdufa_date': next_pdufa.get('date'),
        'next_pdufa_drug': next_pdufa.get('drug_name'),
        'next_adcomm_date': next_adcomm.get('date'),
        'active_clinical_holds': reg.get('active_clinical_hold_count'),
        'recent_warning_letters': reg.get('recent_warning_count'),
        'missing_sources': ','.join(k for k, ok in (company_data.get('data_sources') or {}).items() if not ok),
        'error': scores.get('error', ''),
    }


def write_batch_summary(rows, failures, out_dir):
    """Print a ranked comparison table and write it to CSV. Returns the CSV path."""
    import csv
    os.makedirs(out_dir, exist_ok=True)
    rows = sorted(rows, key=lambda r: r['overall_score'] or 0, reverse=True)
    rows += [{'ticker': f.get('ticker'), 'name': f.get('name'), 'error': f.get('error')} for f in failures]

    path = os.path.join(out_dir, f"batch_summary_{datetime.now():%Y%m%d_%H%M%S}.csv")
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k) for k in SUMMARY_COLUMNS})

    fmt = lambda v, spec='': '-' if v is None or v == '' else format(v, spec)
    print("\n" + "=" * 104)
    print(f" {'#':>2} {'Ticker':<6} {'Name':<26} {'Score':>5} {'Rating':<12} {'Fin':>4} {'Pipe':>4} "
          f"{'Reg':>4} {'Mkt':>4} {'Cov':>4} {'MCap$B':>7} {'rNPV/MC':>7} {'Runway':>7}")
    print("-" * 104)
    for i, r in enumerate(rows, 1):
        if r.get('overall_score') is None:
            print(f" {i:>2} {r['ticker'] or '':<6} {(r['name'] or '')[:26]:<26} FAILED: {r.get('error')}")
            continue
        runway = 'CF+' if r['cash_flow_positive'] else fmt(r['cash_runway_months'], '.0f')
        print(f" {i:>2} {r['ticker']:<6} {(r['name'] or '')[:26]:<26} {r['overall_score']:>5.1f} {r['rating'] or '':<12} "
              f"{fmt(r['financial'], '.0f'):>4} {fmt(r['pipeline'], '.0f'):>4} {fmt(r['regulatory'], '.0f'):>4} "
              f"{fmt(r['market'], '.0f'):>4} {r['data_coverage']:>4.0%} {fmt(r['market_cap_b'], '.1f'):>7} "
              f"{fmt(r['rnpv_to_market_cap'], '.2f'):>7} {runway:>7}")
    print("=" * 104)
    print(f" Summary written to {path}\n")
    return path


def load_batch(path):
    """Read a CSV of companies (columns: ticker, name)."""
    import pandas as pd
    df = pd.read_csv(path, dtype=str).fillna('')
    return [{'ticker': str(row.get('ticker', '')), 'name': str(row.get('name', '')), 'cik': str(row.get('cik', ''))}
            for _, row in df.iterrows()]


def main(argv=None):
    """Main function to run the biotech evaluation pipeline."""
    args = parse_args(argv)
    config = load_config()
    setup_logging(config)
    logger.info("Starting Biotech Evaluation Tool")

    if args.batch:
        companies = load_batch(args.batch)
    elif args.ticker or args.company:
        companies = [{'ticker': args.ticker or '', 'name': args.company or ''}]
    else:
        logger.error("No company specified. Use --ticker, --company, or --batch")
        return 1

    if args.market_source:
        config.setdefault('market_data', {})['source'] = args.market_source
    source = config.get('market_data', {}).get('source', 'auto')
    if 'stock' not in args.skip and not config['api_keys'].get('alpha_vantage'):
        try:
            import yfinance  # noqa: F401
            has_yf = source != 'alphavantage'
        except ImportError:
            has_yf = False
        if not has_yf:
            logger.warning("No market data source: install yfinance or set ALPHA_VANTAGE_API_KEY")

    data_store = DataStore(config['database'])
    fetchers = build_fetchers(config, skip=args.skip)

    results = []
    failures = []
    for company in companies:
        label = company['name'] or company['ticker']
        logger.info(f"Processing company: {label}")
        try:
            if args.update:
                existing = data_store.get_company_data(company['ticker'] or company['name'])
                if existing:
                    logger.info(f"Refreshing existing data for {label} (last update {existing.get('last_update')})")

            company_data, scores = evaluate_company(company, config, fetchers, data_store)
            print_summary(company_data, scores)

            charts = {}
            if args.charts or args.report:
                from analysis.visualization import DataVisualizer
                charts = DataVisualizer(config['output'].get('charts_dir')).generate_charts(company_data, scores)

            results.append({'company': label, 'data': company_data, 'scores': scores, 'charts': charts})

            if args.report:
                from output.generate_report import ReportGenerator
                report_path = ReportGenerator(config['output']).generate_report(company_data, scores, charts)
                logger.info(f"Report generated: {report_path}")

        except Exception as e:
            logger.error(f"Error processing {label}: {e}")
            logger.debug(traceback.format_exc())
            failures.append({'ticker': company['ticker'], 'name': company['name'], 'error': str(e)})

    if len(companies) > 1 or args.batch:
        out_dir = os.path.join(PROJECT_ROOT, config.get('output', {}).get('reports_dir', 'output/reports'))
        write_batch_summary([summary_row(r['data'], r['scores']) for r in results], failures, out_dir)

    if results and (args.calendar or args.batch or len(companies) > 1):
        from output.catalyst_calendar import write_calendar
        out_dir = os.path.join(PROJECT_ROOT, config.get('output', {}).get('reports_dir', 'output/reports'))
        cal = write_calendar([r['data'] for r in results], out_dir)
        print(f"\nCatalyst calendar: {len(cal['events'])} upcoming events -> {cal['csv']} / {cal['ics']}")
        for e in cal['events'][:10]:
            approx = '~' if e.get('date_approximate') else ' '
            print(f"  {e['date']}{approx} {e['ticker']:<6} {e['event_type']:<18} {e['product'][:40]}")

    if args.dashboard:
        from output.dashboard import run_dashboard
        logger.info("Launching dashboard")
        run_dashboard(results, config['output']['dashboard'])

    logger.info(f"Biotech Evaluation Tool completed: {len(results)}/{len(companies)} companies evaluated")
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
