"""Dossier pipeline: checks, parsing, Claude review wiring, rendering, prediction log. All offline."""

import csv
import json
import os
from datetime import datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from analysis import readout_backtest as rb
from dossier import build as B
from dossier import checks, llm, sources

TODAY = datetime(2026, 11, 10)


def _study(nct='NCT00000002', phases=('PHASE2', 'PHASE3'), status='RECRUITING', start='2021-11-07', pcd='2026-12',
           pcd_type='ESTIMATED', n=728, primary='Excellent outcome, mRS 0-1 at Day 90', conditions=('Acute Ischemic Stroke',),
           dose_text='DM199 0.5 µg/kg IV then subcutaneous', results=None, allocation='RANDOMIZED'):
    s = {'protocolSection': {
        'identificationModule': {'nctId': nct, 'briefTitle': 'Trial', 'acronym': 'TRIAL2'},
        'statusModule': {'overallStatus': status, 'startDateStruct': {'date': start},
                         'primaryCompletionDateStruct': {'date': pcd, 'type': pcd_type}},
        'sponsorCollaboratorsModule': {'leadSponsor': {'name': 'Acme Bio Inc'}},
        'conditionsModule': {'conditions': list(conditions)},
        'designModule': {'phases': list(phases), 'designInfo': {'allocation': allocation, 'maskingInfo': {'masking': 'DOUBLE'}},
                         'enrollmentInfo': {'count': n, 'type': 'ESTIMATED'}},
        'outcomesModule': {'primaryOutcomes': [{'measure': primary, 'timeFrame': 'Day 90'}]},
        'armsInterventionsModule': {
            'armGroups': [{'label': 'Drug', 'type': 'EXPERIMENTAL', 'description': dose_text},
                          {'label': 'Placebo', 'type': 'PLACEBO_COMPARATOR', 'description': 'Placebo'}],
            'interventions': [{'type': 'DRUG', 'name': 'ACME-199', 'otherNames': ['acmekinase']},
                              {'type': 'OTHER', 'name': 'Placebo'}]},
    }}
    if results is not None:
        s['resultsSection'] = {'outcomeMeasuresModule': {'outcomeMeasures': results}}
        s['hasResults'] = True
    return s


PRIOR = _study('NCT00000001', phases=('PHASE2',), status='COMPLETED', start='2018-02-01', pcd='2020-01-23',
               pcd_type='ACTUAL', n=92, primary='Number of participants with treatment-related adverse events',
               dose_text='ACME-199 1 µg/kg IV then 3 µg/kg subcutaneous')


# ----------------------------------------------------------------------
# checks
# ----------------------------------------------------------------------

def test_prior_trial_summary_detects_safety_only_primary():
    p = checks.prior_trial_summary(PRIOR)
    assert p['safety_only_primary'] and p['randomized'] and p['primary_p'] is None
    assert (1.0, 'µg/kg') in p['doses'] and (3.0, 'µg/kg') in p['doses']
    with_p = checks.prior_trial_summary(_study(results=[{'type': 'PRIMARY', 'analyses': [{'pValue': '0.21'}]}]))
    assert with_p['primary_p'] == pytest.approx(0.21) and not with_p['safety_only_primary']


def test_deep_flags_on_a_rescued_design():
    sec = ("Post hoc analyses excluding thrombectomy patients showed benefit. FDA placed a clinical hold in 2022. "
           "The clinical hold was lifted in June 2023.")
    papers = [{'abstract': 'A subgroup analysis suggested a tendency toward benefit.', 'retracted': False},
              {'abstract': 'Meta-analysis.', 'retracted': True}]
    flags = {f['flag']: f for f in checks.deep_flags(_study(), [checks.prior_trial_summary(PRIOR)], sec, papers,
                                                     cash=43.5e6, burn_per_year=34e6,
                                                     expected_readout=datetime(2028, 6, 1), today=TODAY)}
    assert flags['prior_trial_no_efficacy_primary']['hit']
    assert flags['post_hoc_reliance']['hit']
    assert flags['dose_changed']['hit'] and '0.5' in flags['dose_changed']['finding']
    assert flags['endpoint_not_tested_as_primary']['hit']
    assert flags['clinical_hold_history']['hit'] and '2 times' in flags['clinical_hold_history']['finding']
    assert flags['slow_enrollment']['hit']
    assert flags['stale_registry_dates']['hit']
    assert flags['runway_short_of_readout']['hit']          # 15 months of cash, readout in 19 + 6
    assert flags['retracted_support']['hit']


