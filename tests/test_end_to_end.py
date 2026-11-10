"""End-to-end pipeline test: main.evaluate_company with stub fetchers + real DataStore."""

import json
import sqlite3

import numpy as np
import pytest

import main
from storage.data_store import DataStore


class _Stub:
    def __init__(self, **methods):
        for name, value in methods.items():
            setattr(self, name, (lambda v: (lambda *a, **k: v))(value))


class _Boom:
    def __getattr__(self, name):
        def fail(*a, **k):
            raise ConnectionError("network down")
        return fail


@pytest.fixture
def config(tmp_path):
    return {
        "api_keys": {"alpha_vantage": "", "fda": "", "sec_edgar": ""},
        "database": {"type": "sqlite", "path": str(tmp_path / "test.db")},
        "model": {
            "weights": {"financial": 20, "pipeline": 30, "regulatory": 15, "market": 20, "management": 15},
            "pipeline": {"discount_rate": 0.12},
        },
        "output": {},
    }


@pytest.fixture
def fetchers(tmp_path, v2_studies, sec_raw, fda_raw, stock_raw, monkeypatch):
    from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
    trials = ClinicalTrialsFetcher()
    trials.cache_dir = str(tmp_path)
    monkeypatch.setattr(trials, "_fetch_trials_data", lambda name, max_results=100: v2_studies)
    # numpy scalars in the stock payload exercise DataStore serialization
    stock_raw["market_metrics"]["volatility_30d"] = np.float64(35.0)
    return {
        "sec": _Stub(fetch_financial_data=sec_raw),
        "trials": trials,
        "fda": _Stub(fetch_regulatory_info=fda_raw),
        "stock": _Stub(fetch_stock_data=stock_raw),
    }


def test_evaluate_company_end_to_end(config, fetchers):
    store = DataStore(config["database"])
    data, scores = main.evaluate_company({"ticker": "acme", "name": ""}, config, fetchers, store)

    assert data["ticker"] == "ACME"
    assert data["name"] == "Acme Biosciences"          # resolved from SEC registrant name
    assert all(data["data_sources"].values())
    assert data["pipeline"]["total_candidates"] == 3
    assert data["financial"]["cash_runway_months"] == pytest.approx(15.0)
    # market cap filled from SEC shares x price (OVERVIEW is premium-only)
    assert data["market"]["market_cap"] == pytest.approx(50e6 * data["market"]["current_price"])
    assert data["market"]["market_cap_source"] == "sec_shares_x_price"
    assert data["pipeline_npv"]["total_rnpv"] > 0
    assert "error" not in scores and 0 < scores["overall_score"] <= 100
    assert scores["missing_categories"] == []

    # Persisted, including the scores
    row = sqlite3.connect(config["database"]["path"]).execute(
        "SELECT data_json, scores_json FROM companies WHERE ticker='ACME'").fetchone()
    assert row is not None
    assert json.loads(row[1])["overall_score"] == pytest.approx(scores["overall_score"])
    assert json.loads(row[0])["market"]["volatility_30d"] == 35.0


def test_failing_source_degrades_gracefully(config, fetchers):
    fetchers["stock"] = _Boom()
    fetchers["fda"] = None   # e.g. --skip fda
    data, scores = main.evaluate_company({"ticker": "ACME", "name": "Acme Bio"}, config, fetchers)
    assert data["data_sources"]["stock"] is False and data["data_sources"]["fda"] is False
    assert set(scores["missing_categories"]) == {"market", "regulatory"}
    assert scores["overall_score"] > 0


@pytest.mark.parametrize("raw, expected", [
    ("BIOGEN INC.", "Biogen"),
    ("Vertex Pharmaceuticals Inc / MA", "Vertex Pharmaceuticals"),
    ("REGENERON PHARMACEUTICALS, INC.", "Regeneron Pharmaceuticals"),
    ("", ""),
])
def test_short_company_name(raw, expected):
    assert main.short_company_name(raw) == expected


def test_load_config_env_overrides(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("api_keys:\n  alpha_vantage: ''\ndatabase:\n  type: sqlite\n  path: x.db\n")
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "from-env")
    loaded = main.load_config(str(cfg))
    assert loaded["api_keys"]["alpha_vantage"] == "from-env"
    assert loaded["api_keys"]["fda"] == ""
    assert loaded["database"]["path"].endswith("x.db") and loaded["database"]["path"] != "x.db"


def test_main_without_company_returns_error_code(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "load_config", lambda: {
        "api_keys": {}, "database": {"path": str(tmp_path / "x.db")},
        "logging": {"level": "INFO", "file": str(tmp_path / "x.log")}})
    assert main.main([]) == 1


def test_batch_summary(config, fetchers, tmp_path, capsys):
    data, scores = main.evaluate_company({"ticker": "ACME", "name": "Acme Bio"}, config, fetchers)
    row = main.summary_row(data, scores)
    assert row["ticker"] == "ACME" and row["overall_score"] == pytest.approx(scores["overall_score"], abs=0.05)
    assert row["late_stage_candidates"] == 1
    assert row["rnpv_to_market_cap"] == pytest.approx(row["rnpv_m"] * 1e6 / (row["market_cap_b"] * 1e9), abs=0.01)

    weak = dict(row, ticker="WEAK", overall_score=10.0)
    path = main.write_batch_summary([weak, row], [{"ticker": "BAD", "name": "", "error": "boom"}], str(tmp_path))

    import csv
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["ticker"] for r in rows] == ["ACME", "WEAK", "BAD"]     # ranked, failures last
    assert rows[2]["error"] == "boom"
    out = capsys.readouterr().out
    assert "FAILED: boom" in out and "ACME" in out


def test_reports_carry_sources_and_disclaimer(config, fetchers, tmp_path):
    import openpyxl
    from output.generate_report import ReportGenerator

    data, scores = main.evaluate_company({"ticker": "acme", "name": ""}, config, fetchers)
    assert [r['key'] for r in data['provenance']] == ['sec', 'trials', 'fda', 'stock']

    paths = ReportGenerator({'reports_dir': str(tmp_path)}).generate_report(data, scores)
    assert paths and paths['pdf'] and paths['excel']
    wb = openpyxl.load_workbook(paths['excel'])
    sheet = wb['Sources & Disclaimer']
    text = ' '.join(str(c.value) for row in sheet.iter_rows() for c in row if c.value)
    assert 'ClinicalTrials.gov' in text and 'not investment advice' in text
