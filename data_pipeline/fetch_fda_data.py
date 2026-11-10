"""
Fixed FDA Data Fetcher Module

This module handles fetching regulatory data from FDA sources with corrections
based on the identified working endpoints.
"""

import os
import logging
import requests
import json
import re
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import pandas as pd
import io
import csv
import time
from data_pipeline.utils import create_directory, rate_limit, cache_age_days, mark_cache_fetched, cache_path
from data_pipeline.fetch_clinical_trials import sponsor_matches
from data_pipeline.fetch_sec_events import ClinicalHoldFetcher, PDUFAFetcher

logger = logging.getLogger(__name__)

class FDADataFetcher:
    """
    Enhanced class to fetch and parse FDA regulatory data for biotech companies.
    """
    
    def __init__(self, api_key=None, max_retries=3):
        """
        Initialize the FDA data fetcher.
        
        Args:
            api_key: API key for OpenFDA (optional)
            max_retries: Maximum retry attempts for failed requests
        """
        self.api_key = api_key
        self.openfda_base_url = "https://api.fda.gov"
        self.fda_web_base_url = "https://www.fda.gov"
        self.biopharm_catalyst_url = "https://www.biopharmcatalyst.com"
        self.max_retries = max_retries
        
        # Create cache directory
        self.cache_dir = cache_path('fda')
        create_directory(self.cache_dir)
        
        # Default penalty values for regulatory events
        self.default_penalties = {
            'warning_letter': -10,
            'clinical_hold': -30,
            'crl': -20,  # Complete Response Letter
            'recall': -15
        }
        
        # Weights for positive factors
        self.positive_weights = {
            'approval': 10,  # Points for each approval
            'breakthrough': 5,  # Breakthrough designation
            'fast_track': 3,   # Fast track designation
            'orphan_drug': 2,  # Orphan drug designation
            'priority_review': 3  # Priority review
        }
        
        # For regulatory event classification
        self.recall_severity = {
            'Class I': 3,    # Most severe
            'Class II': 2,   # Medium severity
            'Class III': 1   # Least severe
        }
        
        # Set up session for connection pooling
        self.session = requests.Session()
        # Set reasonable timeouts
        self.timeout = (10, 30)  # (connect timeout, read timeout)
        
        # Create a User-Agent that won't be blocked
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Connection': 'keep-alive'
        }
    
    def _fetch_with_retry(self, url, params=None, headers=None):
        """
        Fetch data with retry logic to handle temporary failures.
        
        Args:
            url: URL to fetch
            params: Query parameters (for API requests)
            headers: Request headers
            
        Returns:
            Response object or None if all retries fail
        """
        if not headers:
            headers = self.headers
        
        for attempt in range(self.max_retries):
            try:
                if attempt > 0:
                    # Exponential backoff
                    sleep_time = 2 ** attempt
                    logger.info(f"Retry attempt {attempt+1}/{self.max_retries}, waiting {sleep_time} seconds")
                    time.sleep(sleep_time)
                
                response = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
                
                # Return the response regardless of status code so we can handle it later
                return response
            
            except requests.exceptions.Timeout:
                logger.warning(f"Request timed out. Retrying ({attempt+1}/{self.max_retries})...")
            except requests.exceptions.ConnectionError:
                logger.warning(f"Connection error. Retrying ({attempt+1}/{self.max_retries})...")
            except Exception as e:
                logger.error(f"Error during request: {str(e)}")
                if attempt == self.max_retries - 1:
                    return None
        
        return None
    
    @rate_limit(60)  # openFDA allows 240/min without a key
    def _fetch_openfda_data(self, endpoint, params):
        """
        Fetch data from OpenFDA API with improved error handling.
        
        Args:
            endpoint: API endpoint path
            params: Query parameters
            
        Returns:
            JSON response or empty dict on failure
        """
        if self.api_key:
            params['api_key'] = self.api_key
            
        url = f"{self.openfda_base_url}/{endpoint}"
        
        response = self._fetch_with_retry(url, params=params)
        
        # (a requests.Response is falsy for 4xx/5xx, so test for None explicitly)
        if response is None:
            return {}
            
        if response.status_code == 404:
            # openFDA answers "No matches found!" with a 404: a real, cacheable empty result
            return {'error': {'code': 'NOT_FOUND'}, 'results': []}
        if response.status_code != 200:
            logger.error(f"OpenFDA API error: {response.status_code} for {endpoint}")
            return {}
            
        try:
            return response.json()
        except json.JSONDecodeError:
            logger.error(f"Failed to decode JSON response from {endpoint}")
            return {}
    
    @rate_limit(10)  # Be polite when scraping fda.gov pages
    def _fetch_fda_website(self, url):
        """
        Fetch and parse content from FDA website with improved error handling.
        
        Args:
            url: URL to fetch
            
        Returns:
            BeautifulSoup object or None on failure
        """
        response = self._fetch_with_retry(url)
        
        if response is None:
            return None
            
        if response.status_code != 200:
            logger.error(f"FDA website error: {response.status_code} for {url}")
            return None
            
        try:
            return BeautifulSoup(response.text, 'html.parser')
        except Exception as e:
            logger.error(f"Error parsing HTML: {str(e)}")
            return None
    
    def _fetch_drugsfda_approvals(self, company_name):
        """
        Fetch drug approvals from OpenFDA with fixes based on debug logs.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            List of approval information or empty list on failure
        """
        logger.info(f"Fetching drug approvals for {company_name}")
        
        # Check cache first
        cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_approvals_v3.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            try:
                cache_age = cache_age_days(cache_file)
            except OSError:
                logger.warning("Could not determine cache file age")
        
        # Use cache if less than 30 days old
        if os.path.exists(cache_file) and cache_age < 30:
            try:
                with open(cache_file, 'r') as f:
                    return json.load(f)
            except json.JSONDecodeError:
                logger.warning(f"Cache file {cache_file} is corrupted. Fetching fresh data.")
            except Exception as e:
                logger.warning(f"Error reading cache: {str(e)}. Fetching fresh data.")
        
        try:
            # Query OpenFDA for drug approvals - USE ONLY WORKING ENDPOINT
            # From debug logs, we see that manufacturer_name query works
            # (sponsor_name is an exact-match field holding abbreviations like
            # "ALNYLAM PHARMS INC", so it can't be searched by company name.)
            params = {
                'search': f'openfda.manufacturer_name:"{company_name}"',
                'limit': 100
            }

            response = self._fetch_openfda_data('drug/drugsfda.json', params)

            if not response:
                # Request failed: don't cache, or one bad call hides approvals for 30 days
                raise RuntimeError("openFDA drugsfda request failed")
            if 'error' in response:
                logger.warning(f"No drug approvals found for {company_name}")
                with open(cache_file, 'w') as f:
                    json.dump([], f)
                mark_cache_fetched(cache_file)
                return []
            
            approvals = []
            
            for result in response.get('results', []):
                products = result.get('products', [])
                application_number = result.get('application_number', '')
                
                # Extract application type (NDA, BLA, etc)
                app_type = None
                if application_number:
                    if application_number.startswith('NDA'):
                        app_type = 'NDA'
                    elif application_number.startswith('BLA'):
                        app_type = 'BLA'
                    elif application_number.startswith('ANDA'):
                        app_type = 'ANDA'
                
                for product in products:
                    approval_info = {
                        'application_number': application_number,
                        'application_type': app_type,
                        'product_number': product.get('product_number', ''),
                        'brand_name': product.get('brand_name', ''),
                        'generic_name': product.get('active_ingredients', [{}])[0].get('name', '') if product.get('active_ingredients') else '',
                        'dosage_form': product.get('dosage_form', ''),
                        'route': product.get('route', ''),
                        'marketing_status': product.get('marketing_status', '')
                    }
                    
                    # Approval date = the original application's approval, not the
                    # latest supplement (a 2024 labeling supplement on a 2005 drug
                    # made it look like a recent approval).
                    submissions = result.get('submissions', [])
                    if submissions:
                        approval_info['approval_date'] = self._original_approval_date(submissions)
                        latest_submission = max(submissions, key=lambda x: x.get('submission_status_date', ''))
                        approval_info['latest_action_date'] = latest_submission.get('submission_status_date', '')
                        approval_info['submission_type'] = latest_submission.get('submission_type', '')
                        approval_info['submission_status'] = latest_submission.get('submission_status', '')
                        
                        # Look for expedited review designations
                        for submission in submissions:
                            # Extract review priority
                            review_priority = submission.get('review_priority', '').lower()
                            if 'priority' in review_priority:
                                approval_info['priority_review'] = True
                            elif 'standard' in review_priority:
                                approval_info['priority_review'] = False
                            
                            # Look for other designations in submission data
                            submission_data = str(submission).lower()
                            approval_info['breakthrough'] = 'breakthrough' in submission_data
                            approval_info['fast_track'] = 'fast track' in submission_data
                            approval_info['accelerated'] = 'accelerated' in submission_data
                    
                    # Try to extract therapeutic area based on the drug name and indications
                    approval_info['therapeutic_area'] = self._classify_therapeutic_area(
                        approval_info['brand_name'], approval_info['generic_name']
                    )
                    
                    approvals.append(approval_info)
            
            # Cache the results
            with open(cache_file, 'w') as f:
                json.dump(approvals, f)
            mark_cache_fetched(cache_file)
            
            return approvals
            
        except Exception as e:
            logger.error(f"Error fetching drug approvals: {str(e)}")
            raise
    
    def _fetch_drug_approvals(self, company_name):
        """openFDA drugsfda approvals plus Purple Book biologics (CBER vaccines, gene therapies)."""
        self.approval_errors = []
        try:
            approvals = self._fetch_drugsfda_approvals(company_name)
        except Exception as e:
            logger.warning(f"openFDA drugsfda lookup failed: {e}")
            self.approval_errors.append('drugsfda')
            approvals = []
        try:
            biologics = self._fetch_purple_book_approvals(company_name)
        except Exception as e:
            self.approval_errors.append('purple_book')
            logger.warning(f"Purple Book lookup failed: {e}")
            biologics = []
        return self._merge_approvals(approvals, biologics)

    @staticmethod
    def _original_approval_date(submissions):
        """Earliest approved ORIG submission date (YYYYMMDD), else earliest approval of any kind."""
        approved = [x for x in submissions if (x.get('submission_status') or '').upper() == 'AP'
                    and x.get('submission_status_date')]
        orig = [x for x in approved if (x.get('submission_type') or '').upper() == 'ORIG']
        pool = orig or approved
        return min(x['submission_status_date'] for x in pool) if pool else ''

    # ------------------------------------------------------------------
    # Purple Book: all licensed biologics, including CBER products
    # (vaccines, gene and cell therapies) that openFDA drugsfda leaves out.
    # ------------------------------------------------------------------
    PURPLE_BOOK_DOWNLOADS = "https://purplebooksearch.fda.gov/index.cfm?event=downloads"
    _MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
               'september', 'october', 'november', 'december']

    @rate_limit(10)
    def _download(self, url, timeout=120):
        response = self._fetch_with_retry(url)
        if response is None or response.status_code != 200:
            raise RuntimeError(f"HTTP {getattr(response, 'status_code', 'error')} for {url}")
        return response

    def _latest_purple_book_url(self):
        html = self._download(self.PURPLE_BOOK_DOWNLOADS).text
        links = re.findall(r'https://www\.accessdata\.fda\.gov/drugsatfda_docs/PurpleBook/(\d{4})/'
                           r'purplebook-search-([A-Za-z]+)-data-download\.csv', html)
        ranked = [(int(y), self._MONTHS.index(m.lower()), y, m) for y, m in links if m.lower() in self._MONTHS]
        if not ranked:
            return None
        _, _, year, month = max(ranked)
        return (f"https://www.accessdata.fda.gov/drugsatfda_docs/PurpleBook/{year}/"
                f"purplebook-search-{month}-data-download.csv")

    def _purple_book_rows(self, max_age_days=30):
        """All products in the latest monthly Purple Book release (cached, shared by all companies)."""
        cache_file = os.path.join(self.cache_dir, 'purplebook_latest.csv')
        if cache_age_days(cache_file) >= max_age_days:
            url = self._latest_purple_book_url()
            if not url:
                logger.warning("Could not find a Purple Book data download link")
                return []
            text = self._download(url).content.decode('utf-8-sig', errors='replace')
            with open(cache_file, 'w', encoding='utf-8') as f:
                f.write(text)
            mark_cache_fetched(cache_file)
        with open(cache_file, encoding='utf-8') as f:
            rows = list(csv.reader(f))
        # Each monthly report has a "changes" table then the full product
        # list; both start with an 'N/R/U' header. The last one is the full list.
        headers = [i for i, r in enumerate(rows) if r and r[0].strip() == 'N/R/U']
        if not headers:
            return []
        header = [h.strip() for h in rows[headers[-1]]]
        return [dict(zip(header, r)) for r in rows[headers[-1] + 1:] if len(r) >= len(header) // 2]

    def _fetch_purple_book_approvals(self, company_name):
        """Licensed biologics (CDER and CBER) whose applicant is the company."""
        products = {}
        for row in self._purple_book_rows():
            if not sponsor_matches(row.get('Applicant', ''), company_name):
                continue
            if (row.get('Submission Type') or 'Original').strip() not in ('Original', ''):
                continue
            if (row.get('Licensure') or '').strip() != 'Licensed':
                continue
            bla = re.sub(r'\D', '', row.get('BLA Number', ''))
            brand = (row.get('Proprietary Name') or '').strip()
            key = (bla, brand.lower())
            if key in products:
                continue
            raw_date = (row.get('Approval Date') or row.get('Date of First Licensure') or '').strip()
            try:
                approval_date = datetime.strptime(raw_date, '%B %d, %Y').strftime('%Y-%m-%d')
            except ValueError:
                approval_date = raw_date
            products[key] = {
                'application_number': f"BLA{bla}",
                'application_type': 'BLA',
                'brand_name': brand,
                'generic_name': (row.get('Proper Name') or '').strip(),
                'dosage_form': (row.get('Dosage Form') or '').strip(),
                'route': (row.get('Route of Administration') or '').strip(),
                'marketing_status': (row.get('Marketing Status') or '').strip(),
                'approval_date': approval_date,
                'center': (row.get('Center') or '').strip(),
                'source': 'Purple Book',
                'therapeutic_area': self._classify_therapeutic_area(brand, row.get('Proper Name', '')),
            }
        return list(products.values())

    @staticmethod
    def _merge_approvals(primary, extra):
        """Add Purple Book products not already in the drugsfda list (matched by application number)."""
        seen = {re.sub(r'\D', '', a.get('application_number') or '') for a in primary}
        seen.discard('')
        merged = list(primary)
        for a in extra:
            num = re.sub(r'\D', '', a.get('application_number') or '')
            if num and num in seen:
                continue
            seen.add(num)
            merged.append(a)
        return merged

    def _classify_therapeutic_area(self, brand_name, generic_name):
        """
        Attempt to classify drug into therapeutic area based on name.
        
        Args:
            brand_name: Brand name of the drug
            generic_name: Generic name of the drug
            
        Returns:
            Therapeutic area classification or 'Unknown'
        """
        # Combine names for analysis
        combined = f"{brand_name} {generic_name}".lower()
        
        # Define therapeutic area keywords
        therapeutic_areas = {
            'Oncology': ['cancer', 'tumor', 'oncology', 'carcinoma', 'sarcoma', 'leukemia', 'lymphoma', 'myeloma'],
            'Neurology': ['alzheimer', 'parkinson', 'multiple sclerosis', 'epilepsy', 'seizure', 'neurology'],
            'Immunology': ['immun', 'antibody', 'rheumatoid', 'psoriasis', 'lupus'],
            'Cardiovascular': ['heart', 'cardio', 'hypertension', 'cholesterol', 'stroke'],
            'Infectious Disease': ['viral', 'bacteria', 'infection', 'hiv', 'antibiotic', 'antiviral'],
            'Metabolic Disorders': ['diabetes', 'obesity', 'metabolic'],
            'Respiratory': ['asthma', 'copd', 'respiratory', 'pulmonary'],
            'Rare Disease': ['orphan', 'rare'],
            'Psychiatry': ['depression', 'anxiety', 'schizophrenia', 'bipolar', 'psychiatric'],
            'Dermatology': ['skin', 'derma', 'psoriasis', 'eczema']
        }
        
        # Check for matches
        for area, keywords in therapeutic_areas.items():
            for keyword in keywords:
                if keyword in combined:
                    return area
        
        return 'Unknown'
    
    WARNING_LETTER_EXPORT = ("https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/"
                             "compliance-actions-and-activities/warning-letters/datatables-data")

    def _fetch_warning_letters(self, company_name, max_age_days=14):
        """
        FDA warning letters addressed to the company.

        Uses the spreadsheet export behind fda.gov's warning-letter search
        (the page itself is rendered client-side, so scraping it finds nothing).
        The search is full-text, so results are filtered to letters whose
        recipient is the company itself, not ones that merely mention it.

        Returns:
            List of {'date', 'title', 'company_name', 'issuing_office', 'is_closed', 'posted_date', 'source'}
        """
        logger.info(f"Fetching FDA warning letters for {company_name}")
        safe = re.sub(r'[^A-Za-z0-9_-]+', '_', company_name)
        cache_file = os.path.join(self.cache_dir, f"{safe}_warnings_v2.json")
        if cache_age_days(cache_file) < max_age_days:
            try:
                with open(cache_file, 'r') as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                pass

        params = {'search_api_fulltext': company_name, 'order': '', 'page': '', '_format': 'xlsx'}
        response = self._fetch_with_retry(self.WARNING_LETTER_EXPORT, params=params)
        if response is None or response.status_code != 200:
            raise RuntimeError(f"warning letter export failed ({getattr(response, 'status_code', 'no response')})")

        letters = []
        if response.content:
            df = pd.read_excel(io.BytesIO(response.content))
            for _, row in df.iterrows():
                recipient = str(row.get('Company Name') or '')
                if not sponsor_matches(recipient, company_name):
                    continue
                issued = pd.to_datetime(row.get('Letter Issue Date'), errors='coerce')
                posted = pd.to_datetime(row.get('Posted Date'), errors='coerce')
                letters.append({
                    'date': issued.strftime('%Y-%m-%d') if not pd.isna(issued) else None,
                    'posted_date': posted.strftime('%Y-%m-%d') if not pd.isna(posted) else None,
                    'title': str(row.get('Subject') or '').strip(),
                    'company_name': recipient.strip(),
                    'issuing_office': str(row.get('Issuing Office') or '').strip(),
                    'is_closed': not pd.isna(row.get('Closeout Letter')),
                    'source': 'fda.gov warning letters',
                })
        letters.sort(key=lambda x: x.get('date') or '', reverse=True)

        with open(cache_file, 'w') as f:
            json.dump(letters, f)
        mark_cache_fetched(cache_file)
        return letters

    def _fetch_clinical_holds(self, company_name, cik=None):
        """
        Clinical holds disclosed in the company's 8-K filings.

        FDA doesn't publish clinical holds, but companies must disclose
        material ones, so this searches SEC full-text search for 8-Ks that
        mention a clinical hold being placed or lifted (needs the CIK).

        Returns:
            List of holds: {'date_placed', 'program', 'is_resolved', 'date_lifted', 'partial', 'text', 'url', 'source'}
        """
        if not cik:
            logger.info("No CIK available; skipping clinical-hold search in SEC filings")
            return []
        return ClinicalHoldFetcher().fetch_holds(cik)

    def _fetch_recalls(self, company_name):
        """
        Fetch product recalls from FDA - FIXED BASED ON DEBUG LOGS.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            List of recall information
        """
        logger.info(f"Fetching product recalls for {company_name}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_recalls.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            try:
                cache_age = cache_age_days(cache_file)
                if cache_age < 30:
                    try:
                        with open(cache_file, 'r') as f:
                            return json.load(f)
                    except (json.JSONDecodeError, Exception) as e:
                        logger.warning(f"Error reading cache: {str(e)}. Fetching fresh data.")
            except OSError:
                logger.warning("Could not determine cache file age")
                
        try:
            # FIXED: From debug logs, we know only the drug/enforcement.json endpoint works
            # with the recalling_firm search parameter
            recalls = []
            
            # Only try the working endpoint
            url = f"{self.openfda_base_url}/drug/enforcement.json"
            params = {
                'search': f'recalling_firm:"{company_name}"',
                'limit': 50
            }
            
            response = self._fetch_openfda_data('drug/enforcement.json', params)
            
            if response and 'results' in response:
                for result in response.get('results', []):
                    recall = {
                        'recall_number': result.get('recall_number', ''),
                        'product_description': result.get('product_description', ''),
                        'reason_for_recall': result.get('reason_for_recall', ''),
                        'recall_initiation_date': result.get('recall_initiation_date', ''),
                        'status': result.get('status', ''),
                        'classification': result.get('classification', ''),
                        'code_info': result.get('code_info', '')
                    }
                    
                    # Add severity level based on classification
                    if 'classification' in recall:
                        class_txt = recall['classification']
                        
                        if 'Class I' in class_txt:
                            recall['severity'] = 'High'
                            recall['severity_score'] = 3
                        elif 'Class II' in class_txt:
                            recall['severity'] = 'Medium'
                            recall['severity_score'] = 2
                        elif 'Class III' in class_txt:
                            recall['severity'] = 'Low'
                            recall['severity_score'] = 1
                        else:
                            recall['severity'] = 'Unknown'
                            recall['severity_score'] = 0
                    
                    # Categorize recalls by type
                    reason = recall.get('reason_for_recall', '').lower()
                    
                    if any(term in reason for term in ['contamination', 'sterility', 'impurity']):
                        recall['category'] = 'Quality/Contamination'
                    elif any(term in reason for term in ['label', 'packaging', 'instructions']):
                        recall['category'] = 'Labeling/Packaging'
                    elif any(term in reason for term in ['adverse', 'side effect', 'safety']):
                        recall['category'] = 'Safety/Adverse Event'
                    elif any(term in reason for term in ['potency', 'specification', 'stability']):
                        recall['category'] = 'Potency/Specification'
                    else:
                        recall['category'] = 'Other'
                    
                    recalls.append(recall)
            
            # Cache results
            try:
                with open(cache_file, 'w') as f:
                    json.dump(recalls, f)
                mark_cache_fetched(cache_file)
            except Exception as e:
                logger.error(f"Error caching recalls: {str(e)}")
                
            return recalls
            
        except Exception as e:
            logger.error(f"Error fetching recalls: {str(e)}")
            # Cache empty result to prevent repeated failures
            try:
                with open(cache_file, 'w') as f:
                    json.dump([], f)
                mark_cache_fetched(cache_file)
            except Exception:
                pass
            return []
    
    def _fetch_complete_response_letters(self, company_name):
        """
        Fetch Complete Response Letters from openFDA's CRL transparency dataset
        (https://api.fda.gov/transparency/crl.json, published by FDA since 2025).

        Each record says whether the application was later approved
        ('approval_status': 'Approved') or is still unapproved.

        Args:
            company_name: Name of the biotech company

        Returns:
            List of CRL dicts (date, application_number, approval_status, ...)
        """
        logger.info(f"Fetching Complete Response Letters for {company_name}")

        cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_crls_v2.json")
        if cache_age_days(cache_file) < 7:
            try:
                with open(cache_file, 'r') as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError) as e:
                logger.warning(f"Error reading CRL cache: {e}. Fetching fresh data.")

        def query(name):
            data = self._fetch_openfda_data('transparency/crl.json', {
                'search': f'company_name:"{name}"',
                'limit': 100,
            })
            return data.get('results', []) if data else []

        results = query(company_name)

        # "Regeneron" won't phrase-match if the user typed a longer name the FDA
        # spells differently; retry with the distinctive first word, but only
        # keep companies whose name starts with it.
        first = company_name.split()[0] if company_name.split() else ''
        if not results and len(first) >= 5 and first.lower() != company_name.lower():
            results = [r for r in query(first)
                       if (r.get('company_name') or '').lower().startswith(first.lower())]

        crls = []
        seen = set()
        for r in results:
            app = r.get('application_number')
            app = app[0] if isinstance(app, list) and app else app
            key = (app, r.get('letter_date'))
            if key in seen:
                continue
            seen.add(key)
            date = r.get('letter_date') or ''
            try:
                iso_date = datetime.strptime(date, '%m/%d/%Y').strftime('%Y-%m-%d')
            except ValueError:
                iso_date = date
            crls.append({
                'date': iso_date,
                'application_number': app,
                'approval_status': r.get('approval_status'),
                'is_resolved': (r.get('approval_status') or '').lower() == 'approved',
                'letter_type': r.get('letter_type'),
                'company_name': r.get('company_name'),
                'file_name': r.get('file_name'),
            })
        crls.sort(key=lambda c: c['date'], reverse=True)

        try:
            with open(cache_file, 'w') as f:
                json.dump(crls, f)
            mark_cache_fetched(cache_file)
        except OSError as e:
            logger.error(f"Error caching CRLs: {e}")

        return crls

    def _fetch_upcoming_fda_dates(self, company_name, cik=None):
        """
        PDUFA goal dates the company disclosed in 8-K press releases (last 2 years).

        FDA doesn't publish goal dates, so sponsor disclosures are the
        primary free source. Past dates are kept too (catalyst history).

        Returns:
            [{'date', 'drug_name', 'event_type', 'date_approximate', 'text', 'url', 'source', ...}]
        """
        if not cik:
            logger.info("No CIK available; skipping PDUFA date search in SEC filings")
            return []
        return PDUFAFetcher().fetch_pdufa_dates(cik)

    FEDERAL_REGISTER_URL = "https://www.federalregister.gov/api/v1/documents.json"

    @rate_limit(30)
    def _federal_register_search(self, term, since):
        params = {
            'conditions[agencies][]': 'food-and-drug-administration',
            'conditions[type][]': 'NOTICE',
            'conditions[term]': term,
            'conditions[publication_date][gte]': since,
            'per_page': 50,
            'order': 'newest',
            'fields[]': ['title', 'publication_date', 'abstract', 'html_url', 'document_number', 'dates',
                         'raw_text_url'],
        }
        response = self.session.get(self.FEDERAL_REGISTER_URL, params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json().get('results', []) or []

    @staticmethod
    def parse_adcomm_notice(notice, company_name):
        """
        One advisory-committee meeting notice -> catalyst dict, or None if the
        company isn't the subject (VRBPAC strain-selection meetings, etc.).

        Notices say e.g. "The committee will discuss the Biologics License
        Application (BLA) 125781 from Sarepta Therapeutics, Inc. for
        delandistrogene moxeparvovec with the requested indication ..."
        """
        abstract = re.sub(r'\s+', ' ', (notice.get('abstract') or '') + ' ' + (notice.get('agenda') or ''))
        first = (re.findall(r'[A-Za-z0-9]+', company_name or '') or [''])[0]
        if not first or not re.search(r'\b' + re.escape(first), abstract, re.I):
            return None

        drug = None
        stop = r'(?=\s+with\b|\s+for the\b|\s+to prevent\b|\s+in\s|\s*\(|[,.;]|$)'
        not_product = r'(?!(?:the\s+)?(?:proposed\s+)?(?:treatment|prevention|use|indication|patients|adults)\b)'
        patterns = (
            # "... sBLA 125387, aflibercept solution for intravitreal injection, submitted by Regeneron ..."
            (r'application\s*(?:\([A-Za-z]+\))?\s*\d+,\s+(?:for\s+)?([^,;(]{3,120})(?:\s*\([^)]*\))?[^,;]{0,60}?,\s+(?:submitted|sponsored)\s+by\s+([^,;]{2,80})', 2, 1),
            # "... NDA 215887, for tofersen (BIIB067) intrathecal injection, submitted by Biogen Inc., ..."
            (r'\bfor\s+' + not_product + r'([^,;(]{3,120})(?:\s*\([^)]*\))?[^,;]{0,60}?,\s+(?:submitted|sponsored)\s+by\s+([^,;]{2,80})', 2, 1),
            # "... BLA 125781 from Sarepta Therapeutics, Inc. for delandistrogene moxeparvovec with ..."
            # "... an EUA request by Novavax for a vaccine to prevent COVID-19 ..."
            (r'\b(?:from|by)\s+(.{2,80}?)\s+for\s+(?:an?\s+|the\s+)?' + not_product + r'(.+?)' + stop, 1, 2),
        )
        for rx, company_group, drug_group in patterns:
            for m in re.finditer(rx, abstract):
                if sponsor_matches(m.group(company_group), company_name):
                    drug = re.sub(r'\s*\(.*$', '', m.group(drug_group)).strip()
                    for _ in range(4):   # "aflibercept solution for intravitreal injection" -> "aflibercept"
                        drug = re.sub(r'\s+(?:solution|injection|tablets?|capsules?|suspension|lipid complex|intrathecal|intravenous|subcutaneous|intravitreal|oral|for\s.*)$', '', drug, flags=re.I).strip()
                    if drug.lower() in ('vaccine', 'a vaccine', 'the vaccine'):
                        target = re.search(r'\bto prevent\s+([A-Za-z0-9-]+)', abstract[m.end():m.end() + 80])
                        drug = f"{target.group(1)} vaccine" if target else drug
                    break
            if drug:
                break
        if drug is None:
            # "... the EUA of the Moderna COVID-19 mRNA vaccine to include ..."
            m = re.search(r'\b(?:of|for|on)\s+(?:the\s+)?(' + re.escape(first) + r'[^,.;]{0,60}?)(?=\s+to\b|\s+for\b|[,.;])',
                          abstract, re.I)
            if not m:
                return None
            drug = m.group(1).strip()

        when = None
        dates_text = notice.get('dates') or abstract
        dm = re.search(r'\b(January|February|March|April|May|June|July|August|September|October|November|December)'
                       r'\s+(\d{1,2})(?:\s*(?:,|and|-|through)\s*(?:[A-Z][a-z]+\s+)?\d{1,2})?,\s*(20\d\d)', dates_text)
        if dm:
            try:
                when = datetime.strptime(f"{dm.group(1)} {dm.group(2)} {dm.group(3)}", '%B %d %Y').strftime('%Y-%m-%d')
            except ValueError:
                when = None
        if not when:
            return None
        committee = (notice.get('title') or '').split(';')[0].strip()
        return {
            'date': when,
            'drug_name': drug[:80],
            'event_type': 'Advisory Committee',
            'committee': committee,
            'indication': '',
            'date_approximate': False,
            'text': abstract[:400],
            'url': notice.get('html_url', ''),
            'source': 'Federal Register',
            'drug_identified': True,
        }

    def _fetch_advisory_committee_meetings(self, company_name, years=5, max_age_days=7):
        """
        FDA advisory committee meetings about the company's products.

        Uses the Federal Register API (free, no key): FDA must publish each
        meeting notice at least 15 days ahead (21 CFR 14.20), and the abstract
        names the applicant and product.

        Returns:
            List of {'date', 'drug_name', 'event_type': 'Advisory Committee', 'committee', 'url', ...}
        """
        safe = re.sub(r'[^A-Za-z0-9_-]+', '_', company_name)
        cache_file = os.path.join(self.cache_dir, f"{safe}_adcomm_v8.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r') as f:
                return json.load(f)

        first = (re.findall(r'[A-Za-z0-9]+', company_name) or [company_name])[0]
        since = (datetime.now() - timedelta(days=365 * years)).strftime('%Y-%m-%d')
        notices = self._federal_register_search(f'"advisory committee" "notice of meeting" {first}', since)
        meetings, seen = [], set()
        for notice in notices:
            item = self.parse_adcomm_notice(notice, company_name)
            if item is None and notice.get('raw_text_url'):
                # Details are often only in the notice's "Agenda:" section
                try:
                    text = self._download(notice['raw_text_url']).text
                    i = text.find('Agenda')
                    if i >= 0:
                        item = self.parse_adcomm_notice(dict(notice, agenda=text[i:i + 1500]), company_name)
                except Exception as e:
                    logger.debug(f"Could not read {notice.get('raw_text_url')}: {e}")
            if item and (item['date'], item['drug_name'].lower()) not in seen:
                seen.add((item['date'], item['drug_name'].lower()))
                meetings.append(item)
        meetings.sort(key=lambda x: x['date'])

        with open(cache_file, 'w') as f:
            json.dump(meetings, f)
        mark_cache_fetched(cache_file)
        return meetings

    def _fetch_orphan_drug_designations(self, company_name):
        """
        Fetch orphan drug designations for a company.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            List of orphan drug designations
        """
        logger.info(f"Fetching orphan drug designations for {company_name}")
        
        # Check cache first
        cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_orphan.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            try:
                cache_age = cache_age_days(cache_file)
                if cache_age < 30:
                    try:
                        with open(cache_file, 'r') as f:
                            return json.load(f)
                    except (json.JSONDecodeError, Exception) as e:
                        logger.warning(f"Error reading cache: {str(e)}. Fetching fresh data.")
            except OSError:
                logger.warning("Could not determine cache file age")
        
        # Would require scraping FDA orphan drug database
        logger.info(f"No direct FDA API for orphan drug designations exists. To implement a full solution, "
                  "scraping the FDA orphan drug database would be required.")
        
        orphan_drugs = []
        
        # Cache the results
        try:
            with open(cache_file, 'w') as f:
                json.dump(orphan_drugs, f)
            mark_cache_fetched(cache_file)
        except Exception as e:
            logger.error(f"Error caching orphan drug designations: {str(e)}")
        
        return orphan_drugs
    
    def _calculate_regulatory_score(self, regulatory_data, config=None):
        """
        Calculate a regulatory risk score based on FDA events.
        
        Args:
            regulatory_data: Collected regulatory data
            config: Configuration with penalty values (optional)
            
        Returns:
            Numerical score and explanation
        """
        # Use default penalties if no config provided
        penalties = self.default_penalties
        if config and 'regulatory' in config:
            penalties.update(config['regulatory'])
        
        # Start with neutral score
        base_score = 70  # Start with moderately positive score
        penalty_explanations = []
        positive_factors = []
        
        # Negative factors
        
        # Warning letters
        warning_letters = regulatory_data.get('warning_letters', [])
        warning_count = len(warning_letters)
        if warning_count > 0:
            # Calculate weighted penalty based on severity
            high_severity = sum(1 for w in warning_letters if w.get('severity') == 'High')
            med_severity = sum(1 for w in warning_letters if w.get('severity') == 'Medium')
            low_severity = sum(1 for w in warning_letters if w.get('severity') == 'Low')
            
            weighted_penalty = (high_severity * 1.5 + med_severity * 1.0 + low_severity * 0.5) * penalties['warning_letter']
            
            base_score += weighted_penalty  # Penalty is negative
            penalty_explanations.append(f"{warning_count} FDA warning letter(s): {weighted_penalty:.1f} points")
        
        # Clinical holds
        hold_count = len(regulatory_data.get('clinical_holds', []))
        if hold_count > 0:
            hold_penalty = penalties['clinical_hold'] * hold_count
            base_score += hold_penalty  # Penalty is negative
            penalty_explanations.append(f"{hold_count} clinical hold(s): {hold_penalty} points")
        
        # Complete Response Letters
        crl_count = len(regulatory_data.get('complete_response_letters', []))
        if crl_count > 0:
            crl_penalty = penalties['crl'] * crl_count
            base_score += crl_penalty  # Penalty is negative
            penalty_explanations.append(f"{crl_count} Complete Response Letter(s): {crl_penalty} points")
        
        # Recalls - weighted by severity
        recalls = regulatory_data.get('recalls', [])
        recall_count = len(recalls)
        if recall_count > 0:
            # Calculate weighted penalty based on severity
            weighted_penalty = 0
            for recall in recalls:
                severity_score = recall.get('severity_score', 2)  # Default to medium
                weighted_penalty += penalties['recall'] * (severity_score / 2.0)
                
            base_score += weighted_penalty  # Penalty is negative
            penalty_explanations.append(f"{recall_count} product recall(s): {weighted_penalty:.1f} points")
        
        # Calculate positive factors
        
        # Drug approvals
        approvals = regulatory_data.get('drug_approvals', [])
        approval_count = len(approvals)
        if approval_count > 0:
            # Give points for recent approvals (within last 5 years)
            recent_approvals = 0
            for approval in approvals:
                try:
                    approval_date = approval.get('approval_date', '')
                    if approval_date:
                        date_obj = datetime.strptime(approval_date, '%Y%m%d')
                        if (datetime.now() - date_obj).days < 5 * 365:
                            recent_approvals += 1
                except Exception:
                    pass
            
            approval_points = min(30, recent_approvals * self.positive_weights['approval'])
            base_score += approval_points
            positive_factors.append(f"{recent_approvals} recent drug approval(s): +{approval_points} points")
        
        # Expedited approvals
        breakthrough_count = sum(1 for a in approvals if a.get('breakthrough', False))
        if breakthrough_count > 0:
            points = breakthrough_count * self.positive_weights['breakthrough']
            base_score += points
            positive_factors.append(f"{breakthrough_count} breakthrough designation(s): +{points} points")
            
        fast_track_count = sum(1 for a in approvals if a.get('fast_track', False))
        if fast_track_count > 0:
            points = fast_track_count * self.positive_weights['fast_track']
            base_score += points
            positive_factors.append(f"{fast_track_count} fast track designation(s): +{points} points")
        
        # Orphan drug designations
        orphan_count = len(regulatory_data.get('orphan_drug_designations', []))
        if orphan_count > 0:
            points = min(10, orphan_count * self.positive_weights['orphan_drug'])
            base_score += points
            positive_factors.append(f"{orphan_count} orphan drug designation(s): +{points} points")
        
        # Ensure score stays within 0-100 range
        final_score = max(0, min(100, base_score))
        
        return {
            'score': final_score,
            'explanations': penalty_explanations + positive_factors,
            'positive_factors': positive_factors,
            'warning_factors': penalty_explanations
        }
    
    def fetch_regulatory_info(self, company_name, cik=None):
        """
        Fetch comprehensive regulatory information for a biotech company.

        Args:
            company_name: Name of the biotech company
            cik: SEC CIK (optional; enables the clinical-hold search in 8-K filings)
            
        Returns:
            Dictionary of regulatory information and metrics
        """
        logger.info(f"Fetching regulatory info for {company_name}")
        
        try:
            # Check cache
            cache_file = os.path.join(self.cache_dir, f"{company_name.replace(' ', '_')}_{cik or 'nocik'}_regulatory_v5.json")
            cache_age = float('inf')
            
            if os.path.exists(cache_file):
                try:
                    cache_age = cache_age_days(cache_file)
                    if cache_age < 7:  # Use cache if less than 7 days old
                        try:
                            with open(cache_file, 'r') as f:
                                return json.load(f)
                        except (json.JSONDecodeError, Exception) as e:
                            logger.warning(f"Error reading cache: {str(e)}. Fetching fresh data.")
                except OSError:
                    logger.warning("Could not determine cache file age")
            
            # Fetch various regulatory data with proper error handling
            # Use try/except for each fetch to continue even if one fails
            
            drug_approvals = []
            warning_letters = []
            clinical_holds = []
            recalls = []
            crls = []
            upcoming_dates = []
            adcomm_meetings = []
            orphan_drugs = []
            
            failed_sources = []
            try:
                drug_approvals = self._fetch_drug_approvals(company_name)
                failed_sources += [f"approvals:{e}" for e in getattr(self, 'approval_errors', [])]
            except Exception as e:
                failed_sources.append('approvals')
                logger.error(f"Error fetching drug approvals: {str(e)}")
            
            try:
                warning_letters = self._fetch_warning_letters(company_name)
            except Exception as e:
                failed_sources.append('warning_letters')
                logger.error(f"Error fetching warning letters: {str(e)}")
            
            try:
                clinical_holds = self._fetch_clinical_holds(company_name, cik)
            except Exception as e:
                failed_sources.append('clinical_holds')
                logger.error(f"Error fetching clinical holds: {str(e)}")
            
            try:
                recalls = self._fetch_recalls(company_name)
            except Exception as e:
                logger.error(f"Error fetching recalls: {str(e)}")
            
            try:
                crls = self._fetch_complete_response_letters(company_name)
            except Exception as e:
                logger.error(f"Error fetching complete response letters: {str(e)}")
            
            try:
                upcoming_dates = self._fetch_upcoming_fda_dates(company_name, cik)
            except Exception as e:
                failed_sources.append('pdufa_dates')
                logger.error(f"Error fetching upcoming FDA dates: {str(e)}")
            
            try:
                adcomm_meetings = self._fetch_advisory_committee_meetings(company_name)
            except Exception as e:
                failed_sources.append('advisory_committees')
                logger.error(f"Error fetching advisory committee meetings: {str(e)}")
            
            try:
                orphan_drugs = self._fetch_orphan_drug_designations(company_name)
            except Exception as e:
                logger.error(f"Error fetching orphan drug designations: {str(e)}")
            
            # Compile the regulatory data
            regulatory_data = {
                'company_name': company_name,
                'drug_approvals': drug_approvals,
                'warning_letters': warning_letters,
                'clinical_holds': clinical_holds,
                'recalls': recalls,
                'complete_response_letters': crls,
                # PDUFA goal dates and advisory-committee meetings form one catalyst list
                'upcoming_fda_dates': sorted(list(upcoming_dates) + list(adcomm_meetings),
                                             key=lambda x: x.get('date') or ''),
                'advisory_committee_meetings': adcomm_meetings,
                'orphan_drug_designations': orphan_drugs,
                'approval_count': len(drug_approvals),
                'warning_letter_count': len(warning_letters),
                'clinical_hold_count': len(clinical_holds),
                'recall_count': len(recalls),
                'crl_count': len(crls),
                'failed_sources': failed_sources,
                'fetch_date': datetime.now().isoformat()
            }
            
            # Calculate additional metrics with error handling
            try:
                regulatory_data['regulatory_score'] = self._calculate_regulatory_score(regulatory_data)
            except Exception as e:
                logger.error(f"Error calculating regulatory score: {str(e)}")
                regulatory_data['regulatory_score'] = {'score': 50, 'explanations': ["Error calculating score"]}
            
            try:
                regulatory_data['therapeutic_areas'] = self._analyze_therapeutic_areas(drug_approvals)
            except Exception as e:
                logger.error(f"Error analyzing therapeutic areas: {str(e)}")
                regulatory_data['therapeutic_areas'] = {}
            
            try:
                regulatory_data['approval_metrics'] = self._analyze_approval_history(drug_approvals)
            except Exception as e:
                logger.error(f"Error analyzing approval history: {str(e)}")
                regulatory_data['approval_metrics'] = {}
            
            try:
                regulatory_data['approval_pathways'] = self._analyze_approval_pathways(drug_approvals)
            except Exception as e:
                logger.error(f"Error analyzing approval pathways: {str(e)}")
                regulatory_data['approval_pathways'] = {}
            
            try:
                regulatory_data['regulatory_timeline'] = self._generate_regulatory_timeline(regulatory_data)
            except Exception as e:
                logger.error(f"Error generating regulatory timeline: {str(e)}")
                regulatory_data['regulatory_timeline'] = []
            
            # Cache the results
            try:
                with open(cache_file, 'w') as f:
                    json.dump(regulatory_data, f)
                mark_cache_fetched(cache_file)
            except Exception as e:
                logger.error(f"Error caching regulatory data: {str(e)}")
            
            return regulatory_data
            
        except Exception as e:
            logger.error(f"Error fetching regulatory info for {company_name}: {str(e)}")
            # Return partial data if available
            return {
                'company_name': company_name,
                'error': str(e),
                'fetch_date': datetime.now().isoformat(),
                'drug_approvals': [],
                'warning_letters': [],
                'clinical_holds': [],
                'recalls': [],
                'complete_response_letters': [],
                'approval_count': 0,
                'warning_letter_count': 0,
                'clinical_hold_count': 0,
                'recall_count': 0,
                'crl_count': 0,
                'regulatory_score': {'score': 50, 'explanations': ["Error fetching complete data"]}
            }
    
    def _analyze_therapeutic_areas(self, drug_approvals):
        """
        Analyze drug approvals by therapeutic area.
        
        Args:
            drug_approvals: List of drug approval data
            
        Returns:
            Dictionary with therapeutic area analysis
        """
        # Count approvals by therapeutic area
        area_counts = {}
        
        for approval in drug_approvals:
            area = approval.get('therapeutic_area', 'Unknown')
            if area not in area_counts:
                area_counts[area] = 0
            area_counts[area] += 1
        
        # Calculate percentages
        total = len(drug_approvals) if drug_approvals else 1  # Avoid division by zero
        area_percentages = {area: (count / total) * 100 for area, count in area_counts.items()}
        
        # Find primary therapeutic areas (>20% of approvals)
        primary_areas = [area for area, percentage in area_percentages.items() if percentage >= 20]
        
        return {
            'area_counts': area_counts,
            'area_percentages': area_percentages,
            'primary_areas': primary_areas,
            'total_approvals': total
        }
    
    def _analyze_approval_history(self, drug_approvals):
        """
        Analyze historical drug approval patterns.
        
        Args:
            drug_approvals: List of drug approval data
            
        Returns:
            Dictionary with approval history metrics
        """
        # Group approvals by year
        approvals_by_year = {}
        
        for approval in drug_approvals:
            try:
                approval_date = approval.get('approval_date', '')
                if approval_date:
                    year = approval_date[:4]  # First 4 characters should be year
                    if year not in approvals_by_year:
                        approvals_by_year[year] = 0
                    approvals_by_year[year] += 1
            except Exception:
                # Skip approvals with invalid dates
                continue
        
        # Calculate annual approval rate
        years = sorted(approvals_by_year.keys())
        if len(years) >= 2:
            earliest_year = int(years[0])
            latest_year = int(years[-1])
            year_span = latest_year - earliest_year + 1
            total_approvals = sum(approvals_by_year.values())
            annual_rate = total_approvals / year_span
        else:
            annual_rate = len(drug_approvals)  # Default if insufficient data
        
        # Calculate 5-year trend
        current_year = datetime.now().year
        last_5_years = [str(y) for y in range(current_year - 4, current_year + 1)]
        approvals_5y = [approvals_by_year.get(year, 0) for year in last_5_years]
        
        # Determine trend direction
        if len(approvals_5y) >= 3:
            if approvals_5y[-1] > approvals_5y[-2] and approvals_5y[-2] > approvals_5y[-3]:
                trend = 'increasing'
            elif approvals_5y[-1] < approvals_5y[-2] and approvals_5y[-2] < approvals_5y[-3]:
                trend = 'decreasing'
            else:
                trend = 'stable'
        else:
            trend = 'insufficient data'
        
        return {
            'approvals_by_year': approvals_by_year,
            'annual_approval_rate': annual_rate,
            'five_year_approvals': approvals_5y,
            'trend': trend
        }
    
    def _analyze_approval_pathways(self, drug_approvals):
        """
        Analyze approval pathways used by the company.
        
        Args:
            drug_approvals: List of drug approval data
            
        Returns:
            Dictionary with approval pathway metrics
        """
        # Count by application type
        app_types = {}
        for approval in drug_approvals:
            app_type = approval.get('application_type', 'Unknown')
            if app_type not in app_types:
                app_types[app_type] = 0
            app_types[app_type] += 1
        
        # Count expedited programs
        expedited = {
            'breakthrough': sum(1 for a in drug_approvals if a.get('breakthrough', False)),
            'fast_track': sum(1 for a in drug_approvals if a.get('fast_track', False)),
            'accelerated': sum(1 for a in drug_approvals if a.get('accelerated', False)),
            'priority_review': sum(1 for a in drug_approvals if a.get('priority_review', False))
        }
        
        # Calculate expedited percentage
        total = len(drug_approvals) if drug_approvals else 1
        any_expedited = sum(1 for a in drug_approvals if any([
            a.get('breakthrough', False),
            a.get('fast_track', False),
            a.get('accelerated', False),
            a.get('priority_review', False)
        ]))
        
        expedited_percentage = (any_expedited / total) * 100
        
        return {
            'application_types': app_types,
            'expedited_programs': expedited,
            'expedited_percentage': expedited_percentage
        }
    
    def _generate_regulatory_timeline(self, regulatory_data):
        """
        Generate a timeline of regulatory events and upcoming dates.
        
        Args:
            regulatory_data: Comprehensive regulatory data
            
        Returns:
            List of timeline events in chronological order
        """
        timeline = []
        
        # Add drug approvals to timeline
        for approval in regulatory_data.get('drug_approvals', []):
            try:
                approval_date = approval.get('approval_date', '')
                if approval_date:
                    timeline.append({
                        'date': approval_date,
                        'type': 'approval',
                        'description': f"FDA approved {approval.get('brand_name', 'drug')} ({approval.get('generic_name', '')})",
                        'details': approval
                    })
            except Exception:
                continue
        
        # Add recalls to timeline
        for recall in regulatory_data.get('recalls', []):
            try:
                recall_date = recall.get('recall_initiation_date', '')
                if recall_date:
                    timeline.append({
                        'date': recall_date,
                        'type': 'recall',
                        'description': f"Product recall: {recall.get('product_description', 'Product')}",
                        'details': recall
                    })
            except Exception:
                continue
                
        # Add warning letters to timeline
        for warning in regulatory_data.get('warning_letters', []):
            try:
                warning_date = warning.get('date', '')
                if warning_date:
                    timeline.append({
                        'date': warning_date,
                        'type': 'warning_letter',
                        'description': f"FDA issued warning letter: {warning.get('title', 'Warning Letter')}",
                        'details': warning
                    })
            except Exception:
                continue
        
        # Add upcoming FDA dates
        for upcoming in regulatory_data.get('upcoming_fda_dates', []):
            try:
                due_date = upcoming.get('date', '')
                if due_date:
                    timeline.append({
                        'date': due_date,
                        'type': 'upcoming',
                        'description': f"Upcoming {upcoming.get('event_type', 'FDA decision')} for {upcoming.get('drug_name', 'drug')}",
                        'details': upcoming
                    })
            except Exception:
                continue
        
        # Add advisory committee meetings
        for meeting in regulatory_data.get('advisory_committee_meetings', []):
            try:
                meeting_date = meeting.get('date', '')
                if meeting_date:
                    timeline.append({
                        'date': meeting_date,
                        'type': 'adcomm',
                        'description': f"Advisory Committee Meeting: {meeting.get('title', 'AdComm Meeting')}",
                        'details': meeting
                    })
            except Exception:
                continue
        
        # Sort timeline by date (past events first, then future events)
        try:
            timeline.sort(key=lambda x: x['date'])
        except Exception:
            pass  # Skip sorting if date formats are inconsistent

        return timeline
        
        
    def get_company_therapeutic_focus(self, company_name):
        """
        Determine a company's therapeutic focus areas based on regulatory history.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            Dictionary with therapeutic focus information
        """
        # Get regulatory data
        regulatory_data = self.fetch_regulatory_info(company_name)
        
        # Get therapeutic area analysis
        therapeutic_areas = regulatory_data.get('therapeutic_areas', {})
        
        # Get primary focus areas
        primary_areas = therapeutic_areas.get('primary_areas', [])
        area_percentages = therapeutic_areas.get('area_percentages', {})
        
        # Determine company focus
        if primary_areas:
            focus = primary_areas
        else:
            # If no clear primary areas, get top 2 by percentage
            sorted_areas = sorted(area_percentages.items(), key=lambda x: x[1], reverse=True)
            focus = [area for area, _ in sorted_areas[:2] if area != 'Unknown']
        
        return {
            'company_name': company_name,
            'primary_focus': focus,
            'all_therapeutic_areas': area_percentages
        }
    
    def analyze_regulatory_risks(self, company_name):
        """
        Perform a detailed regulatory risk assessment for a company.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            Dictionary with detailed risk assessment
        """
        # Get regulatory data
        regulatory_data = self.fetch_regulatory_info(company_name)
        
        # Identify risk factors
        risk_factors = []
        
        # Warning letters
        warning_letters = regulatory_data.get('warning_letters', [])
        if warning_letters:
            try:
                recent_warnings = [w for w in warning_letters if w.get('date', '') >= (datetime.now() - timedelta(days=365*2)).strftime('%Y-%m-%d')]
                if recent_warnings:
                    risk_factors.append({
                        'type': 'warning_letters',
                        'severity': 'high' if len(recent_warnings) > 1 else 'medium',
                        'description': f"{len(recent_warnings)} warning letters in past 2 years"
                    })
            except Exception as e:
                logger.error(f"Error processing warning letters for risk assessment: {str(e)}")
        
        # Recalls
        recalls = regulatory_data.get('recalls', [])
        if recalls:
            try:
                recent_recalls = [r for r in recalls if r.get('recall_initiation_date', '') >= (datetime.now() - timedelta(days=365*2)).strftime('%Y%m%d')]
                high_severity_recalls = [r for r in recent_recalls if r.get('severity', '') == 'High']
                
                if high_severity_recalls:
                    risk_factors.append({
                        'type': 'high_severity_recalls',
                        'severity': 'high',
                        'description': f"{len(high_severity_recalls)} Class I recalls in past 2 years"
                    })
                elif recent_recalls:
                    risk_factors.append({
                        'type': 'recalls',
                        'severity': 'medium',
                        'description': f"{len(recent_recalls)} recalls in past 2 years"
                    })
            except Exception as e:
                logger.error(f"Error processing recalls for risk assessment: {str(e)}")
        
        # Clinical holds
        if regulatory_data.get('clinical_hold_count', 0) > 0:
            risk_factors.append({
                'type': 'clinical_holds',
                'severity': 'high',
                'description': f"{regulatory_data['clinical_hold_count']} clinical holds"
            })
        
        # Complete Response Letters
        if regulatory_data.get('crl_count', 0) > 0:
            risk_factors.append({
                'type': 'crls',
                'severity': 'high',
                'description': f"{regulatory_data['crl_count']} Complete Response Letters"
            })
        
        # Determine overall risk level
        high_risks = sum(1 for r in risk_factors if r['severity'] == 'high')
        medium_risks = sum(1 for r in risk_factors if r['severity'] == 'medium')
        
        if high_risks >= 2:
            risk_level = 'High'
            risk_score = min(100, 70 + high_risks * 15)
        elif high_risks == 1 or medium_risks >= 2:
            risk_level = 'Medium'
            risk_score = 40 + high_risks * 15 + medium_risks * 10
        elif medium_risks == 1:
            risk_level = 'Low-Medium'
            risk_score = 30 + medium_risks * 10
        elif risk_factors:
            risk_level = 'Low'
            risk_score = 20
        else:
            risk_level = 'Minimal'
            risk_score = 10
        
        return {
            'company_name': company_name,
            'risk_level': risk_level,
            'risk_score': risk_score,
            'risk_factors': risk_factors,
            'regulatory_score': regulatory_data.get('regulatory_score', {}).get('score', 0)
        }
    
    def generate_upcoming_catalysts(self, company_name):
        """
        Generate a list of upcoming regulatory catalysts for a company.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            List of upcoming catalysts
        """
        # Get regulatory data
        regulatory_data = self.fetch_regulatory_info(company_name)
        
        catalysts = []
        
        # Add upcoming FDA dates
        for date_item in regulatory_data.get('upcoming_fda_dates', []):
            catalysts.append({
                'type': 'pdufa_date',
                'date': date_item.get('date', ''),
                'description': f"{date_item.get('event_type', 'FDA decision')} for {date_item.get('drug_name', '')}",
                'impact': 'high' if date_item.get('event_type', '').lower() in ['pdufa', 'bla', 'nda'] else 'medium'
            })
        
        # Add upcoming advisory committee meetings
        for meeting in regulatory_data.get('advisory_committee_meetings', []):
            catalysts.append({
                'type': 'adcomm',
                'date': meeting.get('date', ''),
                'description': f"Advisory Committee Meeting: {meeting.get('title', '')}",
                'impact': 'high'
            })
        
        # Sort by date
        try:
            catalysts.sort(key=lambda x: x['date'])
        except Exception as e:
            logger.error(f"Error sorting catalysts: {str(e)}")
        
        return {
            'company_name': company_name,
            'catalysts': catalysts
        }
    
    def get_approval_success_metrics(self, company_name):
        """
        Calculate historical approval success metrics for a company.
        
        Args:
            company_name: Name of the biotech company
            
        Returns:
            Dictionary with approval success metrics
        """
        # Get regulatory data
        regulatory_data = self.fetch_regulatory_info(company_name)
        
        # Get approval metrics
        approval_metrics = regulatory_data.get('approval_metrics', {})
        
        # Get approval pathways
        approval_pathways = regulatory_data.get('approval_pathways', {})
        
        # Calculate success scores
        approval_rate = approval_metrics.get('annual_approval_rate', 0)
        expedited_percentage = approval_pathways.get('expedited_percentage', 0)
        
        # Compare to industry averages (these are placeholders)
        industry_avg_rate = 1.2  # Average approvals per year
        industry_avg_expedited = 30  # 30% of programs use expedited pathways
        
        return {
            'company_name': company_name,
            'annual_approval_rate': approval_rate,
            'industry_avg_approval_rate': industry_avg_rate,
            'relative_approval_performance': approval_rate / industry_avg_rate if industry_avg_rate > 0 else 0,
            'expedited_pathway_percentage': expedited_percentage,
            'industry_avg_expedited': industry_avg_expedited,
            'approval_trend': approval_metrics.get('trend', 'stable')
        }

# If run directly, test the module with a sample company
if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(level=logging.INFO)
    
    # Create fetcher
    fetcher = FDADataFetcher()
    
    # Test fetcher with a sample company
    company_name = "Biogen"
    regulatory_info = fetcher.fetch_regulatory_info(company_name)
    
    # Save results to file
    with open(f"{company_name}_regulatory_info.json", "w") as f:
        json.dump(regulatory_info, f, indent=2)
    
    print(f"Saved regulatory information for {company_name} to {company_name}_regulatory_info.json")
    
    # Print key metrics
    print(f"\nRegulatory Profile for {company_name}:")
    print("-" * 50)
    print(f"Drug Approvals: {regulatory_info.get('approval_count', 0)}")
    print(f"Warning Letters: {regulatory_info.get('warning_letter_count', 0)}")
    print(f"Clinical Holds: {regulatory_info.get('clinical_hold_count', 0)}")
    print(f"Product Recalls: {regulatory_info.get('recall_count', 0)}")
    
    # Print therapeutic focus
    therapeutic_areas = regulatory_info.get('therapeutic_areas', {})
    if 'primary_areas' in therapeutic_areas:
        print(f"\nTherapeutic Focus: {', '.join(therapeutic_areas['primary_areas'])}")
    
    # Print regulatory score
    reg_score = regulatory_info.get('regulatory_score', {})
    if 'score' in reg_score:
        print(f"\nRegulatory Score: {reg_score['score']:.1f}/100")
        
    # Print upcoming catalysts
    upcoming_dates = regulatory_info.get('upcoming_fda_dates', [])
    if upcoming_dates:
        print("\nUpcoming FDA Dates:")
        for date_info in upcoming_dates:
            print(f"- {date_info.get('date')}: {date_info.get('event_type')} for {date_info.get('drug_name')}")
    
    # Generate and print risk assessment
    risk_assessment = fetcher.analyze_regulatory_risks(company_name)
    print(f"\nRegulatory Risk Level: {risk_assessment.get('risk_level')}")
        
        # Add warning letters to timeline
    for warning in regulatory_info.get('warning_letters', []):
            try:
                warning_date = warning.get('date', '')
                if warning_date:
                    timeline_events.append({
                        'date': warning_date,
                        'type': 'warning_letter',
                        'description': f"FDA issued warning letter: {warning.get('title', 'Warning Letter')}",
                        'details': warning
                    })
            except Exception:
                continue