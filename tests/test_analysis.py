"""Tests for feature engineering, rNPV and the scoring model."""

from datetime import datetime

import pytest

from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
from processing.clean_transform import DataCleaner
from processing.feature_engineering import FeatureEngineer, _parse_date
from processing.risk_adjusted_npv import NPVCalculator
from analysis.scoring_model import BiotechScorer


@pytest.fixture
def cleaner():
    return DataCleaner()


@pytest.fixture
def fe():
    return FeatureEngineer()


@pytest.fixture
def pipeline_raw(tmp_path, v2_studies, monkeypatch):
    """Pipeline data built through the real fetcher code path (network mocked)."""
    f = ClinicalTrialsFetcher()
    f.cache_dir = str(tmp_path)
    monkeypatch.setattr(f, "_fetch_trials_data", lambda name, max_results=100: v2_studies)
    return f.fetch_trials("Acme Bio")


# --------------------------------------------------------------------------
# Feature engineering
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("2026-03-01", datetime(2026, 3, 1)),
    ("20240301", datetime(2024, 3, 1)),
    ("2024-03", datetime(2024, 3, 1)),
    ("2024-03-01T12:00:00", datetime(2024, 3, 1)),
    ("03/15/2025", datetime(2025, 3, 15)),
    ("garbage", None),
    (None, None),
])
def test_parse_date(raw, expected):
    assert _parse_date(raw) == expected


def test_financial_features(cleaner, fe, sec_raw):
    feats = fe.extract_financial_features(cleaner.clean_financial_data(sec_raw))
    assert feats["cash_runway_months"] == pytest.approx(15.0)
    assert feats["r_and_d_intensity"] == pytest.approx(0.8)
    assert feats["net_loss"] == pytest.approx(190e6)
    assert feats["is_cash_flow_positive"] is False
    # cash fell 360M -> 300M across the two periods
    assert feats["cash_trend"]["direction"] == "decreasing"
    assert feats["cash_trend"]["is_improving"] is False
    assert 0 <= feats["financial_health_score"] <= 100


def test_trend_direction_aware(fe):
    assert fe._calculate_trend([100, 80, 60], higher_is_better=False)["is_improving"] is True
    assert fe._calculate_trend([100, 120, 150])["is_improving"] is True
    assert fe._calculate_trend([100, 101])["direction"] == "stable"


def test_pipeline_features(cleaner, fe, pipeline_raw, as_of):
    feats = fe.extract_pipeline_features(cleaner.clean_pipeline_data(pipeline_raw), as_of=as_of)

    assert feats["total_trials"] == 5
    assert feats["total_candidates"] == 3
    assert feats["lead_candidates"][0]["name"] == "Acmeumab"
    assert feats["candidates_by_phase"] == {"phase_3": 1, "phase_1_2": 1, "phase_0": 1}
    assert feats["late_stage_candidate_count"] == 1
    assert feats["trials_by_phase"]["phase_3"] == 1
    assert feats["active_trials"] == 3
    assert 0 < feats["pipeline_maturity_score"] <= 100
    assert 0 < feats["pipeline_diversity_score"] <= 100

    # Nearest future primary completion among active trials: NCT002 on 2026-03-31
    nxt = feats["days_to_next_milestone"]
    assert nxt["trial"] == "NCT002"
    assert nxt["days"] == (datetime(2026, 3, 31) - as_of).days


def test_pipeline_features_empty(fe):
    assert fe.extract_pipeline_features({}) == {}
    feats = fe.extract_pipeline_features({"trials": [], "drug_candidates": []})
    assert feats["pipeline_maturity_score"] is None
    assert feats["days_to_next_milestone"] is None


def test_maturity_rewards_late_stage(fe):
    early = [{"highest_phase_str": "Phase 1"}] * 3
    late = [{"highest_phase_str": "Phase 3"}] + early
    assert fe._pipeline_maturity_score(late) > fe._pipeline_maturity_score(early)


