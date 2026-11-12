"""Assemble, render and log a dossier; scan a universe for upcoming readouts."""

import csv
import json
import logging
import os
import re
from datetime import datetime, timedelta

from dossier import checks, sources

logger = logging.getLogger(__name__)

PREDICTIONS_FIELDS = ['logged_at', 'nct', 'ticker', 'source', 'probability', 'low', 'high', 'next_event',
                      'next_event_timing', 'note']


def record_summary(study):
    """The parts of a registry record a reader needs, trimmed."""
    ps = study.get('protocolSection', {})
    return {
        'title': ps.get('identificationModule', {}).get('officialTitle') or ps.get('identificationModule', {}).get('briefTitle'),
        'status': ps.get('statusModule', {}),
        'design': ps.get('designModule', {}),
        'conditions': ps.get('conditionsModule', {}).get('conditions', []),
        'arms': ps.get('armsInterventionsModule', {}),
        'outcomes': ps.get('outcomesModule', {}),
        'eligibility': (ps.get('eligibilityModule', {}).get('eligibilityCriteria') or '')[:3000],
        'description': (ps.get('descriptionModule', {}).get('detailedDescription') or '')[:3000],
    }


def sponsor_has_win(sponsor, related_summaries, industry_df=None, before=None):
    """Did the sponsor have a randomized readout that met its primary endpoint (before `before`)?"""
    if any(p['randomized'] and p['primary_p'] is not None and p['primary_p'] < 0.05 for p in related_summaries):
        return True
    if industry_df is not None and len(industry_df):
        from data_pipeline.fetch_clinical_trials import sponsor_matches
        rows = industry_df[industry_df['ticker'].map(lambda s: sponsor_matches(s, sponsor) or sponsor_matches(sponsor, s))]
        if before is not None:
            rows = rows[rows['primary_completion'] < before]
        return bool((rows['met'] == 1).any())
    return False


