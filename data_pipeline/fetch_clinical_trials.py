"""
Clinical Trials Data Fetcher Module

This module handles fetching clinical trial data from ClinicalTrials.gov for biotech companies,
extracting key information about drug pipelines, current trial status, and progress.
"""

import os
import re
import json
import time
import logging
import requests
import pandas as pd
from datetime import datetime, timedelta
from data_pipeline.utils import create_directory, rate_limit, cache_age_days, mark_cache_fetched, cache_path

logger = logging.getLogger(__name__)


_CORP_WORDS = {'inc', 'incorporated', 'corp', 'corporation', 'co', 'ltd', 'limited', 'plc', 'llc',
               'lp', 'ag', 'sa', 'nv', 'gmbh', 'holdings', 'group', 'the', 'a'}


def _name_tokens(name):
    return [t for t in re.findall(r'[a-z0-9]+', (name or '').lower()) if t not in _CORP_WORDS]


def sponsor_matches(sponsor, company_name):
    """
    True if a trial sponsor name refers to the company.

    The sponsor's first word must start with the company's first word
    ("ModernaTX" ~ "Moderna"), and for multi-word company names the second
    word must appear too ("Beam Research" is not "Beam Therapeutics").
    """
    s, c = _name_tokens(sponsor), _name_tokens(company_name)
    if not s or not c or not s[0].startswith(c[0]):
        return False
    return len(c) == 1 or c[1] in s


_DOSE_RE = re.compile(r'\b\d+(\.\d+)?\s*(mg/kg|mg/m2|mg|mcg|ug|g|ml|%|iu|units?|vg/kg|vg)(?![a-z0-9])')
_FORM_WORDS = {
    'tablet', 'tablets', 'capsule', 'capsules', 'oral', 'lotion', 'cream', 'gel', 'ointment',
    'injection', 'injectable', 'infusion', 'solution', 'suspension', 'iv', 'sc', 'im',
    'intravenous', 'subcutaneous', 'intramuscular', 'intrathecal', 'topical', 'dose', 'doses',
    'low', 'high', 'mid', 'single', 'multiple', 'ascending', 'formulation', 'extended', 'release',
    'er', 'xr', 'sr', 'and', 'or', 'with', 'drug', 'product', 'vial', 'prefilled', 'syringe',
}


def normalize_drug_name(name):
    """Collapse dose / formulation variants: 'Omaveloxolone Lotion 3%' -> 'omaveloxolone'."""
    n = (name or '').lower()
    n = re.sub(r'\s[-–:]\s.*$', '', n)        # arm labels: 'X - Phase 1', 'X - Day 0'
    n = re.sub(r'\(.*?\)|\[.*?\]', ' ', n)
    n = _DOSE_RE.sub(' ', n)
    words = [w for w in re.findall(r'[a-z0-9][a-z0-9\-]*', n) if w not in _FORM_WORDS]
    return ' '.join(words).strip()


# Words that say what kind of product something is, not which product.
# An alias made only of these ("Influenza vaccine", "2024-25 formula") would
# chain unrelated programs together, so it isn't used for merging.
_GENERIC_ALIAS_WORDS = {
    'vaccine', 'vaccines', 'vaccination', 'influenza', 'flu', 'covid-19', 'covid', 'sars-cov-2',
    'formula', 'booster', 'placebo', 'adjuvant', 'adjuvanted', 'monovalent', 'bivalent', 'trivalent',
    'quadrivalent', 'sub', 'variant', 'subvariant', 'strain', 'updated', 'prototype', 'gene', 'therapy',
    'cell', 'cells', 'antibody', 'monoclonal', 'protein', 'subunit', 'mrna', 'sirna', 'combination',
    'treatment', 'study', 'investigational', 'experimental', 'active', 'comparator', 'arm', 'cohort',
    'part', 'the', 'of', 'for', 'to', 'in', 'a', 'an', 'on', 'by', 'plus', 'alone', 'standard', 'care',
}
_YEARISH = re.compile(r'^(19|20)\d\d(-\d{2,4})?$')
_CODE_RE = re.compile(r'\b[a-z]{2,6}-?\d{2,6}[a-z]?\b', re.I)


