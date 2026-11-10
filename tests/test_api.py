"""Read-only API over the DataStore."""

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from data_pipeline.fetch_stock_data import DATA_LICENSES
from output.attribution import build_provenance
from storage.data_store import DataStore


def _company(ticker, score, stock_source='tiingo'):
    return {
        'ticker': ticker, 'name': f'{ticker} Bio', 'as_of': '2026-11-10', 'last_update': '2026-11-10T00:00:00',
        'financial': {'cash_runway_months': 30.0, 'is_cash_flow_positive': False},
        'pipeline': {'drug_candidates': [{}, {}], 'late_stage_candidate_count': 1, 'expected_approvals': 0.7,
                     'trials': [{'nct_id': f'{ticker}1', 'phase': 'Phase 3', 'status': 'Recruiting',
                                 'primary_completion_date': '2027-03-01', 'intervention_names': [f'{ticker}-101'],
                                 'is_lead_sponsor': True, 'title': 'Pivotal'}]},
        'regulatory': {'active_clinical_hold_count': 0, 'upcoming_fda_dates': [
            {'date': '2027-01-15', 'drug_name': f'{ticker}-101', 'event_type': 'PDUFA', 'source': 'SEC 8-K'}]},
        'market': {'market_cap': 1e9, 'current_price': 10.0},
        'pipeline_npv': {'total_rnpv': 5e8},
        'provenance': build_provenance({'sec': True, 'trials': True, 'fda': True, 'stock': True},
                                       stock_license=DATA_LICENSES[stock_source]),
        'scores': {'overall_score': score, 'rating': 'Buy', 'rating_signal': 'Buy', 'data_coverage': 1.0,
                   'missing_categories': [],
                   'category_scores': {'financial': {'score': 70, 'factors': ['Runway 30m (+10)'], 'explanation': 'ok'},
                                       'management': {'score': 0, 'has_data': False}},
                   'strengths': ['Strong pipeline'], 'weaknesses': [], 'opportunities': [], 'threats': []},
    }


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / 'api.db')
    store = DataStore({'type': 'sqlite', 'path': path})
    store.save_company_data(_company('AAA', 60.0))
    store.save_company_data(_company('BBB', 80.0, stock_source='yfinance'))
    return path


def test_health_and_ranked_list(db):
    client = TestClient(create_app(db_path=db, api_keys=[]))
    assert client.get('/health').json()['companies'] == 2
    body = client.get('/v1/companies').json()
    assert [c['ticker'] for c in body['companies']] == ['BBB', 'AAA']
    assert 'not investment advice' in body['meta']['disclaimer']


def test_company_summary_scores_and_404(db):
    client = TestClient(create_app(db_path=db, api_keys=[]))
    s = client.get('/v1/companies/aaa').json()
    assert s['overall_score'] == 60.0 and s['metrics']['risk_adjusted_npv'] == 5e8
    assert s['categories']['management']['score'] is None
    assert any('ClinicalTrials.gov' in src['name'] for src in s['sources'])
    detail = client.get('/v1/companies/AAA/scores').json()
    assert detail['categories']['financial']['factors'] == ['Runway 30m (+10)']
    assert detail['swot']['strengths'] == ['Strong pipeline']
    assert client.get('/v1/companies/ZZZ').status_code == 404


def test_catalysts_json_filters_and_ics(db):
    client = TestClient(create_app(db_path=db, api_keys=[]))
    all_events = client.get('/v1/catalysts', params={'days': 1000}).json()
    assert all_events['count'] == 4
    pdufa = client.get('/v1/catalysts', params={'days': 1000, 'event_type': 'PDUFA', 'ticker': 'bbb'}).json()
    assert [(e['ticker'], e['event_type']) for e in pdufa['catalysts']] == [('BBB', 'PDUFA')]
    one = client.get('/v1/companies/AAA/catalysts', params={'days': 1000}).json()
    assert {e['event_type'] for e in one['catalysts']} == {'PDUFA', 'Trial readout'}
    ics = client.get('/v1/catalysts.ics', params={'days': 1000})
    assert ics.headers['content-type'].startswith('text/calendar') and ics.text.count('BEGIN:VEVENT') == 4
    assert client.get('/v1/catalysts', params={'days': 0}).status_code == 422


def test_api_key_required_when_configured(db):
    client = TestClient(create_app(db_path=db, api_keys=['secret']))
    assert client.get('/health').status_code == 200          # health stays open for probes
    assert client.get('/v1/companies').status_code == 401
    assert client.get('/v1/companies', headers={'X-API-Key': 'wrong'}).status_code == 401
    assert client.get('/v1/companies', headers={'X-API-Key': 'secret'}).status_code == 200


def test_licensed_mode_withholds_personal_use_market_data(db):
    config = {'market_data': {'require_licensed': True}}
    client = TestClient(create_app(config=config, db_path=db, api_keys=[]))
    bbb = client.get('/v1/companies/BBB').json()       # yfinance-sourced
    assert bbb['metrics']['market_cap'] is None and 'withheld' in bbb['licensing_note']
    aaa = client.get('/v1/companies/AAA').json()       # Tiingo-sourced
    assert aaa['metrics']['market_cap'] == 1e9 and aaa['licensing_note'] is None