def collect(nct, ticker=None, today=None, expected_readout=None, fetchers=None, industry_df=None):
    """Everything the dossier shows, as one dict (also saved as dossier.json)."""
    today = today or datetime.now()
    study = sources.fetch_trial(nct)
    ps = study['protocolSection']
    sponsor = ps.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', '')
    start = checks._date(ps.get('statusModule', {}).get('startDateStruct', {}).get('date'))

    related = []
    try:
        related = sources.related_trials(study)
    except Exception as e:
        logger.warning(f"related trials: {e}")
    priors = [checks.prior_trial_summary(s) for s in related]
    priors = [p for p in priors if (checks._date(p['primary_completion']) or today) < (start or today)
              and set(p['phases'] or []) & {'PHASE1', 'PHASE2', 'PHASE3'}]

    import pandas as pd
    win = sponsor_has_win(sponsor, priors, industry_df, pd.Timestamp(start) if start else None)
    mech = checks.mechanical_flags(study, win)
    try:
        model = checks.load_or_fit_base_model()
        model_p = checks.model_probability(mech, model)
    except Exception as e:
        logger.warning(f"base model unavailable: {e}")
        model, model_p = None, None

    names = sources.intervention_names(study)
    acronym = ps.get('identificationModule', {}).get('acronym')
    sec_excerpts, financials, filings_text = [], {}, ''
    sec = (fetchers or {}).get('sec')
    if ticker and sec is not None:
        try:
            fin = sec.fetch_financial_data(ticker, num_periods=8)
            cik = fin.get('cik')
            cash, burn = checks.burn_from_financials(fin.get('periods'))
            financials = {'cik': cik, 'company': fin.get('company_name'), 'cash': cash, 'burn_per_year': burn,
                          'shares_outstanding': fin.get('shares_outstanding')}
            for f in sources.sec_filings(cik):
                filings_text += ' ' + f['text']
                for e in sources.excerpts(f['text'], [acronym] + names[:3] + sources.KEYWORDS, max_per_term=2):
                    sec_excerpts.append({**e, 'form': f['form'], 'date': f['date'], 'url': f['url']})
        except Exception as e:
            logger.warning(f"SEC sources: {e}")
    stock = (fetchers or {}).get('stock')
    if ticker and stock is not None:
        try:
            hist, src = stock.fetch_price_history(ticker, (today - timedelta(days=730)).strftime('%Y-%m-%d'),
                                                  today.strftime('%Y-%m-%d'))
            if not hist.empty:
                close = float(hist['close'].iloc[-1])
                financials.update({'price': close, 'price_date': str(hist.index[-1].date()), 'price_source': src,
                                   'price_2y_low': float(hist['close'].min()), 'price_2y_high': float(hist['close'].max())})
                if financials.get('shares_outstanding'):
                    financials['market_cap'] = close * financials['shares_outstanding']
        except Exception as e:
            logger.warning(f"prices: {e}")

    papers = []
    try:
        cond = ' OR '.join(ps.get('conditionsModule', {}).get('conditions', [])[:2])
        papers = sources.pubmed([n for n in names if not re.search(r'\s', n) or len(n) < 40][:4], cond or None)
    except Exception as e:
        logger.warning(f"PubMed: {e}")

    pcd = ps.get('statusModule', {}).get('primaryCompletionDateStruct', {})
    readout = expected_readout or checks._date(pcd.get('date'))
    deep = checks.deep_flags(study, priors, filings_text, papers, financials.get('cash'),
                             financials.get('burn_per_year'), readout, today)
    n = (ps.get('designModule', {}).get('enrollmentInfo') or {}).get('count')
    sizes = checks.stated_sample_sizes([e['text'] for e in sec_excerpts], n)
    similar = checks.similar_readouts(industry_df, ps.get('conditionsModule', {}).get('conditions', []))
    return {
        'as_of': today.strftime('%Y-%m-%d'), 'ticker': ticker,
        'trial': {'nct': nct, 'sponsor': sponsor, 'acronym': acronym, 'interventions': names,
                  'record_summary': record_summary(study)},
        'prior_trials': priors,
        'checks': {'mechanical': {k: mech[k] for k in checks.MODEL_FEATURES + ['phase', 'enrollment']},
                   'model_probability': model_p, 'model': model, 'deep': deep,
                   'similar_readouts': similar, 'readout_date_used': readout.strftime('%Y-%m-%d') if readout else None,
                   'readout_date_from_registry': expected_readout is None,
                   'power': {str(k): v for k, v in checks.power_table(sizes).items()}},
        'financials': financials, 'sec_excerpts': sec_excerpts[:40], 'papers': papers,
    }


# ----------------------------------------------------------------------
# Rendering
# ----------------------------------------------------------------------

def _pct(v):
    return 'n/a' if v is None else f"{v * 100:.0f}%"