def specific_alias_key(alias, company_name=None):
    """
    Normalized alias usable for merging synonyms, or None if it's too generic.

    'NVX-CoV2373' -> 'nvx-cov2373'; 'Influenza vaccine' -> None;
    'Novavax' (the company itself) -> None.
    """
    key = normalize_drug_name(alias)
    if len(key) < 4:
        return None
    company = set(_name_tokens(company_name))
    words = [w for w in key.split() if w not in _GENERIC_ALIAS_WORDS
             and not _YEARISH.match(w) and w not in company]
    if not words:
        return None
    has_digit = any(ch.isdigit() for w in words for ch in w)
    if has_digit or len(words) >= 2 or len(words[0]) >= 6:
        return key
    return None


def parenthetical_codes(name):
    """Development codes given in brackets: 'Tofersen 100 mg (BIIB067)' -> ['BIIB067']."""
    codes = []
    for inner in re.findall(r'\(([^)]*)\)', name or ''):
        codes.extend(m.group(0) for m in _CODE_RE.finditer(inner))
    return codes


HOLD_REASON_RE = re.compile(r'clinical hold|fda hold|partial hold|regulatory hold|placed on hold by', re.I)


class ClinicalTrialsFetcher:
    """
    Class to fetch and parse clinical trial data from ClinicalTrials.gov
    """
    
    # ClinicalTrials.gov retired the classic /api/query/* endpoints in 2024.
    # This fetcher uses the v2 REST API: https://clinicaltrials.gov/data-api/api
    API_URL = "https://clinicaltrials.gov/api/v2/studies"
    PAGE_SIZE = 200

    # v2 returns enum-style statuses; map them to the human-readable form the
    # rest of the pipeline (progress calc, scoring) expects.
    STATUS_MAP = {
        'NOT_YET_RECRUITING': 'Not yet recruiting',
        'RECRUITING': 'Recruiting',
        'ENROLLING_BY_INVITATION': 'Enrolling by invitation',
        'ACTIVE_NOT_RECRUITING': 'Active, not recruiting',
        'COMPLETED': 'Completed',
        'SUSPENDED': 'Suspended',
        'TERMINATED': 'Terminated',
        'WITHDRAWN': 'Withdrawn',
        'UNKNOWN': 'Unknown status',
    }

    # Interventions that are never real pipeline assets
    NON_CANDIDATE_INTERVENTIONS = (
        'placebo', 'saline', 'vehicle', 'sham', 'standard of care',
        'best supportive care', 'no intervention',
    )

    def __init__(self, cache_days=7):
        """Initialize the clinical trials data fetcher."""
        self.base_url = self.API_URL
        self.cache_days = cache_days

        # Create cache directory
        self.cache_dir = cache_path('clinical_trials')
        create_directory(self.cache_dir)

        # Fields to request from the v2 API (keeps responses small)
        self.fields = [
            "NCTId", "BriefTitle", "OfficialTitle", "Condition", "Phase",
            "OverallStatus", "StartDate", "PrimaryCompletionDate", "CompletionDate",
            "EnrollmentCount", "InterventionName", "InterventionType",
            "InterventionOtherName", "WhyStopped", "LastUpdatePostDate",
            "LeadSponsorName", "CollaboratorName",
        ]

    @rate_limit(30)  # v2 API allows ~50 req/min; stay well under it
    def _fetch_page(self, params):
        """Fetch one page of results from the v2 API."""
        response = requests.get(self.base_url, params=params, timeout=30)
        if response.status_code != 200:
            logger.error(f"Failed to fetch clinical trials: {response.status_code}")
            response.raise_for_status()
        return response.json()

    def _query_sponsor(self, sponsor, max_results):
        """All studies matching one sponsor/collaborator name (paginated)."""
        studies = []
        params = {
            'query.spons': sponsor,
            'fields': ','.join(self.fields),
            'pageSize': min(self.PAGE_SIZE, max_results),
            'sort': 'LastUpdatePostDate:desc',
            'format': 'json',
        }
        while len(studies) < max_results:
            data = self._fetch_page(params)
            studies.extend(data.get('studies', []))
            token = data.get('nextPageToken')
            if not token:
                break
            params['pageToken'] = token
        return studies[:max_results]

    def _discover_sponsor_aliases(self, company_name, limit=3):
        """
        Find the names a company actually registers trials under.

        ClinicalTrials.gov's sponsor search matches whole words, so "Moderna"
        misses every trial registered by "ModernaTX, Inc.". A free-text search
        surfaces those sponsor names; keep the ones that match the company.
        """
        try:
            data = self._fetch_page({
                'query.term': company_name,
                'fields': 'LeadSponsorName',
                'pageSize': 200,
                'format': 'json',
            })
        except Exception as e:
            logger.warning(f"Sponsor alias lookup failed for {company_name}: {e}")
            return []

        counts = {}
        for study in data.get('studies', []):
            name = (study.get('protocolSection', {}).get('sponsorCollaboratorsModule', {})
                    .get('leadSponsor', {}).get('name'))
            if name and sponsor_matches(name, company_name):
                counts[name] = counts.get(name, 0) + 1
        aliases = sorted(counts, key=counts.get, reverse=True)
        return [a for a in aliases if a.lower() != company_name.lower()][:limit]

    def _fetch_trials_data(self, company_name, max_results=300):
        """
        Fetch raw study records for a company (as lead sponsor or collaborator),
        including trials registered under sponsor-name variants.

        Args:
            company_name: Name of the biotech company
            max_results: Maximum number of trials to retrieve (default: 300;
                large companies have several hundred, and the most recently
                updated 100 left much of a big pipeline out)

        Returns:
            List of raw v2 study dicts
        """
        safe_name = re.sub(r'[^A-Za-z0-9_-]+', '_', company_name)
        cache_file = os.path.join(self.cache_dir, f"{safe_name}_{max_results}_trials_v4.json")

        if cache_age_days(cache_file) < self.cache_days:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)

        aliases = self._discover_sponsor_aliases(company_name)
        if aliases:
            logger.info(f"Sponsor names for {company_name}: {aliases}")

        studies, seen = [], set()
        for sponsor in aliases + [company_name]:
            if len(studies) >= max_results:
                break
            for study in self._query_sponsor(sponsor, max_results):
                nct = study.get('protocolSection', {}).get('identificationModule', {}).get('nctId')
                if nct and nct not in seen:
                    seen.add(nct)
                    studies.append(study)

        studies = studies[:max_results]

        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(studies, f)
        mark_cache_fetched(cache_file)

        return studies

    @staticmethod
    def _phase_text(phases):
        """["PHASE1", "PHASE2"] -> "phase 1 / phase 2" (readable by _normalize_phase)."""
        parts = []
        for p in phases or []:
            p = p.upper()
            if p == 'EARLY_PHASE1':
                parts.append('early phase 1')
            elif p.startswith('PHASE'):
                parts.append('phase ' + p[len('PHASE'):])
            elif p == 'NA':
                parts.append('n/a')
            else:
                parts.append(p.lower())
        return ' / '.join(parts) or None

    def _parse_study(self, study):
        """Convert one v2 study record into the flat trial dict used downstream."""
        protocol = study.get('protocolSection', {})
        ident = protocol.get('identificationModule', {})
        status_mod = protocol.get('statusModule', {})
        design = protocol.get('designModule', {})
        sponsors = protocol.get('sponsorCollaboratorsModule', {})
        conditions = protocol.get('conditionsModule', {})
        arms = protocol.get('armsInterventionsModule', {})

        raw_status = status_mod.get('overallStatus', '') or ''
        interventions = arms.get('interventions', []) or []
        enrollment = design.get('enrollmentInfo', {}).get('count')

        trial = {
            'nct_id': ident.get('nctId'),
            'title': ident.get('briefTitle') or ident.get('officialTitle'),
            'phase': self._phase_text(design.get('phases')),
            'status': self.STATUS_MAP.get(raw_status, raw_status.replace('_', ' ').capitalize()),
            'start_date': self._parse_date(status_mod.get('startDateStruct', {}).get('date')),
            'completion_date': self._parse_date(status_mod.get('completionDateStruct', {}).get('date')),
            'primary_completion_date': self._parse_date(status_mod.get('primaryCompletionDateStruct', {}).get('date')),
            'enrollment': int(enrollment) if isinstance(enrollment, (int, float)) else None,
            'conditions': conditions.get('conditions', []) or [],
            'intervention_names': [i.get('name', '') for i in interventions],
            'intervention_types': [(i.get('type') or 'Unknown').capitalize() for i in interventions],
            'intervention_other_names': [i.get('otherNames', []) or [] for i in interventions],
            'why_stopped': status_mod.get('whyStopped'),
            'last_update': self._parse_date(status_mod.get('lastUpdatePostDateStruct', {}).get('date')),
            'lead_sponsor': sponsors.get('leadSponsor', {}).get('name'),
            'collaborators': [c.get('name') for c in sponsors.get('collaborators', []) or [] if c.get('name')],
        }
        trial['progress'] = self._calculate_trial_progress(trial)
        trial['phase_normalized'] = self._normalize_phase(trial['phase'])
        return trial

    def _parse_trials(self, studies):
        """Parse a list of raw v2 studies, skipping malformed records."""
        trials = []
        for study in studies or []:
            try:
                trial = self._parse_study(study)
                if trial.get('nct_id'):
                    trials.append(trial)
            except Exception as e:
                logger.warning(f"Skipping malformed study record: {e}")
        return trials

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
        status = (trial.get('status') or '').lower()
        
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
    
    PHASE_VALUE = {
        'Phase 0': 0, 'Phase 1': 1, 'Phase 1/2': 1.5, 'Phase 2': 2, 'Phase 2/3': 2.5,
        'Phase 3': 3, 'Phase 3/4': 3.5, 'Phase 4': 4, 'N/A': 0, 'Unknown': 0,
    }
    ACTIVE_STATUSES = {'recruiting', 'active, not recruiting', 'enrolling by invitation',
                       'not yet recruiting'}
    DEAD_STATUSES = {'terminated', 'withdrawn', 'suspended'}

    # Co-administered / background medications that show up as "Drug"
    # interventions in a sponsor's own trials but are not its pipeline.
    SUPPORTIVE_CARE = (
        'antibiotic', 'glucocorticoid', 'corticosteroid', 'steroid', 'prednisone', 'prednisolone',
        'methylprednisolone', 'dexamethasone', 'sirolimus', 'tacrolimus', 'cyclosporine',
        'antihistamine', 'acetaminophen', 'paracetamol', 'ibuprofen', 'premedication',
        'rescue medication', 'background therapy', 'immunosuppress', 'standard therapy',
    )
    # Another company's name in an intervention = comparator / combination partner
    OTHER_COMPANIES = (
        'pfizer', 'moderna', 'biontech', 'merck', 'novartis', 'roche', 'genentech', 'sanofi',
        'gsk', 'glaxosmithkline', 'astrazeneca', 'johnson', 'janssen', 'lilly', 'abbvie',
        'bristol', 'amgen', 'gilead', 'regeneron', 'novavax', 'biogen', 'vertex', 'takeda',
        'bayer', 'boehringer', 'seqirus', 'sinovac', 'sinopharm', 'csl',
        # Marketed comparator brands and generic "licensed" comparators
        'fluzone', 'fluad', 'flublok', 'afluria', 'fluarix', 'flucelvax', 'comirnaty',
        'licensed seasonal', 'licensed vaccine', 'formulation buffer', 'diluent',
    )

    def _is_non_pipeline_intervention(self, name, company_name=None):
        n = name.lower()
        if any(m in n for m in self.NON_CANDIDATE_INTERVENTIONS + self.SUPPORTIVE_CARE):
            return True
        own = (company_name or '').lower().split()[:1]
        return any(c in n and not (own and own[0].startswith(c)) for c in self.OTHER_COMPANIES)

    def _extract_drug_candidates(self, trials, as_of=None, recent_months=18, company_name=None):
        """
        Extract drug candidates from the company's own (lead-sponsored) trials.

        - Formulation / dose variants are merged ("Omaveloxolone Lotion 3%"
          and "Omaveloxolone" are one asset).
        - Highest phase only counts trials that weren't terminated, withdrawn
          or suspended - a failed Phase 3 doesn't make a Phase 3 asset.
        - is_active: an ongoing trial, or one that completed within
          `recent_months`. Programs with no new trial since are flagged inactive
          (biotechs usually start the next study within ~18 months of a readout).
        - Background medications (steroids, antibiotics, ...) and other
          companies' products (comparators) are skipped.
        - Synonyms are merged: a development code and its INN/brand are one
          asset when a trial lists one as the other's "other name"
          ("SARS-CoV-2 rS/Matrix-M1 Adjuvant" = "NVX-CoV2373"), or when a code
          is given in brackets ("Tofersen (BIIB067)").

        Args:
            trials: Parsed trial dicts (with 'is_lead_sponsor' when known)
            as_of: Reference date (defaults to now)
            recent_months: Window for "recently completed"
            company_name: The company (so its own name isn't treated as a comparator)

        Returns:
            Dict of normalized name -> candidate dict
        """
        as_of = as_of or datetime.now()
        cutoff = as_of - timedelta(days=int(recent_months * 30.44))

        # Collaborator trials name other companies' drugs and comparators
        own = [t for t in trials if t.get('is_lead_sponsor')]
        pool = own if own else trials

        drug_candidates = {}
        alias_keys = {}   # candidate key -> set of specific alias keys
        for trial in pool:
            names = trial.get('intervention_names', []) or []
            types = trial.get('intervention_types', []) or []
            other_names = trial.get('intervention_other_names', []) or []
            status = (trial.get('status') or '').lower()
            for i, name in enumerate(names):
                itype = types[i] if i < len(types) else 'Unknown'
                if itype.lower() not in ('drug', 'biological', 'genetic'):
                    continue
                if not name or self._is_non_pipeline_intervention(name, company_name):
                    continue
                key = normalize_drug_name(name)
                if not key:
                    continue

                drug = drug_candidates.setdefault(key, {
                    'name': name,
                    'aliases': set(),
                    'type': itype,
                    'highest_phase': -1,
                    'highest_phase_str': 'N/A',
                    'trials': [],
                    'conditions': set(),
                    'status': 'Unknown',
                    'is_active': False,
                    'last_activity': None,
                })
                drug['aliases'].add(name)
                keys = alias_keys.setdefault(key, set())
                extra = list(other_names[i]) if i < len(other_names) else []
                for alias in extra + parenthetical_codes(name):
                    if self._is_non_pipeline_intervention(alias, company_name):
                        continue
                    akey = specific_alias_key(alias, company_name)
                    if akey and akey != key:
                        keys.add(akey)
                        drug['aliases'].add(alias)
                if len(name) < len(drug['name']):
                    drug['name'] = name  # shortest spelling is usually the base name
                if trial['nct_id'] not in drug['trials']:
                    drug['trials'].append(trial['nct_id'])
                drug['conditions'].update(c for c in trial.get('conditions', []) if c)

                end = trial.get('primary_completion_date') or trial.get('completion_date') or trial.get('start_date')
                if end and (drug['last_activity'] is None or end > drug['last_activity']):
                    drug['last_activity'] = end

                if status in self.ACTIVE_STATUSES:
                    drug['is_active'] = True
                elif status == 'completed' and end:
                    try:
                        if datetime.strptime(end[:10], '%Y-%m-%d') >= cutoff:
                            drug['is_active'] = True
                    except ValueError:
                        pass

                if status in self.DEAD_STATUSES:
                    continue
                phase = trial.get('phase_normalized', 'Unknown')
                value = self.PHASE_VALUE.get(phase, 0)
                if value > drug['highest_phase']:
                    drug['highest_phase'] = value
                    drug['highest_phase_str'] = phase
                    drug['status'] = trial.get('status', 'Unknown')

        drug_candidates = self._merge_synonyms(drug_candidates, alias_keys)

        for drug in drug_candidates.values():
            drug['conditions'] = sorted(drug['conditions'])
            drug['aliases'] = sorted(drug['aliases'])
            if drug['highest_phase'] < 0:
                # Only terminated/withdrawn trials: the program has stopped
                drug['highest_phase_str'] = 'Discontinued'
                drug['is_active'] = False

        return drug_candidates

    @staticmethod
    def _merge_synonyms(candidates, alias_keys):
        """
        Union candidates that share a name or specific alias.

        Args:
            candidates: key -> candidate dict (sets still mutable)
            alias_keys: key -> set of alias keys seen for that candidate

        Returns:
            New key -> candidate dict, one entry per merged asset
        """
        parent = {k: k for k in candidates}

        def find(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k

        owner = {}  # alias/name key -> first candidate key that claimed it
        for key in candidates:
            for token in {key} | alias_keys.get(key, set()):
                if token in candidates and token != key:
                    parent[find(token)] = find(key)
                if token in owner:
                    parent[find(owner[token])] = find(key)
                else:
                    owner[token] = key

        groups = {}
        for key in candidates:
            groups.setdefault(find(key), []).append(key)

        merged = {}
        for members in groups.values():
            # The member with the most trials names the asset
            members.sort(key=lambda k: (-len(candidates[k]['trials']), len(candidates[k]['name'])))
            base = dict(candidates[members[0]])
            base['aliases'] = set(base['aliases'])
            base['conditions'] = set(base['conditions'])
            base['trials'] = list(base['trials'])
            for k in members[1:]:
                other = candidates[k]
                base['aliases'] |= set(other['aliases'])
                base['conditions'] |= set(other['conditions'])
                base['trials'] += [t for t in other['trials'] if t not in base['trials']]
                base['is_active'] = base['is_active'] or other['is_active']
                if other['last_activity'] and (base['last_activity'] is None or other['last_activity'] > base['last_activity']):
                    base['last_activity'] = other['last_activity']
                if other['highest_phase'] > base['highest_phase']:
                    base['highest_phase'] = other['highest_phase']
                    base['highest_phase_str'] = other['highest_phase_str']
                    base['status'] = other['status']
            merged[members[0]] = base
        return merged

    def _hold_trials(self, trials):
        """Company-led trials stopped or suspended because of a clinical hold."""
        holds = []
        for t in trials:
            why = t.get('why_stopped') or ''
            if t.get('is_lead_sponsor') and HOLD_REASON_RE.search(why):
                holds.append({
                    'nct_id': t.get('nct_id'),
                    'status': t.get('status'),
                    'why_stopped': why,
                    'interventions': [n for n in t.get('intervention_names', []) if n][:3],
                    'date': t.get('last_update'),
                })
        return holds

    def fetch_trials(self, company_name, max_results=300):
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
            # Fetch raw study records (v2 JSON API)
            studies = self._fetch_trials_data(company_name, max_results)
            
            # Parse trials data
            trials = self._parse_trials(studies)

            if not trials:
                logger.warning(f"No trials found for {company_name}")
                return {}

            for trial in trials:
                trial['is_lead_sponsor'] = sponsor_matches(trial.get('lead_sponsor') or '', company_name)

            # Extract drug candidates
            drug_candidates = self._extract_drug_candidates(trials, company_name=company_name)
            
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
                'lead_sponsor_trials': sum(1 for t in trials if t['is_lead_sponsor']),
                'trials': trials,
                'drug_candidates': list(drug_candidates.values()),
                'hold_trials': self._hold_trials(trials),
                'phase_distribution': phase_counts,
                'status_distribution': status_counts,
                'fetch_date': datetime.now().isoformat()
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Error fetching trials for {company_name}: {str(e)}")
            return {}
