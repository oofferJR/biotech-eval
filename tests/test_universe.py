"""Survivorship-free universe: cover-page parsing, company fates, fate-aware backtest."""

import threading
import time
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

import analysis.backtest as bt
from analysis.universe import classify_fate, common_ticker, parse_cover_page, EdgarUniverse, build_universe
from data_pipeline.fetch_stock_data import _tiingo_record
from data_pipeline.utils import rate_limit

R1 = """<html><table><tr><th>Cover - USD ($) <br> $ in Millions</th><th>12 Months Ended Dec. 31, 2021</th></tr>
<tr><td>Entity Registrant Name</td><td>Entasis Therapeutics Holdings Inc.</td></tr>
<tr><td>Trading Symbol</td><td>ETTX</td></tr>
<tr><td>Security Exchange Name</td><td>NASDAQ</td></tr>
<tr><td>Entity Public Float</td><td></td><td>$ 28.6</td></tr></table></html>"""


def test_parse_cover_page_scales_float():
    c = parse_cover_page(R1)
    assert c['ticker'] == 'ETTX' and c['exchange'] == 'NASDAQ'
    assert c['registrant'] == 'Entasis Therapeutics Holdings Inc.'
    assert c['public_float'] == pytest.approx(28.6e6)


def test_parse_cover_page_rejects_non_tickers():
    c = parse_cover_page(R1.replace('ETTX', 'N/A - not listed'))
    assert c['ticker'] is None


def _subs(rows, tickers=(), former=()):
    return {'name': 'NewCo', 'tickers': list(tickers), 'formerNames': list(former),
            'filings': {'recent': {'form': [r[0] for r in rows], 'filingDate': [r[1] for r in rows],
                                   'items': [r[2] if len(r) > 2 else '' for r in rows]}}}


def test_fate_acquired_bankrupt_delisted_active():
    acquired = _subs([('10-K', '2022-03-01'), ('SC 14D9', '2022-05-10'), ('8-K', '2022-07-01', '2.01,3.01,5.01'),
                      ('15-12G', '2022-07-21')])
    assert classify_fate(acquired, '2022-03-31') == {'fate': 'acquired', 'fate_date': '2022-07-21',
                                                     'current_ticker': None, 'current_name': 'NewCo'}
    bankrupt = _subs([('8-K', '2023-02-01', '1.03,2.04'), ('25-NSE', '2023-02-20'), ('15-12G', '2023-03-01')])
    assert classify_fate(bankrupt, '2022-03-31')['fate'] == 'bankrupt'
    assert classify_fate(bankrupt, '2022-03-31')['fate_date'] == '2023-02-01'
    delisted = _subs([('10-Q', '2022-05-10'), ('25-NSE', '2023-06-01')])
    assert classify_fate(delisted, '2022-03-31')['fate'] == 'delisted'
    active = _subs([('10-Q', '2026-08-01')], tickers=['ABCD'])
    assert classify_fate(active, '2022-03-31') == {'fate': 'active', 'fate_date': None,
                                                   'current_ticker': 'ABCD', 'current_name': 'NewCo'}


def test_fate_ignores_events_before_the_universe_date():
    # A deregistration of an old share class before the universe date is not a fate
    old = _subs([('15-12B', '2021-01-01'), ('10-Q', '2026-08-01')], tickers=['ABCD'])
    assert classify_fate(old, '2022-03-31')['fate'] == 'active'


def test_fate_reverse_merger():
    rm = _subs([('8-K', '2023-09-01', '2.01,5.01,5.03'), ('10-Q', '2026-08-01')], tickers=['NEWC'],
               former=[{'name': 'Old Bio Inc', 'from': '2015-01-01T00:00:00.000Z', 'to': '2023-09-05T00:00:00.000Z'}])
    out = classify_fate(rm, '2022-03-31', name_then='Old Bio Inc')
    assert out['fate'] == 'reverse_merger' and out['fate_date'] == '2023-09-05'
    # Same company, only the punctuation of its name changed: not a reverse merger
    rm['name'] = 'OLD BIO, INC.'
    assert classify_fate(rm, '2022-03-31', name_then='Old Bio Inc')['fate'] == 'active'


def test_class_delisting_is_not_a_company_fate():
    # Merck delisting a series of notes (Form 25) while still filing 10-Qs
    notes = _subs([('25-NSE', '2024-11-04'), ('10-Q', '2025-05-01'), ('10-K', '2026-02-20')], tickers=['MRK'])
    assert classify_fate(notes, '2022-03-31')['fate'] == 'active'
    # A warrant delisting followed later by a real merger
    merged = _subs([('25-NSE', '2023-01-05'), ('10-Q', '2023-05-10'), ('DEFM14A', '2024-01-02'), ('15-12G', '2024-03-01')])
    assert classify_fate(merged, '2022-03-31') == {'fate': 'acquired', 'fate_date': '2024-03-01',
                                                   'current_ticker': None, 'current_name': 'NewCo'}


