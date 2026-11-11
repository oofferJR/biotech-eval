"""
Backtest of a trial-reading checklist on past readouts.

Question: before a randomized Phase 2/3 trial reads out, can red flags in how
the study was designed tell you it is more likely to fail, and does the
stock price already reflect that?

Data (all public, no keys):
- Trials: every randomized Phase 2/3 trial led by a company in a universe CSV
  (analysis.universe), from ClinicalTrials.gov API v2.
- Outcome: the posted results. A trial "met" its primary endpoint if any
  analysis of its first primary outcome has p < 0.05. Trials terminated for
  futility / lack of efficacy count as failures. Trials with neither are
  left out (and counted, since sponsors post failures less often).
- Price reaction: the stock's return vs XBI from 10 days before the primary
  completion date to 120 days after it (topline results usually land in that
  window). Only companies with a price history are covered.

Red flags, fixed before looking at outcomes (each is a known reason trials fail):
  placebo_prone     indication with high placebo response (depression, pain, IBS ...)
  subjective_endpoint  primary endpoint is a rating scale / patient-reported score
  small_trial       fewer than 100 participants
  multiple_primary  two or more primary outcomes to hit
  unproven_sponsor  the company had no earlier randomized readout that met its endpoint
                    (counted only from readouts at least 180 days earlier)

CLI:
    python -m analysis.readout_backtest --universe test_sets/biotech_universe_2022_full.csv
"""

import json
import logging
import math
import os
import re
import time
from datetime import datetime, timedelta

import pandas as pd
import requests

from data_pipeline.utils import cache_path

logger = logging.getLogger(__name__)

API = "https://clinicaltrials.gov/api/v2/studies"
FIELDS = "protocolSection,resultsSection.outcomeMeasuresModule,hasResults"
RED_FLAGS = ['placebo_prone', 'subjective_endpoint', 'small_trial', 'multiple_primary', 'unproven_sponsor']

PLACEBO_PRONE_RE = re.compile(
    r'depress|anxiety|bipolar|schizo|ptsd|post-traumatic|insomnia|pain|migraine|headache|fibromyalg|'
    r'irritable bowel|\bibs\b|functional dyspepsia|overactive bladder|interstitial cystitis|'
    r'dry eye|osteoarthritis|neuropath|restless legs|tinnitus|hot flash|vasomotor|'
    r'alzheimer|agitation|autism|adhd|attention deficit|tourette|chronic fatigue|pruritus|itch|'
    r'erectile|premature ejaculation|hypoactive sexual|binge|obsessive|tardive|essential tremor', re.I)
SUBJECTIVE_RE = re.compile(
    r'\bscale\b|\bscore\b|questionnaire|inventory|patient[- ]reported|self[- ]reported|diary|'
    r'global impression|\bcgi\b|ham-?d|madrs|panss|womac|\bvas\b|visual analog|numeric rating|\bnrs\b|'
    r'symptom|severity|quality of life|\bpgi\b|\bpro\b|itch|pain intensity|sleep latency|'
    r'investigator global|physician global|\biga\b|easi|pasi', re.I)
FUTILITY_RE = re.compile(r'futil|lack of efficacy|did not meet|insufficient efficacy|efficacy|interim analysis', re.I)
BUSINESS_RE = re.compile(r'business|strategic|sponsor decision|funding|financial|portfolio|priorit|acquisition', re.I)


# ----------------------------------------------------------------------
# Fetching
# ----------------------------------------------------------------------

