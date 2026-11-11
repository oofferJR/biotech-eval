"""
Point-in-time backtest of the scoring model.

For each company and each past date T, the raw data fetched today is cut down
to what was known at T, the company is scored as of T, and the score is
compared with what happened next: the forward stock return (vs SPY) and the
FDA/clinical catalysts in the following window.

How each source is reconstructed as of T:
- SEC: XBRL facts filed on or before T (each fact carries its filing date).
- ClinicalTrials.gov: trials that had started by T; a trial completed or
  stopped after T counts as still running at T. The registry only serves
  current records, so later edits (phase, interventions) leak through. Use
  AACT snapshots for a strict point-in-time version.
- FDA: approvals, warning letters, recalls, CRLs and holds dated on or before
  T. A CRL counts as resolved only if the application was approved by T; a
  hold counts as lifted only if lifted by T. PDUFA dates count only if a
  filing disclosed them by T.
- Prices: history up to T for the market score; T -> T+horizon for the outcome.

Survivorship: a hand-picked list of companies that still trade is biased
toward winners. analysis.universe rebuilds the full list of biotech 10-K
filers as of a past date, with what later happened to each (acquired,
bankrupt, delisted, reverse merger). Give that CSV to --batch and the
report adds how often companies in each score bucket failed or were bought
within --fate-horizon days. That comparison uses a score without the market
category (score_ex_market), because delisted companies often have no price
history to compute it from.

Other limits: the trial reconstruction is approximate (registry records are
current versions). Treat results as a sanity check, not proof.
"""

import copy
import math
import logging
from datetime import datetime, timedelta

import pandas as pd

from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
from processing.feature_engineering import _parse_date

logger = logging.getLogger(__name__)

ENDED_STATUSES = {'completed', 'terminated', 'withdrawn', 'suspended'}


def _d(value):
    d = _parse_date(value) if isinstance(value, str) else value
    return d


def _on_or_before(value, as_of):
    d = _d(value)
    return d is not None and d <= as_of


def _digits(s):
    return ''.join(ch for ch in (s or '') if ch.isdigit())


# ----------------------------------------------------------------------
# Point-in-time views
# ----------------------------------------------------------------------

def financial_as_of(financial, as_of):
    """Keep only XBRL facts filed by `as_of`; drop periods left empty."""
    if not financial:
        return {}
    fin = copy.deepcopy(financial)
    periods = {}
    for end, metrics in (fin.get('periods') or {}).items():
        kept = {}
        for key, value in metrics.items():
            if isinstance(value, dict) and 'value' in value:
                if _on_or_before(value.get('filed'), as_of):
                    kept[key] = value
            else:
                kept[key] = value
        if any(isinstance(v, dict) and 'value' in v for v in kept.values()):
            periods[end] = kept
    fin['periods'] = periods
    if not periods:
        return {}
    return fin


def trials_as_of(trials, as_of):
    """Trials that had started by `as_of`, with the status they had then (approximately)."""
    out = []
    for t in trials or []:
        start = _d(t.get('start_date'))
        if start is None or start > as_of:
            continue
        t = dict(t)
        status = (t.get('status') or '').lower()
        ended = _d(t.get('completion_date') or t.get('primary_completion_date'))
        if status in ENDED_STATUSES and (ended is None or ended > as_of):
            t['status'] = 'Active, not recruiting'
            t['why_stopped'] = None
        out.append(t)
    return out


def pipeline_as_of(pipeline, as_of):
    if not pipeline:
        return {}
    fetcher = ClinicalTrialsFetcher.__new__(ClinicalTrialsFetcher)   # no cache dir side effects needed
    trials = trials_as_of(pipeline.get('trials'), as_of)
    if not trials:
        return {}
    company = pipeline.get('company_name')
    candidates = fetcher._extract_drug_candidates(trials, as_of=as_of, company_name=company)
    p = dict(pipeline)
    p.update(trials=trials, total_trials=len(trials),
             lead_sponsor_trials=sum(1 for t in trials if t.get('is_lead_sponsor')),
             drug_candidates=list(candidates.values()), hold_trials=fetcher._hold_trials(trials))
    return p