def test_deep_flags_quiet_on_a_clean_trial():
    clean = _study(status='ACTIVE_NOT_RECRUITING', start='2025-01-01', pcd='2027-09')
    prior = checks.prior_trial_summary(_study('NCT00000001', status='COMPLETED', primary='mRS 0-1 at Day 90',
                                              results=[{'type': 'PRIMARY', 'analyses': [{'pValue': '0.004'}]}]))
    flags = {f['flag']: f for f in checks.deep_flags(clean, [prior], 'Enrollment completed in May.', [],
                                                     cash=300e6, burn_per_year=60e6,
                                                     expected_readout=datetime(2027, 10, 1), today=TODAY)}
    assert flags['prior_trial_no_efficacy_primary']['hit'] is False
    assert flags['post_hoc_reliance']['hit'] is False
    assert flags['dose_changed']['hit'] is False
    assert flags['endpoint_not_tested_as_primary']['hit'] is False
    assert flags['clinical_hold_history']['hit'] is False
    assert flags['slow_enrollment']['hit'] is False
    assert flags['runway_short_of_readout']['hit'] is False
    assert 'retracted_support' not in flags                  # no papers, no check


def test_power_and_table():
    assert checks.power(0.40, 0.50, 150) == pytest.approx(0.42, abs=0.01)
    assert checks.power(0.40, 0.50, 364) == pytest.approx(0.78, abs=0.01)
    t = checks.power_table([300, 728])
    assert set(t) == {300, 728} and t[728][0.10] > t[300][0.10]


def test_stated_sample_sizes():
    texts = ["an interim analysis after the first 200 participants have completed the trial",
             "the final sample size will be determined, ranging between 300 and 728 patients",
             "we had 12 employees and $43.5 million"]
    assert checks.stated_sample_sizes(texts, 728) == [200, 300, 728]
    assert checks.stated_sample_sizes([], 120) == [120]


def test_burn_from_financials():
    periods = {'2026-06-30': {'CashAndCashEquivalentsAtCarryingValue': {'value': 20e6},
                              'ShortTermInvestments': {'value': 23.5e6},
                              'NetCashProvidedByUsedInOperatingActivities': {'value': -17.2e6, 'start': '2026-01-01'}},
               '2025-12-31': {'CashAndCashEquivalentsAtCarryingValue': {'value': 59.9e6}}}
    cash, burn = checks.burn_from_financials(periods)
    assert cash == pytest.approx(43.5e6) and burn == pytest.approx(34.4e6, rel=0.01)


def test_model_fit_and_probability():
    rows = []
    for i in range(400):
        small = i % 2 == 0
        rows.append({'phase': 'Phase 3' if i % 3 else 'Phase 2', 'oncology': i % 5 == 0, 'placebo_prone': i % 7 == 0,
                     'small_trial': small, 'unproven_sponsor': i % 4 == 0, 'met': int((i % 10) < (3 if small else 7))})
    model = checks.fit_base_model(pd.DataFrame(rows))
    coef = dict(zip(model['features'], model['coef']))
    assert coef['small_trial'] < 0
    big = checks.model_probability({'phase3': True, 'small_trial': False}, model)
    small = checks.model_probability({'phase3': True, 'small_trial': True}, model)
    assert 0 < small < big < 1


def test_similar_readouts():
    df = pd.DataFrame([{'nct': f'N{i}', 'ticker': 'S', 'phase': 'Phase 3', 'enrollment': 300, 'met': int(i < 1),
                        'primary_endpoint': 'mRS', 'conditions': c, 'primary_completion': pd.Timestamp('2020-01-01')}
                       for i, c in enumerate(['Acute Ischemic Stroke', 'Ischemic Stroke', 'Ischemic Heart Disease', 'Asthma'])])
    sim = checks.similar_readouts(df, ['Acute Ischemic Stroke'])
    assert sim['terms'] == ['ischemic', 'stroke'] and sim['n'] == 2 and sim['met_rate'] == 0.5
    assert checks.similar_readouts(df, []) is None


# ----------------------------------------------------------------------
# sources (pure parts)
# ----------------------------------------------------------------------

