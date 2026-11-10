"""Offline tests for data fetchers, utilities and cleaning (no network)."""

import json
import os

import numpy as np
import pandas as pd
import pytest

from data_pipeline import utils
from data_pipeline.utils import parse_number, estimate_success_probability, cache_age_days, mark_cache_fetched
from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
from data_pipeline import fetch_stock_data
from data_pipeline.fetch_stock_data import StockDataFetcher
from data_pipeline.fetch_sec_data import SECDataFetcher
from processing.clean_transform import DataCleaner, sec_periods_to_filings


# --------------------------------------------------------------------------
# utils
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("$1,234.50", 1234.5),
    ("(500)", -500.0),
    ("12%", 0.12),
    ("2.5B", 2.5e9),
    ("3M", 3e6),
    ("1.2T", 1.2e12),
    ("None", None),     # Alpha Vantage's missing-value marker
    ("", None),
    ("-", None),
    ("abc", None),
    (None, None),
    (True, None),       # bools are not numbers here
    (np.int64(7), 7),
    (np.float64(1.5), 1.5),
    (float("nan"), None),
    (42, 42),
])
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected


def test_parse_number_returns_plain_python_types():
    assert type(parse_number(np.int64(3))) is int
    assert type(parse_number(np.float32(2.0))) is float


def test_estimate_success_probability_handles_case_and_nda_bla():
    assert estimate_success_probability("Phase 3") == 0.5
    assert estimate_success_probability(" phase 2 ") == 0.25
    assert estimate_success_probability("NDA/BLA") == 0.85
    assert estimate_success_probability("something else") == 0.0


def test_single_format_currency_definition():
    src = open(utils.__file__, encoding="utf8").read()
    assert src.count("def format_currency(") == 1
    assert utils.format_currency(2.5e9) == "$2.50B"
    assert utils.format_currency("None") == "N/A"


def test_cache_age_ignores_file_mtime(tmp_path):
    """A freshly cloned/copied cache file must not look fresh."""
    f = tmp_path / "x.json"
    f.write_text("{}")
    assert cache_age_days(str(f)) == float("inf")   # no marker -> stale
    mark_cache_fetched(str(f))
    assert cache_age_days(str(f)) < 0.01
    assert cache_age_days(str(tmp_path / "missing.json")) == float("inf")


# --------------------------------------------------------------------------
# ClinicalTrials.gov v2 fetcher
# --------------------------------------------------------------------------

@pytest.fixture
def trials_fetcher(tmp_path, monkeypatch):
    f = ClinicalTrialsFetcher()
    f.cache_dir = str(tmp_path)
    return f


def test_v2_study_parsing(trials_fetcher, v2_studies):
    trials = {t["nct_id"]: t for t in trials_fetcher._parse_trials(v2_studies)}

    assert trials["NCT001"]["phase_normalized"] == "Phase 3"
    assert trials["NCT002"]["phase_normalized"] == "Phase 1/2"
    assert trials["NCT004"]["phase_normalized"] == "Phase 0"   # EARLY_PHASE1
    assert trials["NCT005"]["phase_normalized"] == "N/A"

    assert trials["NCT001"]["status"] == "Recruiting"
    assert trials["NCT002"]["status"] == "Active, not recruiting"
    assert trials["NCT003"]["progress"] == 100                 # completed
    assert trials["NCT004"]["progress"] == 0                   # not yet recruiting
    assert trials["NCT002"]["start_date"] == "2023-05-01"      # YYYY-MM padded
    assert trials["NCT001"]["lead_sponsor"] == "Acme Bio"
    assert trials["NCT001"]["collaborators"] == ["Big Pharma"]
    assert trials["NCT001"]["intervention_types"] == ["Biological", "Drug"]


def test_malformed_study_is_skipped(trials_fetcher, v2_studies):
    trials = trials_fetcher._parse_trials(v2_studies + [{"protocolSection": None}, {}])
    assert len(trials) == len(v2_studies)


