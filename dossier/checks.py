"""
Checklist logic for a dossier. Pure functions: everything here runs offline
on already-collected sources.

Two kinds of checks:
- mechanical flags: the ones backtested on 3,839 past readouts
  (analysis.readout_backtest), turned into a probability by a logistic model
  fitted on that dataset;
- deep-dive flags: patterns a careful reader looks for (post-hoc rescue,
  dose change, endpoint change, financing gap ...). These are heuristics that
  point the reader at evidence; they are not yet backtested.
"""

import json
import math
import os
import re
from datetime import datetime

from data_pipeline.utils import cache_path
from analysis.readout_backtest import design_features, parse_p

MODEL_FEATURES = ['phase3', 'oncology', 'placebo_prone', 'small_trial', 'unproven_sponsor']
SAFETY_PRIMARY_RE = re.compile(r'adverse event|safety|tolerab|\bteae|\bsae', re.I)
POST_HOC_RE = re.compile(r'post[- ]hoc|subgroup|subset of (patients|participants)|when (participants|patients) [^.]{0,80}(are|were) excluded|exploratory analys', re.I)
HOLD_RE = re.compile(r'clinical hold', re.I)
DOSE_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(µg/kg|ug/kg|mcg/kg|mg/kg|mg/m2|µg|mcg|mg)\b', re.I)
SCALE_RE = re.compile(r'\b(mRS|NIHSS|Barthel|HbA1c|ALSFRS-R|EDSS|ADAS-Cog|CDR-SB|MADRS|HAM-D|PANSS|WOMAC|NRS|VAS|ORR|PFS|OS|'
                      r'eGFR|UPCR|LDL-C|FEV1|6MWD|NSAA|SF-36|EASI|PASI|IGA|ACR20|DAS28|BCVA|IOP)\b')


# ----------------------------------------------------------------------
# Mechanical flags + base-rate model
# ----------------------------------------------------------------------

def mechanical_flags(study, sponsor_has_win):
    f = design_features(study)
    f['phase3'] = f['phase'] == 'Phase 3'
    f['unproven_sponsor'] = not sponsor_has_win
    return f


def fit_base_model(df):
    """Logistic regression of 'met primary endpoint' on the mechanical flags (industry readouts)."""
    from sklearn.linear_model import LogisticRegression
    X = df.assign(phase3=df['phase'].eq('Phase 3'))[MODEL_FEATURES].astype(float).values
    y = df['met'].astype(int).values
    m = LogisticRegression(C=1.0, max_iter=1000).fit(X, y)
    return {'features': MODEL_FEATURES, 'intercept': float(m.intercept_[0]),
            'coef': [float(c) for c in m.coef_[0]], 'n': int(len(df)), 'base_rate': float(y.mean()),
            'fitted': datetime.now().strftime('%Y-%m-%d')}


def load_or_fit_base_model(path=None, refit=False):
    path = path or cache_path('dossier', 'base_model.json')
    if os.path.exists(path) and not refit:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    from analysis.readout_backtest import build_industry_dataset
    df, _ = build_industry_dataset()
    model = fit_base_model(df)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(model, f, indent=1)
    return model


def model_probability(flags, model):
    z = model['intercept'] + sum(c * float(bool(flags.get(k))) for k, c in zip(model['features'], model['coef']))
    return 1 / (1 + math.exp(-z))


# ----------------------------------------------------------------------
# Deep-dive flags
# ----------------------------------------------------------------------

def _primary_text(study):
    prim = study.get('protocolSection', {}).get('outcomesModule', {}).get('primaryOutcomes', []) or []
    return ' '.join(f"{o.get('measure', '')} {o.get('description', '')}" for o in prim)


def _all_outcome_text(study):
    om = study.get('protocolSection', {}).get('outcomesModule', {})
    outs = (om.get('primaryOutcomes') or []) + (om.get('secondaryOutcomes') or [])
    return ' '.join(f"{o.get('measure', '')} {o.get('description', '')}" for o in outs)