def fetch_studies(ncts, pause=0.35):
    """Full v2 records (protocol + posted outcome measures) for NCT ids, cached per id."""
    cache_dir = cache_path('ct_full')
    os.makedirs(cache_dir, exist_ok=True)
    out, todo = {}, []
    for n in ncts:
        p = os.path.join(cache_dir, f"{n}.json")
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                out[n] = json.load(f)
        else:
            todo.append(n)
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        for attempt in range(4):
            try:
                r = requests.get(API, params={'filter.ids': ','.join(chunk), 'fields': FIELDS, 'pageSize': 50},
                                 timeout=60)
                if r.status_code in (429, 500, 502, 503):
                    time.sleep(2 ** attempt)
                    continue
                r.raise_for_status()
                break
            except requests.RequestException as e:
                logger.warning(f"ClinicalTrials.gov batch failed: {e}")
                time.sleep(2 ** attempt)
        else:
            continue
        for s in r.json().get('studies', []):
            n = s['protocolSection']['identificationModule']['nctId']
            out[n] = s
            with open(os.path.join(cache_dir, f"{n}.json"), 'w', encoding='utf-8') as f:
                json.dump(s, f)
        time.sleep(pause)
    return out


# ----------------------------------------------------------------------
# Pure parsing (tested offline)
# ----------------------------------------------------------------------

def parse_p(value):
    """'<0.001' -> 0.001, '0.03' -> 0.03, '>0.05' -> 0.05, 'NA' -> None."""
    if value is None:
        return None
    m = re.search(r'(\d*\.\d+|\d+(?:\.\d+)?(?:[eE]-?\d+)?)', str(value).replace(' ', ''))
    if not m:
        return None
    try:
        p = float(m.group(1))
    except ValueError:
        return None
    return p if 0 <= p <= 1 else None


def readout_label(study):
    """
    1 = met primary endpoint, 0 = missed / stopped for futility, None = unknown.

    Returns (label, source, p_value).
    """
    ps = study.get('protocolSection', {})
    status = ps.get('statusModule', {})
    oms = ((study.get('resultsSection') or {}).get('outcomeMeasuresModule') or {}).get('outcomeMeasures') or []
    primary = [o for o in oms if o.get('type') == 'PRIMARY']
    for o in primary[:1]:
        ps_ = [parse_p(a.get('pValue')) for a in o.get('analyses') or []]
        ps_ = [p for p in ps_ if p is not None]
        if ps_:
            best = min(ps_)
            return int(best < 0.05), 'posted_results', best
    if status.get('overallStatus') in ('TERMINATED', 'WITHDRAWN', 'SUSPENDED'):
        why = status.get('whyStopped') or ''
        if FUTILITY_RE.search(why) and not BUSINESS_RE.search(why) and 'safety' not in why.lower():
            return 0, 'stopped_futility', None
    return None, None, None


def design_features(study):
    ps = study.get('protocolSection', {})
    design = ps.get('designModule', {})
    info = design.get('designInfo', {})
    cond_text = ' '.join(ps.get('conditionsModule', {}).get('conditions', []) +
                         ps.get('conditionsModule', {}).get('keywords', []) +
                         [ps.get('identificationModule', {}).get('briefTitle', '')])
    prim = ps.get('outcomesModule', {}).get('primaryOutcomes', []) or []
    prim_text = ' '.join(f"{o.get('measure', '')} {o.get('description', '')}" for o in prim)
    arms = ps.get('armsInterventionsModule', {})
    arm_types = {a.get('type') for a in arms.get('armGroups', []) or []}
    interventions = ' '.join(i.get('name', '') for i in arms.get('interventions', []) or [])
    masking = (info.get('maskingInfo') or {}).get('masking', 'NONE')
    enrollment = (design.get('enrollmentInfo') or {}).get('count')
    phases = design.get('phases') or []
    return {
        'phase': 'Phase 3' if 'PHASE3' in phases else 'Phase 2',
        'enrollment': enrollment,
        'randomized': info.get('allocation') == 'RANDOMIZED',
        'double_blind': masking in ('DOUBLE', 'TRIPLE', 'QUADRUPLE'),
        'placebo_controlled': 'PLACEBO_COMPARATOR' in arm_types or bool(re.search(r'placebo|vehicle|sham', interventions, re.I)),
        'oncology': bool(re.search(r'cancer|tumou?r|carcinoma|lymphoma|leuk|myeloma|melanoma|sarcoma|glioma|glioblastoma|neoplasm',
                                   cond_text, re.I)),
        'placebo_prone': bool(PLACEBO_PRONE_RE.search(cond_text)),
        'subjective_endpoint': bool(SUBJECTIVE_RE.search(prim_text)) and not re.search(
            r'survival|mortality|death|response rate|progression|hba1c|ldl|viral load|relapse rate|exacerbation rate',
            prim_text, re.I),
        'small_trial': bool(enrollment is not None and enrollment < 100),
        'multiple_primary': len(prim) >= 2,
        'conditions': '; '.join(ps.get('conditionsModule', {}).get('conditions', [])[:3]),
        'primary_endpoint': (prim[0].get('measure', '') if prim else '')[:160],
    }


