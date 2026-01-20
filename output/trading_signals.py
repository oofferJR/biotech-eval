"""
Module for generating trading signals based on biotech company analysis.
Combines multiple data sources to create buy/sell/hold recommendations with confidence levels.
"""

import logging
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Union
import sys
import os

# Add parent directory to path to import from other modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analysis.side_effect_predictor import SideEffectPredictor
from processing.endpoint_analysis import EndpointAnalyzer

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class TradingSignalGenerator:
    """Generates trading signals for biotech companies."""
    
    def __init__(self, config_path: str = None):
        """Initialize the trading signal generator.
        
        Args:
            config_path: Path to configuration file
        """
        self.config = self._load_config(config_path)
        
        # Initialize components
        self.side_effect_predictor = SideEffectPredictor()
        self.endpoint_analyzer = EndpointAnalyzer()
        
        # Store generated signals
        self.signals = []
        
        # Define signal thresholds
        self.signal_thresholds = {
            "strong_buy": 80,
            "buy": 60,
            "hold": 40,
            "sell": 20,
            "strong_sell": 0
        }
    
    def _load_config(self, config_path: str) -> Dict:
        """Load configuration from a JSON file.
        
        Args:
            config_path: Path to configuration file
            
        Returns:
            Dictionary with configuration
        """
        default_config = {
            "signal_weights": {
                "endpoint_manipulation": -0.3,   # Strong negative impact
                "side_effect_risk": -0.25,       # Strong negative impact
                "trial_success_probability": 0.3, # Strong positive impact
                "insider_trading": 0.2,          # Moderate impact
                "cash_runway": 0.15,             # Moderate impact
                "pipeline_diversity": 0.1,       # Minor impact
                "market_sentiment": 0.05         # Minor impact
            },
            "confidence_thresholds": {
                "very_high": 0.85,
                "high": 0.75,
                "medium": 0.6,
                "low": 0.5,
                "very_low": 0.0
            },
            "time_horizons": {
                "short_term": 30,   # 30 days
                "medium_term": 90,  # 90 days
                "long_term": 365    # 1 year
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
    
    def generate_signal(self, ticker: str, drug_name: Optional[str] = None, time_horizon: str = "medium_term") -> Dict:
        """Generate a trading signal for a biotech company.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug (if focusing on a specific drug)
            time_horizon: Time horizon for the signal (short_term, medium_term, long_term)
            
        Returns:
            Dictionary with trading signal
        """
        logger.info(f"Generating trading signal for {ticker}" + (f" ({drug_name})" if drug_name else ""))
        
        try:
            # Gather data for analysis
            endpoint_data = self._get_endpoint_manipulation_data(ticker)
            side_effect_data = self._get_side_effect_risk_data(ticker, drug_name)
            trial_success_data = self._get_trial_success_probability(ticker, drug_name)
            insider_data = self._get_insider_trading_data(ticker)
            financial_data = self._get_financial_data(ticker)
            pipeline_data = self._get_pipeline_data(ticker)
            sentiment_data = self._get_market_sentiment_data(ticker)
            
            # Calculate component scores (0-100)
            endpoint_score = self._calculate_endpoint_score(endpoint_data)
            side_effect_score = self._calculate_side_effect_score(side_effect_data)
            trial_success_score = self._calculate_trial_success_score(trial_success_data)
            insider_score = self._calculate_insider_score(insider_data)
            financial_score = self._calculate_financial_score(financial_data)
            pipeline_score = self._calculate_pipeline_score(pipeline_data)
            sentiment_score = self._calculate_sentiment_score(sentiment_data)
            
            # Calculate weighted score
            weights = self.config["signal_weights"]
            
            weighted_score = (
                endpoint_score * weights["endpoint_manipulation"] +
                side_effect_score * weights["side_effect_risk"] +
                trial_success_score * weights["trial_success_probability"] +
                insider_score * weights["insider_trading"] +
                financial_score * weights["cash_runway"] +
                pipeline_score * weights["pipeline_diversity"] +
                sentiment_score * weights["market_sentiment"]
            )
            
            # Normalize score to 0-100
            normalized_score = min(max(weighted_score + 50, 0), 100)
            
            # Determine signal type
            signal_type = self._determine_signal_type(normalized_score)
            
            # Calculate confidence level
            confidence_level = self._calculate_confidence_level(
                endpoint_data, side_effect_data, trial_success_data, 
                insider_data, financial_data, pipeline_data, sentiment_data
            )
            
            # Create signal
            signal = {
                "ticker": ticker,
                "drug_name": drug_name,
                "signal_type": signal_type,
                "score": normalized_score,
                "confidence": confidence_level,
                "time_horizon": time_horizon,
                "horizon_days": self.config["time_horizons"][time_horizon],
                "component_scores": {
                    "endpoint_manipulation": endpoint_score,
                    "side_effect_risk": side_effect_score,
                    "trial_success_probability": trial_success_score,
                    "insider_trading": insider_score,
                    "cash_runway": financial_score,
                    "pipeline_diversity": pipeline_score,
                    "market_sentiment": sentiment_score
                },
                "rationale": self._generate_rationale(
                    signal_type, 
                    endpoint_data, side_effect_data, trial_success_data,
                    insider_data, financial_data, pipeline_data, sentiment_data
                ),
                "generated_at": datetime.now().isoformat(),
                "expiration": (datetime.now() + timedelta(days=self.config["time_horizons"][time_horizon])).isoformat()
            }
            
            # Store signal
            self.signals.append(signal)
            
            logger.info(f"Generated {signal_type.upper()} signal for {ticker} with confidence {confidence_level}")
            return signal
            
        except Exception as e:
            logger.error(f"Error generating trading signal for {ticker}: {str(e)}")
            return {"error": str(e)}
    
    def _get_endpoint_manipulation_data(self, ticker: str) -> Dict:
        """Get data about endpoint manipulation for company trials.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with endpoint manipulation data
        """
        # In a real implementation, this would query the database for company trials
        # For this example, we'll return placeholder data
        
        # Get NCT IDs for company trials
        nct_ids = self._get_company_trial_ids(ticker)
        
        # Analyze each trial for endpoint manipulation
        manipulations = []
        for nct_id in nct_ids:
            try:
                analysis = self.endpoint_analyzer.analyze_trial_endpoints(nct_id)
                if analysis.get("has_primary_endpoint_change"):
                    manipulations.append({
                        "nct_id": nct_id,
                        "risk_score": analysis.get("manipulation_risk", {}).get("score", 0),
                        "risk_level": analysis.get("manipulation_risk", {}).get("level", "Low"),
                        "changes": analysis.get("endpoint_changes", [])
                    })
            except Exception as e:
                logger.warning(f"Error analyzing trial {nct_id}: {str(e)}")
        
        return {
            "ticker": ticker,
            "trials_analyzed": len(nct_ids),
            "manipulations_found": len(manipulations),
            "manipulation_details": manipulations
        }
    
    def _get_company_trial_ids(self, ticker: str) -> List[str]:
        """Get clinical trial IDs for a company.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            List of NCT IDs
        """
        # In a real implementation, this would query a database or ClinicalTrials.gov
        # For this example, we'll return placeholder data
        
        # Mapping of companies to sample trial IDs (purely illustrative)
        company_trials = {
            "BIIB": ["NCT03887455", "NCT03887468", "NCT03887481"],
            "REGN": ["NCT03345901", "NCT03345914", "NCT03345927"],
            "MRNA": ["NCT04470427", "NCT04283461", "NCT04400838"],
            "VRTX": ["NCT03525444", "NCT03525457", "NCT03525470"],
            "ALXN": ["NCT03056040", "NCT03056053", "NCT03056066"]
        }
        
        return company_trials.get(ticker, [])
    
    def _get_side_effect_risk_data(self, ticker: str, drug_name: Optional[str]) -> Dict:
        """Get data about side effect risks for company drugs.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of specific drug (if any)
            
        Returns:
            Dictionary with side effect risk data
        """
        # If a specific drug is provided
        if drug_name:
            try:
                # Get drug info
                results = self.side_effect_predictor.predict_side_effects(drug_name)
                
                return {
                    "ticker": ticker,
                    "drug_name": drug_name,
                    "high_severity_effects": results.get("high_severity_effects", []),
                    "medium_severity_effects": results.get("medium_severity_effects", []),
                    "risk_assessment": results.get("overall_risk_assessment", {}),
                    "similar_drug_issues": results.get("similar_drug_issues", [])
                }
            except Exception as e:
                logger.warning(f"Error getting side effect data for {drug_name}: {str(e)}")
                return {}
        
        # If no specific drug, get data for company's lead drugs
        company_drugs = self._get_company_lead_drugs(ticker)
        drug_risks = []
        
        for drug in company_drugs:
            try:
                results = self.side_effect_predictor.predict_side_effects(drug["name"])
                
                drug_risks.append({
                    "drug_name": drug["name"],
                    "risk_assessment": results.get("overall_risk_assessment", {}),
                    "high_severity_count": len(results.get("high_severity_effects", [])),
                    "phase": drug.get("phase", "Unknown")
                })
            except Exception as e:
                logger.warning(f"Error getting side effect data for {drug['name']}: {str(e)}")
        
        return {
            "ticker": ticker,
            "drugs_analyzed": len(company_drugs),
            "drug_risks": drug_risks
        }
    
    def _get_company_lead_drugs(self, ticker: str) -> List[Dict]:
        """Get lead drugs for a company.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            List of dictionaries with drug information
        """
        # In a real implementation, this would query a database or company SEC filings
        # For this example, we'll return placeholder data
        
        # Mapping of companies to sample lead drugs (purely illustrative)
        company_drugs = {
            "BIIB": [
                {"name": "Aducanumab", "phase": "Approved", "indication": "Alzheimer's disease"},
                {"name": "BIIB080", "phase": "Phase 2", "indication": "Alzheimer's disease"}
            ],
            "REGN": [
                {"name": "Dupixent", "phase": "Approved", "indication": "Atopic dermatitis"},
                {"name": "REGN1908-1909", "phase": "Phase 2", "indication": "Cat allergy"}
            ],
            "MRNA": [
                {"name": "mRNA-1273", "phase": "Approved", "indication": "COVID-19 prevention"},
                {"name": "mRNA-1647", "phase": "Phase 2", "indication": "Cytomegalovirus"}
            ],
            "VRTX": [
                {"name": "Trikafta", "phase": "Approved", "indication": "Cystic fibrosis"},
                {"name": "VX-880", "phase": "Phase 1/2", "indication": "Type 1 diabetes"}
            ],
            "ALXN": [
                {"name": "Soliris", "phase": "Approved", "indication": "PNH"},
                {"name": "ALXN2040", "phase": "Phase 2", "indication": "Kidney disease"}
            ]
        }
        
        return company_drugs.get(ticker, [])
    
    def _get_trial_success_probability(self, ticker: str, drug_name: Optional[str]) -> Dict:
        """Get probability of trial success for company drugs.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of specific drug (if any)
            
        Returns:
            Dictionary with trial success probability data
        """
        # In a real implementation, this would use a machine learning model
        # For this example, we'll return placeholder data
        
        if drug_name:
            # Get probability for specific drug
            # This would be based on drug mechanism, historical success rates, company experience, etc.
            return {
                "ticker": ticker,
                "drug_name": drug_name,
                "success_probability": 0.65,  # 65% success probability (example)
                "confidence": "medium",
                "historical_success_rate": 0.58,  # Industry average for similar drugs
                "phase": "Phase 2"  # Current phase
            }
        
        # Get probabilities for company's pipeline
        company_drugs = self._get_company_lead_drugs(ticker)
        drug_probabilities = []
        
        for drug in company_drugs:
            # Calculate probability based on phase and other factors
            # In a real implementation, this would use a trained model
            
            # Simple placeholder logic
            base_probability = {
                "Preclinical": 0.1,
                "Phase 1": 0.35,
                "Phase 2": 0.25,
                "Phase 3": 0.58,
                "Filed": 0.85,
                "Approved": 1.0
            }.get(drug.get("phase", "Unknown"), 0.5)
            
            drug_probabilities.append({
                "drug_name": drug["name"],
                "phase": drug.get("phase", "Unknown"),
                "success_probability": base_probability,
                "indication": drug.get("indication", "Unknown")
            })
        
        return {
            "ticker": ticker,
            "drugs_analyzed": len(company_drugs),
            "drug_probabilities": drug_probabilities,
            "average_probability": sum(d["success_probability"] for d in drug_probabilities) / len(drug_probabilities) if drug_probabilities else 0
        }
    
    def _get_insider_trading_data(self, ticker: str) -> Dict:
        """Get data about insider trading activity.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with insider trading data
        """
        # In a real implementation, this would query SEC Form 4 filings
        # For this example, we'll return placeholder data
        
        return {
            "ticker": ticker,
            "recent_transactions": 5,
            "buy_count": 2,
            "sell_count": 3,
            "net_shares": -15000,  # Negative means net selling
            "largest_transaction": {
                "insider": "CEO",
                "type": "sell",
                "shares": 10000,
                "value": 1200000,
                "date": "2023-05-15"
            },
            "unusual_activity": True if ticker in ["BIIB", "ALXN"] else False  # Just for this example
        }
    
    def _get_financial_data(self, ticker: str) -> Dict:
        """Get financial data for company.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with financial data
        """
        # In a real implementation, this would query financial statements
        # For this example, we'll return placeholder data
        
        return {
            "ticker": ticker,
            "cash": 1500000000,  # $1.5B
            "debt": 500000000,   # $500M
            "quarterly_burn": 200000000,  # $200M per quarter
            "runway_months": 18,  # 18 months of cash
            "revenue": 300000000,  # $300M quarterly revenue
            "profitable": ticker in ["REGN", "VRTX"],  # Just for this example
            "financing_risk": "low" if ticker in ["MRNA", "REGN", "VRTX"] else "medium"
        }
    
    def _get_pipeline_data(self, ticker: str) -> Dict:
        """Get data about company's drug pipeline.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with pipeline data
        """
        # In a real implementation, this would query a pipeline database
        # For this example, we'll return placeholder data
        
        # Get company drugs
        company_drugs = self._get_company_lead_drugs(ticker)
        
        # Count drugs by phase
        phases = {"Preclinical": 0, "Phase 1": 0, "Phase 2": 0, "Phase 3": 0, "Filed": 0, "Approved": 0}
        
        for drug in company_drugs:
            phase = drug.get("phase", "Unknown")
            if phase in phases:
                phases[phase] += 1
        
        # Count unique indications
        indications = set(drug.get("indication", "Unknown") for drug in company_drugs)
        
        return {
            "ticker": ticker,
            "total_drugs": len(company_drugs),
            "phases": phases,
            "unique_indications": len(indications),
            "diversity_score": min(len(indications) * 10, 100)  # 0-100 score based on indication diversity
        }
    
    def _get_market_sentiment_data(self, ticker: str) -> Dict:
        """Get market sentiment data.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with market sentiment data
        """
        # In a real implementation, this would query news sentiment, analyst ratings, etc.
        # For this example, we'll return placeholder data
        
        return {
            "ticker": ticker,
            "news_sentiment": 0.65,  # -1 to 1 scale
            "analyst_buy": 8,
            "analyst_hold": 3,
            "analyst_sell": 1,
            "price_target_average": 150,
            "price_target_high": 180,
            "price_target_low": 120,
            "short_interest": 0.08  # 8% of float
        }
    
    def _calculate_endpoint_score(self, endpoint_data: Dict) -> float:
        """Calculate score for endpoint manipulation data.
        
        Args:
            endpoint_data: Endpoint manipulation data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no trials analyzed, return neutral score
        if not endpoint_data.get("trials_analyzed", 0):
            return 50
        
        # If no manipulations found, return perfect score
        if not endpoint_data.get("manipulations_found", 0):
            return 100
        
        # Calculate score based on manipulations found and their severity
        manipulation_ratio = endpoint_data.get("manipulations_found", 0) / endpoint_data.get("trials_analyzed", 1)
        
        # Average risk score of manipulations (0-100)
        average_risk = 0
        manipulations = endpoint_data.get("manipulation_details", [])
        if manipulations:
            average_risk = sum(m.get("risk_score", 0) for m in manipulations) / len(manipulations)
        
        # Higher is worse for manipulations, so invert the score
        return max(0, 100 - (manipulation_ratio * 50) - (average_risk * 0.5))
    
    def _calculate_side_effect_score(self, side_effect_data: Dict) -> float:
        """Calculate score for side effect risk data.
        
        Args:
            side_effect_data: Side effect risk data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not side_effect_data:
            return 50
        
        # If single drug
        if "drug_name" in side_effect_data:
            risk_assessment = side_effect_data.get("risk_assessment", {})
            risk_score = risk_assessment.get("score", 50)
            
            # Invert score (higher risk score = lower trading score)
            return max(0, 100 - risk_score)
        
        # If multiple drugs
        drug_risks = side_effect_data.get("drug_risks", [])
        if not drug_risks:
            return 50
        
        # Calculate weighted average of risk scores
        # Late-stage drugs have higher weight
        weighted_sum = 0
        total_weight = 0
        
        for drug in drug_risks:
            # Determine weight based on phase
            phase_weight = {
                "Preclinical": 0.2,
                "Phase 1": 0.4,
                "Phase 2": 0.6,
                "Phase 3": 0.8,
                "Filed": 1.0,
                "Approved": 1.0
            }.get(drug.get("phase", "Unknown"), 0.5)
            
            risk_score = drug.get("risk_assessment", {}).get("score", 50)
            weighted_sum += (100 - risk_score) * phase_weight  # Invert score
            total_weight += phase_weight
        
        return weighted_sum / total_weight if total_weight > 0 else 50
    
    def _calculate_trial_success_score(self, trial_data: Dict) -> float:
        """Calculate score for trial success probability data.
        
        Args:
            trial_data: Trial success probability data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not trial_data:
            return 50
        
        # If single drug
        if "drug_name" in trial_data:
            # Direct mapping from probability to score
            return trial_data.get("success_probability", 0.5) * 100
        
        # If multiple drugs
        drug_probs = trial_data.get("drug_probabilities", [])
        if not drug_probs:
            return 50
        
        # Calculate weighted average
        weighted_sum = 0
        total_weight = 0
        
        for drug in drug_probs:
            # Determine weight based on phase
            phase_weight = {
                "Preclinical": 0.2,
                "Phase 1": 0.4,
                "Phase 2": 0.6,
                "Phase 3": 0.8,
                "Filed": 1.0,
                "Approved": 1.0
            }.get(drug.get("phase", "Unknown"), 0.5)
            
            weighted_sum += drug.get("success_probability", 0.5) * 100 * phase_weight
            total_weight += phase_weight
        
        return weighted_sum / total_weight if total_weight > 0 else 50
    
    def _calculate_insider_score(self, insider_data: Dict) -> float:
        """Calculate score for insider trading data.
        
        Args:
            insider_data: Insider trading data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not insider_data:
            return 50
        
        # Calculate base score based on buy/sell ratio
        buy_count = insider_data.get("buy_count", 0)
        sell_count = insider_data.get("sell_count", 0)
        
        if buy_count + sell_count == 0:
            return 50
        
        buy_ratio = buy_count / (buy_count + sell_count)
        base_score = buy_ratio * 100
        
        # Adjust for unusual activity
        if insider_data.get("unusual_activity", False):
            # If net selling and unusual activity, penalize more
            if insider_data.get("net_shares", 0) < 0:
                base_score *= 0.8
            # If net buying and unusual activity, bonus
            else:
                base_score = min(100, base_score * 1.2)
        
        return base_score
    
    def _calculate_financial_score(self, financial_data: Dict) -> float:
        """Calculate score for financial data.
        
        Args:
            financial_data: Financial data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not financial_data:
            return 50
        
        # Calculate base score based on cash runway
        runway_months = financial_data.get("runway_months", 0)
        
        if runway_months >= 36:
            base_score = 100
        elif runway_months >= 24:
            base_score = 80
        elif runway_months >= 18:
            base_score = 70
        elif runway_months >= 12:
            base_score = 50
        elif runway_months >= 6:
            base_score = 30
        else:
            base_score = 10
        
        # Adjust for profitability
        if financial_data.get("profitable", False):
            base_score = min(100, base_score * 1.2)
        
        # Adjust for financing risk
        financing_risk = financial_data.get("financing_risk", "medium")
        if financing_risk == "high":
            base_score *= 0.8
        elif financing_risk == "low":
            base_score = min(100, base_score * 1.1)
        
        return base_score
    
    def _calculate_pipeline_score(self, pipeline_data: Dict) -> float:
        """Calculate score for pipeline data.
        
        Args:
            pipeline_data: Pipeline data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not pipeline_data:
            return 50
        
        # Calculate base score based on pipeline diversity
        diversity_score = pipeline_data.get("diversity_score", 50)
        
        # Adjust based on phase distribution
        phases = pipeline_data.get("phases", {})
        late_stage_count = phases.get("Phase 3", 0) + phases.get("Filed", 0) + phases.get("Approved", 0)
        early_stage_count = phases.get("Preclinical", 0) + phases.get("Phase 1", 0) + phases.get("Phase 2", 0)
        
        # If good balance of early and late stage, bonus
        if late_stage_count > 0 and early_stage_count > 0:
            phase_bonus = 10
        else:
            phase_bonus = 0
        
        return min(100, diversity_score + phase_bonus)
    
    def _calculate_sentiment_score(self, sentiment_data: Dict) -> float:
        """Calculate score for market sentiment data.
        
        Args:
            sentiment_data: Market sentiment data
            
        Returns:
            Score (0-100, higher is better)
        """
        # If no data, return neutral score
        if not sentiment_data:
            return 50
        
        # Calculate analyst score (0-100)
        buy_count = sentiment_data.get("analyst_buy", 0)
        hold_count = sentiment_data.get("analyst_hold", 0)
        sell_count = sentiment_data.get("analyst_sell", 0)
        
        total_ratings = buy_count + hold_count + sell_count
        if total_ratings == 0:
            analyst_score = 50
        else:
            analyst_score = (buy_count * 100 + hold_count * 50 + sell_count * 0) / total_ratings
        
        # Calculate news sentiment score (-1 to 1 -> 0-100)
        news_score = (sentiment_data.get("news_sentiment", 0) + 1) / 2 * 100
        
        # Combine scores (weighted)
        combined_score = analyst_score * 0.7 + news_score * 0.3
        
        # Adjust for short interest
        short_interest = sentiment_data.get("short_interest", 0)
        if short_interest > 0.2:  # High short interest
            combined_score *= 0.8
        
        return combined_score
    
    def _determine_signal_type(self, score: float) -> str:
        """Determine signal type based on score.
        
        Args:
            score: Normalized score (0-100)
            
        Returns:
            Signal type (strong_buy, buy, hold, sell, strong_sell)
        """
        thresholds = self.signal_thresholds
        
        if score >= thresholds["strong_buy"]:
            return "strong_buy"
        elif score >= thresholds["buy"]:
            return "buy"
        elif score >= thresholds["hold"]:
            return "hold"
        elif score >= thresholds["sell"]:
            return "sell"
        else:
            return "strong_sell"
    
    def _calculate_confidence_level(self, endpoint_data: Dict, side_effect_data: Dict, trial_data: Dict,
                                   insider_data: Dict, financial_data: Dict, pipeline_data: Dict,
                                   sentiment_data: Dict) -> str:
        """Calculate confidence level for signal.
        
        Args:
            endpoint_data: Endpoint manipulation data
            side_effect_data: Side effect risk data
            trial_data: Trial success probability data
            insider_data: Insider trading data
            financial_data: Financial data
            pipeline_data: Pipeline data
            sentiment_data: Market sentiment data
            
        Returns:
            Confidence level (very_high, high, medium, low, very_low)
        """
        # Calculate data completeness score
        completeness_scores = []
        
        # Check if each data component is complete
        if endpoint_data and endpoint_data.get("trials_analyzed", 0) > 0:
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if side_effect_data and (side_effect_data.get("drug_name") or side_effect_data.get("drugs_analyzed", 0) > 0):
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if trial_data and (trial_data.get("drug_name") or trial_data.get("drugs_analyzed", 0) > 0):
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if insider_data and insider_data.get("recent_transactions", 0) >= 0:
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if financial_data and "runway_months" in financial_data:
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if pipeline_data and pipeline_data.get("total_drugs", 0) > 0:
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        if sentiment_data and "news_sentiment" in sentiment_data:
            completeness_scores.append(1.0)
        else:
            completeness_scores.append(0.0)
        
        # Calculate average completeness
        data_completeness = sum(completeness_scores) / len(completeness_scores)
        
        # Determine confidence level based on data completeness
        thresholds = self.config["confidence_thresholds"]
        
        if data_completeness >= thresholds["very_high"]:
            return "very_high"
        elif data_completeness >= thresholds["high"]:
            return "high"
        elif data_completeness >= thresholds["medium"]:
            return "medium"
        elif data_completeness >= thresholds["low"]:
            return "low"
        else:
            return "very_low"
    
    def _generate_rationale(self, signal_type: str, endpoint_data: Dict, side_effect_data: Dict, 
                           trial_data: Dict, insider_data: Dict, financial_data: Dict, 
                           pipeline_data: Dict, sentiment_data: Dict) -> str:
        """Generate rationale for trading signal.
        
        Args:
            signal_type: Type of signal
            endpoint_data: Endpoint manipulation data
            side_effect_data: Side effect risk data
            trial_data: Trial success probability data
            insider_data: Insider trading data
            financial_data: Financial data
            pipeline_data: Pipeline data
            sentiment_data: Market sentiment data
            
        Returns:
            Rationale string
        """
        reasons = []
        
        # Add rationale based on signal type and data
        if signal_type in ["strong_buy", "buy"]:
            # Positive reasons
            if trial_data and "average_probability" in trial_data and trial_data["average_probability"] > 0.6:
                reasons.append(f"High trial success probability ({trial_data['average_probability']:.1%})")
            
            if insider_data and insider_data.get("buy_count", 0) > insider_data.get("sell_count", 0):
                reasons.append(f"Net insider buying ({insider_data.get('buy_count', 0)} buys vs {insider_data.get('sell_count', 0)} sells)")
            
            if financial_data and financial_data.get("runway_months", 0) >= 24:
                reasons.append(f"Strong cash runway ({financial_data.get('runway_months', 0)} months)")
            
            if pipeline_data and pipeline_data.get("diversity_score", 0) > 70:
                reasons.append("Diverse pipeline portfolio")
            
            if sentiment_data and sentiment_data.get("analyst_buy", 0) > (sentiment_data.get("analyst_hold", 0) + sentiment_data.get("analyst_sell", 0)):
                reasons.append("Strong analyst buy recommendations")
            
        elif signal_type in ["strong_sell", "sell"]:
            # Negative reasons
            if endpoint_data and endpoint_data.get("manipulations_found", 0) > 0:
                reasons.append(f"Endpoint manipulation detected in {endpoint_data.get('manipulations_found', 0)} trials")
            
            if side_effect_data:
                if "risk_assessment" in side_effect_data and side_effect_data["risk_assessment"].get("level") in ["High", "Medium"]:
                    reasons.append(f"High side effect risk ({side_effect_data['risk_assessment'].get('level')})")
                elif "drug_risks" in side_effect_data:
                    high_risk_drugs = [d for d in side_effect_data["drug_risks"] if d.get("risk_assessment", {}).get("level") in ["High", "Medium"]]
                    if high_risk_drugs:
                        reasons.append(f"High side effect risk in {len(high_risk_drugs)} drugs")
            
            if insider_data and insider_data.get("sell_count", 0) > insider_data.get("buy_count", 0):
                reasons.append(f"Net insider selling ({insider_data.get('sell_count', 0)} sells vs {insider_data.get('buy_count', 0)} buys)")
            
            if financial_data and financial_data.get("runway_months", 0) < 12:
                reasons.append(f"Limited cash runway ({financial_data.get('runway_months', 0)} months)")
            
            if sentiment_data and sentiment_data.get("analyst_sell", 0) > sentiment_data.get("analyst_buy", 0):
                reasons.append("Analyst sell recommendations outweigh buys")
            
        else:  # hold
            # Mixed reasons
            positive_count = 0
            negative_count = 0
            
            # Count positive factors
            if trial_data and "average_probability" in trial_data and trial_data["average_probability"] > 0.5:
                positive_count += 1
            
            if insider_data and insider_data.get("buy_count", 0) >= insider_data.get("sell_count", 0):
                positive_count += 1
            
            if financial_data and financial_data.get("runway_months", 0) >= 18:
                positive_count += 1
            
            # Count negative factors
            if endpoint_data and endpoint_data.get("manipulations_found", 0) > 0:
                negative_count += 1
            
            if side_effect_data:
                if "risk_assessment" in side_effect_data and side_effect_data["risk_assessment"].get("level") in ["High"]:
                    negative_count += 1
            
            if financial_data and financial_data.get("runway_months", 0) < 18:
                negative_count += 1
            
            reasons.append(f"Mixed signals: {positive_count} positive factors vs {negative_count} negative factors")
        
        # If not enough specific reasons, add a generic one
        if len(reasons) < 2:
            if signal_type in ["strong_buy", "buy"]:
                reasons.append("Overall positive outlook based on combined factors")
            elif signal_type in ["strong_sell", "sell"]:
                reasons.append("Overall negative outlook based on combined factors")
            else:
                reasons.append("Balanced risk-reward profile")
        
        return "Signal based on: " + "; ".join(reasons) + "."
    
    def get_signals_for_watchlist(self, tickers: List[str], time_horizon: str = "medium_term") -> List[Dict]:
        """Generate signals for a list of tickers.
        
        Args:
            tickers: List of company stock tickers
            time_horizon: Time horizon for the signals
            
        Returns:
            List of signal dictionaries
        """
        signals = []
        
        for ticker in tickers:
            try:
                signal = self.generate_signal(ticker, time_horizon=time_horizon)
                signals.append(signal)
            except Exception as e:
                logger.error(f"Error generating signal for {ticker}: {str(e)}")
        
        return signals
    
    def get_drug_specific_signals(self, ticker_drug_pairs: List[Tuple[str, str]], time_horizon: str = "medium_term") -> List[Dict]:
        """Generate signals for specific ticker and drug pairs.
        
        Args:
            ticker_drug_pairs: List of (ticker, drug_name) tuples
            time_horizon: Time horizon for the signals
            
        Returns:
            List of signal dictionaries
        """
        signals = []
        
        for ticker, drug_name in ticker_drug_pairs:
            try:
                signal = self.generate_signal(ticker, drug_name, time_horizon)
                signals.append(signal)
            except Exception as e:
                logger.error(f"Error generating signal for {ticker} ({drug_name}): {str(e)}")
        
        return signals
    
    def summarize_signals(self, signals: List[Dict]) -> Dict:
        """Summarize a list of trading signals.
        
        Args:
            signals: List of signal dictionaries
            
        Returns:
            Summary dictionary
        """
        if not signals:
            return {"error": "No signals provided"}
        
        # Count signals by type
        signal_counts = {
            "strong_buy": 0,
            "buy": 0,
            "hold": 0,
            "sell": 0,
            "strong_sell": 0
        }
        
        # Track high confidence signals
        high_confidence = []
        
        # Track average scores
        total_score = 0
        
        for signal in signals:
            signal_type = signal.get("signal_type")
            if signal_type in signal_counts:
                signal_counts[signal_type] += 1
            
            # Check for high confidence
            if signal.get("confidence") in ["high", "very_high"]:
                high_confidence.append({
                    "ticker": signal.get("ticker"),
                    "drug_name": signal.get("drug_name"),
                    "signal_type": signal_type,
                    "score": signal.get("score")
                })
            
            # Add to total score
            total_score += signal.get("score", 0)
        
        # Calculate average score
        average_score = total_score / len(signals) if signals else 0
        
        # Determine overall market sentiment
        if average_score >= 70:
            overall_sentiment = "bullish"
        elif average_score >= 55:
            overall_sentiment = "slightly bullish"
        elif average_score >= 45:
            overall_sentiment = "neutral"
        elif average_score >= 30:
            overall_sentiment = "slightly bearish"
        else:
            overall_sentiment = "bearish"
        
        return {
            "signal_counts": signal_counts,
            "total_signals": len(signals),
            "average_score": average_score,
            "overall_sentiment": overall_sentiment,
            "high_confidence_signals": high_confidence,
            "timestamp": datetime.now().isoformat()
        }

# Example usage
if __name__ == "__main__":
    generator = TradingSignalGenerator()
    
    # Generate signal for a specific stock
    signal = generator.generate_signal("BIIB")
    print(json.dumps(signal, indent=2))
    
    # Generate signal for a specific drug
    drug_signal = generator.generate_signal("MRNA", "mRNA-1273")
    print(json.dumps(drug_signal, indent=2))
    
    # Generate signals for a watchlist
    watchlist_signals = generator.get_signals_for_watchlist(["BIIB", "MRNA", "REGN"])
    summary = generator.summarize_signals(watchlist_signals)
    print(json.dumps(summary, indent=2))