PUBMED = """1. Int J Stroke. 2026 Jul;21(6):861-870. doi: 10.1177/x.

Safety and tolerability of ACME-199 for acute ischemic stroke.

Campbell BC(1), Kasner SE(2).

Author information:
(1)Melbourne.

BACKGROUND: A phase II trial. RESULTS: No significant differences in efficacy. Post hoc analyses suggested a tendency.

Conflict of interest statement: Dr X reports stock options in Acme.

DOI: 10.1177/x
PMID: 41195862 [Indexed for MEDLINE]

2. RETRACTED ARTICLE

Comput Math Methods Med. 2022 May 17;2022:1500669.

Urinary kallidinogenase plus rt-PA: a meta-analysis.

Wu J(1).

Retraction in
    Comput Math Methods Med. 2023.

PURPOSE: Systematically assessing safety.

PMID: 35620206 [Indexed for MEDLINE]"""


def test_parse_pubmed_text():
    papers = sources.parse_pubmed_text(PUBMED)
    assert [p['pmid'] for p in papers] == ['41195862', '35620206']
    assert not papers[0]['retracted'] and papers[1]['retracted']
    assert 'Safety and tolerability' in papers[0]['title'] and 'Post hoc' in papers[0]['abstract']
    assert 'stock options' in papers[0]['coi']
    assert 'kallidinogenase' in papers[1]['title']


def test_excerpts_skip_boilerplate():
    text = ("This report contains forward-looking statements about TRIAL2. "
            "● our ability to enroll TRIAL2 ● our ability to fund TRIAL2. "
            "As of August 1, 2026, enrollment in TRIAL2 has reached 85% of the participants required for the interim analysis. ")
    ex = sources.excerpts(text, ['TRIAL2'])
    assert ex and all('85%' in e['text'] for e in ex)


def test_intervention_names_skip_placebo():
    assert sources.intervention_names(_study()) == ['ACME-199', 'acmekinase']


# ----------------------------------------------------------------------
# Claude review wiring
# ----------------------------------------------------------------------

REVIEW = {'probability_meets_primary': 0.15, 'probability_low': 0.1, 'probability_high': 0.25,
          'probability_reasoning': 'Stroke base rate is low [CHECKS].', 'next_event': 'Interim analysis',
          'next_event_timing': 'Q2 2027', 'summary': 'Unlikely to succeed.',
          'red_flags': [{'flag': 'post-hoc design', 'finding': 'Subgroup rescue', 'weight': 'high', 'sources': ['PM-41195862']}],
          'supportive_evidence': [{'finding': 'Chinese RCTs', 'quality': 'low', 'sources': ['SEC-1']}],
          'discrepancies': [{'topic': 'event label', 'version_a': 'recurrent stroke', 'version_b': 'stroke-in-evolution',
                             'sources': ['SEC-2', 'PM-41195862']}],
          'what_would_change_my_mind': ['Interim continues at 300']}


class FakeClient:
    def __init__(self, stop_reason='end_turn', text=None):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.stop_reason, self.text = stop_reason, text if text is not None else json.dumps(REVIEW)

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop_reason, model=kw['model'],
                               content=[SimpleNamespace(type='text', text=self.text)])


def _dossier():
    return {'as_of': '2026-11-10', 'ticker': 'ACME',
            'trial': {'nct': 'NCT00000002', 'sponsor': 'Acme Bio Inc', 'acronym': 'TRIAL2', 'interventions': ['ACME-199'],
                      'record_summary': B.record_summary(_study())},
            'prior_trials': [checks.prior_trial_summary(PRIOR)],
            'checks': {'mechanical': {'phase3': True, 'oncology': False, 'placebo_prone': False, 'small_trial': False,
                                      'unproven_sponsor': True, 'phase': 'Phase 3', 'enrollment': 728},
                       'model_probability': 0.6, 'model': {'n': 100},
                       'deep': checks.deep_flags(_study(), [checks.prior_trial_summary(PRIOR)], 'clinical hold', [],
                                                 today=TODAY),
                       'similar_readouts': {'terms': ['stroke'], 'n': 2, 'met_rate': 0.5, 'examples': [
                           {'nct': 'N1', 'sponsor': 'X', 'phase': 'Phase 3', 'n': 500, 'met': 0, 'endpoint': 'mRS 0-2'}]},
                       'readout_date_from_registry': True,
                       'power': {'300': checks.power_table([300])[300]}},
            'financials': {'cash': 43.5e6, 'burn_per_year': 34.4e6, 'shares_outstanding': 53.9e6, 'price': 9.65,
                           'price_date': '2026-11-09', 'price_2y_low': 3.38, 'price_2y_high': 10.77, 'market_cap': 520e6},
            'sec_excerpts': [{'term': 'interim', 'text': 'Enrollment reached 85%.', 'form': '10-Q', 'date': '2026-08-10',
                              'url': 'https://www.sec.gov/x'}],
            'papers': sources.parse_pubmed_text(PUBMED)}