def add_sponsor_record(df, lag_days=180):
    """
    unproven_sponsor = the company had no earlier randomized readout that met its
    endpoint, counting only readouts at least `lag_days` before this one.
    """
    df = df.sort_values('primary_completion').copy()
    flags = []
    for _, row in df.iterrows():
        cutoff = row['primary_completion'] - timedelta(days=lag_days)
        prior = df[(df['ticker'] == row['ticker']) & (df['primary_completion'] < cutoff) & (df['met'] == 1)]
        flags.append(prior.empty)
    df['unproven_sponsor'] = flags
    return df


def window_excess_return(prices, bench, start, end):
    if prices is None or prices.empty or bench is None or bench.empty:
        return None

    def ret(p):
        a, b = p[p.index <= start], p[(p.index > start) & (p.index <= end)]
        if a.empty or b.empty or (b.index.max() - start).days < (end - start).days * 0.8:
            return None
        return float(b['close'].iloc[-1] / a['close'].iloc[-1] - 1)

    r, rb = ret(prices), ret(bench)
    return None if r is None or rb is None else r - rb


# ----------------------------------------------------------------------
# Dataset and report
# ----------------------------------------------------------------------

def candidate_trials(universe, start='2016-01-01', end='2025-06-30'):
    """(company row, NCT id, primary completion) for randomized Phase 2/3 trials each company led."""
    from data_pipeline.fetch_clinical_trials import sponsor_matches
    out = []
    for _, c in universe.iterrows():
        safe = re.sub(r'[^A-Za-z0-9_-]+', '_', c['name'])
        p = cache_path('clinical_trials', f"{safe}_300_trials_v4.json")
        if not os.path.exists(p):
            continue
        with open(p, encoding='utf-8') as f:
            studies = json.load(f)
        for s in studies:
            ps = s.get('protocolSection', {})
            sponsor = ps.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', '')
            phases = ps.get('designModule', {}).get('phases') or []
            pcd = (ps.get('statusModule', {}).get('primaryCompletionDateStruct') or {}).get('date')
            if not sponsor_matches(sponsor, c['name']) or not ({'PHASE2', 'PHASE3'} & set(phases)) or not pcd:
                continue
            pcd = pcd if len(pcd) > 7 else pcd + '-15'
            if not (start <= pcd <= end):
                continue
            out.append({'ticker': c['ticker'], 'name': c['name'], 'fate': c.get('fate', ''),
                        'price_ticker': c.get('price_ticker', ''),
                        'nct': ps['identificationModule']['nctId'], 'primary_completion': pcd,
                        'status': ps.get('statusModule', {}).get('overallStatus')})
    return pd.DataFrame(out).drop_duplicates('nct') if out else pd.DataFrame()


