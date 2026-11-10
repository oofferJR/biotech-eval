"""Offline tests for warning letters, clinical holds, Purple Book and synonym merging."""

import io
from datetime import datetime

import pandas as pd
import pytest

from data_pipeline import fetch_sec_events
from data_pipeline.fetch_sec_events import (
    classify_hold_sentence, event_date, group_hold_events, hold_status, ClinicalHoldFetcher,
)
from data_pipeline.fetch_clinical_trials import (
    ClinicalTrialsFetcher, specific_alias_key, parenthetical_codes, normalize_drug_name,
)
from data_pipeline.fetch_fda_data import FDADataFetcher
from processing.clean_transform import DataCleaner
from processing.feature_engineering import FeatureEngineer
from analysis.scoring_model import BiotechScorer


# ---------------------------------------------------------------- clinical holds

@pytest.mark.parametrize("sentence, expected", [
    ('The FDA has placed a clinical hold on the Company\'s LGMD gene therapy trials.', 'placed'),
    ('On July 29, 2022, we were informed that the BEAM-201 IND was placed on clinical hold.', 'placed'),
    ('In December 2022, we announced that the FDA had lifted the clinical hold.', 'lifted'),
    ('The FDA clinical hold following a single adverse event report has been lifted.', 'lifted'),
    ('Our ENVISION study of ELEVIDYS also remains on clinical hold.', 'ongoing'),
    ('The FDA may place a clinical hold on our trials at any time.', None),
    ('If the FDA imposes a clinical hold, our development could be delayed.', None),
    ('We intend to seek to discuss a BLA after the clinical hold is lifted.', None),
    ('Clinical holds are a risk for all biotechnology companies.', None),
])
def test_classify_hold_sentence(sentence, expected):
    assert classify_hold_sentence(sentence) == expected


def test_event_date_prefers_date_in_sentence():
    s = 'We submitted our response in November 2022 and in December 2022, the FDA had lifted the clinical hold.'
    end = s.index('clinical hold') + len('clinical hold')
    assert event_date(s, end, '2023-02-28') == '2022-12-01'
    assert event_date('The FDA lifted the clinical hold.', 30, '2023-02-28') == '2023-02-28'
    # A date after the filing is a plan, not the event
    assert event_date('We expect the hold to be lifted in March 2030.', 40, '2023-02-28') == '2023-02-28'


def _ev(date, kind, codes=(), text=''):
    return {'date': date, 'kind': kind, 'codes': list(codes), 'program': '', 'text': text, 'url': 'u'}


def test_group_hold_events_dedupes_repeats_and_resolves():
    events = [
        _ev('2022-07-29', 'placed', ['BEAM-201']),
        _ev('2022-11-07', 'placed', ['BEAM-201']),      # repeated in the next quarterly report
        _ev('2022-12-01', 'lifted'),                     # no code: resolves the latest open hold
        _ev('2025-06-01', 'placed', ['BEAM-302']),       # a different program
    ]
    holds = group_hold_events(events)
    assert len(holds) == 2
    beam302, beam201 = holds
    assert beam201['is_resolved'] and beam201['date_lifted'] == '2022-12-01'
    assert beam302['codes'] == ['BEAM-302'] and not beam302['is_resolved']


def test_group_hold_events_lift_without_known_placement():
    holds = group_hold_events([_ev('2025-05-01', 'lifted')])
    assert len(holds) == 1 and holds[0]['is_resolved'] and holds[0]['date_placed'] is None


def test_hold_status_stale_after_silence():
    as_of = datetime(2026, 11, 10)
    assert hold_status({'is_resolved': True}, as_of) == 'lifted'
    assert hold_status({'is_resolved': False, 'last_mentioned': '2026-08-05'}, as_of) == 'open'
    assert hold_status({'is_resolved': False, 'last_mentioned': '2022-05-05'}, as_of) == 'stale'


class _Resp:
    def __init__(self, payload=None, text='', status=200, content=b''):
        self._payload, self.text, self.status_code, self.content = payload, text, status, content

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def __bool__(self):          # like requests.Response: falsy for 4xx/5xx
        return self.status_code < 400