def render(d, review=None):
    t, c, fin = d['trial'], d['checks'], d.get('financials') or {}
    rs = t['record_summary']
    design = rs.get('design', {})
    status = rs.get('status', {})
    prim = (rs.get('outcomes', {}).get('primaryOutcomes') or [{}])[0]
    L = [f"# {d.get('ticker') or t['sponsor']}: {t.get('acronym') or t['nct']} ({t['nct']})", "",
         f"*Dossier built {d['as_of']} from public sources. Not investment advice.*", ""]
    L += ["## Summary", ""]
    if review:
        L += [f"- **Claude review ({review.get('model', 'Claude')}):** {review['summary']}",
              f"- **Probability of meeting the primary endpoint:** {_pct(review['probability_meets_primary'])} "
              f"(range {_pct(review['probability_low'])} to {_pct(review['probability_high'])}). {review['probability_reasoning']}",
              f"- **Next event:** {review['next_event']} ({review['next_event_timing']})"]
    sim = c.get('similar_readouts')
    if sim and sim.get('n'):
        L.append(f"- **Similar past readouts:** {sim['n']} industry trials in '{' '.join(sim['terms'])}' met their primary "
                 f"endpoint {_pct(sim['met_rate'])} of the time (examples below).")
    L += [f"- **Base-rate model:** {_pct(c.get('model_probability'))} chance of meeting the primary endpoint, from the "
          f"phase and mechanical red flags only (fitted on {c['model']['n'] if c.get('model') else 'n/a'} past industry "
          f"readouts; it does not know the disease area, and posted-results data overstate success, so treat it as an "
          f"upper anchor).",
          f"- **Deep-dive flags raised:** {sum(1 for f in c['deep'] if f['hit'])} of {len(c['deep'])} "
          f"({', '.join(f['flag'] for f in c['deep'] if f['hit']) or 'none'})."]
    if fin.get('market_cap'):
        L.append(f"- **Market:** ${fin['price']:.2f} on {fin['price_date']}, market cap about ${fin['market_cap'] / 1e6:,.0f}M "
                 f"(2-year range ${fin['price_2y_low']:.2f} to ${fin['price_2y_high']:.2f}).")
    L += ["", "## The trial", "", "| | |", "|---|---|",
          f"| Title | {rs.get('title')} |",
          f"| Sponsor | {t['sponsor']} |",
          f"| Phase / design | {', '.join(design.get('phases') or [])}; {(design.get('designInfo') or {}).get('allocation', '')}, "
          f"masking {((design.get('designInfo') or {}).get('maskingInfo') or {}).get('masking', 'n/a')} |",
          f"| Enrollment | {(design.get('enrollmentInfo') or {}).get('count')} ({(design.get('enrollmentInfo') or {}).get('type', '').lower()}) |",
          f"| Status | {status.get('overallStatus')}; started {status.get('startDateStruct', {}).get('date')}; primary completion "
          f"{status.get('primaryCompletionDateStruct', {}).get('date')} ({status.get('primaryCompletionDateStruct', {}).get('type', '').lower()}) |",
          f"| Primary endpoint | {prim.get('measure', '')}, {prim.get('timeFrame', '')} |",
          f"| Interventions | {', '.join(t['interventions'])} |", ""]

    L += ["## Checklist", "", "**Mechanical flags (backtested):**", "", "| Flag | Value |", "|---|---|"]
    for k in checks.MODEL_FEATURES:
        L.append(f"| {k} | {'yes' if c['mechanical'].get(k) else 'no'} |")
    L += ["", "**Deep-dive flags (heuristics, check the evidence):**", "", "| Flag | Raised | Evidence | Weight |", "|---|---|---|---|"]
    for f in c['deep']:
        hit = 'n/a' if f['hit'] is None else ('**yes**' if f['hit'] else 'no')
        L.append(f"| {f['flag']} | {hit} | {f['finding']} | {f['weight']} |")

    if review:
        L += ["", "## Claude review", "", "**Red flags:**", ""]
        L += [f"- **{r['flag']}** ({r['weight']}): {r['finding']} [{', '.join(r['sources'])}]" for r in review['red_flags']]
        L += ["", "**Supportive evidence:**", ""]
        L += [f"- {s['finding']} (quality: {s['quality']}) [{', '.join(s['sources'])}]" for s in review['supportive_evidence']]
        if review['discrepancies']:
            L += ["", "**Discrepancies between sources:**", ""]
            L += [f"- {x['topic']}: \"{x['version_a']}\" vs \"{x['version_b']}\" [{', '.join(x['sources'])}]"
                  for x in review['discrepancies']]
        L += ["", "**What would change the view:**", ""] + [f"- {w}" for w in review['what_would_change_my_mind']]

    if c.get('readout_date_from_registry') and any(f['flag'] == 'stale_registry_dates' and f['hit'] for f in c['deep']):
        L += ["", "> The registry's completion date looks stale and the runway check used it. Rebuild with "
              "`--expected-readout YYYY-MM-DD` once the filings give a better date."]
    if sim and sim.get('examples'):
        L += ["", f"## Similar past readouts ('{' '.join(sim['terms'])}')", "",
              "| Trial | Sponsor | Phase | n | Met primary | Primary endpoint |", "|---|---|---|---|---|---|"]
        L += [f"| {e['nct']} | {e['sponsor']} | {e['phase']} | {e['n']} | {'yes' if e['met'] else 'no'} | {e['endpoint']} |"
              for e in sim['examples']]
    if c.get('power'):
        effects = sorted({e for v in c['power'].values() for e in v})
        L += ["", "## Power (binary endpoint, 40% placebo response assumed)", "",
              "| Total n | " + " | ".join(f"+{int(e * 100)} pts" for e in effects) + " |",
              "|---" * (len(effects) + 1) + "|"]
        for n, row in sorted(c['power'].items(), key=lambda kv: int(kv[0])):
            L.append(f"| {n} | " + " | ".join(_pct(row[e]) for e in effects) + " |")

    if d['prior_trials']:
        L += ["", "## Earlier trials of this drug by the sponsor", "", "| Trial | Phase | Randomized | n | Status | Primary p | Safety-only primary |",
              "|---|---|---|---|---|---|---|"]
        for p in d['prior_trials']:
            L.append(f"| {p['nct']} | {', '.join(p['phases'] or [])} | {'yes' if p['randomized'] else 'no'} | {p['enrollment']} | "
                     f"{p['status']} | {p['primary_p'] if p['primary_p'] is not None else 'n/a'} | {'yes' if p['safety_only_primary'] else 'no'} |")

    if fin:
        L += ["", "## Money", ""]
        if fin.get('cash') is not None:
            L.append(f"- Cash and short-term investments: ${fin['cash'] / 1e6:.1f}M")
        if fin.get('burn_per_year'):
            L.append(f"- Operating burn: ${fin['burn_per_year'] / 1e6:.1f}M per year "
                     f"(runway about {fin['cash'] / fin['burn_per_year'] * 12:.0f} months)" if fin.get('cash') else '')
        if fin.get('shares_outstanding'):
            L.append(f"- Shares outstanding: {fin['shares_outstanding'] / 1e6:.1f}M")

    if d.get('sec_excerpts'):
        L += ["", "## Filing excerpts", ""]
        for i, e in enumerate(d['sec_excerpts'][:20], 1):
            L.append(f"- [SEC-{i}] {e['form']} {e['date']} ({e['term']}): {e['text'][:500]}")
    if d.get('papers'):
        L += ["", "## Literature", ""]
        for a in d['papers']:
            L.append(f"- [PM-{a['pmid']}] {'**RETRACTED** ' if a['retracted'] else ''}{a['title']} ({a['citation'][:90]})")
    L += ["", "## Sources", "", f"- ClinicalTrials.gov {t['nct']}: https://clinicaltrials.gov/study/{t['nct']}"]
    L += [f"- ClinicalTrials.gov {p['nct']}: https://clinicaltrials.gov/study/{p['nct']}" for p in d['prior_trials']]
    L += sorted({f"- SEC {e['form']} {e['date']}: {e['url']}" for e in d.get('sec_excerpts', [])})
    L += [f"- PubMed {a['pmid']}: https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}/" for a in d.get('papers', [])]
    return '\n'.join(x for x in L if x is not None) + '\n'