def build_dataset(universe, start='2016-01-01', end='2025-06-30', with_prices=True):
    cands = candidate_trials(universe, start, end)
    if cands.empty:
        return cands, {}
    studies = fetch_studies(cands['nct'].tolist())
    rows = []
    for _, c in cands.iterrows():
        s = studies.get(c['nct'])
        if not s:
            continue
        feats = design_features(s)
        if not feats['randomized']:
            continue
        label, source, p = readout_label(s)
        rows.append({**c.to_dict(), **feats, 'met': label, 'label_source': source, 'p_value': p})
    df = pd.DataFrame(rows)
    stats = {'candidates': len(cands), 'randomized': len(df), 'labelled': int(df['met'].notna().sum())}
    df = df[df['met'].notna()].copy()
    df['primary_completion'] = pd.to_datetime(df['primary_completion'])
    df = add_sponsor_record(df)
    df['red_flags'] = df[RED_FLAGS].sum(axis=1)
    if with_prices:
        df['excess_return'] = _returns(df)
    return df, stats


def _returns(df):
    from data_pipeline.fetch_stock_data import StockDataFetcher
    stock = StockDataFetcher('', source='auto')
    lo = (df['primary_completion'].min() - timedelta(days=30)).strftime('%Y-%m-%d')
    hi = min(datetime.now(), df['primary_completion'].max() + timedelta(days=150)).strftime('%Y-%m-%d')
    bench, _ = stock.fetch_price_history('XBI', lo, hi)
    cache = {}
    out = []
    for _, r in df.iterrows():
        t = r.get('price_ticker') or ''
        if t and t not in cache:
            cache[t] = stock.fetch_price_history(t, lo, hi)[0]
        pcd = r['primary_completion'].to_pydatetime()
        out.append(window_excess_return(cache.get(t), bench, pcd - timedelta(days=10), pcd + timedelta(days=120))
                   if t else None)
    return out


INDUSTRY_PIECES = ','.join([
    'NCTId', 'BriefTitle', 'LeadSponsorName', 'OverallStatus', 'WhyStopped', 'PrimaryCompletionDate', 'Phase',
    'DesignAllocation', 'DesignMasking', 'EnrollmentCount', 'Condition', 'Keyword', 'PrimaryOutcomeMeasure',
    'PrimaryOutcomeDescription', 'ArmGroupType', 'InterventionName', 'OutcomeMeasureType', 'OutcomeAnalysisPValue'])


def fetch_industry_trials(start='2012-01-01', end='2024-12-31', with_results=True):
    """
    Every industry-led randomized Phase 2/3 trial with a primary completion in
    [start, end] (with posted results, or terminated without them), fetched
    in 1000-study pages with only the fields the checklist needs.
    """
    q = (f"AREA[LeadSponsorClass]INDUSTRY AND AREA[DesignAllocation]RANDOMIZED AND "
         f"(AREA[Phase]PHASE2 OR AREA[Phase]PHASE3) AND AREA[PrimaryCompletionDate]RANGE[{start},{end}]")
    params = {'query.term': q, 'fields': INDUSTRY_PIECES, 'pageSize': 1000}
    if with_results:
        params.update({'filter.overallStatus': 'COMPLETED|TERMINATED', 'aggFilters': 'results:with'})
    else:
        params.update({'filter.overallStatus': 'TERMINATED', 'aggFilters': 'results:without'})
    cache_dir = cache_path('ct_industry')
    os.makedirs(cache_dir, exist_ok=True)
    studies, token, page = [], None, 0
    while True:
        path = os.path.join(cache_dir, f"{start}_{end}_{int(with_results)}_p{page}.json")
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        else:
            if page and not token:
                break
            for attempt in range(4):
                r = requests.get(API, params={**params, **({'pageToken': token} if token else {})}, timeout=120)
                if r.status_code in (429, 500, 502, 503):
                    time.sleep(2 ** attempt)
                    continue
                r.raise_for_status()
                break
            data = r.json()
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
            time.sleep(0.5)
        studies += data.get('studies', [])
        token = data.get('nextPageToken')
        page += 1
        if not token:
            break
    return studies