def test_hold_fetcher_reads_press_releases_not_contracts(tmp_path, monkeypatch):
    hits = {'hits': {'hits': [
        {'_id': '0001-25-000001:pr.htm', '_source': {'file_date': '2025-07-21', 'form': '8-K',
                                                     'file_type': 'EX-99.1', 'ciks': ['0000873303']}},
        {'_id': '0001-25-000002:contract.htm', '_source': {'file_date': '2025-08-01', 'form': '8-K',
                                                           'file_type': 'EX-10.1', 'ciks': ['0000873303']}},
    ]}}
    pages = {
        'pr.htm': '<p>Today the FDA has placed a clinical hold on SRP-9003 trials.</p>',
        'contract.htm': '<p>"Eligible Candidates" shall exclude any candidate placed on clinical hold.</p>',
    }
    fetched = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if 'efts' in url:
            return _Resp(hits if params['forms'] == '8-K' else {'hits': {'hits': []}})
        fetched.append(url.rsplit('/', 1)[-1])
        return _Resp(text=pages[url.rsplit('/', 1)[-1]])

    monkeypatch.setattr(fetch_sec_events.requests, 'get', fake_get)
    f = ClinicalHoldFetcher(user_agent='test test@example.com')
    f.cache_dir = str(tmp_path)
    holds = f.fetch_holds(873303)
    assert fetched == ['pr.htm']
    assert len(holds) == 1 and holds[0]['codes'] == ['SRP-9003'] and holds[0]['status'] == 'open'


# ---------------------------------------------------------------- FDA: warning letters / Purple Book

def _xlsx(rows):
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
    return buf.getvalue()


def test_warning_letters_keep_only_letters_to_the_company(tmp_path, monkeypatch):
    content = _xlsx([
        {'Posted Date': '09/16/2025', 'Letter Issue Date': '09/09/2025', 'Company Name': 'Novo Nordisk Inc.',
         'Issuing Office': 'CDER', 'Subject': 'False & Misleading Claims', 'Response Letter': None,
         'Closeout Letter': None},
        {'Posted Date': '12/01/2025', 'Letter Issue Date': '11/20/2025', 'Company Name': 'Catalent Indiana, LLC',
         'Issuing Office': 'OMQ', 'Subject': 'CGMP', 'Response Letter': None, 'Closeout Letter': None},
        {'Posted Date': '05/01/2023', 'Letter Issue Date': '04/01/2023', 'Company Name': 'Novo Nordisk A/S',
         'Issuing Office': 'CDER', 'Subject': 'CGMP', 'Response Letter': None, 'Closeout Letter': '01/01/2024'},
    ])
    f = FDADataFetcher('')
    f.cache_dir = str(tmp_path)
    monkeypatch.setattr(f, '_fetch_with_retry', lambda url, params=None, headers=None: _Resp(content=content))
    letters = f._fetch_warning_letters('Novo Nordisk')
    assert [l['date'] for l in letters] == ['2025-09-09', '2023-04-01']
    assert letters[0]['is_closed'] is False and letters[1]['is_closed'] is True


PURPLE_CSV = '''Purple Book Monthly Historical Data Changes Report - October 2026,,,
,,,
N/R/U,Applicant,BLA Number,Proprietary Name,Proper Name,Licensure,Approval Date,Submission Type,Center,Dosage Form,Route of Administration,Marketing Status
N,"Other Co",111,Foo,foo-abc,Licensed,"October 1, 2026",Original,CDER,Injection,IV,Rx
,,,
N/R/U,Applicant,BLA Number,Proprietary Name,Proper Name,Licensure,Approval Date,Submission Type,Center,Dosage Form,Route of Administration,Marketing Status
,"ModernaTX, Inc. ",125752,Spikevax,"COVID-19 Vaccine, mRNA",Licensed,"January 31, 2022",Original,CBER,Injection,IM,Rx
,"ModernaTX, Inc. ",125752,Spikevax,"COVID-19 Vaccine, mRNA",Licensed,"August 22, 2024",Supplement,CBER,Injection,IM,Rx
,"ModernaTX, Inc. ",125796,mresvia,RSV vaccine,Licensed,"May 31, 2024",Original,CBER,Injection,IM,Rx
,"Sarepta Therapeutics, Inc.",125781,ELEVIDYS,delandistrogene,Licensed,"June 22, 2023",Original,CBER,Infusion,IV,Rx
'''