def regulatory_as_of(regulatory, as_of):
    if not regulatory:
        return {}
    r = copy.deepcopy(regulatory)
    r['drug_approvals'] = [a for a in r.get('drug_approvals', []) if _on_or_before(a.get('approval_date'), as_of)]
    approved_apps = {_digits(a.get('application_number')) for a in r['drug_approvals']} - {''}
    r['warning_letters'] = [w for w in r.get('warning_letters', []) if _on_or_before(w.get('date'), as_of)]
    r['recalls'] = [x for x in r.get('recalls', []) if _on_or_before(x.get('recall_initiation_date'), as_of)]
    crls = []
    for c in r.get('complete_response_letters', []) or []:
        if _on_or_before(c.get('date'), as_of):
            c = dict(c, is_resolved=_digits(c.get('application_number')) in approved_apps)
            crls.append(c)
    r['complete_response_letters'] = crls

    holds = []
    for h in r.get('clinical_holds', []) or []:
        placed, lifted = _d(h.get('date_placed')), _d(h.get('date_lifted'))
        if placed is None or placed > as_of:
            continue
        lifted_by_then = lifted is not None and lifted <= as_of
        holds.append(dict(h, is_resolved=lifted_by_then, date_lifted=h.get('date_lifted') if lifted_by_then else None,
                          status='lifted' if lifted_by_then else 'open', last_mentioned=as_of.strftime('%Y-%m-%d')))
    r['clinical_holds'] = holds

    events = []
    for e in r.get('upcoming_fda_dates', []) or []:
        if e.get('event_type') == 'Advisory Committee':
            known = _d(e.get('date')) and _d(e.get('date')) - timedelta(days=15) <= as_of   # notice >= 15 days ahead
        else:
            known = _on_or_before(e.get('filing_date') or e.get('date'), as_of)
        if known:
            events.append(e)
    r['upcoming_fda_dates'] = events
    return r


def stock_as_of(stock_fetcher, ticker, prices, spy, as_of, lookback_days=400):
    window = prices[(prices.index <= as_of) & (prices.index >= as_of - timedelta(days=lookback_days))]
    spy_w = spy[(spy.index <= as_of) & (spy.index >= as_of - timedelta(days=lookback_days))] if spy is not None else None
    return stock_fetcher.stock_result_from_prices(ticker, window, spy_w, source='backtest')


def forward_return(prices, as_of, horizon_days):
    """Close-to-close return from the last close on/before as_of to the last close within the horizon."""
    if prices is None or prices.empty:
        return None
    before = prices[prices.index <= as_of]
    after = prices[(prices.index > as_of) & (prices.index <= as_of + timedelta(days=horizon_days))]
    if before.empty or after.empty or (after.index.max() - as_of).days < horizon_days * 0.8:
        return None   # horizon not complete yet
    return float(after['close'].iloc[-1] / before['close'].iloc[-1] - 1)


def catalysts_between(regulatory, start, end):
    """FDA / clinical outcomes in (start, end]: the events a score should anticipate."""
    def within(v):
        d = _d(v)
        return d is not None and start < d <= end

    reg = regulatory or {}
    return {
        'approvals': sum(1 for a in reg.get('drug_approvals', []) if within(a.get('approval_date'))),
        'crls': sum(1 for c in reg.get('complete_response_letters', []) or [] if within(c.get('date'))),
        'holds_placed': sum(1 for h in reg.get('clinical_holds', []) or [] if within(h.get('date_placed'))),
        'warning_letters': sum(1 for w in reg.get('warning_letters', []) or [] if within(w.get('date'))),
    }


# ----------------------------------------------------------------------
# Runner and report
# ----------------------------------------------------------------------