def build_industry_dataset(start='2012-01-01', end='2024-12-31'):
    """Checklist features + outcome for all industry trials; the sponsor name stands in for the ticker."""
    rows = []
    for with_results in (True, False):
        for s in fetch_industry_trials(start, end, with_results):
            ps = s.get('protocolSection', {})
            pcd = (ps.get('statusModule', {}).get('primaryCompletionDateStruct') or {}).get('date')
            if not pcd:
                continue
            label, source, p = readout_label(s)
            if label is None:
                continue
            feats = design_features(s)
            rows.append({'ticker': ps.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', ''),
                         'nct': ps['identificationModule']['nctId'],
                         'primary_completion': pcd if len(pcd) > 7 else pcd + '-15',
                         **feats, 'met': label, 'label_source': source, 'p_value': p})
    df = pd.DataFrame(rows).drop_duplicates('nct')
    stats = {'candidates': len(df), 'randomized': len(df), 'labelled': len(df)}
    df['primary_completion'] = pd.to_datetime(df['primary_completion'])
    df = add_sponsor_record(df)
    df['red_flags'] = df[RED_FLAGS].sum(axis=1)
    return df, stats


EXPLORATORY = ['oncology', 'double_blind', 'placebo_controlled']


def exploratory(df):
    """Design traits that were not pre-registered as red flags: reported separately, not tested as the checklist."""
    out = []
    for f in EXPLORATORY + ['phase3']:
        col = df['phase'].eq('Phase 3') if f == 'phase3' else df[f]
        on, off = df[col], df[~col]
        out.append({'trait': f, 'n_on': int(len(on)), 'met_on': float(on['met'].mean()) if len(on) else None,
                    'met_off': float(off['met'].mean()) if len(off) else None})
    return out


def _fisher(a, b, c, d):
    try:
        from scipy.stats import fisher_exact
        return float(fisher_exact([[a, b], [c, d]])[1])
    except Exception:
        return None


def report(df, stats):
    from analysis.backtest import _auc
    out = {'stats': stats, 'trials': int(len(df)), 'companies': int(df['ticker'].nunique()),
           'base_rate': float(df['met'].mean()) if len(df) else None}
    flags = []
    for f in RED_FLAGS:
        on, off = df[df[f]], df[~df[f]]
        flags.append({'flag': f, 'n_on': int(len(on)), 'met_on': float(on['met'].mean()) if len(on) else None,
                      'n_off': int(len(off)), 'met_off': float(off['met'].mean()) if len(off) else None,
                      'p': _fisher(int(on['met'].sum()), int(len(on) - on['met'].sum()),
                                   int(off['met'].sum()), int(len(off) - off['met'].sum()))})
    out['flags'] = flags
    # AUC: does a higher red-flag count mean "missed"? (_auc: lower score -> label 1)
    out['flag_count_auc'] = _auc(-df['red_flags'], 1 - df['met'])
    by_count = []
    for k, g in df.groupby(df['red_flags'].clip(upper=3)):
        er = g['excess_return'].dropna() if 'excess_return' in g else pd.Series(dtype=float)
        by_count.append({'red_flags': f"{int(k)}{'+' if k == 3 else ''}", 'n': int(len(g)), 'met': float(g['met'].mean()),
                         'n_returns': int(len(er)),
                         'median_excess': float(er.median()) if len(er) else None,
                         'mean_excess': float(er.mean()) if len(er) else None})
    out['by_count'] = by_count
    if 'excess_return' in df:
        er = df.dropna(subset=['excess_return'])
        out['returns'] = {
            'n': int(len(er)),
            'median_met': float(er[er['met'] == 1]['excess_return'].median()) if (er['met'] == 1).any() else None,
            'median_missed': float(er[er['met'] == 0]['excess_return'].median()) if (er['met'] == 0).any() else None,
        }
    return out


