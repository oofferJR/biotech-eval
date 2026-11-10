"""Point-in-time views, outcome measurement and the calibration report."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from analysis import backtest as bt
from data_pipeline.fetch_stock_data import StockDataFetcher

T = datetime(2025, 6, 1)


def test_financial_as_of_drops_facts_filed_later():
    fin = {'ticker': 'X', 'periods': {
        '2025-03-31': {'end_date': '2025-03-31',
                       'CashAndCashEquivalentsAtCarryingValue': {'value': 1e9, 'filed': '2025-05-05'}},
        '2025-06-30': {'end_date': '2025-06-30',
                       'CashAndCashEquivalentsAtCarryingValue': {'value': 2e9, 'filed': '2025-08-05'}},
    }}
    view = bt.financial_as_of(fin, T)
    assert list(view['periods']) == ['2025-03-31']
    assert fin['periods']['2025-06-30']       # original untouched
    assert bt.financial_as_of({'periods': {'2025-06-30': fin['periods']['2025-06-30']}}, T) == {}


def test_trials_as_of_restores_status_at_the_time():
    trials = [
        {'nct_id': 'A', 'start_date': '2024-01-01', 'status': 'Terminated', 'completion_date': '2025-09-01',
         'why_stopped': 'FDA clinical hold'},
        {'nct_id': 'B', 'start_date': '2025-08-01', 'status': 'Recruiting'},            # not started yet
        {'nct_id': 'C', 'start_date': '2023-01-01', 'status': 'Completed', 'completion_date': '2024-06-01'},
    ]
    view = {t['nct_id']: t for t in bt.trials_as_of(trials, T)}
    assert set(view) == {'A', 'C'}
    assert view['A']['status'] == 'Active, not recruiting' and view['A']['why_stopped'] is None
    assert view['C']['status'] == 'Completed'


def test_regulatory_as_of_resolves_crls_and_holds_at_the_time():
    reg = {
        'drug_approvals': [{'application_number': 'BLA761234', 'approval_date': '2025-09-01'},
                           {'application_number': 'NDA200001', 'approval_date': '2020-01-01'}],
        'complete_response_letters': [{'application_number': 'BLA 761234', 'date': '2025-01-10', 'is_resolved': True}],
        'clinical_holds': [{'date_placed': '2025-02-01', 'date_lifted': '2025-07-01', 'is_resolved': True},
                           {'date_placed': '2025-07-15'}],
        'warning_letters': [{'date': '2025-03-01'}, {'date': '2025-10-01'}],
        'upcoming_fda_dates': [{'event_type': 'PDUFA', 'date': '2025-09-01', 'filing_date': '2025-03-01'},
                               {'event_type': 'PDUFA', 'date': '2025-12-01', 'filing_date': '2025-08-01'},
                               {'event_type': 'Advisory Committee', 'date': '2025-06-10'}],
    }
    v = bt.regulatory_as_of(reg, T)
    assert [a['application_number'] for a in v['drug_approvals']] == ['NDA200001']
    [crl] = v['complete_response_letters']
    assert crl['is_resolved'] is False            # approved only after T
    [hold] = v['clinical_holds']
    assert hold['status'] == 'open' and hold['date_lifted'] is None
    assert len(v['warning_letters']) == 1
    assert [e['date'] for e in v['upcoming_fda_dates']] == ['2025-09-01', '2025-06-10']


def _prices(start='2024-01-01', days=700, drift=0.001):
    idx = pd.date_range(start, periods=days, freq='D')
    close = 100 * np.cumprod(np.full(days, 1 + drift))
    return pd.DataFrame({'open': close, 'high': close * 1.01, 'low': close * 0.99, 'close': close,
                         'volume': 1e6}, index=idx)


def test_forward_return_and_incomplete_horizon():
    p = _prices()
    r = bt.forward_return(p, T, 180)
    assert r == pytest.approx(1.001 ** 180 - 1, rel=1e-3)
    assert bt.forward_return(p, p.index.max() - pd.Timedelta(days=10), 180) is None


def test_catalysts_between():
    reg = {'drug_approvals': [{'approval_date': '2025-07-01'}], 'complete_response_letters': [{'date': '2025-05-01'}],
           'clinical_holds': [{'date_placed': '2025-08-01'}], 'warning_letters': []}
    assert bt.catalysts_between(reg, T, datetime(2025, 12, 1)) == {
        'approvals': 1, 'crls': 0, 'holds_placed': 1, 'warning_letters': 0}


def test_run_backtest_and_report(tmp_path):
    raws = {}
    prices = {'SPY': _prices(drift=0.0005)}
    for i, (ticker, drift) in enumerate([('AAA', 0.002), ('BBB', 0.0), ('CCC', -0.001), ('DDD', 0.001)]):
        raws[ticker] = {
            'ticker': ticker, 'name': f'{ticker} Bio',
            'financial': {'ticker': ticker, 'periods': {'2024-12-31': {
                'end_date': '2024-12-31',
                'CashAndCashEquivalentsAtCarryingValue': {'value': (i + 1) * 5e8, 'filed': '2025-02-15'},
                'NetCashProvidedByUsedInOperatingActivities': {'value': -2e8, 'start': '2024-01-01', 'filed': '2025-02-15'},
            }}},
            'pipeline': {'company_name': f'{ticker} Bio', 'trials': [
                {'nct_id': f'{ticker}1', 'start_date': '2024-01-01', 'status': 'Recruiting', 'phase_normalized': 'Phase 3',
                 'intervention_names': [f'{ticker}-101'], 'intervention_types': ['Drug'], 'conditions': ['X'],
                 'primary_completion_date': '2026-06-01', 'is_lead_sponsor': True}]},
            'regulatory': {'company_name': f'{ticker} Bio', 'drug_approvals': [], 'clinical_holds': []},
            'stock': {},
        }
        prices[ticker] = _prices(drift=drift)
    dates = bt.month_steps(datetime(2025, 3, 1), datetime(2025, 9, 1), 3)
    assert [d.strftime('%Y-%m') for d in dates] == ['2025-03', '2025-06', '2025-09']

    config = {'model': {}, 'reporting': {}}
    results = bt.run_backtest(raws, dates, config, StockDataFetcher(''), prices, horizon_days=90)
    assert len(results) == 12
    assert results['data_coverage'].min() > 0.6
    assert results['fwd_return'].notna().all()
    report = bt.calibration_report(results, 90)
    assert report['observations'] == 12 and report['pooled_spearman'] is not None
    assert {b['bucket'] for b in report['by_bucket']}

    csv_path, md_path = tmp_path / 'r.csv', tmp_path / 'r.md'
    bt.write_report(results, report, csv_path, md_path)
    text = md_path.read_text(encoding='utf-8')
    assert 'Rank correlation' in text and 'survivorship' in text
    assert len(pd.read_csv(csv_path)) == 12
