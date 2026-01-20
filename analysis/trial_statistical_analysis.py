"""
Module for analyzing clinical trial statistics to identify potential issues.
Detects problems like p-hacking, underpowered studies, post-hoc analyses, and multiplicity issues.
"""

import logging
import json
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Union
import re
import requests
from bs4 import BeautifulSoup
import math
import scipy.stats as stats
import sys
import os
from xml.etree import ElementTree as ET

# Add parent directory to path to import from other modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from processing.endpoint_analysis import EndpointAnalyzer

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class TrialStatisticalAnalyzer:
    """Analyzes clinical trial statistics for potential issues and manipulation."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the trial statistical analyzer.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.endpoint_analyzer = EndpointAnalyzer(cache_dir)
        
        # Common statistical red flags
        self.statistical_flags = {
            # P-value issues
            "marginal_significance": {
                "description": "P-value is just below 0.05 threshold (0.04-0.05)",
                "severity": "medium"
            },
            "inconsistent_significance": {
                "description": "Inconsistent statistical significance across endpoints",
                "severity": "medium"
            },
            "rounded_p_values": {
                "description": "Many p-values reported as 'p<0.05' without actual values",
                "severity": "low"
            },
            
            # Sample size issues
            "underpowered_study": {
                "description": "Sample size too small for reliable statistical power",
                "severity": "high"
            },
            "overestimated_effect_size": {
                "description": "Effect size used for power calculations appears unrealistically large",
                "severity": "medium"
            },
            "high_dropout_rate": {
                "description": "High participant dropout rate (>20%)",
                "severity": "medium"
            },
            
            # Analysis issues
            "multiple_testing": {
                "description": "Multiple endpoints tested without proper correction",
                "severity": "high"
            },
            "post_hoc_subgroups": {
                "description": "Post-hoc subgroup analyses presented as primary findings",
                "severity": "high"
            },
            "inappropriate_baseline": {
                "description": "Inappropriate baseline comparison",
                "severity": "medium"
            },
            "data_dredging": {
                "description": "Numerous analyses performed but only favorable ones reported",
                "severity": "high"
            },
            "interim_analyses": {
                "description": "Multiple interim analyses without proper alpha spending",
                "severity": "medium"
            },
            
            # Reporting issues
            "selective_reporting": {
                "description": "Selective reporting of outcomes/timepoints",
                "severity": "high"
            },
            "missing_data_handling": {
                "description": "Questionable handling of missing data",
                "severity": "medium"
            },
            "inappropriate_imputation": {
                "description": "Inappropriate imputation methods for missing data",
                "severity": "medium"
            },
            "harking": {
                "description": "Hypothesizing After Results are Known (HARKing)",
                "severity": "high"
            }
        }
    
    def analyze_trial_statistics(self, nct_id: str) -> Dict:
        """Analyze a clinical trial for statistical issues.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            Dictionary with statistical analysis results
        """
        logger.info(f"Analyzing trial statistics for {nct_id}")
        
        try:
            # Get trial data
            trial_data = self._get_trial_data(nct_id)
            
            if not trial_data:
                return {"error": f"Could not retrieve data for trial {nct_id}"}
            
            # Check for endpoint changes (using EndpointAnalyzer)
            endpoint_analysis = self.endpoint_analyzer.analyze_trial_endpoints(nct_id)
            
            # Analyze sample size and power
            sample_size_analysis = self._analyze_sample_size(trial_data)
            
            # Analyze statistical methods
            statistical_methods_analysis = self._analyze_statistical_methods(trial_data)
            
            # Analyze reported results
            results_analysis = self._analyze_reported_results(trial_data)
            
            # Get publication data if available
            publications = self._get_related_publications(nct_id)
            publication_analysis = self._analyze_publications(publications)
            
            # Identify red flags
            red_flags = self._identify_red_flags(
                endpoint_analysis,
                sample_size_analysis,
                statistical_methods_analysis,
                results_analysis,
                publication_analysis
            )
            
            # Calculate overall risk score
            risk_score = self._calculate_risk_score(red_flags)
            
            # Compile results
            result = {
                "nct_id": nct_id,
                "trial_title": trial_data.get("brief_title", "Unknown"),
                "sponsor": trial_data.get("sponsor", "Unknown"),
                "phase": trial_data.get("phase", "Unknown"),
                "enrollment": trial_data.get("enrollment", 0),
                "sample_size_analysis": sample_size_analysis,
                "statistical_methods_analysis": statistical_methods_analysis,
                "results_analysis": results_analysis,
                "endpoint_analysis": {
                    "has_primary_endpoint_change": endpoint_analysis.get("has_primary_endpoint_change", False),
                    "manipulation_risk": endpoint_analysis.get("manipulation_risk", {})
                },
                "publication_analysis": publication_analysis,
                "red_flags": red_flags,
                "risk_score": risk_score,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed statistical analysis for trial {nct_id}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing trial {nct_id}: {str(e)}")
            return {"error": str(e)}
    
    def _get_trial_data(self, nct_id: str) -> Dict:
        """Fetch trial data from ClinicalTrials.gov.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            Dictionary with trial data
        """
        logger.info(f"Fetching trial data for {nct_id}")
        
        try:
            # Use API to get XML data
            url = f"https://clinicaltrials.gov/api/query/full_studies?expr={nct_id}&fmt=json"
            
            response = requests.get(url)
            
            if response.status_code != 200:
                logger.warning(f"API returned status {response.status_code} for {nct_id}")
                return {}
            
            data = response.json()
            
            # Extract study details
            studies = data.get("FullStudiesResponse", {}).get("FullStudies", [])
            
            if not studies:
                logger.warning(f"No study found for {nct_id}")
                return {}
            
            study = studies[0]
            study_data = study.get("Study", {})
            protocol = study_data.get("ProtocolSection", {})
            
            # Extract key information
            design_info = protocol.get("DesignModule", {})
            eligibility_info = protocol.get("EligibilityModule", {})
            description_info = protocol.get("DescriptionModule", {})
            status_info = protocol.get("StatusModule", {})
            
            # Extract statistical analysis information if available
            has_results = "ResultsSection" in study_data
            results_info = {}
            
            if has_results:
                results_section = study_data.get("ResultsSection", {})
                outcomes = results_section.get("OutcomeMeasuresModule", {}).get("OutcomeMeasureList", {}).get("OutcomeMeasure", [])
                participant_flow = results_section.get("ParticipantFlowModule", {})
                baseline_data = results_section.get("BaselineCharacteristicsModule", {})
                
                results_info = {
                    "has_results": True,
                    "outcomes": outcomes,
                    "participant_flow": participant_flow,
                    "baseline_data": baseline_data
                }
            
            # Compile trial data
            trial_data = {
                "nct_id": nct_id,
                "brief_title": description_info.get("BriefTitle", ""),
                "official_title": description_info.get("OfficialTitle", ""),
                "phase": protocol.get("PhaseList", {}).get("Phase", []),
                "study_type": design_info.get("StudyType", ""),
                "primary_purpose": design_info.get("PrimaryPurposeList", {}).get("PrimaryPurpose", ""),
                "sponsor": protocol.get("SponsorCollaboratorsModule", {}).get("LeadSponsor", {}).get("LeadSponsorName", ""),
                "enrollment": status_info.get("EnrollmentInfo", {}).get("EnrollmentCount", 0),
                "intervention_model": design_info.get("DesignInfo", {}).get("InterventionModel", ""),
                "allocation": design_info.get("DesignInfo", {}).get("Allocation", ""),
                "masking": design_info.get("DesignInfo", {}).get("Masking", ""),
                "primary_outcome_measures": design_info.get("OutcomeMeasuresModule", {}).get("PrimaryOutcomeList", {}).get("PrimaryOutcome", []),
                "secondary_outcome_measures": design_info.get("OutcomeMeasuresModule", {}).get("SecondaryOutcomeList", {}).get("SecondaryOutcome", []),
                "eligibility_criteria": eligibility_info.get("EligibilityCriteria", ""),
                "minimum_age": eligibility_info.get("MinimumAge", ""),
                "maximum_age": eligibility_info.get("MaximumAge", ""),
                "gender": eligibility_info.get("Gender", ""),
                "statistical_analysis_plan": design_info.get("StatsAnalysisInfo", {}),
                **results_info
            }
            
            return trial_data
            
        except Exception as e:
            logger.error(f"Error fetching trial data for {nct_id}: {str(e)}")
            return {}
    
    def _analyze_sample_size(self, trial_data: Dict) -> Dict:
        """Analyze sample size and statistical power.
        
        Args:
            trial_data: Dictionary with trial data
            
        Returns:
            Dictionary with sample size analysis
        """
        enrollment = trial_data.get("enrollment", 0)
        phase = trial_data.get("phase", "")
        primary_outcomes = trial_data.get("primary_outcome_measures", [])
        
        # Check if sample size seems appropriate based on phase
        is_underpowered = False
        power_concerns = []
        
        # Typical minimum sample sizes by phase
        min_size_by_phase = {
            "Phase 1": 20,
            "Phase 2": 80,
            "Phase 3": 200,
            "Phase 4": 200
        }
        
        # Standard minimum sample sizes for detecting effect sizes
        # For a power of 80% and alpha of 0.05
        standard_sizes = {
            "large_effect": 64,    # For detecting large effect sizes (d = 0.8)
            "medium_effect": 128,  # For detecting medium effect sizes (d = 0.5)
            "small_effect": 788    # For detecting small effect sizes (d = 0.2)
        }
        
        # Determine minimum expected sample size based on phase
        min_expected = 0
        for phase_type, min_size in min_size_by_phase.items():
            if phase_type.lower() in str(phase).lower():
                min_expected = min_size
                break
        
        # Check if underpowered
        if enrollment < min_expected and min_expected > 0:
            is_underpowered = True
            power_concerns.append(f"Enrollment ({enrollment}) is lower than typically expected for {phase} trials (min {min_expected})")
        
        # Check for evidence of power calculation in design
        power_calculation_mentioned = False
        statistical_plan = trial_data.get("statistical_analysis_plan", {})
        
        # Search for power calculation terms in statistical analysis plan
        if statistical_plan:
            plan_text = json.dumps(statistical_plan).lower()
            power_terms = ["power", "sample size calculation", "effect size", "detectable difference"]
            for term in power_terms:
                if term in plan_text:
                    power_calculation_mentioned = True
                    break
        
        # Check outcome measures for number of outcomes
        outcome_count = len(primary_outcomes)
        
        # Multiple primary outcomes increase risk of finding significance by chance
        multiple_primary_outcomes = outcome_count > 1
        
        # Evaluate sample size adequacy for multiple testing
        if multiple_primary_outcomes and enrollment < min_expected * outcome_count:
            power_concerns.append(f"Sample size may be inadequate for {outcome_count} primary outcomes")
        
        # Analyze dropout rates if results are available
        dropout_rate = None
        high_dropout = False
        
        if trial_data.get("has_results", False):
            participant_flow = trial_data.get("participant_flow", {})
            
            # Extract completion data if available
            if participant_flow:
                try:
                    # This structure might vary depending on the exact format of the API response
                    # Simplified for demonstration
                    periods = participant_flow.get("FlowPeriodList", {}).get("FlowPeriod", [])
                    
                    if periods:
                        # Check the last period for completion
                        last_period = periods[-1]
                        milestone_data = last_period.get("FlowMilestoneList", {}).get("FlowMilestone", [])
                        
                        total_started = 0
                        total_completed = 0
                        
                        for milestone in milestone_data:
                            if "STARTED" in milestone.get("MilestoneType", "").upper():
                                total_started = int(milestone.get("ParticipantCountList", {}).get("ParticipantCount", 0))
                            elif "COMPLETED" in milestone.get("MilestoneType", "").upper():
                                total_completed = int(milestone.get("ParticipantCountList", {}).get("ParticipantCount", 0))
                        
                        if total_started > 0:
                            dropout_rate = (total_started - total_completed) / total_started
                            high_dropout = dropout_rate > 0.2  # 20% dropout is generally concerning
                            
                            if high_dropout:
                                power_concerns.append(f"High dropout rate ({dropout_rate:.1%}) may reduce statistical power")
                except Exception as e:
                    logger.warning(f"Error analyzing dropout rate: {str(e)}")
        
        return {
            "enrollment": enrollment,
            "is_underpowered": is_underpowered,
            "power_calculation_mentioned": power_calculation_mentioned,
            "multiple_primary_outcomes": multiple_primary_outcomes,
            "primary_outcome_count": outcome_count,
            "dropout_rate": dropout_rate,
            "high_dropout": high_dropout,
            "power_concerns": power_concerns
        }
    
    def _analyze_statistical_methods(self, trial_data: Dict) -> Dict:
        """Analyze the statistical methods used in the trial.
        
        Args:
            trial_data: Dictionary with trial data
            
        Returns:
            Dictionary with statistical methods analysis
        """
        # Extract statistical analysis plan
        stats_plan = trial_data.get("statistical_analysis_plan", {})
        stats_plan_text = json.dumps(stats_plan).lower()
        
        # Check for multiple testing
        multiple_testing_terms = ["multiple testing", "multiple comparisons", "bonferroni", 
                                 "benjamini", "false discovery", "family-wise error",
                                 "hochberg", "holm", "sidak"]
        
        multiple_testing_adjusted = False
        for term in multiple_testing_terms:
            if term in stats_plan_text:
                multiple_testing_adjusted = True
                break
        
        # Check for interim analyses
        interim_analysis_terms = ["interim analysis", "interim analyses", "stopping rule", 
                                 "alpha spending", "o'brien-fleming", "lan-demets", 
                                 "group sequential", "haybittle-peto"]
        
        interim_analyses_mentioned = False
        for term in interim_analysis_terms:
            if term in stats_plan_text:
                interim_analyses_mentioned = True
                break
        
        # Check for subgroup analyses
        subgroup_analysis_terms = ["subgroup analysis", "subgroup analyses", "stratified analysis", 
                                  "subset analysis", "interaction test"]
        
        subgroup_analyses_mentioned = False
        for term in subgroup_analysis_terms:
            if term in stats_plan_text:
                subgroup_analyses_mentioned = True
                break
        
        # Check for missing data handling
        missing_data_terms = ["missing data", "imputation", "last observation", "locf", 
                             "multiple imputation", "missing at random", "missing not at random",
                             "complete case", "available case"]
        
        missing_data_handling_mentioned = False
        for term in missing_data_terms:
            if term in stats_plan_text:
                missing_data_handling_mentioned = True
                break
        
        # Check for intention-to-treat
        itt_terms = ["intention to treat", "intent to treat", "itt", "modified itt", "mitt"]
        
        itt_mentioned = False
        for term in itt_terms:
            if term in stats_plan_text:
                itt_mentioned = True
                break
        
        # Identify flags in statistical methods
        flags = []
        
        # Check if multiple testing adjustment is needed but not mentioned
        if trial_data.get("multiple_primary_outcomes", False) and not multiple_testing_adjusted:
            flags.append({
                "flag": "multiple_testing",
                "description": "Multiple primary outcomes without adjustment for multiple testing",
                "severity": "high"
            })
        
        # Check for interim analyses without proper planning
        if interim_analyses_mentioned and not any(term in stats_plan_text for term in ["alpha spending", "o'brien-fleming", "lan-demets"]):
            flags.append({
                "flag": "interim_analyses",
                "description": "Interim analyses mentioned without proper alpha spending function",
                "severity": "medium"
            })
        
        # Check for subgroup analyses without proper planning
        if subgroup_analyses_mentioned and not "interaction test" in stats_plan_text:
            flags.append({
                "flag": "post_hoc_subgroups",
                "description": "Subgroup analyses planned without proper interaction testing",
                "severity": "medium"
            })
        
        # Check for missing data handling
        if not missing_data_handling_mentioned:
            flags.append({
                "flag": "missing_data_handling",
                "description": "No explicit plan for handling missing data",
                "severity": "low"
            })
        
        return {
            "multiple_testing_adjusted": multiple_testing_adjusted,
            "interim_analyses_mentioned": interim_analyses_mentioned,
            "subgroup_analyses_mentioned": subgroup_analyses_mentioned,
            "missing_data_handling_mentioned": missing_data_handling_mentioned,
            "intention_to_treat_mentioned": itt_mentioned,
            "flags": flags
        }
    
    def _analyze_reported_results(self, trial_data: Dict) -> Dict:
        """Analyze the reported results for statistical issues.
        
        Args:
            trial_data: Dictionary with trial data
            
        Returns:
            Dictionary with results analysis
        """
        # Check if trial has results
        has_results = trial_data.get("has_results", False)
        
        if not has_results:
            return {"has_results": False}
        
        # Extract outcome data
        outcomes = trial_data.get("outcomes", [])
        
        # Initialize counters and lists
        p_values = []
        marginal_p_values = 0  # p-values between 0.04 and 0.05
        significant_outcomes = 0
        non_significant_outcomes = 0
        rounded_p_values = 0  # p-values reported as p<0.05 without exact value
        flags = []
        
        # Analyze each outcome
        for outcome in outcomes:
            # Check if it's a primary outcome
            is_primary = outcome.get("OutcomeMeasureType", "") == "Primary"
            
            # Extract statistical analyses
            analyses = outcome.get("OutcomeAnalysisList", {}).get("OutcomeAnalysis", [])
            
            for analysis in analyses:
                p_value_str = analysis.get("PValue", "")
                
                # Skip if no p-value reported
                if not p_value_str:
                    continue
                
                # Check for rounded p-values
                if p_value_str.startswith("<") or p_value_str.startswith(">"):
                    rounded_p_values += 1
                    continue
                
                # Try to extract numerical p-value
                try:
                    p_value = float(p_value_str)
                    p_values.append(p_value)
                    
                    # Check if significant
                    if p_value < 0.05:
                        significant_outcomes += 1
                        
                        # Check if marginally significant
                        if 0.04 <= p_value < 0.05:
                            marginal_p_values += 1
                    else:
                        non_significant_outcomes += 1
                        
                except ValueError:
                    # Unable to parse p-value
                    pass
        
        # Add flags based on p-value distribution
        if marginal_p_values > 0:
            flags.append({
                "flag": "marginal_significance",
                "description": f"Found {marginal_p_values} p-values that are marginally significant (0.04-0.05)",
                "severity": "medium"
            })
        
        if rounded_p_values > 0:
            flags.append({
                "flag": "rounded_p_values",
                "description": f"Found {rounded_p_values} p-values reported as inequalities (e.g., p<0.05) without exact values",
                "severity": "low"
            })
        
        # Check for potential selective reporting
        primary_outcomes_count = sum(1 for o in outcomes if o.get("OutcomeMeasureType", "") == "Primary")
        reported_primary_outcomes = sum(1 for o in outcomes if o.get("OutcomeMeasureType", "") == "Primary" and o.get("OutcomeAnalysisList", {}))
        
        if primary_outcomes_count > reported_primary_outcomes:
            flags.append({
                "flag": "selective_reporting",
                "description": f"Not all primary outcomes have reported analyses ({reported_primary_outcomes} of {primary_outcomes_count})",
                "severity": "high"
            })
        
        # Check expected vs. actual number of primary outcomes
        design_primary_outcomes = trial_data.get("primary_outcome_measures", [])
        expected_primary_count = len(design_primary_outcomes)
        
        if primary_outcomes_count != expected_primary_count and expected_primary_count > 0:
            flags.append({
                "flag": "selective_reporting",
                "description": f"Number of reported primary outcomes ({primary_outcomes_count}) differs from protocol ({expected_primary_count})",
                "severity": "high"
            })
        
        return {
            "has_results": True,
            "p_values": p_values,
            "marginal_p_values_count": marginal_p_values,
            "significant_outcomes_count": significant_outcomes,
            "non_significant_outcomes_count": non_significant_outcomes,
            "rounded_p_values_count": rounded_p_values,
            "primary_outcomes_reported": reported_primary_outcomes,
            "expected_primary_outcomes": expected_primary_count,
            "flags": flags
        }
    
    def _get_related_publications(self, nct_id: str) -> List[Dict]:
        """Get publications related to this trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            List of publication dictionaries
        """
        # In a real implementation, this would use PubMed API or similar
        # For this example, we'll just return a placeholder
        
        # Simulate finding 0-2 publications
        np.random.seed(hash(nct_id) % 10000)
        num_publications = np.random.randint(0, 3)
        
        publications = []
        for i in range(num_publications):
            publications.append({
                "title": f"Publication {i+1} for {nct_id}",
                "journal": f"Journal of Medical Research",
                "date": f"2023-{np.random.randint(1, 13):02d}",
                "authors": f"Author A, Author B, et al.",
                "doi": f"10.1000/example.{hash(nct_id) % 1000}.{i+1}"
            })
        
        return publications
    
    def _analyze_publications(self, publications: List[Dict]) -> Dict:
        """Analyze publications for statistical issues.
        
        Args:
            publications: List of publication dictionaries
            
        Returns:
            Dictionary with publication analysis
        """
        # In a real implementation, this would analyze the full text of publications
        # For this example, we'll just return a placeholder
        
        return {
            "publication_count": len(publications),
            "has_publications": len(publications) > 0,
            "publications": publications,
            "flags": []  # Would contain flags from publication analysis
        }
    
    def _identify_red_flags(self, endpoint_analysis: Dict, sample_size_analysis: Dict,
                           statistical_methods_analysis: Dict, results_analysis: Dict,
                           publication_analysis: Dict) -> List[Dict]:
        """Combine all analyses to identify red flags.
        
        Args:
            endpoint_analysis: Endpoint analysis results
            sample_size_analysis: Sample size analysis results
            statistical_methods_analysis: Statistical methods analysis results
            results_analysis: Results analysis results
            publication_analysis: Publication analysis results
            
        Returns:
            List of red flags
        """
        red_flags = []
        
        # Add flags from endpoint analysis
        if endpoint_analysis.get("has_primary_endpoint_change", False):
            red_flags.append({
                "flag": "primary_endpoint_change",
                "description": "Primary endpoint was changed during the trial",
                "severity": "high",
                "source": "endpoint_analysis"
            })
        
        # Add flags from sample size analysis
        if sample_size_analysis.get("is_underpowered", False):
            red_flags.append({
                "flag": "underpowered_study",
                "description": "Study appears to be underpowered",
                "severity": "high",
                "source": "sample_size_analysis"
            })
        
        if sample_size_analysis.get("high_dropout", False):
            red_flags.append({
                "flag": "high_dropout_rate",
                "description": f"High dropout rate ({sample_size_analysis.get('dropout_rate', 0):.1%})",
                "severity": "medium",
                "source": "sample_size_analysis"
            })
        
        # Add flags from statistical methods analysis
        for flag in statistical_methods_analysis.get("flags", []):
            red_flags.append({
                **flag,
                "source": "statistical_methods_analysis"
            })
        
        # Add flags from results analysis
        for flag in results_analysis.get("flags", []):
            red_flags.append({
                **flag,
                "source": "results_analysis"
            })
        
        # Add flags from publication analysis
        for flag in publication_analysis.get("flags", []):
            red_flags.append({
                **flag,
                "source": "publication_analysis"
            })
        
        return red_flags
    
    def _calculate_risk_score(self, red_flags: List[Dict]) -> Dict:
        """Calculate overall risk score based on red flags.
        
        Args:
            red_flags: List of red flags
            
        Returns:
            Dictionary with risk score
        """
        # Count flags by severity
        high_severity = sum(1 for flag in red_flags if flag.get("severity") == "high")
        medium_severity = sum(1 for flag in red_flags if flag.get("severity") == "medium")
        low_severity = sum(1 for flag in red_flags if flag.get("severity") == "low")
        
        # Calculate weighted score
        weighted_score = (high_severity * 10) + (medium_severity * 5) + (low_severity * 1)
        
        # Determine risk level
        if high_severity >= 2 or weighted_score >= 15:
            risk_level = "high"
        elif high_severity >= 1 or medium_severity >= 2 or weighted_score >= 5:
            risk_level = "medium"
        else:
            risk_level = "low"
        
        # Key concerns (high and medium severity flags)
        key_concerns = [flag.get("description") for flag in red_flags 
                       if flag.get("severity") in ["high", "medium"]]
        
        return {
            "score": weighted_score,
            "level": risk_level,
            "high_severity_count": high_severity,
            "medium_severity_count": medium_severity,
            "low_severity_count": low_severity,
            "total_flags": len(red_flags),
            "key_concerns": key_concerns
        }
    
    def analyze_multiple_trials(self, nct_ids: List[str]) -> pd.DataFrame:
        """Analyze multiple trials and return results as a DataFrame.
        
        Args:
            nct_ids: List of ClinicalTrials.gov identifiers
            
        Returns:
            DataFrame with analysis results
        """
        results = []
        
        for nct_id in nct_ids:
            analysis = self.analyze_trial_statistics(nct_id)
            
            if "error" not in analysis:
                results.append({
                    "nct_id": analysis["nct_id"],
                    "title": analysis.get("trial_title", "Unknown"),
                    "sponsor": analysis.get("sponsor", "Unknown"),
                    "phase": analysis.get("phase", "Unknown"),
                    "enrollment": analysis.get("enrollment", 0),
                    "endpoint_change": analysis.get("endpoint_analysis", {}).get("has_primary_endpoint_change", False),
                    "risk_score": analysis.get("risk_score", {}).get("score", 0),
                    "risk_level": analysis.get("risk_score", {}).get("level", "unknown"),
                    "high_severity_flags": analysis.get("risk_score", {}).get("high_severity_count", 0),
                    "total_flags": analysis.get("risk_score", {}).get("total_flags", 0)
                })
        
        return pd.DataFrame(results)
    
    def calculate_p_hacking_probability(self, p_values: List[float]) -> float:
        """Calculate the probability of p-hacking based on p-value distribution.
        
        Args:
            p_values: List of p-values
            
        Returns:
            Probability of p-hacking (0-1)
        """
        if not p_values or len(p_values) < 5:
            return 0.0
        
        # Count p-values in ranges
        just_significant = sum(1 for p in p_values if 0.03 < p < 0.05) / len(p_values)
        very_significant = sum(1 for p in p_values if p < 0.01) / len(p_values)
        
        # In non-p-hacked studies, p-values should be somewhat uniformly distributed
        # or more concentrated at very low values
        
        # High proportion just below threshold is suspicious
        if just_significant > 0.5:
            return 0.9  # Very high probability
        elif just_significant > 0.3:
            return 0.7  # High probability
        elif just_significant > 0.2:
            return 0.5  # Medium probability
        
        # Lack of very significant results with many just-significant ones is suspicious
        if just_significant > 0.2 and very_significant < 0.1:
            return 0.6  # Medium-high probability
        
        return 0.2  # Low probability by default
    
    def estimate_true_power(self, enrollment: int, effect_size: float = None, reported_power: float = None) -> float:
        """Estimate the true statistical power of a study.
        
        Args:
            enrollment: Number of participants
            effect_size: Reported or assumed effect size
            reported_power: Reported statistical power
            
        Returns:
            Estimated true power (0-1)
        """
        # If no effect size provided but reported power is available, work backwards
        if effect_size is None and reported_power is not None:
            # Assuming a t-test, alpha=0.05, two groups of equal size
            n_per_group = enrollment / 2
            
            # Estimate effect size for reported power
            # Using approximation from Cohen's d calculation
            df = 2 * n_per_group - 2
            t_critical = stats.t.ppf(0.975, df)  # Two-tailed test
            
            # Solve for effect size
            effect_size = (2 * t_critical) / math.sqrt(n_per_group)
            
            # Adjust effect size to match reported power (approximate)
            adjustment = math.sqrt(reported_power / 0.8)  # Assuming 0.8 is standard power
            effect_size = effect_size / adjustment
        
        # If still no effect size, use a conservative estimate
        if effect_size is None:
            # Conservative effect sizes by field
            # Clinical trials often have smaller effect sizes than expected
            effect_size = 0.3  # Small-to-medium effect
        
        # Calculate power
        n_per_group = enrollment / 2
        df = 2 * n_per_group - 2
        
        # Calculate non-centrality parameter
        ncp = effect_size * math.sqrt(n_per_group / 2)
        
        # Critical t-value for alpha=0.05
        t_critical = stats.t.ppf(0.975, df)
        
        # Calculate power
        power = 1 - stats.nct.cdf(t_critical, df, ncp)
        
        return min(max(power, 0), 1)  # Ensure between 0 and 1
    
    def check_p_value_misreporting(self, reported_p: str, test_statistic: float, test_type: str, df: int = None, sample_size: int = None) -> Dict:
        """Check if a p-value appears to be misreported.
        
        Args:
            reported_p: Reported p-value as string
            test_statistic: Test statistic (t, z, F, etc.)
            test_type: Type of test (t-test, chi-square, etc.)
            df: Degrees of freedom (for t, F, chi-square)
            sample_size: Sample size (for some calculations)
            
        Returns:
            Dictionary with verification results
        """
        # Parse reported p-value
        try:
            if reported_p.startswith("<"):
                reported_p_value = float(reported_p[1:])
                is_inequality = True
            elif reported_p.startswith(">"):
                reported_p_value = float(reported_p[1:])
                is_inequality = True
            else:
                reported_p_value = float(reported_p)
                is_inequality = False
        except ValueError:
            return {
                "can_verify": False,
                "reason": "Could not parse reported p-value"
            }
        
        # Calculate p-value based on test statistic and type
        calculated_p = None
        
        if test_type.lower() == "t-test":
            if df is None:
                return {
                    "can_verify": False,
                    "reason": "Degrees of freedom required for t-test verification"
                }
            
            # Two-tailed p-value
            calculated_p = 2 * (1 - stats.t.cdf(abs(test_statistic), df))
            
        elif test_type.lower() == "z-test":
            # Two-tailed p-value
            calculated_p = 2 * (1 - stats.norm.cdf(abs(test_statistic)))
            
        elif test_type.lower() == "chi-square":
            if df is None:
                return {
                    "can_verify": False,
                    "reason": "Degrees of freedom required for chi-square verification"
                }
            
            calculated_p = 1 - stats.chi2.cdf(test_statistic, df)
            
        elif test_type.lower() == "f-test":
            if not isinstance(df, tuple) or len(df) != 2:
                return {
                    "can_verify": False,
                    "reason": "Two degrees of freedom (numerator, denominator) required for F-test"
                }
            
            dfn, dfd = df
            calculated_p = 1 - stats.f.cdf(test_statistic, dfn, dfd)
            
        else:
            return {
                "can_verify": False,
                "reason": f"Unsupported test type: {test_type}"
            }
        
        # Check for discrepancy
        if is_inequality:
            # For inequality reporting, check if the inequality is consistent
            if reported_p.startswith("<"):
                is_consistent = calculated_p < reported_p_value
            else:  # >
                is_consistent = calculated_p > reported_p_value
            
            discrepancy = None  # Can't calculate exact discrepancy for inequalities
        else:
            # For exact reporting, check the magnitude of discrepancy
            discrepancy = abs(calculated_p - reported_p_value)
            is_consistent = discrepancy < 0.01  # Allow for rounding differences
        
        result = {
            "can_verify": True,
            "reported_p": reported_p_value,
            "calculated_p": calculated_p,
            "is_consistent": is_consistent
        }
        
        if discrepancy is not None:
            result["discrepancy"] = discrepancy
        
        if not is_consistent:
            result["warning"] = "Reported p-value appears inconsistent with test statistic"
        
        return result
    
    def analyze_subgroup_reporting(self, trial_data: Dict) -> Dict:
        """Analyze reporting of subgroup analyses.
        
        Args:
            trial_data: Dictionary with trial data
            
        Returns:
            Dictionary with subgroup analysis assessment
        """
        has_results = trial_data.get("has_results", False)
        
        if not has_results:
            return {"has_subgroup_analyses": False}
        
        outcomes = trial_data.get("outcomes", [])
        subgroup_analyses = []
        flags = []
        
        for outcome in outcomes:
            analyses = outcome.get("OutcomeAnalysisList", {}).get("OutcomeAnalysis", [])
            
            for analysis in analyses:
                # Check if this is a subgroup analysis
                analysis_description = analysis.get("AnalysisDescription", "").lower()
                non_inferiority_type = analysis.get("NonInferiorityType", "").lower()
                
                is_subgroup = any(term in analysis_description for term in ["subgroup", "subset", "stratified"])
                                
                if is_subgroup:
                    p_value = analysis.get("PValue", "")
                    ci_lower = analysis.get("CILowerLimit", "")
                    ci_upper = analysis.get("CIUpperLimit", "")
                    
                    subgroup_analyses.append({
                        "outcome": outcome.get("OutcomeMeasureTitle", ""),
                        "description": analysis_description,
                        "p_value": p_value,
                        "ci_lower": ci_lower,
                        "ci_upper": ci_upper
                    })
        
        # Check if interaction tests were reported
        interaction_tests_reported = any("interaction" in analysis.get("AnalysisDescription", "").lower() 
                                        for outcome in outcomes 
                                        for analysis in outcome.get("OutcomeAnalysisList", {}).get("OutcomeAnalysis", []))
        
        # Check for potential issues
        if len(subgroup_analyses) > 0 and not interaction_tests_reported:
            flags.append({
                "flag": "post_hoc_subgroups",
                "description": "Subgroup analyses reported without proper interaction tests",
                "severity": "high"
            })
        
        # Check if multiplicity adjustment was mentioned
        statistical_plan = trial_data.get("statistical_analysis_plan", {})
        plan_text = json.dumps(statistical_plan).lower()
        
        multiplicity_adjusted = any(term in plan_text for term in ["multiple comparisons", "multiplicity", "bonferroni"])
        
        if len(subgroup_analyses) > 3 and not multiplicity_adjusted:
            flags.append({
                "flag": "multiple_testing",
                "description": f"Multiple subgroup analyses ({len(subgroup_analyses)}) without multiplicity adjustment",
                "severity": "high"
            })
        
        return {
            "has_subgroup_analyses": len(subgroup_analyses) > 0,
            "subgroup_analyses_count": len(subgroup_analyses),
            "interaction_tests_reported": interaction_tests_reported,
            "multiplicity_adjusted": multiplicity_adjusted,
            "subgroup_analyses": subgroup_analyses,
            "flags": flags
        }
    
    def analyze_missing_data_handling(self, trial_data: Dict) -> Dict:
        """Analyze handling of missing data.
        
        Args:
            trial_data: Dictionary with trial data
            
        Returns:
            Dictionary with missing data handling assessment
        """
        has_results = trial_data.get("has_results", False)
        
        if not has_results:
            return {"missing_data_analyzed": False}
        
        # Extract statistical analysis plan
        stats_plan = trial_data.get("statistical_analysis_plan", {})
        plan_text = json.dumps(stats_plan).lower()
        
        # Check for missing data handling methods
        missing_data_terms = {
            "complete_case": ["complete case", "listwise deletion"],
            "available_case": ["available case", "pairwise deletion"],
            "last_observation": ["last observation", "locf", "carried forward"],
            "multiple_imputation": ["multiple imputation", "mi "],
            "mean_imputation": ["mean imputation", "average imputation"],
            "regression_imputation": ["regression imputation", "predicted value"],
            "maximum_likelihood": ["maximum likelihood", "ml estimation", "full information"]
        }
        
        missing_data_methods = {}
        for method, terms in missing_data_terms.items():
            missing_data_methods[method] = any(term in plan_text for term in terms)
        
        # Determine if any method was mentioned
        any_method_mentioned = any(missing_data_methods.values())
        
        # Check for problematic methods
        problematic_methods = ["complete_case", "available_case", "last_observation", "mean_imputation"]
        uses_problematic_method = any(missing_data_methods[method] for method in problematic_methods)
        
        # Check for best practices
        uses_best_practice = missing_data_methods["multiple_imputation"] or missing_data_methods["maximum_likelihood"]
        
        # Extract participant flow for dropout analysis
        participant_flow = trial_data.get("participant_flow", {})
        high_dropout = False
        dropout_rate = None
        
        if participant_flow:
            # Extract dropout information (simplified)
            # In a real implementation, would parse the full participant flow structure
            try:
                # Simplified version
                periods = participant_flow.get("FlowPeriodList", {}).get("FlowPeriod", [])
                
                if periods:
                    last_period = periods[-1]
                    milestone_data = last_period.get("FlowMilestoneList", {}).get("FlowMilestone", [])
                    
                    total_started = 0
                    total_completed = 0
                    
                    for milestone in milestone_data:
                        if "STARTED" in milestone.get("MilestoneType", "").upper():
                            total_started = int(milestone.get("ParticipantCountList", {}).get("ParticipantCount", 0))
                        elif "COMPLETED" in milestone.get("MilestoneType", "").upper():
                            total_completed = int(milestone.get("ParticipantCountList", {}).get("ParticipantCount", 0))
                    
                    if total_started > 0:
                        dropout_rate = (total_started - total_completed) / total_started
                        high_dropout = dropout_rate > 0.2  # 20% dropout is generally concerning
            except Exception as e:
                logger.warning(f"Error analyzing participant flow: {str(e)}")
        
        # Generate flags
        flags = []
        
        if high_dropout and not any_method_mentioned:
            flags.append({
                "flag": "missing_data_handling",
                "description": f"High dropout rate ({dropout_rate:.1%}) with no explicit missing data handling method",
                "severity": "high"
            })
        elif high_dropout and uses_problematic_method:
            flags.append({
                "flag": "inappropriate_imputation",
                "description": f"High dropout rate ({dropout_rate:.1%}) with potentially biased missing data method",
                "severity": "medium"
            })
        elif not any_method_mentioned:
            flags.append({
                "flag": "missing_data_handling",
                "description": "No explicit missing data handling method mentioned",
                "severity": "low"
            })
        
        return {
            "missing_data_analyzed": any_method_mentioned,
            "high_dropout": high_dropout,
            "dropout_rate": dropout_rate,
            "methods_used": {k: v for k, v in missing_data_methods.items() if v},
            "uses_problematic_method": uses_problematic_method,
            "uses_best_practice": uses_best_practice,
            "flags": flags
        }

# Example usage
if __name__ == "__main__":
    analyzer = TrialStatisticalAnalyzer()
    
    # Example NCT ID for analysis
    nct_id = "NCT03759015"  # Example trial ID
    
    # Analyze trial statistics
    analysis = analyzer.analyze_trial_statistics(nct_id)
    print(json.dumps(analysis["risk_score"], indent=2))
    
    # Print red flags
    for flag in analysis.get("red_flags", []):
        print(f"- {flag['description']} (Severity: {flag['severity']})")
    
    # Analyze multiple trials
    nct_ids = ["NCT03759015", "NCT03345901", "NCT04470427"]
    multi_analysis = analyzer.analyze_multiple_trials(nct_ids)
    print(multi_analysis[["nct_id", "risk_level", "high_severity_flags", "total_flags"]])