def test_purple_book_adds_cber_products(tmp_path, monkeypatch):
    from data_pipeline.utils import mark_cache_fetched
    f = FDADataFetcher('')
    f.cache_dir = str(tmp_path)
    path = tmp_path / 'purplebook_latest.csv'
    path.write_text(PURPLE_CSV, encoding='utf-8')
    mark_cache_fetched(str(path))
    products = f._fetch_purple_book_approvals('Moderna')
    assert {(p['brand_name'], p['approval_date'], p['center']) for p in products} == {
        ('Spikevax', '2022-01-31', 'CBER'), ('mresvia', '2024-05-31', 'CBER')}

    merged = f._merge_approvals([{'application_number': 'BLA125752', 'brand_name': 'SPIKEVAX'}], products)
    assert [m['brand_name'] for m in merged] == ['SPIKEVAX', 'mresvia']


def test_original_approval_date_ignores_supplements():
    subs = [{'submission_type': 'SUPPL', 'submission_status': 'AP', 'submission_status_date': '20240115'},
            {'submission_type': 'ORIG', 'submission_status': 'AP', 'submission_status_date': '20050301'},
            {'submission_type': 'SUPPL', 'submission_status': 'TA', 'submission_status_date': '20250101'}]
    assert FDADataFetcher._original_approval_date(subs) == '20050301'


# ---------------------------------------------------------------- features / scoring

def test_regulatory_features_and_score_use_hold_status():
    as_of = datetime(2026, 11, 10)
    reg = {
        'company_name': 'X',
        'warning_letters': [{'date': '2025-09-09', 'is_closed': False}, {'date': '2024-04-01', 'is_closed': True},
                            {'date': '2019-01-01', 'is_closed': False}],
        'clinical_holds': [
            {'status': 'open', 'date_placed': '2026-07-01'},
            {'status': 'lifted', 'date_placed': '2025-01-01', 'date_lifted': '2025-03-01'},
            {'status': 'stale', 'date_placed': '2022-05-05'},
        ],
    }
    feats = FeatureEngineer().extract_regulatory_features(reg, as_of=as_of)
    assert feats['recent_warning_count'] == 2 and feats['open_recent_warning_count'] == 1
    assert (feats['active_clinical_hold_count'], feats['recently_lifted_hold_count'],
            feats['stale_clinical_hold_count']) == (1, 1, 1)

    factors = BiotechScorer()._score_regulatory(feats)['factors']
    assert any('(1 open, 1 closed out) (-14)' in f for f in factors)
    assert any('Clinical holds: 1 active, 1 recently lifted, 1 unconfirmed/stale (-28)' in f for f in factors)


def test_holds_from_trials():
    holds = DataCleaner.holds_from_trials([
        {'nct_id': 'NCT1', 'status': 'Suspended', 'why_stopped': 'FDA clinical hold', 'date': '2026-09-01',
         'interventions': ['ACM-1']},
        {'nct_id': 'NCT2', 'status': 'Terminated', 'why_stopped': 'Partial clinical hold', 'date': '2021-01-01'},
    ], as_of=datetime(2026, 11, 10))
    assert [h['status'] for h in holds] == ['open', 'past']
    assert holds[1]['partial'] is True and holds[0]['program'] == 'ACM-1'


def test_pipeline_score_keeps_rising_with_depth():
    scorer = BiotechScorer()

    def pipe(expected):
        return {'pipeline_maturity_score': 70, 'pipeline_diversity_score': 70, 'late_stage_candidate_count': 5,
                'expected_approvals': expected, 'drug_candidates': [{}] * 20,
                'lead_candidates': [{'highest_phase_str': 'Phase 3'}], 'average_trial_progress': 50}

    scores = [scorer._score_pipeline(pipe(e))['score'] for e in (1, 2, 4, 8)]
    assert scores == sorted(scores) and len(set(scores)) == 4
    assert scores[-1] < 100      # 100 needs maturity + diversity + depth all maxed