# ----------------------------------------------------------------------
# Prediction log (the track record)
# ----------------------------------------------------------------------

def log_prediction(path, nct, ticker, source, probability, low=None, high=None, next_event='', timing='', note=''):
    """Append one timestamped forecast. Never rewrites earlier rows."""
    new = not os.path.exists(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'a', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=PREDICTIONS_FIELDS)
        if new:
            w.writeheader()
        w.writerow({'logged_at': datetime.now().isoformat(timespec='seconds'), 'nct': nct, 'ticker': ticker or '',
                    'source': source, 'probability': None if probability is None else round(probability, 4),
                    'low': low, 'high': high, 'next_event': next_event, 'next_event_timing': timing, 'note': note})


def build(nct, ticker=None, out_dir='dossiers', use_llm=False, client=None, fetchers=None, today=None,
          expected_readout=None, industry_df=None, predictions_path=None):
    d = collect(nct, ticker, today, expected_readout, fetchers, industry_df)
    review = None
    if use_llm:
        from dossier import llm
        review = llm.review(d, client=client)
    folder = os.path.join(out_dir, f"{(ticker or d['trial']['sponsor'].split()[0]).upper()}_{nct}")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'dossier.json'), 'w', encoding='utf-8') as f:
        json.dump({**d, 'review': review}, f, indent=1, default=str)
    md = os.path.join(folder, 'DOSSIER.md' if not os.path.exists(os.path.join(folder, 'DOSSIER.md')) else 'DOSSIER_auto.md')
    with open(md, 'w', encoding='utf-8') as f:
        f.write(render(d, review))
    predictions_path = predictions_path or os.path.join(out_dir, 'predictions.csv')
    log_prediction(predictions_path, nct, ticker, 'base_model', d['checks']['model_probability'])
    if review:
        log_prediction(predictions_path, nct, ticker, f"claude:{review.get('model')}", review['probability_meets_primary'],
                       review['probability_low'], review['probability_high'], review['next_event'], review['next_event_timing'])
    return md, d, review


