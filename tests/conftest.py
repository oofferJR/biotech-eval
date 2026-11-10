"""
Shared fixtures for the offline test suite.

Everything here runs without network access. The older scripts that hit the
real FDA / SEC APIs (test_fda_fetcher.py, test_sec_fetcher.py and the FDA
debug script) are skipped unless you opt in:

    RUN_LIVE_TESTS=1 python tests/test_fda_fetcher.py     # run directly, as before
"""

import os
from datetime import datetime, timedelta

import pandas as pd
import numpy as np
import pytest

# Live-network debug scripts: their test_* functions take positional args
# (fetcher, company) and are meant to be run as scripts, not collected.
collect_ignore = ["test_fda_fetcher.py", "test_sec_fetcher.py", "test fda api shit.py"]


@pytest.fixture
def as_of():
    """Fixed reference date so date-dependent features are deterministic."""
    return datetime(2026, 1, 15)


@pytest.fixture
def v2_studies():
    """Raw ClinicalTrials.gov v2 study records, shaped like the real API."""
    def study(nct, phases, status, interventions, conditions, start, primary, completion=None):
        return {"protocolSection": {
            "identificationModule": {"nctId": nct, "briefTitle": f"Study {nct}"},
            "statusModule": {
                "overallStatus": status,
                "startDateStruct": {"date": start},
                "primaryCompletionDateStruct": {"date": primary},
                "completionDateStruct": {"date": completion or primary},
            },
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Acme Bio"},
                                           "collaborators": [{"name": "Big Pharma"}]},
            "conditionsModule": {"conditions": conditions},
            "designModule": {"phases": phases, "enrollmentInfo": {"count": 120}},
            "armsInterventionsModule": {"interventions": interventions},
        }}

    drug = lambda name, t="DRUG": {"type": t, "name": name}
    return [
        study("NCT001", ["PHASE3"], "RECRUITING",
              [drug("Acmeumab", "BIOLOGICAL"), drug("Placebo")], ["Breast Cancer"], "2024-01-01", "2026-06-30"),
        study("NCT002", ["PHASE1", "PHASE2"], "ACTIVE_NOT_RECRUITING",
              [drug("ACM-201")], ["Alzheimer Disease"], "2023-05", "2026-03-31"),
        study("NCT003", ["PHASE2"], "COMPLETED",
              [drug("Acmeumab", "BIOLOGICAL")], ["Lung Cancer"], "2020-01-01", "2022-01-01"),
        study("NCT004", ["EARLY_PHASE1"], "NOT_YET_RECRUITING",
              [drug("ACM-305"), drug("Saline Solution")], ["Rare Disease X"], "2026-09-01", "2028-01-01"),
        study("NCT005", ["NA"], "TERMINATED",
              [{"type": "DEVICE", "name": "Gadget"}], ["Pain"], "2019-01-01", "2020-01-01"),
    ]


@pytest.fixture
def sec_raw():
    """SECDataFetcher.fetch_financial_data output for a cash-burning biotech."""
    def v(value, form="10-Q", start=None):
        return {"value": value, "start": start, "unit": "USD", "form": form, "filed": "2025-11-01", "label": "x"}
    return {
        "ticker": "ACME",
        "company_name": "ACME BIOSCIENCES INC.",
        "cik": "12345",
        "filings": [{"form": "10-Q", "filing_date": "2025-11-01", "accession_number": "0001-25-000001"}],
        "shares_outstanding": 50_000_000,
        "periods": {
            "2025-09-30": {
                "end_date": "2025-09-30",
                "CashAndCashEquivalentsAtCarryingValue": v(300e6),
                "Assets": v(500e6),
                "Liabilities": v(100e6),
                "ResearchAndDevelopmentExpense": v(160e6, start="2025-01-01"),
                "OperatingExpenses": v(200e6, start="2025-01-01"),
                "NetIncomeLoss": v(-190e6, start="2025-01-01"),
                # 9-month YTD operating cash flow of -$180M -> $20M / month burn
                "NetCashProvidedByUsedInOperatingActivities": v(-180e6, start="2025-01-01"),
                "period_label": "2025 Q3",
            },
            "2025-06-30": {
                "end_date": "2025-06-30",
                "CashAndCashEquivalentsAtCarryingValue": v(360e6),
                "Assets": v(560e6),
                "Liabilities": v(100e6),
                "NetCashProvidedByUsedInOperatingActivities": v(-110e6, start="2025-01-01"),
                "period_label": "2025 Q2",
            },
        },
    }


@pytest.fixture
def fda_raw():
    """FDADataFetcher.fetch_regulatory_info output."""
    return {
        "company_name": "Acme Bio",
        "drug_approvals": [
            {"application_number": "BLA1", "brand_name": "ACMEVA", "approval_date": "20240301"},
            {"application_number": "BLA1", "brand_name": "ACMEVA", "approval_date": "20250110"},  # supplement
            {"application_number": "NDA2", "brand_name": "OLDDRUG", "approval_date": "20120101"},
        ],
        "warning_letters": [{"title": "WL", "date": "2025-06-01"}, {"title": "old WL", "date": "2015-01-01"}],
        "clinical_holds": [],
        "recalls": [{"recall_number": "R1", "classification": "Class I"},
                    {"recall_number": "R2", "classification": "Class II"}],
        "complete_response_letters": [],
        "upcoming_fda_dates": [
            {"date": "2026-04-01", "drug_name": "Acmeumab", "event_type": "PDUFA", "indication": "Breast Cancer"},
            {"date": "2024-01-01", "drug_name": "Past", "event_type": "PDUFA", "indication": "x"},
        ],
        "regulatory_score": {"score": 70, "explanations": []},
    }


def make_price_history(n=260, start=100.0, drift=0.002, seed=0):
    rng = np.random.default_rng(seed)
    closes = start * np.cumprod(1 + drift + rng.normal(0, 0.01, n))
    dates = pd.bdate_range(end="2026-01-14", periods=n)
    return [{"date": d.strftime("%Y-%m-%d"), "open": c, "high": c * 1.01, "low": c * 0.99,
             "close": float(c), "volume": 1e6} for d, c in zip(dates, closes)]


@pytest.fixture
def stock_raw():
    """StockDataFetcher.fetch_stock_data output (free-tier: no OVERVIEW data)."""
    history = make_price_history()
    return {
        "ticker": "ACME",
        "company_name": None,
        "market_metrics": {"current_price": history[-1]["close"], "volatility_30d": 35.0,
                           "1d_change": 0.5, "3m_change": 12.0, "1y_change": 40.0,
                           "52w_high": max(p["high"] for p in history), "52w_low": 90.0},
        "financial_metrics": {},
        "quarterly_data": [],
        "price_history": history,
        "burn_rate_monthly": None,
        "cash_runway_months": None,
    }