def test_expected_approvals_feature(as_of):
    pipeline = {'trials': [], 'drug_candidates': [
        {'name': 'A', 'highest_phase_str': 'Phase 3', 'is_active': True, 'trials': ['a'], 'conditions': ['X']},
        {'name': 'B', 'highest_phase_str': 'Phase 1', 'is_active': True, 'trials': ['b'], 'conditions': ['Y']},
    ]}
    feats = FeatureEngineer().extract_pipeline_features(pipeline, as_of=as_of)
    assert feats['expected_approvals'] == pytest.approx(0.66)


# ---------------------------------------------------------------- synonyms

@pytest.mark.parametrize("alias, expected", [
    ('NVX-CoV2373', 'nvx-cov2373'),
    ('SARS-CoV-2 rS/Matrix-M Adjuvant', 'sars-cov-2 rs matrix-m adjuvant'),
    ('Influenza vaccine', None),
    ('2024-25 COVID-19 vaccination', None),
    ('Novavax', None),
    ('Omicron XBB.1.5', 'omicron xbb 1 5'),
])
def test_specific_alias_key(alias, expected):
    assert specific_alias_key(alias, 'Novavax') == expected


def test_parenthetical_codes_and_arm_labels():
    assert parenthetical_codes('Tofersen 100 mg (BIIB067)') == ['BIIB067']
    assert normalize_drug_name('SARS-CoV-2 rS - Phase 1') == 'sars-cov-2 rs'


def _trial(nct, drugs, others, phase='Phase 3', status='Recruiting'):
    return {'nct_id': nct, 'phase_normalized': phase, 'status': status, 'intervention_names': list(drugs),
            'intervention_types': ['Biological'] * len(drugs), 'intervention_other_names': list(others),
            'primary_completion_date': '2027-01-01', 'conditions': ['COVID-19'], 'is_lead_sponsor': True}


def test_synonyms_merge_through_other_names():
    trials = [
        _trial('T1', ['NVX-CoV2373'], [['Monovalent SARS-CoV-2 rS vaccine']]),
        _trial('T2', ['SARS-CoV-2 rS/Matrix-M1 Adjuvant', 'Placebo'], [['NVX-CoV2373'], ['Saline']], phase='Phase 2'),
        _trial('T3', ['Tofersen (BIIB067)'], [[]]),
        _trial('T4', ['BIIB067'], [[]], phase='Phase 1'),
        # A generic other-name must not chain unrelated vaccines together
        _trial('T5', ['tNIV'], [['Influenza vaccine']]),
        _trial('T6', ['qNIV'], [['Influenza vaccine']]),
    ]
    c = ClinicalTrialsFetcher()._extract_drug_candidates(trials, as_of=datetime(2026, 1, 15), company_name='Novavax')
    by_name = {v['name']: v for v in c.values()}
    assert len(c) == 4
    nvx = next(v for v in c.values() if 'NVX-CoV2373' in v['aliases'])
    assert sorted(nvx['trials']) == ['T1', 'T2'] and nvx['highest_phase_str'] == 'Phase 3'
    tof = next(v for v in c.values() if 'BIIB067' in v['aliases'])
    assert sorted(tof['trials']) == ['T3', 'T4']
    assert {'tNIV', 'qNIV'} <= set(by_name)


# ---------------------------------------------------------------- PDUFA dates

from data_pipeline.fetch_sec_events import pdufa_mentions, latest_pdufa_dates, relabel_unnamed


@pytest.mark.parametrize("sentence, filed, date, approx, drug", [
    ("The PDUFA target action date for the sNDA for vutrisiran is March 23, 2025.", "2025-02-13",
     "2025-03-23", False, "vutrisiran"),
    ("FDA has assigned a PDUFA date for mRNA-1010 of August 5, 2026.", "2026-07-31", "2026-08-05", False, "mRNA-1010"),
    ("The PDUFA target action date for cemdisiran , an investigational RNAi therapeutic for the treatment of adult "
     "patients with generalized myasthenia gravis who are anti-acetylcholine receptor antibody-positive, is in "
     "November 2026.", "2026-10-29", "2026-11-01", True, "cemdisiran"),
    # No year: the next April after a January filing
    ("Chronic spontaneous urticaria sBLA resubmitted (PDUFA April 18)", "2025-01-13", "2025-04-18", False,
     "Undisclosed product"),
])
def test_pdufa_mentions(sentence, filed, date, approx, drug):
    [m] = pdufa_mentions(sentence, filed)
    assert (m['date'], m['date_approximate'], m['drug_name']) == (date, approx, drug)