def test_drug_candidates_exclude_placebo_and_devices(trials_fetcher, v2_studies):
    trials = trials_fetcher._parse_trials(v2_studies)
    candidates = trials_fetcher._extract_drug_candidates(trials)
    names = {c["name"] for c in candidates.values()}
    assert names == {"Acmeumab", "ACM-201", "ACM-305"}
    acmeumab = candidates["acmeumab"]
    assert acmeumab["highest_phase_str"] == "Phase 3"
    assert sorted(acmeumab["trials"]) == ["NCT001", "NCT003"]
    assert acmeumab["conditions"] == ["Breast Cancer", "Lung Cancer"]


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_fetch_trials_paginates_and_caches(trials_fetcher, v2_studies, monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(dict(params))
        if "query.term" in params:   # sponsor alias discovery
            return _FakeResponse({"studies": []})
        if "pageToken" not in params:
            return _FakeResponse({"studies": v2_studies[:3], "nextPageToken": "abc"})
        return _FakeResponse({"studies": v2_studies[3:]})

    monkeypatch.setattr("data_pipeline.fetch_clinical_trials.requests.get", fake_get)

    result = trials_fetcher.fetch_trials("Acme Bio", max_results=50)
    assert result["total_trials"] == 5
    assert len(calls) == 3                       # alias lookup + 2 pages
    assert calls[1]["query.spons"] == "Acme Bio"
    assert calls[2]["pageToken"] == "abc"
    assert "v2" in trials_fetcher.base_url
    assert result["phase_distribution"]["Phase 3"] == 1
    assert result["lead_sponsor_trials"] == 5

    # Second call is served from cache
    trials_fetcher.fetch_trials("Acme Bio", max_results=50)
    assert len(calls) == 3


def test_fetch_trials_uses_discovered_sponsor_alias(trials_fetcher, v2_studies, monkeypatch):
    """Moderna registers trials as 'ModernaTX, Inc.', which a plain sponsor search misses."""
    import copy

    def with_sponsor(study, name):
        st = copy.deepcopy(study)
        st["protocolSection"]["sponsorCollaboratorsModule"]["leadSponsor"]["name"] = name
        return st

    def lead(name):
        return {"protocolSection": {"sponsorCollaboratorsModule": {"leadSponsor": {"name": name}}}}

    sponsors_queried = []

    def fake_get(url, params=None, timeout=None):
        if "query.term" in params:
            return _FakeResponse({"studies": [lead("ModernaTX, Inc."), lead("ModernaTX, Inc."),
                                              lead("Vertex Pharmaceuticals Incorporated")]})
        sponsors_queried.append(params["query.spons"])
        if params["query.spons"] == "ModernaTX, Inc.":
            return _FakeResponse({"studies": [with_sponsor(s, "ModernaTX, Inc.") for s in v2_studies[:2]]})
        return _FakeResponse({"studies": [with_sponsor(v2_studies[0], "ModernaTX, Inc."),   # duplicate
                                          with_sponsor(v2_studies[2], "Vertex Pharmaceuticals Incorporated")]})

    monkeypatch.setattr("data_pipeline.fetch_clinical_trials.requests.get", fake_get)
    result = trials_fetcher.fetch_trials("Moderna")

    assert sponsors_queried == ["ModernaTX, Inc.", "Moderna"]
    assert result["total_trials"] == 3                       # de-duplicated by NCT id
    assert result["lead_sponsor_trials"] == 2
    # Candidates only come from Moderna-led trials, not the Vertex one
    assert {c["name"] for c in result["drug_candidates"]} == {"Acmeumab", "ACM-201"}


@pytest.mark.parametrize("sponsor, company, expected", [
    ("ModernaTX, Inc.", "Moderna", True),
    ("Regeneron Pharmaceuticals", "Regeneron", True),
    ("Beam Therapeutics Inc.", "Beam Therapeutics", True),
    ("Ion Beam Applications", "Beam Therapeutics", False),
    ("Beam Research, Inc.", "Beam Therapeutics", False),
    ("Vertex Pharmaceuticals Incorporated", "Moderna", False),
    ("", "Moderna", False),
])
def test_sponsor_matches(sponsor, company, expected):
    from data_pipeline.fetch_clinical_trials import sponsor_matches
    assert sponsor_matches(sponsor, company) is expected


@pytest.mark.parametrize("raw, expected", [
    ("Omaveloxolone Lotion 3%", "omaveloxolone"),
    ("Omaveloxolone Lotion 0.5%", "omaveloxolone"),
    ("Bardoxolone methyl oral capsules", "bardoxolone methyl"),
    ("Tofersen 100 mg (BIIB067)", "tofersen"),
    ("mRNA-1283", "mrna-1283"),
])
def test_normalize_drug_name(raw, expected):
    from data_pipeline.fetch_clinical_trials import normalize_drug_name
    assert normalize_drug_name(raw) == expected


def _trial(nct, phase, status, drugs, end, lead=True, conditions=("X",)):
    return {"nct_id": nct, "phase_normalized": phase, "status": status, "intervention_names": list(drugs),
            "intervention_types": ["Drug"] * len(drugs), "primary_completion_date": end,
            "conditions": list(conditions), "is_lead_sponsor": lead}


def test_candidate_activity_and_failed_trials(trials_fetcher):
    from datetime import datetime
    trials = [
        # Failed program: Phase 3 terminated, older Phase 2 completed long ago
        _trial("T1", "Phase 3", "Terminated", ["Simufilam"], "2024-11-01"),
        _trial("T2", "Phase 2", "Completed", ["Simufilam 100 mg"], "2020-01-01"),
        # Live program
        _trial("T3", "Phase 2", "Recruiting", ["ACM-1"], "2027-01-01"),
        _trial("T4", "Phase 1", "Completed", ["ACM-1 oral tablet"], "2025-06-01"),
        # Only withdrawn
        _trial("T5", "Phase 1", "Withdrawn", ["ACM-9"], "2025-01-01"),
        # Comparator drug in someone else's trial
        _trial("T6", "Phase 3", "Recruiting", ["Comparatorumab"], "2027-01-01", lead=False),
    ]
    c = trials_fetcher._extract_drug_candidates(trials, as_of=datetime(2026, 1, 15))

    assert set(c) == {"simufilam", "acm-1", "acm-9"}
    assert c["simufilam"]["highest_phase_str"] == "Phase 2"     # terminated Phase 3 doesn't count
    assert c["simufilam"]["is_active"] is False                  # nothing ongoing or recent
    assert c["acm-1"]["is_active"] is True and c["acm-1"]["highest_phase_str"] == "Phase 2"
    assert c["acm-1"]["name"] == "ACM-1" and len(c["acm-1"]["trials"]) == 2
    assert c["acm-9"]["highest_phase_str"] == "Discontinued" and c["acm-9"]["is_active"] is False


def test_runway_counts_marketable_securities():
    periods = {"2025-09-30": {
        "end_date": "2025-09-30",
        "CashAndCashEquivalentsAtCarryingValue": {"value": 1.2e9, "form": "10-Q"},
        "MarketableSecuritiesCurrent": {"value": 4.8e9, "form": "10-Q"},
        "NetCashProvidedByUsedInOperatingActivities": {"value": -2.7e9, "start": "2025-01-01", "form": "10-Q"},
    }}
    cleaned = DataCleaner().clean_financial_data({"ticker": "X", "periods": periods})
    assert cleaned["liquid_assets"] == 6.0e9
    assert cleaned["cash_runway_months"] == pytest.approx(6.0e9 / 0.3e9)   # 20 months, not 4


def test_fetch_trials_http_error_returns_empty(trials_fetcher, monkeypatch):
    monkeypatch.setattr("data_pipeline.fetch_clinical_trials.requests.get",
                        lambda *a, **k: _FakeResponse({}, status=500))
    assert trials_fetcher.fetch_trials("Nobody Inc") == {}


# --------------------------------------------------------------------------
# Stock fetcher
# --------------------------------------------------------------------------

def _price_df(n):
    idx = pd.bdate_range(end="2026-01-14", periods=n)
    closes = np.linspace(100, 120, n)
    return pd.DataFrame({"open": closes, "high": closes + 1, "low": closes - 1,
                         "close": closes, "volume": 1e6}, index=idx)


def test_market_metrics_with_short_history_does_not_crash():
    """Free-tier history is ~100 days: the 200d MA used to raise float(None)."""
    metrics = StockDataFetcher("k")._calculate_market_metrics(_price_df(100))
    assert metrics["200d_ma"] is None
    assert metrics["50d_ma"] == pytest.approx(_price_df(100)["close"].iloc[-50:].mean())
    assert metrics["volatility_30d"] is not None


def test_market_metrics_tiny_history():
    metrics = StockDataFetcher("k")._calculate_market_metrics(_price_df(10))
    assert metrics["50d_ma"] is None and metrics["volatility_30d"] is None


@pytest.mark.parametrize("payload", [
    {"Note": "Thank you for using Alpha Vantage! Our standard API rate limit is 25 requests per day."},
    {"Information": "This is a premium endpoint."},
    {"Error Message": "Invalid API call."},
])
def test_alpha_vantage_notices_are_errors(payload, monkeypatch):
    monkeypatch.setattr(fetch_stock_data.requests, "get", lambda *a, **k: _FakeResponse(payload))
    fetcher = StockDataFetcher("key")
    assert fetcher._fetch_alpha_vantage_data.__wrapped__(fetcher, "OVERVIEW", "ACME") == {}


def test_alpha_vantage_without_key_makes_no_request(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("should not call the API without a key")
    monkeypatch.setattr(fetch_stock_data.requests, "get", boom)
    fetcher = StockDataFetcher("")
    assert fetcher._fetch_alpha_vantage_data.__wrapped__(fetcher, "OVERVIEW", "ACME") == {}


def test_price_history_records_keep_dates():
    records = fetch_stock_data._price_history_records(_price_df(3))
    assert records[0]["date"] == "2026-01-12"
    assert set(records[0]) == {"date", "open", "high", "low", "close", "volume"}


def test_free_cash_flow_handles_none_strings():
    assert fetch_stock_data._free_cash_flow("100", "30") == 70
    assert fetch_stock_data._free_cash_flow("None", "30") is None


# --------------------------------------------------------------------------
# SEC + cleaning
# --------------------------------------------------------------------------

def test_sec_latest_shares_outstanding():
    facts = {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2025-04-20", "val": 10}, {"end": "2025-10-25", "val": 12}, {"end": "2025-07-20", "val": 11},
    ]}}}}}
    assert SECDataFetcher._latest_shares_outstanding(facts) == 12
    assert SECDataFetcher._latest_shares_outstanding({"facts": {}}) is None