# ----------------------------------------------------------------------
# Scan a universe for upcoming readouts
# ----------------------------------------------------------------------

ONGOING = ('RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION')


def fetch_upcoming(start, end):
    """
    Ongoing industry-led randomized Phase 2/3 trials whose primary completion
    falls in the months [start, end] ("YYYY-MM"), in one registry query.
    Cached per day, so a rerun the same day is offline.
    """
    import calendar
    import requests
    from analysis.readout_backtest import API, INDUSTRY_PIECES
    from data_pipeline.utils import cache_path
    y, m = map(int, end.split('-'))
    last = f"{end}-{calendar.monthrange(y, m)[1]:02d}"
    q = (f"AREA[LeadSponsorClass]INDUSTRY AND AREA[DesignAllocation]RANDOMIZED AND "
         f"(AREA[Phase]PHASE2 OR AREA[Phase]PHASE3) AND AREA[PrimaryCompletionDate]RANGE[{start}-01,{last}]")
    params = {'query.term': q, 'fields': INDUSTRY_PIECES, 'pageSize': 1000,
              'filter.overallStatus': '|'.join(ONGOING)}
    cache_dir = cache_path('ct_upcoming')
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{start}_{end}_{datetime.now():%Y%m%d}.json")
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    studies, token = [], None
    while True:
        r = requests.get(API, params={**params, **({'pageToken': token} if token else {})}, timeout=120)
        r.raise_for_status()
        data = r.json()
        studies += data.get('studies', [])
        token = data.get('nextPageToken')
        if not token:
            break
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(studies, f)
    return studies


def scan(universe, start, end, model=None, studies=None):
    """
    Randomized Phase 2/3 trials led by active universe companies with primary
    completion in [start, end]. Trials come from one live registry query
    (fetch_upcoming) unless `studies` is given.
    """
    import pandas as pd
    from data_pipeline.fetch_clinical_trials import sponsor_matches, _name_tokens
    if studies is None:
        studies = fetch_upcoming(start, end)
    by_first = {}
    for _, c in universe.iterrows():
        if c.get('fate', 'active') not in ('active', ''):
            continue
        for name in {c.get('name', ''), c.get('current_name', '')} - {''}:
            tokens = _name_tokens(name)
            if tokens:
                by_first.setdefault(tokens[0], []).append((c['ticker'], name))
    rows = []
    for s in studies:
        ps = s['protocolSection']
        st = ps.get('statusModule', {})
        sponsor = ps.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', '')
        first = (_name_tokens(sponsor) or [''])[0]
        match = next(((t, n) for k in range(1, len(first) + 1) for t, n in by_first.get(first[:k], [])
                      if sponsor_matches(sponsor, n)), None)
        if not match:
            continue
        design = ps.get('designModule', {})
        if (design.get('designInfo') or {}).get('allocation') != 'RANDOMIZED':
            continue
        if not ({'PHASE2', 'PHASE3'} & set(design.get('phases') or [])):
            continue
        if st.get('overallStatus') not in ONGOING:
            continue
        pcd = (st.get('primaryCompletionDateStruct') or {}).get('date', '')
        if not (start <= pcd[:7] <= end):
            continue
        f = checks.design_features(s)
        rows.append({'ticker': match[0], 'company': match[1], 'nct': ps['identificationModule']['nctId'],
                     'phase': f['phase'], 'n': f['enrollment'], 'primary_completion': pcd,
                     'status': st.get('overallStatus'), 'placebo_prone': f['placebo_prone'],
                     'small_trial': f['small_trial'],
                     'condition': f['conditions'][:60], 'title': ps['identificationModule']['briefTitle'][:90]})
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).drop_duplicates('nct').sort_values(['primary_completion', 'ticker'])