def test_regulatory_features(cleaner, fe, fda_raw, as_of):
    feats = fe.extract_regulatory_features(cleaner.clean_regulatory_data(fda_raw), as_of=as_of)
    assert feats["approval_count"] == 3
    assert feats["recent_approval_count"] == 1          # ACMEVA counted once; OLDDRUG too old
    assert feats["warning_letter_count"] == 2
    assert feats["recent_warning_count"] == 1
    assert feats["serious_recall_count"] == 1
    assert [d["drug_name"] for d in feats["upcoming_fda_dates"]] == ["Acmeumab"]   # past date dropped
    assert feats["upcoming_fda_dates"][0]["days_until"] == (datetime(2026, 4, 1) - as_of).days
    assert feats["regulatory_profile_score"] == 70 - 15 - 4   # 1 class I + 1 other recall
    assert feats["fda_composite_score"] == 70


def test_market_features(cleaner, fe, stock_raw):
    feats = fe.extract_market_features(cleaner.clean_stock_data(stock_raw))
    assert feats["price_changes"]["3m"] == 12.0
    assert feats["price_changes"]["1y"] == 40.0
    assert feats["volatility_30d"] == 35.0
    mom = feats["price_momentum"]
    # Fixture is a steady up-drift: price should sit above both MAs
    assert mom["is_above_50d_ma"] is True and mom["is_above_200d_ma"] is True
    assert isinstance(mom["is_uptrend"], bool)
    assert feats["pct_from_52w_high"] <= 0
    assert 0 <= feats["market_performance_score"] <= 100


def test_market_features_detects_golden_cross(fe):
    # Long decline then a sharp rally: the 50d MA crosses above the 200d MA
    # ~11 sessions before the end (inside the 20-session window). The mirror
    # image produces a death cross.
    import numpy as np
    import pandas as pd
    decline_then_rally = list(np.linspace(150, 100, 220)) + [100 + 2.5 * i for i in range(1, 41)]
    rally_then_decline = [250 - c for c in decline_then_rally]
    dates = pd.bdate_range(end="2026-01-14", periods=len(decline_then_rally))
    hist = [{"date": d.strftime("%Y-%m-%d"), "close": c} for d, c in zip(dates, decline_then_rally)]
    hist_down = [{"date": d.strftime("%Y-%m-%d"), "close": c} for d, c in zip(dates, rally_then_decline)]

    up = fe.extract_market_features({"ticker": "X", "price_history": hist, "market_metrics": {}})
    down = fe.extract_market_features({"ticker": "X", "price_history": hist_down, "market_metrics": {}})
    assert up["price_momentum"]["golden_cross"] is True
    assert down["price_momentum"]["death_cross"] is True


def test_market_features_skip_error_payload(fe):
    assert fe.extract_market_features({"ticker": "X", "error": "boom"}) == {}


# --------------------------------------------------------------------------
# rNPV
# --------------------------------------------------------------------------

def test_npv_marketed_drug_is_not_treated_as_preclinical():
    calc = NPVCalculator()
    assert calc._calculate_success_probability("Phase 4") == 1.0
    assert calc._calculate_years_to_market("Phase 4") == 0
    assert calc._calculate_remaining_development_costs("Phase 4")["total"] == 0
    assert calc._calculate_success_probability("Phase 3") == 0.5


def test_npv_later_phase_worth_more():
    calc = NPVCalculator()
    out = calc.calculate_pipeline_npv({"drug_candidates": [
        {"name": "A", "highest_phase_str": "Phase 3", "conditions": ["Breast Cancer"], "trials": ["1"]},
        {"name": "B", "highest_phase_str": "Phase 1", "conditions": ["Breast Cancer"], "trials": ["2"]},
    ]})
    by_name = {d["name"]: d for d in out["drug_npvs"]}
    assert by_name["A"]["rnpv"] > by_name["B"]["rnpv"]
    assert out["total_rnpv"] == pytest.approx(by_name["A"]["rnpv"] + by_name["B"]["rnpv"])
    assert out["npv_breakdown"]["by_indication"]["Breast Cancer"] == pytest.approx(out["total_rnpv"])