def test_sec_periods_to_filings_burn_uses_duration(sec_raw):
    filings = {f["filing_date"]: f for f in sec_periods_to_filings(sec_raw["periods"])}
    q3 = filings["2025-09-30"]
    assert q3["operating_cash_flow_months"] == 9
    assert q3["cash_burn_rate"] == pytest.approx(20e6)
    assert q3["is_cash_flow_positive"] is False
    assert q3["r_and_d_expenses"] == 160e6
    assert q3["filing_type"] == "10-Q"


def test_sec_periods_cash_flow_positive():
    periods = {"2025-12-31": {"end_date": "2025-12-31",
                              "NetCashProvidedByUsedInOperatingActivities": {"value": 5e8, "start": "2025-01-01", "form": "10-K"}}}
    f = sec_periods_to_filings(periods)[0]
    assert f["is_cash_flow_positive"] is True and f["cash_burn_rate"] == 0
    assert f["filing_type"] == "10-K"


def test_sec_concept_aliases():
    periods = {"2025-12-31": {"end_date": "2025-12-31",
                              "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": {"value": 7, "form": "10-K"},
                              "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost": {"value": 3, "form": "10-K"}}}
    f = sec_periods_to_filings(periods)[0]
    assert f["cash_and_equivalents"] == 7 and f["r_and_d_expenses"] == 3