def fate_within(meta, as_of, horizon_days):
    """The company's fate if it happened in (as_of, as_of + horizon], else None."""
    fate, when = (meta or {}).get('fate'), _d((meta or {}).get('fate_date') or None)
    if not fate or fate == 'active' or when is None:
        return None
    return fate if as_of < when <= as_of + timedelta(days=horizon_days) else None


def already_gone(meta, as_of):
    fate, when = (meta or {}).get('fate'), _d((meta or {}).get('fate_date') or None)
    return bool(fate and fate != 'active' and when is not None and when <= as_of)


def run_backtest(raws, as_of_dates, config, stock_fetcher, price_histories, horizon_days=180,
                 meta=None, fate_horizon_days=365):
    """
    Args:
        raws: {ticker: fetch_company_raw(...) output}
        as_of_dates: list of datetimes
        price_histories: {ticker: price DataFrame, 'SPY': DataFrame} covering the dates +- horizon
        meta: {ticker: {'fate', 'fate_date'}} from analysis.universe (optional)
        fate_horizon_days: window for counting acquisitions / failures

    Returns:
        DataFrame, one row per (ticker, as_of)
    """
    from main import assemble_evaluation
    from analysis.universe import FAILED_FATES

    meta = meta or {}
    spy = price_histories.get('SPY')
    rows = []
    for as_of in as_of_dates:
        spy_ret = forward_return(spy, as_of, horizon_days)
        for ticker, raw in raws.items():
            if already_gone(meta.get(ticker), as_of):
                continue
            prices = price_histories.get(ticker)
            view = {
                'ticker': raw['ticker'], 'name': raw['name'],
                'financial': financial_as_of(raw.get('financial'), as_of),
                'pipeline': pipeline_as_of(raw.get('pipeline'), as_of),
                'regulatory': regulatory_as_of(raw.get('regulatory'), as_of),
                'stock': stock_as_of(stock_fetcher, ticker, prices, spy, as_of) if prices is not None and not prices.empty else {},
            }
            if not view['financial'] and not view['pipeline'].get('drug_candidates'):
                continue      # nothing public yet at this date
            try:
                company_data, scores = assemble_evaluation(view, config, as_of=as_of)
                if view['stock']:
                    _, scores_ex = assemble_evaluation({**view, 'stock': {}}, config, as_of=as_of)
                else:
                    scores_ex = scores
            except Exception as e:
                logger.warning(f"Backtest scoring failed for {ticker} at {as_of:%Y-%m-%d}: {e}")
                continue
            fate = fate_within(meta.get(ticker), as_of, fate_horizon_days)
            ret = forward_return(prices, as_of, horizon_days)
            cats = catalysts_between(raw.get('regulatory'), as_of, as_of + timedelta(days=horizon_days))
            cat_scores = scores.get('category_scores', {})
            rows.append({
                'as_of': as_of.strftime('%Y-%m-%d'), 'ticker': ticker,
                'score': round(scores.get('overall_score', 0), 1),
                'score_ex_market': round(scores_ex.get('overall_score', 0), 1),
                'rating': scores.get('rating_signal', scores.get('rating')),
                'data_coverage': round(scores.get('data_coverage', 0), 2),
                **{f"{c}_score": round(v.get('score', 0), 1) for c, v in cat_scores.items() if v.get('has_data', True)},
                'fwd_return': ret, 'spy_return': spy_ret,
                'excess_return': (ret - spy_ret) if ret is not None and spy_ret is not None else None,
                **{f"next_{k}": v for k, v in cats.items()},
                'fate_next': fate or '',
                'failed_next': int(fate in FAILED_FATES),
                'acquired_next': int(fate == 'acquired'),
            })
    return pd.DataFrame(rows)


def _spearman(x, y):
    df = pd.DataFrame({'x': x, 'y': y}).dropna()
    if len(df) < 3 or df['x'].nunique() < 2 or df['y'].nunique() < 2:
        return None
    return float(df['x'].rank().corr(df['y'].rank()))