def doses(study):
    arms = study.get('protocolSection', {}).get('armsInterventionsModule', {})
    text = ' '.join([a.get('description', '') for a in arms.get('armGroups', []) or []] +
                    [i.get('description', '') for i in arms.get('interventions', []) or []] +
                    [study.get('protocolSection', {}).get('descriptionModule', {}).get('detailedDescription', '')])
    return sorted({(float(n), u.lower().replace('ug', 'µg').replace('mcg', 'µg')) for n, u in DOSE_RE.findall(text)})


def prior_trial_summary(study):
    """What an earlier trial of the same drug showed, from its registry record."""
    ps = study.get('protocolSection', {})
    oms = ((study.get('resultsSection') or {}).get('outcomeMeasuresModule') or {}).get('outcomeMeasures') or []
    primary_p = None
    for o in [o for o in oms if o.get('type') == 'PRIMARY'][:1]:
        ps_ = [parse_p(a.get('pValue')) for a in o.get('analyses') or []]
        ps_ = [p for p in ps_ if p is not None]
        primary_p = min(ps_) if ps_ else None
    design = ps.get('designModule', {})
    return {
        'nct': ps.get('identificationModule', {}).get('nctId'),
        'title': ps.get('identificationModule', {}).get('briefTitle'),
        'phases': design.get('phases'),
        'randomized': (design.get('designInfo') or {}).get('allocation') == 'RANDOMIZED',
        'enrollment': (design.get('enrollmentInfo') or {}).get('count'),
        'status': ps.get('statusModule', {}).get('overallStatus'),
        'primary_completion': (ps.get('statusModule', {}).get('primaryCompletionDateStruct') or {}).get('date'),
        'safety_only_primary': bool(SAFETY_PRIMARY_RE.search(_primary_text(study))) and not SCALE_RE.search(_primary_text(study)),
        'primary_p': primary_p,
        'has_results': bool(study.get('hasResults')),
        'doses': doses(study),
        'primary_scales': primary_scales(study),
    }