def test_pdufa_ignores_unrelated_far_dates_and_headers():
    s = ("Revenue guidance assumes approval by the PDUFA date, and our GAAP results for the three months ended "
         "and the reconciliation tables included in this press release cover periods through the fiscal year "
         "ended December 31, 2024.")
    assert pdufa_mentions(s, "2025-02-13") == []
    assert pdufa_mentions("PDUFA " + "x" * 800 + " March 1, 2025", "2025-01-01") == []
    assert pdufa_mentions("No goal-date words here, March 1, 2025.", "2025-01-01") == []
    # "mid-2025" is not a drug code
    [m] = pdufa_mentions("Approval expected mid-2025; PDUFA date of June 1, 2025.", "2025-01-01")
    assert m['drug_name'] == "Undisclosed product"


def test_latest_pdufa_date_wins_and_unnamed_deduped():
    mentions = [
        {'drug_name': 'nusinersen', 'date': '2025-09-22', 'date_approximate': False, 'filing_date': '2025-02-12'},
        {'drug_name': 'nusinersen', 'date': '2026-04-03', 'date_approximate': False, 'filing_date': '2025-10-30'},
        {'drug_name': 'Undisclosed product', 'drug_identified': False, 'date': '2026-04-03',
         'date_approximate': False, 'filing_date': '2025-10-30'},
        {'drug_name': 'Undisclosed product', 'drug_identified': False, 'date': '2026-05-24',
         'date_approximate': False, 'filing_date': '2026-02-06'},
    ]
    out = latest_pdufa_dates(mentions)
    assert [(m['drug_name'], m['date']) for m in out] == [('nusinersen', '2026-04-03'),
                                                          ('Undisclosed product', '2026-05-24')]


def test_relabel_unnamed_uses_known_products():
    dates = [{'drug_name': 'Undisclosed product', 'drug_identified': False, 'date': '2026-05-24',
              'text': 'LEQEMBI IQLIK subcutaneous initiation granted Priority Review with a PDUFA date of May 24, 2026'},
             {'drug_name': 'mRNA-1010', 'date': '2026-08-05', 'text': 'x'}]
    out = relabel_unnamed(dates, ['Leqembi', 'Aduhelm', None, 'mRNA'])
    assert out[0]['drug_name'] == 'Leqembi' and out[1]['drug_name'] == 'mRNA-1010'


def test_upcoming_vs_past_pdufa_features():
    reg = {'upcoming_fda_dates': [
        {'date': '2026-11-30', 'drug_name': 'povetacicept'},
        {'date': '2026-11-01', 'drug_name': 'cemdisiran', 'date_approximate': True},   # this month: still upcoming
        {'date': '2025-03-23', 'drug_name': 'vutrisiran'},
    ]}
    feats = FeatureEngineer().extract_regulatory_features(reg, as_of=datetime(2026, 11, 10))
    assert [u['drug_name'] for u in feats['upcoming_fda_dates']] == ['cemdisiran', 'povetacicept']
    assert feats['upcoming_fda_dates'][1]['days_until'] == 20
    assert [p['drug_name'] for p in feats['past_pdufa_dates']] == ['vutrisiran']


# ---------------------------------------------------------------- openFDA error handling

def test_openfda_404_is_empty_but_failures_are_not_cached(tmp_path, monkeypatch):
    f = FDADataFetcher('')
    f.cache_dir = str(tmp_path)
    monkeypatch.setattr(f, '_fetch_with_retry', lambda url, params=None, headers=None: _Resp(status=404))
    assert f._fetch_drugsfda_approvals('Nobody Bio') == []
    assert list(tmp_path.glob('*_approvals_v3.json'))           # genuine "no matches" is cached

    g = FDADataFetcher('')
    g.cache_dir = str(tmp_path / 'g')
    (tmp_path / 'g').mkdir()
    monkeypatch.setattr(g, '_fetch_with_retry', lambda url, params=None, headers=None: _Resp(status=503))
    with pytest.raises(Exception):
        g._fetch_drugsfda_approvals('Acme Bio')
    assert not list((tmp_path / 'g').glob('*_approvals_v3.json'))