def calibration_report(results, horizon_days):
    """
    Summary stats: rank correlation of score vs forward excess return (per
    date and pooled), returns and catalyst rates by score bucket, and how
    often the top-half scorers beat the bottom half.
    """
    out = {'observations': int(len(results)), 'horizon_days': horizon_days}
    if results.empty:
        return out
    r = results.copy()
    scored = r.dropna(subset=['excess_return'])
    out['observations_with_returns'] = int(len(scored))
    out['pooled_spearman'] = _spearman(scored['score'], scored['excess_return'])
    per_date = {}
    spreads = []
    for as_of, g in scored.groupby('as_of'):
        per_date[as_of] = _spearman(g['score'], g['excess_return'])
        if len(g) >= 4:
            median = g['score'].median()
            top, bottom = g[g['score'] > median], g[g['score'] <= median]
            if len(top) and len(bottom):
                spreads.append(top['excess_return'].mean() - bottom['excess_return'].mean())
    out['spearman_by_date'] = per_date
    out['top_minus_bottom_half'] = {'mean': (sum(spreads) / len(spreads)) if spreads else None,
                                    'positive_share': (sum(s > 0 for s in spreads) / len(spreads)) if spreads else None,
                                    'dates': len(spreads)}

    bins = [0, 45, 55, 70, 85, 101]
    labels = ['<45', '45-55', '55-70', '70-85', '85+']
    r['bucket'] = pd.cut(r['score'], bins=bins, labels=labels, right=False)
    buckets = []
    for label, g in r.groupby('bucket', observed=True):
        er = g['excess_return'].dropna()
        buckets.append({
            'bucket': str(label), 'n': int(len(g)),
            'mean_excess_return': float(er.mean()) if len(er) else None,
            'hit_rate': float((er > 0).mean()) if len(er) else None,
            'approval_rate': float((g['next_approvals'] > 0).mean()),
            'setback_rate': float(((g['next_crls'] + g['next_holds_placed']) > 0).mean()),
        })
    out['by_bucket'] = buckets
    if 'failed_next' in r.columns and (r['failed_next'].sum() or r['acquired_next'].sum()):
        out['fates'] = fate_report(r)
    return out


def _auc(scores, labels):
    """P(score of a positive < score of a negative): 0.5 = no skill, 1 = perfect (lower score = riskier)."""
    df = pd.DataFrame({'s': scores, 'y': labels}).dropna()
    pos, neg = df[df['y'] == 1]['s'], df[df['y'] == 0]['s']
    if pos.empty or neg.empty:
        return None
    ranks = df['s'].rank()
    # Mann-Whitney U for "negatives score higher than positives"
    u = ranks[df['y'] == 0].sum() - len(neg) * (len(neg) + 1) / 2
    return float(u / (len(pos) * len(neg)))


def fate_report(r):
    """Failure / acquisition rates by score_ex_market bucket, plus how well the score ranks failures."""
    col = 'score_ex_market' if 'score_ex_market' in r.columns else 'score'
    bins = [0, 45, 55, 70, 85, 101]
    labels = ['<45', '45-55', '55-70', '70-85', '85+']
    r = r.copy()
    r['fate_bucket'] = pd.cut(r[col], bins=bins, labels=labels, right=False)
    rows = []
    for label, g in r.groupby('fate_bucket', observed=True):
        rows.append({'bucket': str(label), 'n': int(len(g)), 'companies': int(g['ticker'].nunique()),
                     'failure_rate': float(g['failed_next'].mean()),
                     'acquisition_rate': float(g['acquired_next'].mean())})
    first = r.sort_values('as_of').groupby('ticker').head(1)       # one row per company: no repeat counting
    return {
        'score_column': col,
        'observations': int(len(r)),
        'companies': int(r['ticker'].nunique()),
        'failures': int(r['failed_next'].sum()),
        'acquisitions': int(r['acquired_next'].sum()),
        'failure_auc': _auc(r[col], r['failed_next']),
        'failure_auc_first_date': _auc(first[col], first['failed_next']),
        'acquisition_auc': (lambda a: None if a is None else 1 - a)(_auc(r[col], r['acquired_next'])),
        'by_bucket': rows,
    }