def test_npv_uses_config_overrides():
    calc = NPVCalculator({"discount_rate": 0.2, "success_probability": {"phase3": 0.6}})
    assert calc.default_params["discount_rate"] == 0.2
    assert calc._calculate_success_probability("Phase 3") == 0.6


def test_npv_empty():
    assert NPVCalculator().calculate_pipeline_npv({})["total_rnpv"] == 0


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def _scored_company(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of, drop=()):
    data = {
        "ticker": "ACME", "name": "Acme Bio",
        "financial": fe.extract_financial_features(cleaner.clean_financial_data(sec_raw)),
        "pipeline": fe.extract_pipeline_features(cleaner.clean_pipeline_data(pipeline_raw), as_of=as_of),
        "regulatory": fe.extract_regulatory_features(cleaner.clean_regulatory_data(fda_raw), as_of=as_of),
        "market": fe.extract_market_features(cleaner.clean_stock_data(stock_raw)),
    }
    for k in drop:
        data[k] = {}
    return data


def test_score_company_full(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of):
    company = _scored_company(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of)
    scores = BiotechScorer().score_company(company)
    assert "error" not in scores
    assert 0 <= scores["overall_score"] <= 100
    assert scores["data_coverage"] == pytest.approx(1.0)
    assert scores["missing_categories"] == []
    for info in scores["category_scores"].values():
        assert 0 <= info["score"] <= 100
    assert scores["rating"]
    assert scores["qualitative_assessment"]["summary"]


def test_missing_category_is_excluded_not_zeroed(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of):
    full = BiotechScorer().score_company(
        _scored_company(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of))
    no_market = BiotechScorer().score_company(
        _scored_company(cleaner, fe, sec_raw, pipeline_raw, fda_raw, stock_raw, as_of, drop=("market",)))

    assert no_market["missing_categories"] == ["market"]
    assert no_market["data_coverage"] == pytest.approx(0.8)
    assert no_market["scores"]["market"] is None

    # Overall = weighted mean of the categories that do have data
    cats = no_market["category_scores"]
    weights = {"financial": 20, "pipeline": 30, "regulatory": 15, "management": 15}
    expected = sum(cats[c]["score"] * w for c, w in weights.items()) / sum(weights.values())
    assert no_market["overall_score"] == pytest.approx(expected)

    # And the missing category never shows up as a "weakness"
    assert "Poor market performance" not in no_market["weaknesses"]
    assert full["overall_score"] != pytest.approx(0)


def test_cash_flow_positive_scores_as_strong():
    scorer = BiotechScorer()
    pos = scorer._score_financial({"is_cash_flow_positive": True, "cash_runway_months": None})
    unknown = scorer._score_financial({"cash_runway_months": None, "debt_to_asset_ratio": 0.4})
    assert pos["score"] > unknown["score"]
    assert any("self-funding" in f for f in pos["factors"])


def test_unknown_momentum_is_not_penalised():
    scorer = BiotechScorer()
    unknown = scorer._score_market({"price_momentum": {"is_above_50d_ma": None, "is_above_200d_ma": None}})
    below = scorer._score_market({"price_momentum": {"is_above_50d_ma": False, "is_above_200d_ma": False}})
    assert unknown["score"] == 50
    assert below["score"] == 40


def test_swot_factor_matching_ignores_hyphens():
    scorer = BiotechScorer()
    scores = {"category_scores": {"financial": {"score": 20, "factors": ["Cash-flow negative, 3-month trend"]}}}
    assert scorer._identify_weaknesses(scores) == ["Weak financial position"]


def test_scorer_weights_not_shared_between_instances():
    a = BiotechScorer({"weights": {"financial": 50, "pipeline": 50, "regulatory": 0, "market": 0, "management": 0}})
    b = BiotechScorer()
    assert b.weights["financial"] == 20 and a.weights["financial"] == 50