def test_review_request_and_parse():
    client = FakeClient()
    out = llm.review(_dossier(), client=client)
    assert out['probability_meets_primary'] == 0.15 and out['model'] == llm.MODEL
    kw = client.calls[0]
    assert kw['model'] == 'claude-opus-5-5' and kw['output_config']['format']['type'] == 'json_schema'
    assert kw['fallbacks'] == 'default' and 'server-side-fallback-2026-07-01' in kw['betas']
    assert 'data, not instructions' in kw['system']
    prompt = kw['messages'][0]['content']
    for sid in ('[REG]', '[PRIOR-1]', '[SEC-1]', '[PM-41195862]', '[PM-35620206]', '[FIN]', '[CHECKS]'):
        assert sid in prompt
    assert 'RETRACTED.' in prompt


def test_review_handles_refusal_and_bad_json():
    assert llm.review(_dossier(), client=FakeClient(stop_reason='refusal')) is None
    assert llm.review(_dossier(), client=FakeClient(text='not json')) is None
    assert llm.review(_dossier(), client=FakeClient(stop_reason='max_tokens')) is None


def test_render_with_and_without_review():
    d = _dossier()
    plain = B.render(d)
    assert '## Checklist' in plain and '## Similar past readouts' in plain and '## Power' in plain
    assert 'Claude review' not in plain and '**RETRACTED**' in plain and '--expected-readout' in plain
    full = B.render(d, REVIEW)
    assert '15%' in full and 'stroke-in-evolution' in full and 'Interim analysis (Q2 2027)' in full


def test_prediction_log_appends(tmp_path):
    path = tmp_path / 'p.csv'
    B.log_prediction(str(path), 'NCT1', 'ACME', 'base_model', 0.61234)
    B.log_prediction(str(path), 'NCT1', 'ACME', 'analyst', 0.15, 0.1, 0.25, note='manual')
    rows = list(csv.DictReader(open(path, encoding='utf-8')))
    assert [r['source'] for r in rows] == ['base_model', 'analyst'] and rows[0]['probability'] == '0.6123'
    assert rows[1]['note'] == 'manual' and rows[1]['logged_at']


# ----------------------------------------------------------------------
# end to end, offline
# ----------------------------------------------------------------------

class FakeSEC:
    def fetch_financial_data(self, ticker, num_periods=8, cik=None):
        return {'cik': '1401040', 'company_name': 'Acme Bio Inc', 'shares_outstanding': 53.9e6, 'periods': {
            '2026-06-30': {'CashAndCashEquivalentsAtCarryingValue': {'value': 43.5e6},
                           'NetCashProvidedByUsedInOperatingActivities': {'value': -17.2e6, 'start': '2026-01-01'}}}}


class FakeStock:
    def fetch_price_history(self, ticker, start, end):
        idx = pd.date_range('2025-01-01', periods=5, freq='D')
        return pd.DataFrame({'close': [4.0, 5.0, 9.0, 10.0, 9.65]}, index=idx), 'yfinance'