def test_clean_financial_data_from_sec_shape(sec_raw):
    cleaned = DataCleaner().clean_financial_data(sec_raw)
    assert cleaned["latest_filing"]["filing_date"] == "2025-09-30"
    assert cleaned["cash_runway_months"] == pytest.approx(15.0)    # 300M / 20M
    assert cleaned["debt_to_asset_ratio"] == pytest.approx(0.2)
    assert cleaned["filing_history"][0]["accession_number"] == "0001-25-000001"


def test_clean_financial_data_tolerates_missing_values():
    cleaned = DataCleaner().clean_financial_data({"ticker": "X", "filings": [
        {"filing_date": "2025-01-01", "cash_and_equivalents": None, "cash_burn_rate": None}]})
    assert cleaned["cash_runway_months"] is None


def test_clean_stock_data_computes_price_changes_from_dated_history(stock_raw):
    stock_raw["market_metrics"] = {}
    cleaned = DataCleaner().clean_stock_data(stock_raw)
    changes = cleaned["market_metrics"]["price_changes"]
    assert set(changes) >= {"1d", "1w", "1m", "3m", "1y"}
    assert cleaned["price_history"][0]["date"] < cleaned["price_history"][-1]["date"]


# --------------------------------------------------------------------------
# yfinance market data source
# --------------------------------------------------------------------------