def deep_flags(study, priors, sec_text='', abstracts=(), cash=None, burn_per_year=None,
               expected_readout=None, today=None):
    """
    Heuristic red flags with the evidence behind each. Returns a list of
    {'flag', 'hit', 'finding', 'weight'}; 'hit' None means not enough data.
    """
    today = today or datetime.now()
    ps = study.get('protocolSection', {})
    status = ps.get('statusModule', {})
    out = []

    def add(flag, hit, finding, weight):
        out.append({'flag': flag, 'hit': hit, 'finding': finding, 'weight': weight})

    rand_priors = [p for p in priors if p['randomized']]
    # 1. Earlier randomized trial did not show efficacy on its primary endpoint
    if rand_priors:
        missed = [p for p in rand_priors if p['safety_only_primary'] or (p['primary_p'] is not None and p['primary_p'] >= 0.05)]
        add('prior_trial_no_efficacy_primary', bool(missed),
            '; '.join(f"{p['nct']} ({p['enrollment']} pts): "
                      + ('primary endpoint was safety only' if p['safety_only_primary'] else f"primary p={p['primary_p']}")
                      for p in missed) or 'earlier randomized trial(s) had an efficacy primary endpoint', 'high')
    else:
        add('prior_trial_no_efficacy_primary', None, 'no earlier randomized trial of this drug by the sponsor found', 'high')

    # 2. Reliance on post-hoc / subgroup analyses
    texts = [sec_text] + [a.get('abstract', '') for a in abstracts]
    hits = sum(len(POST_HOC_RE.findall(t or '')) for t in texts)
    add('post_hoc_reliance', hits > 0 if any(texts) else None,
        f"{hits} post-hoc / subgroup mentions in filings and abstracts" if any(texts) else 'no text sources', 'high')

    # 3. Dose differs from the earlier trial
    cur = doses(study)
    prior_doses = [d for p in rand_priors for d in p['doses']]
    if cur and prior_doses:
        add('dose_changed', set(cur) != set(prior_doses),
            f"current {sorted(cur)} vs earlier {sorted(set(prior_doses))}", 'high')
    else:
        add('dose_changed', None, 'doses not stated in registry text', 'high')

    # 4. Pivotal primary endpoint was never a primary endpoint before
    cur_scales = set(SCALE_RE.findall(_primary_text(study)))
    prior_primary = set()
    for p in rand_priors:
        prior_primary |= set(p.get('primary_scales') or [])
    if cur_scales and rand_priors:
        add('endpoint_not_tested_as_primary', not (cur_scales & prior_primary),
            f"current primary uses {sorted(cur_scales)}; earlier primaries used {sorted(prior_primary) or 'safety only'}", 'medium')
    else:
        add('endpoint_not_tested_as_primary', None, 'no comparable earlier primary endpoint', 'medium')

    # 5. Clinical hold history
    holds = len(HOLD_RE.findall(sec_text or ''))
    add('clinical_hold_history', holds > 0 if sec_text else None,
        f"'clinical hold' appears {holds} times in recent filings" if sec_text else 'no filings text', 'medium')

    # 6. Slow enrollment
    start = _date(status.get('startDateStruct', {}).get('date'))
    recruiting = status.get('overallStatus') in ('RECRUITING', 'ENROLLING_BY_INVITATION', 'NOT_YET_RECRUITING')
    if start:
        years = (today - start).days / 365.25
        add('slow_enrollment', recruiting and years > 3, f"started {start:%Y-%m}, {years:.1f} years ago, status {status.get('overallStatus')}", 'medium')

    # 7. Registry dates look stale
    pcd = status.get('primaryCompletionDateStruct') or {}
    pcd_d = _date(pcd.get('date'))
    if pcd_d:
        stale = recruiting and (pcd_d - today).days < 180
        add('stale_registry_dates', stale,
            f"primary completion {pcd.get('date')} ({pcd.get('type', '').lower()}) while still {status.get('overallStatus')}", 'low')

    # 8. Cash runway vs the readout
    if cash is not None and burn_per_year:
        runway_years = cash / burn_per_year
        need = None
        if expected_readout:
            need = (expected_readout - today).days / 365.25 + 0.5
        add('runway_short_of_readout', None if need is None else runway_years < need,
            f"cash ${cash / 1e6:.1f}M, burn ${burn_per_year / 1e6:.1f}M/yr -> {runway_years * 12:.0f} months"
            + (f"; readout + 6 months needs {need * 12:.0f}" if need else ''), 'high')

    # 9. Retracted supporting literature
    retracted = [a for a in abstracts if a.get('retracted')]
    if abstracts:
        add('retracted_support', bool(retracted), f"{len(retracted)} retracted of {len(abstracts)} papers found", 'medium')
    return out


def _date(s):
    if not s:
        return None
    for fmt in ('%Y-%m-%d', '%Y-%m'):
        try:
            return datetime.strptime(s[:10] if fmt == '%Y-%m-%d' else s[:7], fmt)
        except ValueError:
            continue
    return None


def primary_scales(study):
    return sorted(set(SCALE_RE.findall(_primary_text(study))))


GENERIC_WORDS = {'disease', 'diseases', 'syndrome', 'chronic', 'acute', 'advanced', 'patients', 'disorder', 'disorders',
                 'infection', 'infections', 'type', 'severe', 'moderate', 'mild', 'adult', 'adults', 'pediatric', 'primary',
                 'secondary', 'metastatic', 'recurrent', 'refractory', 'relapsed', 'healthy', 'volunteers', 'with', 'without',
                 'and', 'the', 'of', 'in', 'or', 'due', 'to', 'associated', 'condition', 'conditions'}


