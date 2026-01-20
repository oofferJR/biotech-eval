"""
Clinical Trials Data Fetcher Module

This module handles fetching clinical trial data from ClinicalTrials.gov for biotech companies,
extracting key information about drug pipelines, current trial status, and progress.
"""

import os
import time
import logging
import requests
import xml.etree.ElementTree as ET
import pandas as pd
from datetime import datetime
from data_pipeline.utils import create_directory, rate_limit

logger = logging.getLogger(__name__)

class ClinicalTrialsFetcher:
    """
    Class to fetch and parse clinical trial data from ClinicalTrials.gov
    """
    
    def __init__(self):
        """Initialize the clinical trials data fetcher."""
        self.base_url = "https://clinicaltrials.gov/api/query/study_fields"
        self.full_study_url = "https://clinicaltrials.gov/api/query/full_studies"
        
        # Create cache directory
        self.cache_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'cache', 'clinical_trials')
        create_directory(self.cache_dir)
        
        # Fields to query for trials
        self.fields = [
            "NCTId", "BriefTitle", "OfficialTitle", "Condition", "Phase", "StudyType",
            "OverallStatus", "StartDate", "PrimaryCompletionDate", "CompletionDate",
            "EnrollmentCount", "InterventionName", "InterventionType", "InterventionDescription",
            "PrimaryOutcomeMeasure", "SponsorCollaboratorsModule"
        ]
    
    @rate_limit(5)  # Limit API calls to be respectful
    def _fetch_trials_data(self, company_name, max_results=100):
        """
        Fetch clinical trials data for a company.
        
        Args:
            company_name: Name of the biotech company
            max_results: Maximum number of trials to retrieve (default: 100)
            
        Returns:
            Response XML text
        """
        # Check cache first
        cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_trials.xml")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 7 days old
        if os.path.exists(cache_file) and cache_age < 7:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return f.read()
        
        # Construct the query - search in all organization fields
        query = f"LEAD OR SPONSOR OR COLLABORATOR CONTAINS {company_name}"
        
        params = {
            'expr': query,
            'fields': ','.join(self.fields),
            'max_rnk': max_results,
            'fmt': 'xml'
        }
        
        response = requests.get(self.base_url, params=params)
        
        if response.status_code != 200:
            logger.error(f"Failed to fetch clinical trials: {response.status_code}")
            response.raise_for_status()
        
        # Cache the result
        with open(cache_file, 'w', encoding='utf-8') as f:
            f.write(response.text)
            
        return response.text
        
    def _parse_trials_xml(self, xml_text):
        """
        Parse XML data from ClinicalTrials.gov.
        
        Args:
            xml_text: XML response from the API
            
        Returns:
            List of dictionaries containing trial information
        """
        try:
            root = ET.fromstring(xml_text)
            trials = []
            
            # Find all study elements
            study_fields = root.findall('.//StudyFields')
            
            for study in study_fields:
                trial = {}
                
                # Extract basic trial information
                trial['nct_id'] = self._get_field_text(study, 'NCTId')
                trial['title'] = self._get_field_text(study, 'BriefTitle') or self._get_field_text(study, 'OfficialTitle')
                trial['phase'] = self._get_field_text(study, 'Phase')
                trial['status'] = self._get_field_text(study, 'OverallStatus')
                trial['start_date'] = self._parse_date(self._get_field_text(study, 'StartDate'))
                trial['completion_date'] = self._parse_date(self._get_field_text(study, 'CompletionDate'))
                trial['primary_completion_date'] = self._parse_date(self._get_field_text(study, 'PrimaryCompletionDate'))
                
                # Extract enrollment information
                enrollment = self._get_field_text(study, 'EnrollmentCount')
                trial['enrollment'] = int(enrollment) if enrollment and enrollment.isdigit() else None
                
                # Extract condition and intervention information
                trial['conditions'] = self._get_field_list(study, 'Condition')
                trial['intervention_names'] = self._get_field_list(study, 'InterventionName')
                trial['intervention_types'] = self._get_field_list(study, 'InterventionType')
                
                # Extract sponsor information
                sponsors = study.find('SponsorCollaboratorsModule')
                if sponsors is not None:
                    lead_sponsor = sponsors.find('LeadSponsor/LeadSponsorName')
                    if lead_sponsor is not None:
                        trial['lead_sponsor'] = lead_sponsor.text
                    
                    collaborators = []
                    for collab in sponsors.findall('CollaboratorList/Collaborator/CollaboratorName'):
                        if collab.text:
                            collaborators.append(collab.text)
                    
                    trial['collaborators'] = collaborators
                
                # Calculate trial progress
                trial['progress'] = self._calculate_trial_progress(trial)
                
                # Normalize phase information
                trial['phase_normalized'] = self._normalize_phase(trial['phase'])
                
                # Add to trials list
                trials.append(trial)
            
            return trials
        
        except Exception as e:
            logger.error(f"Error parsing clinical trials XML: {str(e)}")
            return []
    
    def _get_field_text(self, element, field_name):
        """
        Extract text from a field in the XML.
        
        Args:
            element: XML element to search in
            field_name: Name of the field
            
        Returns:
            Text content or None if not found
        """
        field = element.find(f'./{field_name}')
        if field is not None and field.text:
            return field.text.strip()
        return None
    
    def _get_field_list(self, element, field_name):
        """
        Extract list of values from repeating fields in the XML.
        
        Args:
            element: XML element to search in
            field_name: Name of the field
            
        Returns:
            List of text values
        """
        fields = element.findall(f'.//{field_name}')
        return [field.text.strip() for field in fields if field.text]
    
    def _parse_date(self, date_str):
        """
        Parse date string from ClinicalTrials.gov format.
        
        Args:
            date_str: Date string
            
        Returns:
            Standardized date string (YYYY-MM-DD) or None
        """
        if not date_str:
            return None
        
        try:
            # Handle different date formats
            if len(date_str) == 4:  # Year only
                return f"{date_str}-01-01"
            elif len(date_str) == 7:  # Year and month
                return f"{date_str}-01"
            else:
                # Try different date formats
                formats = ['%B %d, %Y', '%b %d, %Y', '%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y']
                for fmt in formats:
                    try:
                        return datetime.strptime(date_str, fmt).strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        except Exception as e:
            logger.warning(f"Could not parse date '{date_str}': {str(e)}")
        
        return date_str  # Return original if parsing fails
    
    def _normalize_phase(self, phase):
        """
        Normalize clinical trial phase for consistent analysis.
        
        Args:
            phase: Phase string from ClinicalTrials.gov
            
        Returns:
            Normalized phase string or numeric value
        """
        if not phase:
            return 'Unknown'
        
        phase = phase.lower()
        
        if 'early phase 1' in phase or 'phase 0' in phase:
            return 'Phase 0'
        elif 'phase 1' in phase and 'phase 2' in phase:
            return 'Phase 1/2'
        elif 'phase 2' in phase and 'phase 3' in phase:
            return 'Phase 2/3'
        elif 'phase 3' in phase and 'phase 4' in phase:
            return 'Phase 3/4'
        elif 'phase 1' in phase:
            return 'Phase 1'
        elif 'phase 2' in phase:
            return 'Phase 2'
        elif 'phase 3' in phase:
            return 'Phase 3'
        elif 'phase 4' in phase:
            return 'Phase 4'
        elif 'n/a' in phase or 'not applicable' in phase:
            return 'N/A'
        
        return 'Unknown'
    
    def _calculate_trial_progress(self, trial):
        """
        Calculate the progress of a clinical trial based on dates and status.
        
        Args:
            trial: Trial information dictionary
            
        Returns:
            Progress as a percentage (0-100)
        """
        status = trial.get('status', '').lower()
        
        # Handle completed or terminated trials
        if status in ['completed', 'terminated', 'withdrawn']:
            return 100
        
        # Handle not yet recruiting trials
        if status == 'not yet recruiting':
            return 0
        
        # For active trials, calculate based on dates
        start_date = trial.get('start_date')
        completion_date = trial.get('primary_completion_date') or trial.get('completion_date')
        
        if not start_date or not completion_date:
            # Can't calculate progress without dates
            if status == 'recruiting':
                return 30  # Arbitrary value for recruiting
            elif status == 'active, not recruiting':
                return 70  # Arbitrary value for active, not recruiting
            else:
                return 50  # Default for unknown progress
        
        try:
            start = datetime.strptime(start_date, '%Y-%m-%d')
            end = datetime.strptime(completion_date, '%Y-%m-%d')
            now = datetime.now()
            
            # If trial hasn't started yet
            if now < start:
                return 0
            
            # If trial is past completion date but not marked complete
            if now > end:
                return 95  # Not quite 100% as it's not officially completed
            
            # Calculate progress as percentage of time elapsed
            total_days = (end - start).days
            elapsed_days = (now - start).days
            
            if total_days <= 0:
                return 50  # Default if dates are invalid
            
            progress = min(95, int(elapsed_days / total_days * 100))
            return progress
            
        except Exception as e:
            logger.warning(f"Error calculating trial progress: {str(e)}")
            return 50  # Default value
    
    def _extract_drug_candidates(self, trials):
        """
        Extract unique drug candidates from the clinical trials.
        
        Args:
            trials: List of trial information dictionaries
            
        Returns:
            Dictionary of drug candidates with their trials
        """
        drug_candidates = {}
        
        for trial in trials:
            intervention_names = trial.get('intervention_names', [])
            intervention_types = trial.get('intervention_types', [])
            
            # Match interventions with their types
            for i, name in enumerate(intervention_names):
                intervention_type = intervention_types[i] if i < len(intervention_types) else 'Unknown'
                
                # Only include drug, biological, or genetic interventions
                if intervention_type.lower() in ['drug', 'biological', 'genetic']:
                    # Normalize drug name
                    normalized_name = name.lower().strip()
                    
                    # Add to drug candidates dictionary
                    if normalized_name not in drug_candidates:
                        drug_candidates[normalized_name] = {
                            'name': name,
                            'type': intervention_type,
                            'highest_phase': 0,
                            'highest_phase_str': 'N/A',
                            'trials': [],
                            'conditions': set(),
                            'status': 'Unknown'
                        }
                    
                    # Add trial to this drug's trials
                    drug_candidates[normalized_name]['trials'].append(trial['nct_id'])
                    
                    # Update conditions
                    for condition in trial.get('conditions', []):
                        drug_candidates[normalized_name]['conditions'].add(condition)
                    
                    # Update highest phase
                    phase_map = {
                        'Phase 0': 0,
                        'Phase 1': 1,
                        'Phase 1/2': 1.5,
                        'Phase 2': 2,
                        'Phase 2/3': 2.5,
                        'Phase 3': 3,
                        'Phase 3/4': 3.5,
                        'Phase 4': 4,
                        'N/A': 0,
                        'Unknown': 0
                    }
                    
                    phase_value = phase_map.get(trial.get('phase_normalized', 'Unknown'), 0)
                    current_highest = drug_candidates[normalized_name]['highest_phase']
                    
                    if phase_value > current_highest:
                        drug_candidates[normalized_name]['highest_phase'] = phase_value
                        drug_candidates[normalized_name]['highest_phase_str'] = trial.get('phase_normalized', 'Unknown')
                        
                        # Update status based on highest phase trial
                        drug_candidates[normalized_name]['status'] = trial.get('status', 'Unknown')
        
        # Convert conditions sets to lists for JSON serialization
        for drug in drug_candidates.values():
            drug['conditions'] = sorted(list(drug['conditions']))
        
        return drug_candidates
    
    def fetch_trials(self, company_name, max_results=100):
        """
        Fetch and process clinical trials data for a company.
        
        Args:
            company_name: Name of the biotech company
            max_results: Maximum number of trials to retrieve
            
        Returns:
            Dictionary containing processed clinical trials data
        """
        logger.info(f"Fetching clinical trials for {company_name}")
        
        try:
            # Fetch raw XML data
            xml_text = self._fetch_trials_data(company_name, max_results)
            
            # Parse trials data
            trials = self._parse_trials_xml(xml_text)
            
            if not trials:
                logger.warning(f"No trials found for {company_name}")
                return {}
            
            # Extract drug candidates
            drug_candidates = self._extract_drug_candidates(trials)
            
            # Count trials by phase and status
            phase_counts = {}
            status_counts = {}
            
            for trial in trials:
                phase = trial.get('phase_normalized', 'Unknown')
                status = trial.get('status', 'Unknown')
                
                phase_counts[phase] = phase_counts.get(phase, 0) + 1
                status_counts[status] = status_counts.get(status, 0) + 1
            
            result = {
                'company_name': company_name,
                'total_trials': len(trials),
                'trials': trials,
                'drug_candidates': list(drug_candidates.values()),
                'phase_distribution': phase_counts,
                'status_distribution': status_counts,
                'fetch_date': datetime.now().isoformat()
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Error fetching trials for {company_name}: {str(e)}")
            return {}
    
    @rate_limit(2)  # More restrictive limit for full study data
    def _fetch_full_study(self, nct_id):
        """
        Fetch full study details for a clinical trial.
        
        Args:
            nct_id: The NCT identifier for the clinical trial
            
        Returns:
            Full study data XML
        """
        # Check cache first
        cache_file = os.path.join(self.cache_dir, f"{nct_id}_full.xml")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 30 days old (full studies change less frequently)
        if os.path.exists(cache_file) and cache_age < 30:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return f.read()
        
        params = {
            'id': nct_id,
            'fmt': 'xml'
        }
        
        response = requests.get(self.full_study_url, params=params)
        
        if response.status_code != 200:
            logger.error(f"Failed to fetch full study data: {response.status_code}")
            response.raise_for_status()
        
        # Cache the result
        with open(cache_file, 'w', encoding='utf-8') as f:
            f.write(response.text)
            
        return response.text
        """
        Fetch full study details for a clinical trial """