class _FakeYFTicker:
    calls = 0

    def __init__(self, symbol):
        self.symbol = symbol
        self.fast_info = {"marketCap": 4.8e9, "yearHigh": 63.0, "yearLow": 44.0,
                          "fiftyDayAverage": 53.0, "twoHundredDayAverage": 52.0}
        self.info = {"longName": f"{symbol} Inc", "sector": "Healthcare", "industry": "Biotechnology", "beta": 1.8}

    def history(self, period="1y", auto_adjust=False):
        _FakeYFTicker.calls += 1
        idx = pd.bdate_range(end="2026-01-14", periods=260, tz="America/New_York")
        closes = np.linspace(40, 50, len(idx))
        return pd.DataFrame({"Open": closes, "High": closes + 1, "Low": closes - 1,
                             "Close": closes, "Volume": 1e6, "Dividends": 0.0}, index=idx)


@pytest.fixture
def fake_yf(monkeypatch):
    import sys, types
    mod = types.ModuleType("yfinance")
    mod.Ticker = _FakeYFTicker
    monkeypatch.setitem(sys.modules, "yfinance", mod)
    _FakeYFTicker.calls = 0
    return mod


def test_yfinance_source_full_year(fake_yf, tmp_path, monkeypatch):
    def no_av(*a, **k):
        raise AssertionError("Alpha Vantage should not be called when yfinance works")
    monkeypatch.setattr(fetch_stock_data.requests, "get", no_av)

    f = StockDataFetcher("")
    f.cache_dir = str(tmp_path)
    r = f.fetch_stock_data("ACME")

    assert r["data_source"] == "yfinance"
    assert r["company_name"] == "ACME Inc"
    assert r["financial_metrics"]["market_cap"] == 4.8e9
    assert r["market_metrics"]["200d_ma"] is not None          # full year of history
    assert r["market_metrics"]["1y_change"] == pytest.approx(25.0, rel=0.05)
    assert r["price_history"][-1]["date"] == "2026-01-14"      # tz stripped, dates kept

    # Cached: a second fetch doesn't hit yfinance again (ACME + SPY = 2 calls)
    f.fetch_stock_data("ACME")
    assert _FakeYFTicker.calls == 2