def write_markdown(rep, path, df=None):
    pct = lambda v: 'n/a' if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:.0f}%"
    spct = lambda v: 'n/a' if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:+.1f}%"
    names = {'placebo_prone': 'Placebo-prone indication', 'subjective_endpoint': 'Subjective primary endpoint',
             'small_trial': 'Fewer than 100 participants', 'multiple_primary': 'Two or more primary outcomes',
             'unproven_sponsor': 'Company had no earlier win'}
    s = rep['stats']
    lines = [
        "# Trial-readout checklist backtest", "",
        f"{rep['trials']} randomized Phase 2/3 readouts from {rep['companies']} companies with a known outcome "
        f"({s['candidates']} candidate trials, {s['randomized']} randomized, {s['labelled']} with posted p-values "
        f"or stopped for futility). Base rate of meeting the primary endpoint: **{pct(rep['base_rate'])}**.", "",
        "| Red flag | Trials with it | Met endpoint (with) | Met endpoint (without) | Fisher p |",
        "|---|---|---|---|---|",
    ]
    for f in rep['flags']:
        lines.append(f"| {names[f['flag']]} | {f['n_on']} | {pct(f['met_on'])} | {pct(f['met_off'])} | "
                     f"{'n/a' if f['p'] is None else f'{f['p']:.3f}'} |")
    auc = rep.get('flag_count_auc')
    lines += ["", f"Red-flag count as a failure predictor: AUC **{'n/a' if auc is None else f'{auc:.2f}'}** (0.5 = coin flip).", "",
              "| Red flags | Trials | Met endpoint | With price data | Median excess return vs XBI | Mean |",
              "|---|---|---|---|---|---|"]
    for b in rep['by_count']:
        lines.append(f"| {b['red_flags']} | {b['n']} | {pct(b['met'])} | {b['n_returns']} | {spct(b['median_excess'])} | "
                     f"{spct(b['mean_excess'])} |")
    ex = rep.get('exploratory')
    if ex:
        lines += ["", "Exploratory (not part of the checklist, not pre-registered):", "",
                  "| Trait | Trials with it | Met (with) | Met (without) |", "|---|---|---|---|"]
        lines += [f"| {e['trait']} | {e['n_on']} | {pct(e['met_on'])} | {pct(e['met_off'])} |" for e in ex]
    r = rep.get('returns')
    if r:
        lines += ["", f"Stock move from 10 days before to 120 days after primary completion, vs XBI ({r['n']} readouts "
                      f"with prices): median **{spct(r['median_met'])}** when the trial met its endpoint, "
                      f"**{spct(r['median_missed'])}** when it missed."]
    lines += ["", "Caveats: outcome labels come from posted results, and sponsors post failures less often, so "
              "the base rate is likely too high. Registry records are current versions, so endpoint switching "
              "cannot be checked (that needs AACT snapshots). Prices exist only for companies that still trade. "
              "Several trials from one company are not independent."]
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


def cli(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Backtest a trial-design red-flag checklist on past readouts")
    p.add_argument('--universe', default='test_sets/biotech_universe_2022_full.csv')
    p.add_argument('--start', default='2016-01-01')
    p.add_argument('--end', default='2025-06-30')
    p.add_argument('--out', default=os.path.join('output', 'backtests'))
    p.add_argument('--no-prices', action='store_true')
    p.add_argument('--all-industry', action='store_true',
                   help='Every industry-led randomized Phase 2/3 trial with results (labels only, no prices)')
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    if args.all_industry:
        df, stats = build_industry_dataset(max(args.start, '2012-01-01'), args.end)
    else:
        universe = pd.read_csv(args.universe, dtype=str).fillna('')
        df, stats = build_dataset(universe, args.start, args.end, with_prices=not args.no_prices)
    rep = report(df, stats)
    rep['exploratory'] = exploratory(df)
    os.makedirs(args.out, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    md = os.path.join(args.out, f"readouts_{stamp}.md")
    df.to_csv(os.path.join(args.out, f"readouts_{stamp}.csv"), index=False)
    write_markdown(rep, md, df)
    print(open(md, encoding='utf-8').read())
    print(f"Rows: {md[:-3]}.csv")
    return 0


if __name__ == '__main__':
    raise SystemExit(cli())