def test_acquirer_is_not_acquired_and_early_deal_counts():
    # A big pharma files SC TO-T as the bidder and a Form 15 for a note class; it still trades
    bidder = _subs([('SC TO-T', '2026-09-01'), ('8-K', '2026-10-01', '2.01'), ('15-12B', '2026-10-15')], tickers=['MRK'])
    assert classify_fate(bidder, '2022-03-31')['fate'] == 'active'
    # Tender offer launched before the universe date, closed after it
    early = _subs([('SC 14D9', '2022-02-20'), ('8-K', '2022-03-25', '1.01'), ('15-12G', '2022-04-01')])
    assert classify_fate(early, '2022-03-31')['fate'] == 'acquired'


def test_common_ticker_skips_warrants_and_units():
    assert common_ticker(['GOVXW', 'GOVX']) == 'GOVX'
    assert common_ticker(['RVPHW']) == 'RVPH'
    assert common_ticker(['ABCDU', 'ABCD', 'ABCDW']) == 'ABCD'
    assert common_ticker(['MRK']) == 'MRK'
    assert common_ticker(['N/A']) is None


class FakeEdgar(EdgarUniverse):
    def __init__(self):
        pass

    def discover_filers(self, start, end, sics=None, phrase=None):
        return [{'cik': str(i), 'sic': '2834', 'registrant': f'Bio{i} Inc', 'accession': f'acc-{i}', 'filed': start}
                for i in range(4)]

    def cover_page(self, cik, accession):
        return [{'ticker': 'AAA', 'exchange': 'NASDAQ', 'public_float': 300e6, 'registrant': 'Aaa Bio Inc.'},
                {'ticker': 'BBB', 'exchange': 'NASDAQ', 'public_float': 5e6},            # too small
                {'ticker': None, 'exchange': None},                                      # unlisted
                {'ticker': 'DDD', 'exchange': 'NYSE', 'public_float': 80e6}][int(cik)]

    def submissions(self, cik):
        return _subs([('15-12G', '2023-01-01')]) if cik == '3' else _subs([('10-Q', '2026-08-01')], tickers=['AAAX'])


def test_build_universe_filters_and_labels():
    rows = build_universe('2022-01-01', '2022-03-31', min_float=25e6, client=FakeEdgar(), progress=False)
    assert [r['ticker'] for r in rows] == ['AAA', 'DDD']
    aaa, ddd = rows
    assert aaa['name'] == 'Aaa Bio' and aaa['fate'] == 'active' and aaa['price_ticker'] == 'AAAX'
    assert ddd['fate'] == 'delisted' and ddd['price_ticker'] == ''


def test_fate_window_and_already_gone():
    meta = {'fate': 'bankrupt', 'fate_date': '2023-02-01'}
    assert bt.fate_within(meta, datetime(2022, 6, 1), 365) == 'bankrupt'
    assert bt.fate_within(meta, datetime(2021, 6, 1), 365) is None
    assert not bt.already_gone(meta, datetime(2023, 1, 1))
    assert bt.already_gone(meta, datetime(2023, 3, 1))
    assert bt.fate_within({'fate': 'active', 'fate_date': ''}, datetime(2022, 6, 1), 365) is None


def test_auc():
    assert bt._auc([10, 20, 80, 90], [1, 1, 0, 0]) == pytest.approx(1.0)
    assert bt._auc([80, 90, 10, 20], [1, 1, 0, 0]) == pytest.approx(0.0)
    assert bt._auc([1, 2], [0, 0]) is None


def _prices(days=900, drift=0.0):
    idx = pd.date_range('2021-01-01', periods=days, freq='D')
    close = 100 * np.cumprod(np.full(days, 1 + drift))
    return pd.DataFrame({'open': close, 'high': close, 'low': close, 'close': close, 'volume': 1e6}, index=idx)