def test_alpha_vantage_source_skips_premium_and_fundamentals(monkeypatch, tmp_path):
    called = []

    def fake_get(url, params=None, timeout=None):
        called.append(params["function"])
        days = pd.bdate_range(end="2026-01-14", periods=120)
        series = {d.strftime("%Y-%m-%d"): {"1. open": "10", "2. high": "11", "3. low": "9",
                                           "4. close": "10", "5. volume": "100"} for d in days}
        return _FakeResponse({"Meta Data": {}, "Time Series (Daily)": series})

    monkeypatch.setattr(fetch_stock_data.requests, "get", fake_get)
    monkeypatch.setattr(fetch_stock_data, "rate_limit", lambda n: (lambda fn: fn))
    f = StockDataFetcher("key", source="alphavantage")
    f.cache_dir = str(tmp_path)
    f._fetch_alpha_vantage_data = f._fetch_alpha_vantage_data.__wrapped__.__get__(f)
    r = f.fetch_stock_data("ACME")

    assert r["data_source"] == "alphavantage"
    assert called == ["TIME_SERIES_DAILY", "TIME_SERIES_DAILY"]   # ticker + SPY only
    assert r["market_metrics"]["200d_ma"] is None


def test_no_price_data_returns_error(monkeypatch, tmp_path):
    f = StockDataFetcher("", source="alphavantage")
    f.cache_dir = str(tmp_path)
    r = f.fetch_stock_data("NOPE")
    assert r["error"]


def test_fda_crls_from_openfda(tmp_path, monkeypatch):
    from data_pipeline.fetch_fda_data import FDADataFetcher
    f = FDADataFetcher("")
    f.cache_dir = str(tmp_path)
    queries = []

    def fake_openfda(endpoint, params):
        queries.append(params["search"])
        if params["search"] == 'company_name:"Regeneron Pharmaceuticals Inc"':
            return {}                       # long name doesn't phrase-match
        return {"results": [
            {"letter_date": "07/30/2025", "application_number": ["BLA 761303"], "approval_status": "Unapproved",
             "company_name": "Regeneron Pharmaceuticals, Inc.", "text": "long letter..."},
            {"letter_date": "07/30/2025", "application_number": ["BLA 761303"], "approval_status": "Unapproved",
             "company_name": "Regeneron Pharmaceuticals, Inc."},                    # duplicate
            {"letter_date": "06/27/2023", "application_number": ["BLA 761355"], "approval_status": "Approved",
             "company_name": "Regeneron Pharmaceuticals, Inc."},
            {"letter_date": "01/01/2020", "application_number": ["NDA 1"], "approval_status": "Approved",
             "company_name": "Not Regeneron Corp"},                                 # first-word filter drops it
        ]}

    monkeypatch.setattr(f, "_fetch_openfda_data", fake_openfda)
    crls = f._fetch_complete_response_letters("Regeneron Pharmaceuticals Inc")

    assert queries == ['company_name:"Regeneron Pharmaceuticals Inc"', 'company_name:"Regeneron"']
    assert [(c["date"], c["application_number"], c["is_resolved"]) for c in crls] == [
        ("2025-07-30", "BLA 761303", False), ("2023-06-27", "BLA 761355", True)]
    assert "text" not in crls[0]
    # cached
    assert f._fetch_complete_response_letters("Regeneron Pharmaceuticals Inc") == crls
    assert len(queries) == 2


def test_candidate_filters_supportive_care_comparators_and_stale_programs(trials_fetcher):
    from datetime import datetime
    trials = [
        _trial("T1", "Phase 3", "Recruiting", ["SRP-9001", "Sirolimus", "Glucocorticoids", "Antibiotics"], "2027-01-01"),
        _trial("T2", "Phase 3", "Completed", ["NVX-001", "Pfizer mRNA COVID-19 vaccine"], "2026-06-01"),
        # Completed 21 months before as_of, nothing since: program has stalled
        _trial("T3", "Phase 3", "Completed", ["Simufilam"], "2025-01-31"),
    ]
    c = trials_fetcher._extract_drug_candidates(trials, as_of=datetime(2026, 11, 9), company_name="Novavax")
    assert set(c) == {"srp-9001", "nvx-001", "simufilam"}
    assert c["simufilam"]["is_active"] is False
    assert c["nvx-001"]["is_active"] is True


def test_own_company_name_is_not_a_comparator(trials_fetcher):
    trials = [_trial("T1", "Phase 3", "Recruiting", ["Novavax COVID-19 Vaccine"], "2027-01-01")]
    c = trials_fetcher._extract_drug_candidates(trials, company_name="Novavax")
    assert "novavax covid-19 vaccine" in c