def write_report(results, report, path_csv, path_md):
    results.to_csv(path_csv, index=False)

    def pct(v):
        return 'n/a' if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:+.1f}%"

    def num(v):
        return 'n/a' if v is None else f"{v:+.2f}"

    lines = [
        f"# Backtest calibration ({report.get('horizon_days')}-day horizon)",
        "",
        f"Observations: {report.get('observations')} (with complete forward returns: "
        f"{report.get('observations_with_returns', 0)})",
        "",
        f"- Rank correlation of score vs excess return (pooled): **{num(report.get('pooled_spearman'))}**",
        f"- Top-half minus bottom-half excess return, mean over dates: "
        f"**{pct((report.get('top_minus_bottom_half') or {}).get('mean'))}** "
        f"(positive on {pct((report.get('top_minus_bottom_half') or {}).get('positive_share')).lstrip('+')} of "
        f"{(report.get('top_minus_bottom_half') or {}).get('dates', 0)} dates)",
        "",
        "| As of | Spearman |", "|---|---|",
    ]
    lines += [f"| {d} | {num(v)} |" for d, v in sorted((report.get('spearman_by_date') or {}).items())]
    lines += ["", "| Score bucket | n | Mean excess return | Beat SPY | Approval next | CRL/hold next |",
              "|---|---|---|---|---|---|"]
    for b in report.get('by_bucket', []):
        lines.append(f"| {b['bucket']} | {b['n']} | {pct(b['mean_excess_return'])} | "
                     f"{pct(b['hit_rate']).lstrip('+')} | {pct(b['approval_rate']).lstrip('+')} | "
                     f"{pct(b['setback_rate']).lstrip('+')} |")
    fates = report.get('fates')
    if fates:
        auc = lambda v: 'n/a' if v is None else f"{v:.2f}"
        lines += ["", f"## Company fates within the window ({fates['score_column']})", "",
                  f"{fates['companies']} companies, {fates['observations']} observations; "
                  f"{fates['failures']} failures (bankrupt, delisted, reverse merger) and "
                  f"{fates['acquisitions']} acquisitions followed an observation.", "",
                  f"- Failure AUC (low score -> failed; 0.5 = coin flip): **{auc(fates['failure_auc'])}** "
                  f"(first date only, one row per company: {auc(fates['failure_auc_first_date'])})",
                  f"- Acquisition AUC (high score -> acquired): **{auc(fates['acquisition_auc'])}**", "",
                  "| Score bucket | Observations | Companies | Failed next | Acquired next |", "|---|---|---|---|---|"]
        for b in fates['by_bucket']:
            lines.append(f"| {b['bucket']} | {b['n']} | {b['companies']} | {pct(b['failure_rate']).lstrip('+')} | "
                         f"{pct(b['acquisition_rate']).lstrip('+')} |")
    survivorship = ("" if fates else "companies were chosen today, so failures are missing (survivorship bias; "
                    "build the list with analysis.universe instead); ")
    lines += ["", "Caveats: " + survivorship + "ClinicalTrials.gov records are current versions, not historical snapshots; "
              "price returns only cover companies with a price history (delisted names need a Tiingo key); "
              "observations of one company at several dates are not independent. "
              "This is a sanity check, not proof of predictive power."]
    with open(path_md, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def month_steps(start, end, step_months):
    dates, d = [], start
    while d <= end:
        dates.append(d)
        month = d.month - 1 + step_months
        d = d.replace(year=d.year + month // 12, month=month % 12 + 1, day=1)
    return dates


def fetch_universe(batch, fetchers, stock, hist_start, hist_end, workers=4):
    """
    Raw data, price histories and fates for every row of a batch CSV
    (ticker, name[, cik, price_ticker, fate, fate_date]).
    """
    import main as app
    from concurrent.futures import ThreadPoolExecutor

    rows = batch.to_dict('records')

    def one(row):
        key = row['ticker'] or row.get('cik')
        raw = app.fetch_company_raw(row, fetchers, sec_periods=24, fetch_stock=False)   # ~6 years of quarters
        price_ticker = row.get('price_ticker', row['ticker']) if 'price_ticker' in row else row['ticker']
        hist = stock.fetch_price_history(price_ticker, hist_start, hist_end)[0] if stock and price_ticker else None
        return key, raw, hist, {'fate': row.get('fate'), 'fate_date': row.get('fate_date')}

    raws, prices, meta = {}, {}, {}
    results = [one(rows[0])] if rows else []        # warms shared caches (Purple Book, warning letters)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, res in enumerate(pool.map(one, rows[1:]), start=2):
            results.append(res)
            if i % 10 == 0:
                print(f"  fetched {i}/{len(rows)} companies", flush=True)
    for key, raw, hist, m in results:
        key = key if key not in raws else f"{key}_{raw.get('financial', {}).get('cik', '')}"
        raw['ticker'] = key
        raws[key], meta[key] = raw, m
        if hist is not None and not hist.empty:
            prices[key] = hist
    return raws, prices, meta


def cli(argv=None):
    """python -m analysis.backtest --batch test_sets/biotech_10.csv --start 2024-11-01 --end 2026-05-01"""
    import argparse
    import os
    import main as app

    parser = argparse.ArgumentParser(description="Point-in-time backtest of the scoring model")
    parser.add_argument('--batch', '-b', required=True, help='CSV with ticker[,name] columns')
    parser.add_argument('--start', required=True, help='First as-of date (YYYY-MM-DD)')
    parser.add_argument('--end', required=True, help='Last as-of date (YYYY-MM-DD)')
    parser.add_argument('--step-months', type=int, default=3)
    parser.add_argument('--horizon', type=int, default=180, help='Forward window in days')
    parser.add_argument('--fate-horizon', type=int, default=365, help='Window for acquisitions/failures, days')
    parser.add_argument('--workers', type=int, default=4, help='Companies fetched in parallel')
    parser.add_argument('--limit', type=int, default=None, help='Only the first N companies (smoke runs)')
    parser.add_argument('--out', default=os.path.join(app.PROJECT_ROOT, 'output', 'backtests'))
    args = parser.parse_args(argv)

    config = app.load_config()
    app.setup_logging(config)
    fetchers = app.build_fetchers(config, skip=[])
    stock = fetchers.get('stock')
    start, end = datetime.strptime(args.start, '%Y-%m-%d'), datetime.strptime(args.end, '%Y-%m-%d')
    dates = month_steps(start, end, args.step_months)

    batch = pd.read_csv(args.batch, dtype=str).fillna('')
    if args.limit:
        batch = batch.head(args.limit)
    hist_start = (start - timedelta(days=420)).strftime('%Y-%m-%d')
    hist_end = min(datetime.now(), end + timedelta(days=max(args.horizon, args.fate_horizon) + 10)).strftime('%Y-%m-%d')
    raws, prices, meta = fetch_universe(batch, fetchers, stock, hist_start, hist_end, args.workers)
    prices['SPY'], _ = stock.fetch_price_history('SPY', hist_start, hist_end)

    results = run_backtest(raws, dates, config, stock, prices, horizon_days=args.horizon,
                           meta=meta, fate_horizon_days=args.fate_horizon)
    report = calibration_report(results, args.horizon)
    os.makedirs(args.out, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    csv_path = os.path.join(args.out, f"backtest_{stamp}.csv")
    md_path = os.path.join(args.out, f"backtest_{stamp}.md")
    write_report(results, report, csv_path, md_path)
    print(open(md_path, encoding='utf-8').read())
    print(f"Rows: {csv_path}")
    return 0


if __name__ == '__main__':
    raise SystemExit(cli())
