"""
Module for running scenario analysis on biotech companies to evaluate different outcomes.
Performs probability-weighted valuation and stress-testing under various scenarios.
"""

import pandas as pd
import numpy as np
import logging
import json
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Union
import sys
import os

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class ScenarioAnalyzer:
    """Runs scenario analysis for biotech companies."""
    
    def __init__(self, config_path: str = None):
        """Initialize the scenario analyzer.
        
        Args:
            config_path: Path to configuration file
        """
        self.config = self._load_config(config_path)
        
    def _load_config(self, config_path: str) -> Dict:
        """Load configuration from a JSON file.
        
        Args:
            config_path: Path to configuration file
            
        Returns:
            Dictionary with configuration
        """
        default_config = {
            "scenario_probabilities": {
                "base_case": 0.5,
                "best_case": 0.2,
                "worst_case": 0.3
            },
            "discount_rates": {
                "preclinical": 0.25,
                "phase1": 0.18,
                "phase2": 0.15,
                "phase3": 0.12,
                "filed": 0.10,
                "approved": 0.08
            },
            "success_probabilities": {
                "preclinical_to_phase1": 0.40,
                "phase1_to_phase2": 0.65,
                "phase2_to_phase3": 0.32,
                "phase3_to_filed": 0.58,
                "filed_to_approved": 0.85,
                "preclinical_to_approved": 0.05,
                "phase1_to_approved": 0.12,
                "phase2_to_approved": 0.18,
                "phase3_to_approved": 0.50
            },
            "revenue_adjustments": {
                "best_case_multiplier": 1.5,
                "worst_case_multiplier": 0.5
            },
            "time_to_market": {
                "preclinical": 7,
                "phase1": 5,
                "phase2": 4,
                "phase3": 2,
                "filed": 1,
                "approved": 0
            }
        }
        
        if config_path and os.path.exists(config_path):
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    
                # Merge with default config
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                    elif isinstance(value, dict):
                        for subkey, subvalue in value.items():
                            if subkey not in config[key]:
                                config[key][subkey] = subvalue
                
                return config
            except Exception as e:
                logger.error(f"Error loading config from {config_path}: {str(e)}")
                return default_config
        
        return default_config
    
    def analyze_pipeline_scenarios(self, ticker: str, pipeline: List[Dict]) -> Dict:
        """Analyze different scenarios for a drug pipeline.
        
        Args:
            ticker: Company stock ticker
            pipeline: List of pipeline drugs
            
        Returns:
            Dictionary with scenario analysis results
        """
        logger.info(f"Running pipeline scenario analysis for {ticker}")
        
        try:
            # Calculate valuations for each scenario
            base_case = self._calculate_pipeline_value(pipeline, scenario="base_case")
            best_case = self._calculate_pipeline_value(pipeline, scenario="best_case")
            worst_case = self._calculate_pipeline_value(pipeline, scenario="worst_case")
            
            # Calculate probability-weighted valuation
            probabilities = self.config["scenario_probabilities"]
            weighted_value = (
                base_case["total_value"] * probabilities["base_case"] +
                best_case["total_value"] * probabilities["best_case"] +
                worst_case["total_value"] * probabilities["worst_case"]
            )
            
            # Calculate upside and downside
            upside = best_case["total_value"] / base_case["total_value"] - 1
            downside = 1 - worst_case["total_value"] / base_case["total_value"]
            
            # Compile results
            result = {
                "ticker": ticker,
                "scenarios": {
                    "base_case": base_case,
                    "best_case": best_case,
                    "worst_case": worst_case
                },
                "weighted_value": weighted_value,
                "upside_percentage": upside * 100,
                "downside_percentage": downside * 100,
                "risk_reward_ratio": upside / downside if downside > 0 else float('inf'),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed pipeline scenario analysis for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing pipeline scenarios for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def _calculate_pipeline_value(self, pipeline: List[Dict], scenario: str = "base_case") -> Dict:
        """Calculate pipeline value under a specific scenario.
        
        Args:
            pipeline: List of pipeline drugs
            scenario: Scenario type (base_case, best_case, worst_case)
            
        Returns:
            Dictionary with pipeline valuation
        """
        total_value = 0
        drug_values = []
        
        for drug in pipeline:
            try:
                # Get drug information
                name = drug.get("name", "Unknown")
                phase = drug.get("phase", "preclinical").lower()
                indication = drug.get("indication", "Unknown")
                peak_sales = drug.get("peak_sales", 0)
                margins = drug.get("margins", 0.5)  # Default 50% margins
                
                # Adjust for scenario
                if scenario == "best_case":
                    # Better success rates, higher peak sales
                    success_multiplier = 1.3
                    peak_sales_multiplier = self.config["revenue_adjustments"]["best_case_multiplier"]
                    discount_rate_adjustment = -0.02  # Lower discount rate (better)
                elif scenario == "worst_case":
                    # Worse success rates, lower peak sales
                    success_multiplier = 0.7
                    peak_sales_multiplier = self.config["revenue_adjustments"]["worst_case_multiplier"]
                    discount_rate_adjustment = 0.02  # Higher discount rate (worse)
                else:
                    # Base case
                    success_multiplier = 1.0
                    peak_sales_multiplier = 1.0
                    discount_rate_adjustment = 0.0
                
                # Calculate success probability
                success_prob_key = f"{phase}_to_approved"
                if success_prob_key in self.config["success_probabilities"]:
                    success_probability = self.config["success_probabilities"][success_prob_key] * success_multiplier
                else:
                    # Default to preclinical
                    success_probability = self.config["success_probabilities"]["preclinical_to_approved"] * success_multiplier
                
                # Ensure probability is between 0 and 1
                success_probability = min(max(success_probability, 0), 1)
                
                # Calculate discount rate
                base_discount_rate = self.config["discount_rates"].get(phase, 0.15)
                discount_rate = base_discount_rate + discount_rate_adjustment
                
                # Ensure discount rate is reasonable
                discount_rate = min(max(discount_rate, 0.05), 0.30)
                
                # Calculate time to market
                time_to_market = self.config["time_to_market"].get(phase, 5)
                
                # Calculate adjusted peak sales
                adjusted_peak_sales = peak_sales * peak_sales_multiplier
                
                # Calculate NPV of peak sales
                peak_sales_npv = adjusted_peak_sales / (1 + discount_rate) ** time_to_market
                
                # Calculate risk-adjusted NPV
                risk_adjusted_npv = peak_sales_npv * success_probability
                
                # Calculate earnings value (using margins)
                earnings_value = risk_adjusted_npv * margins
                
                # Add to drug values
                drug_values.append({
                    "name": name,
                    "phase": phase,
                    "indication": indication,
                    "peak_sales": adjusted_peak_sales,
                    "success_probability": success_probability,
                    "npv": peak_sales_npv,
                    "risk_adjusted_npv": risk_adjusted_npv,
                    "earnings_value": earnings_value
                })
                
                # Add to total value
                total_value += earnings_value
                
            except Exception as e:
                logger.warning(f"Error calculating value for drug {drug.get('name', 'Unknown')}: {str(e)}")
        
        return {
            "scenario": scenario,
            "total_value": total_value,
            "drug_values": drug_values
        }
    
    def analyze_clinical_trial_scenarios(self, ticker: str, nct_id: str, drug_name: str, indication: str, phase: str) -> Dict:
        """Analyze different scenarios for a clinical trial outcome.
        
        Args:
            ticker: Company stock ticker
            nct_id: ClinicalTrials.gov identifier
            drug_name: Name of the drug
            indication: Therapeutic indication
            phase: Trial phase
            
        Returns:
            Dictionary with trial scenario analysis
        """
        logger.info(f"Running clinical trial scenario analysis for {ticker} drug {drug_name}")
        
        try:
            # Get trial information
            trial_info = self._get_trial_information(nct_id)
            
            # Define scenarios
            scenarios = [
                {
                    "name": "success",
                    "description": "Trial meets primary endpoint with statistical significance",
                    "probability": 0.50 if phase.lower() == "phase3" else 0.30,
                    "price_impact": 0.15  # 15% stock price increase
                },
                {
                    "name": "strong_success",
                    "description": "Trial exceeds primary endpoint with high statistical significance",
                    "probability": 0.10,
                    "price_impact": 0.30  # 30% stock price increase
                },
                {
                    "name": "mixed_results",
                    "description": "Trial meets some endpoints but not others",
                    "probability": 0.15,
                    "price_impact": -0.05  # 5% stock price decrease
                },
                {
                    "name": "failure",
                    "description": "Trial fails to meet primary endpoint",
                    "probability": 0.20,
                    "price_impact": -0.40  # 40% stock price decrease
                },
                {
                    "name": "safety_concerns",
                    "description": "Trial shows significant safety concerns",
                    "probability": 0.05,
                    "price_impact": -0.60  # 60% stock price decrease
                }
            ]
            
            # Normalize probabilities to sum to 1
            total_probability = sum(s["probability"] for s in scenarios)
            for scenario in scenarios:
                scenario["probability"] = scenario["probability"] / total_probability
            
            # Calculate expected value
            expected_price_impact = sum(s["probability"] * s["price_impact"] for s in scenarios)
            
            # Calculate probability of positive outcome
            positive_probability = sum(s["probability"] for s in scenarios if s["price_impact"] > 0)
            
            # Calculate weighted average price impact for positive outcomes
            positive_impacts = [s["price_impact"] for s in scenarios if s["price_impact"] > 0]
            positive_probs = [s["probability"] for s in scenarios if s["price_impact"] > 0]
            
            if positive_impacts and positive_probs:
                avg_positive_impact = sum(i * p for i, p in zip(positive_impacts, positive_probs)) / sum(positive_probs)
            else:
                avg_positive_impact = 0
            
            # Calculate weighted average price impact for negative outcomes
            negative_impacts = [s["price_impact"] for s in scenarios if s["price_impact"] < 0]
            negative_probs = [s["probability"] for s in scenarios if s["price_impact"] < 0]
            
            if negative_impacts and negative_probs:
                avg_negative_impact = sum(i * p for i, p in zip(negative_impacts, negative_probs)) / sum(negative_probs)
            else:
                avg_negative_impact = 0
            
            # Compile results
            result = {
                "ticker": ticker,
                "nct_id": nct_id,
                "drug_name": drug_name,
                "indication": indication,
                "phase": phase,
                "trial_info": trial_info,
                "scenarios": scenarios,
                "expected_price_impact": expected_price_impact,
                "probability_positive_outcome": positive_probability,
                "avg_positive_price_impact": avg_positive_impact,
                "avg_negative_price_impact": avg_negative_impact,
                "risk_reward_ratio": abs(avg_positive_impact / avg_negative_impact) if avg_negative_impact != 0 else float('inf'),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed trial scenario analysis for {ticker} drug {drug_name}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing trial scenarios for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def _get_trial_information(self, nct_id: str) -> Dict:
        """Get information about a clinical trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            Dictionary with trial information
        """
        # In a real implementation, this would query ClinicalTrials.gov
        # For this example, we'll return placeholder data
        
        return {
            "nct_id": nct_id,
            "status": "Recruiting",
            "enrollment": 250,
            "primary_endpoint": "Change in disease progression score",
            "estimated_completion_date": "2023-12-31"
        }
    
    def analyze_fda_approval_scenarios(self, ticker: str, drug_name: str, indication: str) -> Dict:
        """Analyze different scenarios for FDA approval.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            indication: Therapeutic indication
            
        Returns:
            Dictionary with FDA approval scenario analysis
        """
        logger.info(f"Running FDA approval scenario analysis for {ticker} drug {drug_name}")
        
        try:
            # Define scenarios
            scenarios = [
                {
                    "name": "full_approval",
                    "description": "FDA grants full approval for the proposed indication",
                    "probability": 0.55,
                    "price_impact": 0.20  # 20% stock price increase
                },
                {
                    "name": "approval_with_restrictions",
                    "description": "FDA approves with label restrictions or REMS program",
                    "probability": 0.15,
                    "price_impact": 0.05  # 5% stock price increase
                },
                {
                    "name": "approval_with_postmarket_requirements",
                    "description": "FDA approves but requires postmarket studies",
                    "probability": 0.10,
                    "price_impact": 0.0  # Neutral stock price impact
                },
                {
                    "name": "complete_response_letter",
                    "description": "FDA issues a complete response letter requesting more data",
                    "probability": 0.15,
                    "price_impact": -0.30  # 30% stock price decrease
                },
                {
                    "name": "rejection",
                    "description": "FDA rejects the application due to efficacy or safety concerns",
                    "probability": 0.05,
                    "price_impact": -0.60  # 60% stock price decrease
                }
            ]
            
            # Normalize probabilities to sum to 1
            total_probability = sum(s["probability"] for s in scenarios)
            for scenario in scenarios:
                scenario["probability"] = scenario["probability"] / total_probability
            
            # Calculate expected value
            expected_price_impact = sum(s["probability"] * s["price_impact"] for s in scenarios)
            
            # Calculate probability of positive outcome
            positive_probability = sum(s["probability"] for s in scenarios if s["price_impact"] > 0)
            
            # Calculate probability of approval (any type)
            approval_probability = sum(s["probability"] for s in scenarios if "approval" in s["name"])
            
            # Calculate weighted average price impact for positive outcomes
            positive_impacts = [s["price_impact"] for s in scenarios if s["price_impact"] > 0]
            positive_probs = [s["probability"] for s in scenarios if s["price_impact"] > 0]
            
            if positive_impacts and positive_probs:
                avg_positive_impact = sum(i * p for i, p in zip(positive_impacts, positive_probs)) / sum(positive_probs)
            else:
                avg_positive_impact = 0
            
            # Calculate weighted average price impact for negative outcomes
            negative_impacts = [s["price_impact"] for s in scenarios if s["price_impact"] < 0]
            negative_probs = [s["probability"] for s in scenarios if s["price_impact"] < 0]
            
            if negative_impacts and negative_probs:
                avg_negative_impact = sum(i * p for i, p in zip(negative_impacts, negative_probs)) / sum(negative_probs)
            else:
                avg_negative_impact = 0
            
            # Compile results
            result = {
                "ticker": ticker,
                "drug_name": drug_name,
                "indication": indication,
                "scenarios": scenarios,
                "expected_price_impact": expected_price_impact,
                "probability_positive_outcome": positive_probability,
                "probability_approval": approval_probability,
                "avg_positive_price_impact": avg_positive_impact,
                "avg_negative_price_impact": avg_negative_impact,
                "risk_reward_ratio": abs(avg_positive_impact / avg_negative_impact) if avg_negative_impact != 0 else float('inf'),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed FDA approval scenario analysis for {ticker} drug {drug_name}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing FDA approval scenarios for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def analyze_market_entrance_scenarios(self, ticker: str, drug_name: str, indication: str) -> Dict:
        """Analyze different scenarios for market entrance.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            indication: Therapeutic indication
            
        Returns:
            Dictionary with market entrance scenario analysis
        """
        logger.info(f"Running market entrance scenario analysis for {ticker} drug {drug_name}")
        
        try:
            # Define scenarios
            scenarios = [
                {
                    "name": "strong_launch",
                    "description": "Drug launch exceeds expectations with strong adoption",
                    "probability": 0.2,
                    "sales_multiple": 1.5,  # 50% above expected sales
                    "time_to_peak": 3  # 3 years to peak sales
                },
                {
                    "name": "expected_launch",
                    "description": "Drug launch meets expectations with moderate adoption",
                    "probability": 0.5,
                    "sales_multiple": 1.0,  # As expected
                    "time_to_peak": 5  # 5 years to peak sales
                },
                {
                    "name": "slow_launch",
                    "description": "Drug launch is slower than expected with gradual adoption",
                    "probability": 0.2,
                    "sales_multiple": 0.7,  # 30% below expected sales
                    "time_to_peak": 7  # 7 years to peak sales
                },
                {
                    "name": "reimbursement_challenges",
                    "description": "Drug faces significant reimbursement challenges",
                    "probability": 0.07,
                    "sales_multiple": 0.4,  # 60% below expected sales
                    "time_to_peak": 6  # 6 years to peak sales
                },
                {
                    "name": "competitive_pressure",
                    "description": "Drug faces unexpected competitive pressure",
                    "probability": 0.03,
                    "sales_multiple": 0.3,  # 70% below expected sales
                    "time_to_peak": 5  # 5 years to peak sales
                }
            ]
            
            # Normalize probabilities to sum to 1
            total_probability = sum(s["probability"] for s in scenarios)
            for scenario in scenarios:
                scenario["probability"] = scenario["probability"] / total_probability
            
            # Calculate expected sales multiple
            expected_sales_multiple = sum(s["probability"] * s["sales_multiple"] for s in scenarios)
            
            # Calculate expected time to peak
            expected_time_to_peak = sum(s["probability"] * s["time_to_peak"] for s in scenarios)
            
            # Calculate probability of meeting or exceeding expectations
            success_probability = sum(s["probability"] for s in scenarios if s["sales_multiple"] >= 1.0)
            
            # Compile results
            result = {
                "ticker": ticker,
                "drug_name": drug_name,
                "indication": indication,
                "scenarios": scenarios,
                "expected_sales_multiple": expected_sales_multiple,
                "expected_time_to_peak": expected_time_to_peak,
                "probability_meet_or_exceed_expectations": success_probability,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed market entrance scenario analysis for {ticker} drug {drug_name}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing market entrance scenarios for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def analyze_financial_sensitivity(self, ticker: str, financial_data: Dict) -> Dict:
        """Analyze financial sensitivity to different scenarios.
        
        Args:
            ticker: Company stock ticker
            financial_data: Financial data dictionary
            
        Returns:
            Dictionary with financial sensitivity analysis
        """
        logger.info(f"Running financial sensitivity analysis for {ticker}")
        
        try:
            # Extract key financial metrics
            cash = financial_data.get("cash", 0)
            debt = financial_data.get("debt", 0)
            quarterly_burn = financial_data.get("quarterly_burn", 0)
            revenue = financial_data.get("revenue", 0)
            
            # Calculate base case
            base_runway_months = cash / (quarterly_burn / 3) if quarterly_burn > 0 else float('inf')
            
            # Define scenarios
            scenarios = [
                {
                    "name": "base_case",
                    "description": "Current financial projections",
                    "burn_rate_multiple": 1.0,
                    "revenue_multiple": 1.0,
                    "financing_amount": 0
                },
                {
                    "name": "increased_burn",
                    "description": "R&D expenses increase by 20%",
                    "burn_rate_multiple": 1.2,
                    "revenue_multiple": 1.0,
                    "financing_amount": 0
                },
                {
                    "name": "decreased_revenue",
                    "description": "Revenue decreases by 20%",
                    "burn_rate_multiple": 1.0,
                    "revenue_multiple": 0.8,
                    "financing_amount": 0
                },
                {
                    "name": "both_negative",
                    "description": "Increased burn and decreased revenue",
                    "burn_rate_multiple": 1.2,
                    "revenue_multiple": 0.8,
                    "financing_amount": 0
                },
                {
                    "name": "equity_financing",
                    "description": "Successful equity financing",
                    "burn_rate_multiple": 1.0,
                    "revenue_multiple": 1.0,
                    "financing_amount": cash * 0.5  # Raise 50% of current cash
                },
                {
                    "name": "decreased_burn",
                    "description": "Cost cutting measures implemented",
                    "burn_rate_multiple": 0.8,
                    "revenue_multiple": 1.0,
                    "financing_amount": 0
                }
            ]
            
            # Calculate runway for each scenario
            for scenario in scenarios:
                adjusted_burn = quarterly_burn * scenario["burn_rate_multiple"] / 3  # Monthly burn
                adjusted_revenue = revenue * scenario["revenue_multiple"]
                adjusted_cash = cash + scenario["financing_amount"]
                
                net_burn = adjusted_burn - (adjusted_revenue / 12)  # Monthly net burn
                runway_months = adjusted_cash / net_burn if net_burn > 0 else float('inf')
                
                scenario["adjusted_cash"] = adjusted_cash
                scenario["adjusted_burn"] = adjusted_burn
                scenario["adjusted_revenue"] = adjusted_revenue
                scenario["net_burn"] = net_burn
                scenario["runway_months"] = runway_months
                
                # Financing risk level
                if runway_months < 12:
                    scenario["financing_risk"] = "high"
                elif runway_months < 24:
                    scenario["financing_risk"] = "medium"
                else:
                    scenario["financing_risk"] = "low"
            
            # Sort scenarios by runway
            scenarios.sort(key=lambda x: x["runway_months"])
            
            # Compile results
            result = {
                "ticker": ticker,
                "base_runway_months": base_runway_months,
                "scenarios": scenarios,
                "cash": cash,
                "debt": debt,
                "quarterly_burn": quarterly_burn,
                "revenue": revenue,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed financial sensitivity analysis for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing financial sensitivity for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def get_scenario_recommendations(self, ticker: str, scenario_analyses: Dict) -> Dict:
        """Get trading recommendations based on scenario analyses.
        
        Args:
            ticker: Company stock ticker
            scenario_analyses: Dictionary of scenario analyses
            
        Returns:
            Dictionary with trading recommendations
        """
        logger.info(f"Generating scenario-based recommendations for {ticker}")
        
        try:
            recommendations = []
            
            # Check pipeline scenarios
            if "pipeline" in scenario_analyses:
                pipeline = scenario_analyses["pipeline"]
                
                # Check risk-reward ratio
                if pipeline.get("risk_reward_ratio", 0) > 3:
                    recommendations.append({
                        "type": "pipeline",
                        "direction": "buy",
                        "confidence": "high",
                        "reason": f"Favorable risk-reward ratio ({pipeline.get('risk_reward_ratio', 0):.1f}) in pipeline valuation"
                    })
                elif pipeline.get("risk_reward_ratio", 0) > 1.5:
                    recommendations.append({
                        "type": "pipeline",
                        "direction": "buy",
                        "confidence": "medium",
                        "reason": f"Positive risk-reward ratio ({pipeline.get('risk_reward_ratio', 0):.1f}) in pipeline valuation"
                    })
                elif pipeline.get("risk_reward_ratio", 0) < 0.5:
                    recommendations.append({
                        "type": "pipeline",
                        "direction": "sell",
                        "confidence": "medium",
                        "reason": f"Poor risk-reward ratio ({pipeline.get('risk_reward_ratio', 0):.1f}) in pipeline valuation"
                    })
            
            # Check clinical trial scenarios
            if "clinical_trial" in scenario_analyses:
                trial = scenario_analyses["clinical_trial"]
                
                if trial.get("expected_price_impact", 0) > 0.1 and trial.get("probability_positive_outcome", 0) > 0.6:
                    recommendations.append({
                        "type": "clinical_trial",
                        "direction": "buy",
                        "confidence": "high",
                        "reason": f"High probability ({trial.get('probability_positive_outcome', 0):.1%}) of positive trial outcome with significant upside"
                    })
                elif trial.get("expected_price_impact", 0) > 0.05:
                    recommendations.append({
                        "type": "clinical_trial",
                        "direction": "buy",
                        "confidence": "medium",
                        "reason": f"Positive expected price impact ({trial.get('expected_price_impact', 0):.1%}) from trial results"
                    })
                elif trial.get("expected_price_impact", 0) < -0.1:
                    recommendations.append({
                        "type": "clinical_trial",
                        "direction": "sell",
                        "confidence": "medium",
                        "reason": f"Negative expected price impact ({trial.get('expected_price_impact', 0):.1%}) from trial results"
                    })
            
            # Check FDA approval scenarios
            if "fda_approval" in scenario_analyses:
                approval = scenario_analyses["fda_approval"]
                
                if approval.get("expected_price_impact", 0) > 0.1 and approval.get("probability_approval", 0) > 0.7:
                    recommendations.append({
                        "type": "fda_approval",
                        "direction": "buy",
                        "confidence": "high",
                        "reason": f"High probability ({approval.get('probability_approval', 0):.1%}) of FDA approval with significant upside"
                    })
                elif approval.get("expected_price_impact", 0) > 0.05:
                    recommendations.append({
                        "type": "fda_approval",
                        "direction": "buy",
                        "confidence": "medium",
                        "reason": f"Positive expected price impact ({approval.get('expected_price_impact', 0):.1%}) from FDA decision"
                    })
                elif approval.get("expected_price_impact", 0) < -0.1:
                    recommendations.append({
                        "type": "fda_approval",
                        "direction": "sell",
                        "confidence": "medium",
                        "reason": f"Negative expected price impact ({approval.get('expected_price_impact', 0):.1%}) from FDA decision"
                    })
            
            # Check financial sensitivity
            if "financial" in scenario_analyses:
                financial = scenario_analyses["financial"]
                
                worst_scenario = None
                for scenario in financial.get("scenarios", []):
                    if scenario.get("name") == "both_negative":
                        worst_scenario = scenario
                        break
                
                if worst_scenario and worst_scenario.get("runway_months", 0) < 12:
                    recommendations.append({
                        "type": "financial",
                        "direction": "sell",
                        "confidence": "high",
                        "reason": f"High financing risk: {worst_scenario.get('runway_months', 0):.1f} months runway in worst case scenario"
                    })
                elif financial.get("base_runway_months", 0) < 18:
                    recommendations.append({
                        "type": "financial",
                        "direction": "sell",
                        "confidence": "medium",
                        "reason": f"Limited cash runway: {financial.get('base_runway_months', 0):.1f} months in base case"
                    })
                elif financial.get("base_runway_months", 0) > 36:
                    recommendations.append({
                        "type": "financial",
                        "direction": "buy",
                        "confidence": "medium",
                        "reason": f"Strong cash position: {financial.get('base_runway_months', 0):.1f} months runway in base case"
                    })
            
            # Check market entrance scenarios
            if "market_entrance" in scenario_analyses:
                market = scenario_analyses["market_entrance"]
                
                if market.get("expected_sales_multiple", 0) > 1.2:
                    recommendations.append({
                        "type": "market_entrance",
                        "direction": "buy",
                        "confidence": "medium",
                        "reason": f"Expected sales {market.get('expected_sales_multiple', 0):.1f}x above projections"
                    })
                elif market.get("expected_sales_multiple", 0) < 0.8:
                    recommendations.append({
                        "type": "market_entrance",
                        "direction": "sell",
                        "confidence": "medium",
                        "reason": f"Expected sales {market.get('expected_sales_multiple', 0):.1f}x below projections"
                    })
            
            # Compile final recommendation
            buy_recs = [r for r in recommendations if r["direction"] == "buy"]
            sell_recs = [r for r in recommendations if r["direction"] == "sell"]
            
            high_confidence_buys = [r for r in buy_recs if r["confidence"] == "high"]
            high_confidence_sells = [r for r in sell_recs if r["confidence"] == "high"]
            
            if len(high_confidence_buys) > len(high_confidence_sells):
                overall_direction = "strong_buy"
            elif len(high_confidence_sells) > len(high_confidence_buys):
                overall_direction = "strong_sell"
            elif len(buy_recs) > len(sell_recs):
                overall_direction = "buy"
            elif len(sell_recs) > len(buy_recs):
                overall_direction = "sell"
            else:
                overall_direction = "hold"
            
            result = {
                "ticker": ticker,
                "overall_recommendation": overall_direction,
                "recommendations": recommendations,
                "buy_recommendations": len(buy_recs),
                "sell_recommendations": len(sell_recs),
                "high_confidence_buys": len(high_confidence_buys),
                "high_confidence_sells": len(high_confidence_sells),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Generated scenario-based recommendation for {ticker}: {overall_direction}")
            return result
            
        except Exception as e:
            logger.error(f"Error generating scenario recommendations for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}

# Example usage
if __name__ == "__main__":
    analyzer = ScenarioAnalyzer()
    
    # Example pipeline for analysis
    pipeline = [
        {
            "name": "Drug A",
            "phase": "phase3",
            "indication": "Cancer",
            "peak_sales": 1000000000,  # $1B
            "margins": 0.6
        },
        {
            "name": "Drug B",
            "phase": "phase2",
            "indication": "Alzheimer's",
            "peak_sales": 2000000000,  # $2B
            "margins": 0.5
        },
        {
            "name": "Drug C",
            "phase": "phase1",
            "indication": "Diabetes",
            "peak_sales": 500000000,  # $500M
            "margins": 0.7
        }
    ]
    
    # Run pipeline scenario analysis
    pipeline_analysis = analyzer.analyze_pipeline_scenarios("BIIB", pipeline)
    print(json.dumps(pipeline_analysis["weighted_value"], indent=2))
    
    # Run clinical trial scenario analysis
    trial_analysis = analyzer.analyze_clinical_trial_scenarios("BIIB", "NCT12345678", "Drug A", "Cancer", "Phase 3")
    print(f"Expected price impact: {trial_analysis['expected_price_impact']:.1%}")
    
    # Get recommendations
    scenario_analyses = {
        "pipeline": pipeline_analysis,
        "clinical_trial": trial_analysis
    }
    
    recommendations = analyzer.get_scenario_recommendations("BIIB", scenario_analyses)
    print(f"Overall recommendation: {recommendations['overall_recommendation']}")