# ---------------------------------------------------------------- advisory committees

ADCOMM_CASES = [
    ('The committee will discuss the Biologics License Application (BLA) 125781 from Sarepta Therapeutics, Inc. '
     'for delandistrogene moxeparvovec with the requested indication for the treatment of DMD.',
     'The meeting will be held virtually on May 12, 2023, from 9 a.m.', 'Sarepta Therapeutics',
     ('2023-05-12', 'delandistrogene moxeparvovec')),
    ('Agenda: The committee will discuss new drug application (NDA) 215887, for tofersen (BIIB067) intrathecal '
     'injection, submitted by Biogen Inc., for the treatment of amyotrophic lateral sclerosis.',
     'The meeting will be held virtually on March 22, 2023.', 'Biogen', ('2023-03-22', 'tofersen')),
    ('Agenda: The committee will discuss supplemental biologics license application (sBLA) 125387, aflibercept '
     'solution for intravitreal injection, submitted by Regeneron Pharmaceuticals, Inc. The supplement ...',
     'The meeting will be held on January 9, 2023.', 'Regeneron Pharmaceuticals', ('2023-01-09', 'aflibercept')),
    ('This meeting will be held to discuss an Emergency Use Authorization (EUA) request by Novavax for a vaccine '
     'to prevent COVID-19 in individuals 18 years of age and older.',
     'The meeting will be held on June 7, 2022.', 'Novavax', ('2022-06-07', 'COVID-19 vaccine')),
    ('to amend the Emergency Use Authorization (EUA) of the Moderna COVID-19 mRNA vaccine to include ...',
     'The meeting will be held June 14 and June 15, 2022, from 8:30 a.m.', 'Moderna',
     ('2022-06-14', 'Moderna COVID-19 mRNA vaccine')),
]


@pytest.mark.parametrize('abstract, dates, company, expected', ADCOMM_CASES)
def test_parse_adcomm_notice(abstract, dates, company, expected):
    item = FDADataFetcher.parse_adcomm_notice(
        {'abstract': abstract, 'dates': dates, 'title': 'Some Advisory Committee; Notice of Meeting'}, company)
    assert (item['date'], item['drug_name']) == expected
    assert item['event_type'] == 'Advisory Committee' and item['committee'] == 'Some Advisory Committee'


def test_adcomm_notice_not_about_company_is_ignored():
    n = {'abstract': 'The Committee will discuss influenza strain selection.', 'dates': 'March 5, 2026', 'title': 'VRBPAC'}
    assert FDADataFetcher.parse_adcomm_notice(n, 'Moderna') is None
    # another sponsor's application that merely shares a word
    n = {'abstract': 'BLA 1 from Vertex Pharmaceuticals for exa-cel with ...', 'dates': 'May 1, 2023', 'title': 'X'}
    assert FDADataFetcher.parse_adcomm_notice(n, 'CRISPR Therapeutics') is None


def test_adcomm_uses_agenda_when_abstract_is_generic(tmp_path, monkeypatch):
    f = FDADataFetcher('')
    f.cache_dir = str(tmp_path)
    notice = {'abstract': 'The FDA announces a forthcoming public advisory committee meeting.', 'dates': 'March 22, 2023',
              'title': 'PCNS Drugs Advisory Committee; Notice of Meeting', 'raw_text_url': 'http://x/raw.txt'}
    monkeypatch.setattr(f, '_federal_register_search', lambda term, since: [notice])

    class R:
        text = 'Agenda: The committee will discuss NDA 215887, for tofersen intrathecal injection, submitted by Biogen Inc., for ALS.'
    monkeypatch.setattr(f, '_download', lambda url: R())
    [m] = f._fetch_advisory_committee_meetings('Biogen')
    assert m['drug_name'] == 'tofersen' and m['source'] == 'Federal Register'
