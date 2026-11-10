"""Licensed market data, provenance/attribution and rating wording."""

import pytest

from data_pipeline import fetch_stock_data
from data_pipeline.fetch_stock_data import StockDataFetcher, DATA_LICENSES
from output.attribution import build_provenance, personal_use_only
from analysis.scoring_model import BiotechScorer


class _Resp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def _tiingo_rows(n=260, start=100.0):
    import datetime as dt
    d0 = dt.date(2025, 11, 10)
    return [{'date': f"{(d0 + dt.timedelta(days=i)).isoformat()}T00:00:00.000Z", 'open': start + i, 'high': start + i + 1,
             'low': start + i - 1, 'close': start + i, 'volume': 1000 + i} for i in range(n)]


def test_tiingo_used_when_key_set(tmp_path, monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append(url)
        assert params['token'] == 'tk'
        return _Resp(_tiingo_rows())

    monkeypatch.setattr(fetch_stock_data.requests, 'get', fake_get)
    f = StockDataFetcher('', tiingo_key='tk')
    f.cache_dir = str(tmp_path)
    price_df, overview, spy_df, source = f._fetch_prices_and_overview('ACME')
    assert source == 'tiingo' and len(price_df) == 260 and not spy_df.empty
    assert overview['52WeekHigh'] == pytest.approx(360.0)
    assert calls[0].endswith('/tiingo/daily/acme/prices')
    # cached
    f._fetch_prices_and_overview('ACME')
    assert len(calls) == 2


def test_require_licensed_refuses_personal_use_sources(tmp_path, monkeypatch):
    monkeypatch.delenv('TIINGO_API_KEY', raising=False)

    def no_call(*a, **k):
        raise AssertionError("should not fetch from a personal-use source")

    f = StockDataFetcher('av-key', require_licensed=True)
    f.cache_dir = str(tmp_path)
    monkeypatch.setattr(f, '_fetch_yfinance', no_call)
    monkeypatch.setattr(f, '_fetch_daily_prices', no_call)
    price_df, _, _, source = f._fetch_prices_and_overview('ACME')
    assert price_df.empty and source == 'none'


def test_provenance_and_personal_use_flag():
    rows = build_provenance({'sec': True, 'trials': True, 'fda': False, 'stock': True},
                            stock_license=DATA_LICENSES['yfinance'])
    keys = [r['key'] for r in rows]
    assert keys == ['sec', 'trials', 'stock']
    trials = rows[1]
    assert 'ClinicalTrials.gov' in trials['name'] and 'modified' in trials['terms'] and trials['retrieved']
    assert personal_use_only(rows)
    assert not personal_use_only(build_provenance({'stock': True}, stock_license=DATA_LICENSES['tiingo']))


def test_neutral_rating_style():
    company = {'name': 'X',
               'financial': {'cash_runway_months': 40, 'financial_health_score': 80},
               'pipeline': {'pipeline_maturity_score': 80, 'pipeline_diversity_score': 80, 'expected_approvals': 6,
                            'late_stage_candidate_count': 6, 'drug_candidates': [{}] * 12,
                            'lead_candidates': [{'highest_phase_str': 'Phase 3'}]},
               'regulatory': {'regulatory_profile_score': 70},
               'market': {'market_performance_score': 70}}
    buy_sell = BiotechScorer().score_company(company)
    neutral = BiotechScorer({'rating_style': 'neutral'}).score_company(company)
    assert buy_sell['rating'] == buy_sell['rating_signal']
    assert neutral['rating_signal'] == buy_sell['rating']
    assert neutral['rating'] == BiotechScorer.NEUTRAL_RATINGS[buy_sell['rating']]
    assert 'Buy' not in neutral['rating'] and 'Sell' not in neutral['rating']
