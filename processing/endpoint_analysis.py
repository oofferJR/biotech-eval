"""
Module for analyzing clinical trial endpoints to detect changes and statistical manipulation.
Identifies potential p-hacking, endpoint switching, and other statistical issues in trials.
"""

import requests
import pandas as pd
import numpy as np
import re
from bs4 import BeautifulSoup
import logging
from typing import Dict, List, Optional, Tuple, Union
from difflib import SequenceMatcher
import json
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class EndpointAnalyzer:
    """Analyzes clinical trial endpoints for potential manipulation or statistical issues."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the endpoint analyzer.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        }
        
        # Define common signs of endpoint manipulation
        self.manipulation_signs = [
            "changed primary endpoint",
            "modified primary endpoint",
            "amended protocol",
            "revised primary outcome",
            "updated statistical analysis",
            "post-hoc analysis",
            "exploratory analysis",
            "subgroup analysis"
        ]
        
    def analyze_trial_endpoints(self, nct_id: str) -> Dict:
        """Analyze endpoints for a clinical trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier (NCT number)
            
        Returns:
            Dictionary with endpoint analysis results
        """
        logger.info(f"Analyzing endpoints for trial {nct_id}")
        
        try:
            # Get trial history
            history = self._get_trial_history(nct_id)
            
            if not history:
                return {"error": f"Could not retrieve history for trial {nct_id}"}
            
            # Get current endpoints
            current_endpoints = self._get_current_endpoints(nct_id)
            
            # Get original endpoints
            original_endpoints = self._get_original_endpoints(history)
            
            # Compare endpoints
            comparison = self._compare_endpoints(original_endpoints, current_endpoints)
            
            # Check for statistical issues
            statistical_issues = self._check_statistical_issues(nct_id)
            
            # Assess risk of manipulation
            risk_assessment = self._assess_manipulation_risk(comparison, statistical_issues)
            
            result = {
                "nct_id": nct_id,
                "original_endpoints": original_endpoints,
                "current_endpoints": current_endpoints,
                "endpoint_changes": comparison["changes"],
                "has_primary_endpoint_change": comparison["has_primary_endpoint_change"],
                "statistical_issues": statistical_issues,
                "manipulation_risk": risk_assessment,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed endpoint analysis for trial {nct_id}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing trial {nct_id}: {str(e)}")
            return {"error": str(e)}
    
    def _get_trial_history(self, nct_id: str) -> List[Dict]:
        """Get the history of a clinical trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            List of dictionaries with historical versions
        """
        # In real implementation, would use ClinicalTrials.gov archive API
        # For now, simulate with a simplified approach
        
        # Base URL for trial
        url = f"https://clinicaltrials.gov/ct2/history/{nct_id}"
        
        try:
            response = requests.get(url, headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"History page returned status {response.status_code} for {nct_id}")
                return []
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract history table
            history_table = soup.find('table', class_='ct-data_table')
            if not history_table:
                logger.warning(f"No history table found for {nct_id}")
                return []
            
            history = []
            rows = history_table.find_all('tr')
            
            # Skip header row
            for row in rows[1:]:
                cells = row.find_all('td')
                
                if len(cells) >= 3:
                    version_url = cells[0].find('a')['href'] if cells[0].find('a') else None
                    version_date = cells[1].text.strip()
                    version_changes = cells[2].text.strip()
                    
                    if version_url and version_date:
                        history.append({
                            "version_url": f"https://clinicaltrials.gov{version_url}",
                            "version_date": version_date,
                            "version_changes": version_changes
                        })
            
            # Sort by date (oldest first)
            history.sort(key=lambda x: x["version_date"])
            
            return history
            
        except Exception as e:
            logger.error(f"Error fetching trial history for {nct_id}: {str(e)}")
            return []
    
    def _get_current_endpoints(self, nct_id: str) -> Dict:
        """Get current endpoints for a clinical trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            Dictionary with primary and secondary endpoints
        """
        url = f"https://clinicaltrials.gov/ct2/show/{nct_id}"
        
        try:
            response = requests.get(url, headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"Trial page returned status {response.status_code} for {nct_id}")
                return {"primary": [], "secondary": []}
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract primary and secondary outcome measures
            primary_endpoints = []
            secondary_endpoints = []
            
            # Find outcome measure sections
            outcome_sections = soup.find_all('div', class_='tr-indent2')
            
            for section in outcome_sections:
                header = section.find_previous('div', class_='tr-indent1')
                if not header:
                    continue
                
                header_text = header.text.strip().lower()
                outcome_text = section.text.strip()
                
                if "primary" in header_text:
                    primary_endpoints.append(outcome_text)
                elif "secondary" in header_text:
                    secondary_endpoints.append(outcome_text)
            
            return {
                "primary": primary_endpoints,
                "secondary": secondary_endpoints
            }
            
        except Exception as e:
            logger.error(f"Error fetching current endpoints for {nct_id}: {str(e)}")
            return {"primary": [], "secondary": []}
    
    def _get_original_endpoints(self, history: List[Dict]) -> Dict:
        """Get original endpoints from trial history.
        
        Args:
            history: List of trial history dictionaries
            
        Returns:
            Dictionary with original primary and secondary endpoints
        """
        if not history:
            return {"primary": [], "secondary": []}
        
        # Get the first (oldest) version
        oldest_version = history[0]
        
        try:
            response = requests.get(oldest_version["version_url"], headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"Original version page returned status {response.status_code}")
                return {"primary": [], "secondary": []}
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract primary and secondary outcome measures
            primary_endpoints = []
            secondary_endpoints = []
            
            # Find outcome measure sections (archive format might differ)
            outcome_sections = soup.find_all('div', class_='tr-indent2')
            
            for section in outcome_sections:
                header = section.find_previous('div', class_='tr-indent1')
                if not header:
                    continue
                
                header_text = header.text.strip().lower()
                outcome_text = section.text.strip()
                
                if "primary" in header_text:
                    primary_endpoints.append(outcome_text)
                elif "secondary" in header_text:
                    secondary_endpoints.append(outcome_text)
            
            return {
                "primary": primary_endpoints,
                "secondary": secondary_endpoints
            }
            
        except Exception as e:
            logger.error(f"Error fetching original endpoints: {str(e)}")
            return {"primary": [], "secondary": []}
    
    def _compare_endpoints(self, original: Dict, current: Dict) -> Dict:
        """Compare original and current endpoints to detect changes.
        
        Args:
            original: Dictionary with original endpoints
            current: Dictionary with current endpoints
            
        Returns:
            Dictionary with comparison results
        """
        changes = []
        has_primary_endpoint_change = False
        
        # Compare primary endpoints
        for i, orig_endpoint in enumerate(original["primary"]):
            if i < len(current["primary"]):
                curr_endpoint = current["primary"][i]
                
                # Calculate similarity
                similarity = SequenceMatcher(None, orig_endpoint, curr_endpoint).ratio()
                
                if similarity < 0.8:  # If endpoints are significantly different
                    changes.append({
                        "type": "primary_endpoint_changed",
                        "original": orig_endpoint,
                        "current": curr_endpoint,
                        "similarity": similarity
                    })
                    has_primary_endpoint_change = True
            else:
                # Original endpoint was removed
                changes.append({
                    "type": "primary_endpoint_removed",
                    "original": orig_endpoint,
                    "current": None,
                    "similarity": 0.0
                })
                has_primary_endpoint_change = True
        
        # Check for added primary endpoints
        if len(current["primary"]) > len(original["primary"]):
            for i in range(len(original["primary"]), len(current["primary"])):
                changes.append({
                    "type": "primary_endpoint_added",
                    "original": None,
                    "current": current["primary"][i],
                    "similarity": 0.0
                })
                has_primary_endpoint_change = True
        
        # Compare secondary endpoints (similar logic)
        for i, orig_endpoint in enumerate(original["secondary"]):
            if i < len(current["secondary"]):
                curr_endpoint = current["secondary"][i]
                
                # Calculate similarity
                similarity = SequenceMatcher(None, orig_endpoint, curr_endpoint).ratio()
                
                if similarity < 0.8:
                    changes.append({
                        "type": "secondary_endpoint_changed",
                        "original": orig_endpoint,
                        "current": curr_endpoint,
                        "similarity": similarity
                    })
            else:
                # Original endpoint was removed
                changes.append({
                    "type": "secondary_endpoint_removed",
                    "original": orig_endpoint,
                    "current": None,
                    "similarity": 0.0
                })
        
        # Check for added secondary endpoints
        if len(current["secondary"]) > len(original["secondary"]):
            for i in range(len(original["secondary"]), len(current["secondary"])):
                changes.append({
                    "type": "secondary_endpoint_added",
                    "original": None,
                    "current": current["secondary"][i],
                    "similarity": 0.0
                })
        
        # Special case: primary endpoint moved to secondary
        for orig_primary in original["primary"]:
            for curr_secondary in current["secondary"]:
                similarity = SequenceMatcher(None, orig_primary, curr_secondary).ratio()
                
                if similarity > 0.8:
                    changes.append({
                        "type": "primary_moved_to_secondary",
                        "original": orig_primary,
                        "current": curr_secondary,
                        "similarity": similarity
                    })
                    has_primary_endpoint_change = True
        
        return {
            "changes": changes,
            "has_primary_endpoint_change": has_primary_endpoint_change,
            "total_changes": len(changes)
        }
    
    def _check_statistical_issues(self, nct_id: str) -> List[Dict]:
        """Check for statistical issues in the trial.
        
        Args:
            nct_id: ClinicalTrials.gov identifier
            
        Returns:
            List of statistical issues found
        """
        issues = []
        
        # Get full trial record
        url = f"https://clinicaltrials.gov/ct2/show/{nct_id}?displayxml=true"
        
        try:
            response = requests.get(url, headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"XML record returned status {response.status_code} for {nct_id}")
                return issues
            
            # Parse XML content
            soup = BeautifulSoup(response.text, 'xml')
            
            # Check sample size
            enrollment_elem = soup.find('enrollment')
            if enrollment_elem:
                try:
                    enrollment = int(enrollment_elem.text)
                    
                    # Flag small sample sizes
                    if enrollment < 50:
                        issues.append({
                            "type": "small_sample_size",
                            "description": f"Sample size of {enrollment} may be too small for reliable results",
                            "severity": "High" if enrollment < 20 else "Medium"
                        })
                except (ValueError, TypeError):
                    pass
            
            # Check for multiple statistical analyses
            stats_section = soup.find('statistical_analysis')
            if stats_section:
                stats_text = stats_section.text.lower()
                
                # Check for multiple testing
                if any(term in stats_text for term in ["multiple testing", "multiple comparisons", "subgroup"]):
                    issues.append({
                        "type": "multiple_testing",
                        "description": "Multiple statistical tests may increase false positive risk",
                        "severity": "Medium"
                    })
                
                # Check for interim analyses
                if "interim" in stats_text:
                    issues.append({
                        "type": "interim_analyses",
                        "description": "Interim analyses without proper adjustments may lead to false positives",
                        "severity": "Medium"
                    })
            
            # Check for protocol amendments
            if soup.find_all('protocol_amendment'):
                issues.append({
                    "type": "protocol_amendments",
                    "description": "Protocol amendments may indicate changes to original design",
                    "severity": "Low"
                })
            
            return issues
            
        except Exception as e:
            logger.error(f"Error checking statistical issues for {nct_id}: {str(e)}")
            return issues
    
    def _assess_manipulation_risk(self, comparison: Dict, issues: List[Dict]) -> Dict:
        """Assess the risk of endpoint manipulation.
        
        Args:
            comparison: Endpoint comparison results
            issues: Statistical issues found
            
        Returns:
            Dictionary with risk assessment
        """
        # Initialize risk score
        risk_score = 0
        risk_factors = []
        
        # Add points for primary endpoint changes
        if comparison["has_primary_endpoint_change"]:
            risk_score += 50
            risk_factors.append("Primary endpoint changed")
        
        # Add points for each type of change
        for change in comparison["changes"]:
            if change["type"] == "primary_endpoint_changed":
                risk_score += 30
                risk_factors.append(f"Primary endpoint modified (similarity: {change['similarity']:.2f})")
            elif change["type"] == "primary_endpoint_removed":
                risk_score += 40
                risk_factors.append("Primary endpoint removed")
            elif change["type"] == "primary_moved_to_secondary":
                risk_score += 70
                risk_factors.append("Primary endpoint demoted to secondary")
        
        # Add points for statistical issues
        for issue in issues:
            if issue["type"] == "small_sample_size":
                risk_score += 30
                risk_factors.append(issue["description"])
            elif issue["type"] == "multiple_testing":
                risk_score += 40
                risk_factors.append(issue["description"])
            elif issue["type"] == "interim_analyses":
                risk_score += 30
                risk_factors.append(issue["description"])
            elif issue["type"] == "protocol_amendments":
                risk_score += 20
                risk_factors.append(issue["description"])
        
        # Cap risk score at 100
        risk_score = min(risk_score, 100)
        
        # Determine risk level
        if risk_score >= 70:
            risk_level = "High"
        elif risk_score >= 40:
            risk_level = "Medium"
        else:
            risk_level = "Low"
        
        return {
            "score": risk_score,
            "level": risk_level,
            "factors": risk_factors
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
            analysis = self.analyze_trial_endpoints(nct_id)
            
            if "error" not in analysis:
                results.append({
                    "nct_id": analysis["nct_id"],
                    "primary_endpoint_change": analysis["has_primary_endpoint_change"],
                    "num_changes": len(analysis["endpoint_changes"]),
                    "num_issues": len(analysis["statistical_issues"]),
                    "manipulation_risk_score": analysis["manipulation_risk"]["score"],
                    "manipulation_risk_level": analysis["manipulation_risk"]["level"]
                })
        
        return pd.DataFrame(results)

# Example usage
if __name__ == "__main__":
    analyzer = EndpointAnalyzer()
    # Example for a sample trial
    analysis = analyzer.analyze_trial_endpoints("NCT03759015")
    print(json.dumps(analysis, indent=2))