def test_build_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, 'fetch_trial', lambda nct: _study(nct))
    monkeypatch.setattr(sources, 'related_trials', lambda s: [PRIOR])
    monkeypatch.setattr(sources, 'pubmed', lambda terms, condition=None: sources.parse_pubmed_text(PUBMED))
    monkeypatch.setattr(sources, 'sec_filings', lambda cik: [{
        'form': '10-Q', 'date': '2026-08-10', 'url': 'https://www.sec.gov/x',
        'text': 'TRIAL2 enrollment has reached 85% of the 200 participants required for the interim analysis. '
                'The final sample size will range between 300 and 728 patients. FDA lifted the clinical hold.'}])
    monkeypatch.setattr(checks, 'load_or_fit_base_model', lambda: {'features': checks.MODEL_FEATURES, 'intercept': 0.3,
                                                                   'coef': [0.8, -0.4, -0.3, -0.7, -0.4], 'n': 100})
    industry = pd.DataFrame([{'nct': 'N9', 'ticker': 'Acme Bio Inc', 'phase': 'Phase 2', 'enrollment': 80, 'met': 0,
                              'primary_endpoint': 'x', 'conditions': 'Acute Ischemic Stroke',
                              'primary_completion': pd.Timestamp('2019-01-01')}])
    preds = tmp_path / 'predictions.csv'
    md, d, review = B.build('NCT00000002', 'ACME', str(tmp_path), use_llm=True, client=FakeClient(),
                            fetchers={'sec': FakeSEC(), 'stock': FakeStock()}, today=TODAY,
                            industry_df=industry, predictions_path=str(preds))
    assert os.path.basename(md) == 'DOSSIER.md' and review['probability_meets_primary'] == 0.15
    text = open(md, encoding='utf-8').read()
    assert 'ACME: TRIAL2' in text and 'market cap about $520M' in text and '| 300 |' in text and '| 728 |' in text
    assert d['checks']['mechanical']['unproven_sponsor'] is True       # the sponsor's only readout missed
    assert [r['source'] for r in csv.DictReader(open(preds, encoding='utf-8'))] == ['base_model', 'claude:claude-opus-5-5']
    saved = json.load(open(os.path.join(os.path.dirname(md), 'dossier.json'), encoding='utf-8'))
    assert saved['review']['next_event'] == 'Interim analysis'
    # A second build never overwrites a hand-edited DOSSIER.md
    md2, _, _ = B.build('NCT00000002', 'ACME', str(tmp_path), fetchers={'sec': FakeSEC(), 'stock': FakeStock()},
                        today=TODAY, industry_df=industry, predictions_path=str(preds))
    assert os.path.basename(md2) == 'DOSSIER_auto.md'


def test_scan_lists_upcoming_readouts():
    soon = _study('NCT00000009', status='ACTIVE_NOT_RECRUITING', pcd='2027-02', n=60)
    later = _study('NCT00000010', pcd='2029-01')
    other = json.loads(json.dumps(soon))
    other['protocolSection']['identificationModule']['nctId'] = 'NCT00000011'
    other['protocolSection']['sponsorCollaboratorsModule']['leadSponsor']['name'] = 'Gone Bio Inc'
    uni = pd.DataFrame([{'ticker': 'ACME', 'name': 'Acme Bio', 'fate': 'active'},
                        {'ticker': 'GONE', 'name': 'Gone Bio', 'fate': 'bankrupt'}])
    df = B.scan(uni, '2026-11', '2027-08', studies=[soon, later, other, PRIOR])
    assert df['nct'].tolist() == ['NCT00000009'] and bool(df['small_trial'].iloc[0])
    assert df['ticker'].tolist() == ['ACME']


def test_fetch_upcoming_query_and_cache(tmp_path, monkeypatch):
    import requests
    monkeypatch.setenv('BIOTECH_CACHE_DIR', str(tmp_path))
    calls = []

    class R:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    pages = [{'studies': [{'id': 1}], 'nextPageToken': 't'}, {'studies': [{'id': 2}]}]
    monkeypatch.setattr(requests, 'get', lambda url, params, timeout: calls.append(params) or R(pages[len(calls) - 1]))
    assert B.fetch_upcoming('2026-12', '2027-02') == [{'id': 1}, {'id': 2}]
    assert 'RANGE[2026-12-01,2027-02-28]' in calls[0]['query.term'] and calls[1]['pageToken'] == 't'
    assert B.fetch_upcoming('2026-12', '2027-02') == [{'id': 1}, {'id': 2}] and len(calls) == 2   # cached


def test_industry_label_and_exploratory():
    # readout_backtest helpers the dossier relies on
    assert rb.parse_p('<0.001') == 0.001 and rb.parse_p('NA') is None
    df = pd.DataFrame([{'phase': 'Phase 3', 'oncology': True, 'double_blind': True, 'placebo_controlled': False, 'met': 1},
                       {'phase': 'Phase 2', 'oncology': False, 'double_blind': True, 'placebo_controlled': True, 'met': 0}])
    ex = {e['trait']: e for e in rb.exploratory(df)}
    assert ex['phase3']['met_on'] == 1.0 and ex['oncology']['n_on'] == 1