def condition_terms(conditions):
    """'Acute Ischemic Stroke' -> ['ischemic', 'stroke']: the distinctive words of the first condition."""
    for c in conditions or []:
        words = [w for w in re.findall(r'[a-z0-9][a-z0-9\-]+', c.lower()) if w not in GENERIC_WORDS and len(w) > 2]
        if words:
            return words[:3]
    return []


def similar_readouts(industry_df, conditions, limit=8):
    """Past industry readouts whose conditions contain every distinctive word of this trial's condition."""
    terms = condition_terms(conditions)
    if industry_df is None or not len(industry_df) or not terms:
        return None
    cond = industry_df['conditions'].fillna('').str.lower()
    rows = industry_df[cond.apply(lambda c: all(t in c for t in terms))]
    if rows.empty:
        return {'terms': terms, 'n': 0, 'met_rate': None, 'examples': []}
    ex = rows.sort_values('primary_completion', ascending=False).head(limit)
    return {'terms': terms, 'n': int(len(rows)), 'met_rate': float(rows['met'].mean()),
            'examples': [{'nct': r['nct'], 'sponsor': r['ticker'], 'phase': r['phase'], 'n': r['enrollment'],
                          'met': int(r['met']), 'endpoint': str(r['primary_endpoint'])[:120]} for _, r in ex.iterrows()]}


SIZE_RE = re.compile(r'(?<![\d,.$])(\d{2,4})(?:\s*(?:and|to|-|–)\s*(\d{2,4}))?\s+(?:patients|participants|subjects)', re.I)


def stated_sample_sizes(texts, enrollment=None):
    """Sample sizes mentioned near 'interim' / 'sample size' / 'enroll' in filings (e.g. 200, 300, 728)."""
    sizes = set()
    for t in texts:
        if re.search(r'interim|sample size|enroll', t or '', re.I):
            sizes.update(int(n) for pair in SIZE_RE.findall(t) for n in pair if n)
    if enrollment:
        sizes.add(enrollment)
    cap = max(sizes) if sizes else 0
    return sorted(n for n in sizes if 40 <= n <= cap)


# ----------------------------------------------------------------------
# Statistics
# ----------------------------------------------------------------------

def power(p0, p1, n_per_arm, alpha=0.05):
    """Two-sided power of a two-proportion z-test."""
    from scipy.stats import norm
    se = ((p0 * (1 - p0) + p1 * (1 - p1)) / n_per_arm) ** 0.5
    return float(norm.cdf(abs(p1 - p0) / se - norm.ppf(1 - alpha / 2)))


def power_table(sizes, p0=0.4, effects=(0.05, 0.08, 0.10, 0.15)):
    """{total n: {effect: power}} for a 1:1 trial with a binary endpoint."""
    return {n: {e: power(p0, min(0.99, p0 + e), n / 2) for e in effects} for n in sizes if n}


def burn_from_financials(periods):
    """
    Cash and yearly operating burn from SEC XBRL periods (fetch_sec_data output).
    Uses the latest period with both a cash value and an operating cash flow.
    """
    rows = []
    for end, m in (periods or {}).items():
        cash = (m.get('CashAndCashEquivalentsAtCarryingValue') or {}).get('value')
        securities = sum((m.get(k) or {}).get('value') or 0 for k in
                         ('ShortTermInvestments', 'MarketableSecuritiesCurrent', 'AvailableForSaleSecuritiesDebtSecuritiesCurrent'))
        cfo = m.get('NetCashProvidedByUsedInOperatingActivities') or {}
        rows.append((end, cash, securities, cfo))
    rows.sort(key=lambda r: r[0], reverse=True)
    cash = next(((c or 0) + s for _, c, s, _ in rows if c is not None), None)
    for end, _, _, cfo in rows:
        if cfo.get('value') is not None and cfo.get('start'):
            months = max(1, round((_date(end) - _date(cfo['start'])).days / 30.4))
            return cash, -cfo['value'] * 12 / months if cfo['value'] < 0 else 0.0
    return cash, None