def _raw(ticker, cash):
    return {'ticker': ticker, 'name': f'{ticker} Bio',
            'financial': {'ticker': ticker, 'periods': {'2021-12-31': {
                'end_date': '2021-12-31',
                'CashAndCashEquivalentsAtCarryingValue': {'value': cash, 'filed': '2022-02-15'},
                'NetCashProvidedByUsedInOperatingActivities': {'value': -1e8, 'start': '2021-01-01', 'filed': '2022-02-15'},
            }}},
            'pipeline': {'company_name': f'{ticker} Bio', 'trials': [
                {'nct_id': f'{ticker}1', 'start_date': '2020-01-01', 'status': 'Recruiting', 'phase_normalized': 'Phase 2',
                 'intervention_names': [f'{ticker}-1'], 'intervention_types': ['Drug'], 'conditions': ['X'],
                 'primary_completion_date': '2024-06-01', 'is_lead_sponsor': True}]},
            'regulatory': {'company_name': f'{ticker} Bio', 'drug_approvals': [], 'clinical_holds': []}, 'stock': {}}


def test_backtest_with_fates(tmp_path):
    from data_pipeline.fetch_stock_data import StockDataFetcher
    raws = {'RICH': _raw('RICH', 2e9), 'POOR': _raw('POOR', 2e7), 'MID': _raw('MID', 3e8)}
    meta = {'RICH': {'fate': 'acquired', 'fate_date': '2022-11-01'},
            'POOR': {'fate': 'bankrupt', 'fate_date': '2022-10-01'},
            'MID': {'fate': 'active', 'fate_date': ''}}
    prices = {'SPY': _prices(), 'MID': _prices(drift=0.001)}       # delisted names have no prices
    dates = [datetime(2022, 4, 1), datetime(2022, 7, 1), datetime(2022, 12, 1)]
    res = bt.run_backtest(raws, dates, {'model': {}, 'reporting': {}}, StockDataFetcher(''), prices,
                          horizon_days=90, meta=meta, fate_horizon_days=365)
    # POOR and RICH are gone by Dec 2022 -> 3 + 3 + 1 rows
    assert len(res) == 7
    assert set(res[res['as_of'] == '2022-12-01']['ticker']) == {'MID'}
    poor = res[res['ticker'] == 'POOR']
    assert poor['failed_next'].tolist() == [1, 1] and poor['fwd_return'].isna().all()
    assert res[res['ticker'] == 'RICH']['acquired_next'].tolist() == [1, 1]
    mid = res[res['ticker'] == 'MID']
    assert (mid['score'] != mid['score_ex_market']).any()       # market category only in the full score
    report = bt.calibration_report(res, 90)
    fates = report['fates']
    assert fates['failures'] == 2 and fates['acquisitions'] == 2 and fates['companies'] == 3
    assert fates['failure_auc'] == pytest.approx(1.0)            # the cash-poor company scored lowest
    md = tmp_path / 'r.md'
    bt.write_report(res, report, tmp_path / 'r.csv', md)
    text = md.read_text(encoding='utf-8')
    assert 'Company fates' in text and 'Failure AUC' in text and 'survivorship bias' not in text


def test_tiingo_record_prefers_adjusted_prices():
    r = {'date': '2023-05-01T00:00:00.000Z', 'close': 2.0, 'adjClose': 0.2, 'open': 2.1, 'adjOpen': 0.21,
         'high': 2.2, 'adjHigh': 0.22, 'low': 1.9, 'adjLow': 0.19, 'volume': 1000, 'adjVolume': 10000}
    assert _tiingo_record(r) == {'date': '2023-05-01', 'open': 0.21, 'high': 0.22, 'low': 0.19,
                                 'close': 0.2, 'volume': 10000}
    assert _tiingo_record({'date': '2023-05-01', 'close': 5.0}) == {'date': '2023-05-01', 'close': 5.0}


def test_rate_limit_is_thread_safe():
    calls = []

    @rate_limit(600)          # one call per 0.1 s
    def hit():
        calls.append(time.time())

    threads = [threading.Thread(target=hit) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    calls.sort()
    gaps = [b - a for a, b in zip(calls, calls[1:])]
    assert len(calls) == 5 and min(gaps) >= 0.08


def test_sec_fetch_uses_known_cik(monkeypatch):
    from data_pipeline.fetch_sec_data import SECDataFetcher
    f = SECDataFetcher('')
    monkeypatch.setattr(f, '_get_cik_from_ticker', lambda t: pytest.fail('ticker lookup should be skipped'))
    seen = {}
    monkeypatch.setattr(f, '_fetch_company_submissions', lambda c: seen.setdefault('cik', c) and {'name': 'Old Bio'})
    monkeypatch.setattr(f, '_fetch_company_facts', lambda c: {'facts': {}})
    out = f.fetch_financial_data('ETTX', cik='1724344')
    assert seen['cik'] == '0001724344' and out['cik'] == '1724344'