def test_crl_features_and_graded_penalty(cleaner, fe, fda_raw, as_of):
    fda_raw["complete_response_letters"] = [
        {"date": "2025-07-30", "application_number": "BLA 1", "approval_status": "Unapproved", "is_resolved": False},
        {"date": "2024-08-20", "application_number": "BLA 2", "approval_status": "Approved", "is_resolved": True},
        {"date": "2012-01-01", "application_number": "NDA 3", "approval_status": "Approved", "is_resolved": True},
    ]
    feats = fe.extract_regulatory_features(cleaner.clean_regulatory_data(fda_raw), as_of=as_of)
    assert feats["crl_count"] == 3
    assert feats["recent_crl_count"] == 2
    assert feats["unresolved_recent_crl_count"] == 1
    assert feats["latest_crl_date"] == "2025-07-30"

    scorer = BiotechScorer()
    with_crls = scorer._score_regulatory(feats)
    no_crls = scorer._score_regulatory(dict(feats, crl_count=0, unresolved_recent_crl_count=0))
    assert no_crls["score"] - with_crls["score"] == pytest.approx(15 + 2 * 3)
    assert any("1 recent unresolved, 2 older/resolved" in f for f in with_crls["factors"])


def test_inactive_candidates_excluded_from_pipeline_strength(fe, as_of):
    pipeline = {"trials": [], "drug_candidates": [
        {"name": "Dead3", "highest_phase_str": "Phase 3", "is_active": False, "trials": ["a"], "conditions": ["AD"]},
        {"name": "Live1", "highest_phase_str": "Phase 1", "is_active": True, "trials": ["b"], "conditions": ["AD"]},
    ]}
    feats = fe.extract_pipeline_features(pipeline, as_of=as_of)
    assert [c["name"] for c in feats["drug_candidates"]] == ["Live1"]
    assert feats["inactive_candidates"][0]["name"] == "Dead3"
    assert feats["late_stage_candidate_count"] == 0
    assert NPVCalculator().calculate_pipeline_npv(feats)["drug_npvs"][0]["name"] == "Live1"


def test_market_features_without_price_are_missing(cleaner, fe):
    cleaned = cleaner.clean_stock_data({"ticker": "SAVA", "error": "No price data available"})
    assert fe.extract_market_features(cleaned) == {}


def test_low_coverage_gets_no_rating():
    scores = BiotechScorer().score_company({"name": "X", "pipeline": {"pipeline_maturity_score": 80,
                                                                      "drug_candidates": [{}] * 6}})
    assert scores["data_coverage"] < 0.65
    assert scores["rating"] == "Insufficient Data"


def test_marketed_products_not_in_pipeline_or_rnpv(fe, as_of):
    pipeline = {"trials": [], "drug_candidates": [
        {"name": "Marketed", "highest_phase_str": "Phase 4", "is_active": True, "trials": ["a"], "conditions": ["X"]},
        {"name": "Asset", "highest_phase_str": "Phase 2", "is_active": True, "trials": ["b"], "conditions": ["Y"]},
    ]}
    feats = fe.extract_pipeline_features(pipeline, as_of=as_of)
    assert [c["name"] for c in feats["drug_candidates"]] == ["Asset"]
    assert feats["marketed_products"][0]["name"] == "Marketed"
    npv = NPVCalculator().calculate_pipeline_npv(feats)
    assert [d["name"] for d in npv["drug_npvs"]] == ["Asset"]


def test_pipeline_score_distinguishes_pipeline_sizes():
    scorer = BiotechScorer()

    def pipe(n_late, n_total):
        return {"pipeline_maturity_score": 70, "pipeline_diversity_score": 60,
                "late_stage_candidate_count": n_late, "drug_candidates": [{}] * n_total,
                "lead_candidates": [{"highest_phase_str": "Phase 3"}]}

    small, mid, big = (scorer._score_pipeline(pipe(1, 3))["score"],
                       scorer._score_pipeline(pipe(3, 6))["score"],
                       scorer._score_pipeline(pipe(6, 12))["score"])
    assert small < mid < big
