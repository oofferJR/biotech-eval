"""
SEC Data Fetcher Module

This module handles fetching financial data from SEC EDGAR database for biotech companies
using official SEC APIs with flexible data extraction capabilities.
"""

import os
import time
import logging
import json
import requests
from datetime import datetime, timedelta
from data_pipeline.utils import create_directory, rate_limit, cache_path

logger = logging.getLogger(__name__)

class SECDataFetcher:
    """
    Class to fetch and parse financial data from SEC EDGAR API with flexible field selection.
    """
    
    def __init__(self, api_key=None):
        """
        Initialize the SEC data fetcher.
        
        Args:
            api_key: Not strictly needed for EDGAR, but used for tracking
        """
        # SEC requires a proper user agent
        self.headers = {
            'User-Agent': os.environ.get('SEC_USER_AGENT', 'BiotechEvaluator research@yourdomain.com'),
            'Accept-Encoding': 'gzip, deflate'
        }
        
        # Create cache directory
        self.cache_dir = cache_path('sec')
        create_directory(self.cache_dir)
        
        # Default fields to fetch - users can override these
        self.default_metrics = [
            # Balance sheet essentials
            'CashAndCashEquivalentsAtCarryingValue',
            'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents',
            'Cash',
            'ShortTermInvestments',
            'MarketableSecuritiesCurrent',
            'AvailableForSaleSecuritiesDebtSecuritiesCurrent',
            'Assets',
            'Liabilities',
            'LongTermDebt',
            'StockholdersEquity',
            
            # Income statement essentials
            'Revenues',
            'RevenueFromContractWithCustomerExcludingAssessedTax',
            'CostOfRevenue',
            'GrossProfit',
            'ResearchAndDevelopmentExpense',
            'ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost',
            'CostsAndExpenses',
            'SellingGeneralAndAdministrativeExpense',
            'OperatingExpenses',
            'OperatingIncomeLoss',
            'NetIncomeLoss',
            
            # Cash flow essentials
            'NetCashProvidedByUsedInOperatingActivities',
            'NetCashProvidedByUsedInInvestingActivities',
            'NetCashProvidedByUsedInFinancingActivities'
        ]
    
    @rate_limit(300)  # SEC fair-access limit is 10 req/s; stay at 5/s
    def _fetch_sec_api(self, url):
        """
        Fetch data from SEC API with rate limiting.
        
        Args:
            url: URL to fetch
            
        Returns:
            JSON response or None on error
        """
        try:
            response = requests.get(url, headers=self.headers, timeout=30)
            
            if response.status_code != 200:
                logger.error(f"Failed to fetch SEC API data: {response.status_code}")
                return None
                
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching SEC API data: {str(e)}")
            return None
    
    def _get_cik_from_ticker(self, ticker):
        """
        Get the CIK (Central Index Key) for a company.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            CIK number as string (padded to 10 digits)
        """
        # Check cache first
        cache_file = os.path.join(self.cache_dir, f"{ticker}_cik.txt")
        if os.path.exists(cache_file):
            with open(cache_file, 'r') as f:
                return f.read().strip()
        
        # Fetch from SEC ticker lookup
        ticker_lookup_url = "https://www.sec.gov/files/company_tickers.json"
        companies = self._fetch_sec_api(ticker_lookup_url)
        
        if not companies:
            logger.error(f"Could not fetch company tickers")
            return None
        
        # Find the ticker in the data
        cik = None
        for _, company in companies.items():
            if company['ticker'].upper() == ticker.upper():
                cik = company['cik_str']
                break
        
        if not cik:
            logger.error(f"CIK not found for ticker {ticker}")
            return None
        
        # Pad CIK to 10 digits as required by the API
        padded_cik = str(cik).zfill(10)
        
        # Cache the result
        with open(cache_file, 'w') as f:
            f.write(padded_cik)
            
        return padded_cik
    
    def _fetch_company_submissions(self, padded_cik):
        """
        Fetch company submissions data from SEC API.
        
        Args:
            padded_cik: 10-digit padded CIK
            
        Returns:
            Company submissions data dictionary
        """
        submissions_url = f"https://data.sec.gov/submissions/CIK{padded_cik}.json"
        logger.info(f"Fetching submissions from {submissions_url}")
        
        return self._fetch_sec_api(submissions_url)
    
    def _fetch_company_facts(self, padded_cik):
        """
        Fetch company financial facts from SEC API.
        
        Args:
            padded_cik: 10-digit padded CIK
            
        Returns:
            Company facts data dictionary
        """
        facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{padded_cik}.json"
        logger.info(f"Fetching financial facts from {facts_url}")
        
        return self._fetch_sec_api(facts_url)
    
    def _extract_filings_data(self, submissions_data):
        """
        Extract relevant filings data from submissions data.
        
        Args:
            submissions_data: Company submissions data from SEC API
            
        Returns:
            Dictionary of filings data
        """
        if not submissions_data or 'filings' not in submissions_data:
            return {}
        
        # Get recent filings
        form_idx = submissions_data['filings']['recent'].get('form', [])
        filed_idx = submissions_data['filings']['recent'].get('filingDate', [])
        acc_idx = submissions_data['filings']['recent'].get('accessionNumber', [])
        reporting_idx = submissions_data['filings']['recent'].get('reportDate', [])
        
        filings = []
        
        # Extract filings data
        for i in range(len(form_idx)):
            if i < len(form_idx) and form_idx[i] in ['10-K', '10-Q']:
                filing = {
                    'form': form_idx[i],
                    'filing_date': filed_idx[i] if i < len(filed_idx) else None,
                    'accession_number': acc_idx[i] if i < len(acc_idx) else None,
                    'reporting_date': reporting_idx[i] if i < len(reporting_idx) else None
                }
                
                # Add fiscal period information
                if filing['reporting_date']:
                    try:
                        report_date = datetime.strptime(filing['reporting_date'], '%Y-%m-%d')
                        # Determine fiscal quarter/year
                        month = report_date.month
                        if month <= 3:
                            filing['fiscal_quarter'] = 'Q1'
                        elif month <= 6:
                            filing['fiscal_quarter'] = 'Q2'
                        elif month <= 9:
                            filing['fiscal_quarter'] = 'Q3'
                        else:
                            filing['fiscal_quarter'] = 'Q4'
                        filing['fiscal_year'] = report_date.year
                        filing['fiscal_period'] = f"FY{report_date.year} {filing['fiscal_quarter']}"
                    except:
                        pass
                
                filings.append(filing)
        
        # Sort by filing date (newest first)
        filings.sort(key=lambda x: x.get('filing_date', ''), reverse=True)
        
        # Find latest 10-K and 10-Q
        latest_10k = next((f for f in filings if f['form'] == '10-K'), None)
        latest_10q = next((f for f in filings if f['form'] == '10-Q'), None)
        
        filings_data = {
            'all_filings': filings,
            'latest_10k': latest_10k,
            'latest_10q': latest_10q
        }
        
        return filings_data
    
    def _get_available_concepts(self, facts_data):
        """
        Get all available financial concepts for a company.
        
        Args:
            facts_data: Company facts data from SEC API
            
        Returns:
            List of available concept names
        """
        if not facts_data or 'facts' not in facts_data:
            return []
        
        concepts = []
        
        # Get US GAAP concepts
        if 'us-gaap' in facts_data['facts']:
            concepts.extend(list(facts_data['facts']['us-gaap'].keys()))
        
        # Get company-specific concepts
        if 'dei' in facts_data['facts']:
            concepts.extend(list(facts_data['facts']['dei'].keys()))
        
        # Sort alphabetically
        concepts.sort()
        
        return concepts
    
    def _extract_concept_data(self, facts_data, concept_name):
        """
        Extract data for a specific concept.
        
        Args:
            facts_data: Company facts data from SEC API
            concept_name: Name of the concept to extract
            
        Returns:
            Dictionary with concept data and metadata
        """
        if not facts_data or 'facts' not in facts_data:
            return None
        
        # Check in US GAAP namespace
        if 'us-gaap' in facts_data['facts'] and concept_name in facts_data['facts']['us-gaap']:
            concept = facts_data['facts']['us-gaap'][concept_name]
            return {
                'namespace': 'us-gaap',
                'name': concept_name,
                'label': concept.get('label', concept_name),
                'description': concept.get('description', ''),
                'data': concept.get('units', {})
            }
        
        # Check in company-specific namespace
        if 'dei' in facts_data['facts'] and concept_name in facts_data['facts']['dei']:
            concept = facts_data['facts']['dei'][concept_name]
            return {
                'namespace': 'dei',
                'name': concept_name,
                'label': concept.get('label', concept_name),
                'description': concept.get('description', ''),
                'data': concept.get('units', {})
            }
        
        return None
    
    def _extract_financial_metrics(self, facts_data, metrics=None, num_periods=4, forms=None):
        """
        Extract requested financial metrics for the most recent periods.
        
        Args:
            facts_data: Company facts data from SEC API
            metrics: List of specific metrics to extract (or None for defaults)
            num_periods: Number of periods to extract
            forms: List of forms to include (default: ['10-K', '10-Q'])
            
        Returns:
            Dictionary of financial metrics by period
        """
        if not facts_data or 'facts' not in facts_data:
            return {}
        
        # Use default metrics if none provided
        if metrics is None:
            metrics = self.default_metrics
        
        # Use default forms if none provided
        if forms is None:
            forms = ['10-K', '10-Q']
        
        # First, identify available periods from the fact data
        periods = set()
        
        # Get all concepts namespaces
        namespaces = []
        if 'us-gaap' in facts_data['facts']:
            namespaces.append('us-gaap')
        if 'dei' in facts_data['facts']:
            namespaces.append('dei')
        
        # Extract periods from us-gaap concepts only (see note above)
        for namespace in [ns for ns in namespaces if ns == 'us-gaap'] or namespaces:
            for concept_name in facts_data['facts'][namespace]:
                concept = facts_data['facts'][namespace][concept_name]
                if 'units' in concept:
                    for unit_type, units in concept['units'].items():
                        for unit in units:
                            if 'form' in unit and unit['form'] in forms and 'end' in unit:
                                period_data = {
                                    'end': unit['end'],
                                    'form': unit['form'],
                                    'filed': unit.get('filed'),
                                    'frame': unit.get('frame')
                                }
                                periods.add(unit['end'])
        
        # Sort periods (newest first) and limit
        sorted_periods = sorted(list(periods), reverse=True)[:num_periods]
        
        # Extract metrics for each period
        results = {}
        
        for period in sorted_periods:
            period_metrics = {}
            period_metrics['end_date'] = period
            
            # Extract each requested metric
            for metric in metrics:
                found = False
                
                # Check each namespace
                for namespace in namespaces:
                    if metric in facts_data['facts'][namespace]:
                        concept = facts_data['facts'][namespace][metric]
                        if 'units' in concept:
                            # Try to find a value for this period
                            for unit_type, units in concept['units'].items():
                                for unit in units:
                                    if unit.get('end') == period:
                                        # Found a value for this period
                                        value = unit.get('val')
                                        if value is not None:
                                            # Add to results with metadata
                                            period_metrics[metric] = {
                                                'value': value,
                                                'start': unit.get('start'),
                                                'unit': unit_type,
                                                'form': unit.get('form'),
                                                'filed': unit.get('filed'),
                                                'label': concept.get('label', metric)
                                            }
                                            found = True
                                            break
                                if found:
                                    break
                    if found:
                        break
            
            # Add period identifier
            try:
                date_obj = datetime.strptime(period, '%Y-%m-%d')
                # Determine quarter
                if date_obj.month <= 3:
                    quarter = 'Q1'
                elif date_obj.month <= 6:
                    quarter = 'Q2'
                elif date_obj.month <= 9:
                    quarter = 'Q3'
                else:
                    quarter = 'Q4'
                    
                period_metrics['period_label'] = f"{date_obj.year} {quarter}"
            except:
                period_metrics['period_label'] = period
            
            results[period] = period_metrics
        
        return results
    
    def list_available_metrics(self, ticker):
        """
        List all available XBRL metrics for a company.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary with lists of available metrics
        """
        logger.info(f"Fetching available metrics for {ticker}")
        
        # Get CIK for the company
        padded_cik = self._get_cik_from_ticker(ticker)
        if not padded_cik:
            logger.error(f"Could not find CIK for {ticker}")
            return {}
        
        # Get company facts
        facts_data = self._fetch_company_facts(padded_cik)
        if not facts_data or 'facts' not in facts_data:
            logger.error(f"Could not retrieve facts data for {ticker}")
            return {}
        
        # Categorize available metrics
        categories = {
            'balance_sheet': set(),
            'income_statement': set(),
            'cash_flow': set(),
            'equity': set(),
            'operations': set(),
            'biotech_specific': set(),
            'other': set()
        }
        
        all_metrics = []
        
        # Function to categorize concepts
        def categorize_concept(name, label):
            name_lower = name.lower()
            label_lower = label.lower() if label else ''
            
            # Balance sheet items
            if any(x in name_lower for x in ['asset', 'liability', 'debt', 'receivable', 'payable', 'inventory', 'goodwill']):
                categories['balance_sheet'].add(name)
            # Income statement items
            elif any(x in name_lower for x in ['revenue', 'expense', 'income', 'loss', 'earning', 'profit', 'margin', 'tax']):
                categories['income_statement'].add(name)
            # Cash flow items
            elif any(x in name_lower for x in ['cash', 'financing', 'investing', 'dividend']):
                categories['cash_flow'].add(name)
            # Equity items
            elif any(x in name_lower for x in ['stock', 'share', 'equity', 'capital', 'dividend']):
                categories['equity'].add(name)
            # Operations items
            elif any(x in name_lower for x in ['operation', 'segment', 'geographic']):
                categories['operations'].add(name)
            # Biotech specific items
            elif any(x in name_lower or x in label_lower for x in ['research', 'development', 'clinical', 'trial', 'drug', 'patent', 'fda', 'approval']):
                categories['biotech_specific'].add(name)
            # Other
            else:
                categories['other'].add(name)
        
        # Process US GAAP concepts
        if 'us-gaap' in facts_data['facts']:
            for concept, data in facts_data['facts']['us-gaap'].items():
                label = data.get('label', concept)
                all_metrics.append({
                    'name': concept,
                    'namespace': 'us-gaap',
                    'label': label,
                    'description': data.get('description', '')
                })
                categorize_concept(concept, label)
        
        # Process company-specific concepts
        if 'dei' in facts_data['facts']:
            for concept, data in facts_data['facts']['dei'].items():
                label = data.get('label', concept)
                all_metrics.append({
                    'name': concept,
                    'namespace': 'dei',
                    'label': label,
                    'description': data.get('description', '')
                })
                categorize_concept(concept, label)
        
        # Convert sets to sorted lists
        for category in categories:
            categories[category] = sorted(list(categories[category]))
        
        # Sort all metrics alphabetically
        all_metrics.sort(key=lambda x: x['name'])
        
        return {
            'ticker': ticker,
            'all_metrics': all_metrics,
            'categories': categories
        }
    
    def fetch_financial_data(self, ticker, metrics=None, num_periods=4, forms=None, simplify=False, cik=None):
        """
        Fetch financial data for a company from SEC APIs.
        
        Args:
            ticker: Company ticker symbol
            metrics: List of specific XBRL metrics to extract (None for defaults)
            num_periods: Number of periods to include (default: 4)
            forms: List of forms to include (default: ['10-K', '10-Q'])
            simplify: Whether to simplify output by extracting just the values
            cik: Known CIK (skips the ticker lookup; needed for delisted
                 companies whose ticker is gone or reused)
            
        Returns:
            Dictionary of financial metrics
        """
        logger.info(f"Fetching SEC data for {ticker}")
        
        # Get CIK for the company
        padded_cik = str(int(cik)).zfill(10) if cik else self._get_cik_from_ticker(ticker)
        if not padded_cik:
            logger.error(f"Could not find CIK for {ticker}")
            return {}
        
        # Get submissions data (includes filing history)
        submissions_data = self._fetch_company_submissions(padded_cik)
        if not submissions_data:
            logger.error(f"Could not retrieve submissions data for {ticker}")
            return {}
        
        # Get company facts (includes financial data)
        facts_data = self._fetch_company_facts(padded_cik)
        if not facts_data:
            logger.error(f"Could not retrieve financial facts for {ticker}")
            return {}
        
        # Extract company name
        company_name = submissions_data.get('name', '')
        
        # Extract filings data
        filings_data = self._extract_filings_data(submissions_data)
        
        # Extract financial metrics for requested metrics
        financial_metrics = self._extract_financial_metrics(facts_data, metrics, num_periods, forms)
        
        # Simplify output if requested
        if simplify and financial_metrics:
            simplified_metrics = {}
            for period, data in financial_metrics.items():
                simplified_period = {}
                for key, value in data.items():
                    if isinstance(value, dict) and 'value' in value:
                        simplified_period[key] = value['value']
                    else:
                        simplified_period[key] = value
                simplified_metrics[period] = simplified_period
            financial_metrics = simplified_metrics
        
        # Create the result
        result = {
            'ticker': ticker,
            'company_name': company_name,
            'cik': padded_cik.lstrip('0'),  # Remove leading zeros
            'filings': filings_data.get('all_filings', []),
            'latest_10k': filings_data.get('latest_10k'),
            'latest_10q': filings_data.get('latest_10q'),
            'periods': financial_metrics,
            'shares_outstanding': self._latest_shares_outstanding(facts_data)
        }
        
        return result
    
    @staticmethod
    def _latest_shares_outstanding(facts_data):
        """Most recent cover-page share count (dei:EntityCommonStockSharesOutstanding)."""
        try:
            units = facts_data['facts']['dei']['EntityCommonStockSharesOutstanding']['units']['shares']
        except (KeyError, TypeError):
            return None
        latest = max((u for u in units if u.get('val') is not None), key=lambda u: u.get('end', ''), default=None)
        return latest.get('val') if latest else None

    def fetch_specific_concept(self, ticker, concept_name, num_periods=10):
        """
        Fetch data for a specific financial concept across multiple periods.
        
        Args:
            ticker: Company ticker symbol
            concept_name: The exact XBRL concept name to fetch
            num_periods: Number of periods to include
            
        Returns:
            Dictionary with concept data and history
        """
        logger.info(f"Fetching concept {concept_name} for {ticker}")
        
        # Get CIK for the company
        padded_cik = self._get_cik_from_ticker(ticker)
        if not padded_cik:
            logger.error(f"Could not find CIK for {ticker}")
            return {}
        
        # Get company facts (includes financial data)
        facts_data = self._fetch_company_facts(padded_cik)
        if not facts_data:
            logger.error(f"Could not retrieve financial facts for {ticker}")
            return {}
        
        # Extract data for the specific concept
        concept_data = self._extract_concept_data(facts_data, concept_name)
        if not concept_data:
            logger.error(f"Concept {concept_name} not found for {ticker}")
            return {
                'ticker': ticker,
                'concept': concept_name,
                'error': f"Concept not found"
            }
        
        # Extract historical values
        history = []
        for unit_type, units in concept_data['data'].items():
            for unit in units:
                history.append({
                    'end_date': unit.get('end'),
                    'value': unit.get('val'),
                    'unit': unit_type,
                    'form': unit.get('form'),
                    'filed': unit.get('filed'),
                    'frame': unit.get('frame')
                })
        
        # Sort by end date (newest first) and limit
        history.sort(key=lambda x: x.get('end_date', ''), reverse=True)
        history = history[:num_periods]
        
        result = {
            'ticker': ticker,
            'concept': concept_name,
            'label': concept_data['label'],
            'description': concept_data['description'],
            'history': history
        }
        
        return result
    
    def fetch_multiple_concepts(self, ticker, concepts, num_periods=6):
        """
        Fetch data for multiple concepts with historical comparison.
        
        Args:
            ticker: Company ticker symbol
            concepts: List of XBRL concept names to fetch
            num_periods: Number of periods to include
            
        Returns:
            Dictionary with historical data for all concepts
        """
        logger.info(f"Fetching multiple concepts for {ticker}")
        
        # Get CIK for the company
        padded_cik = self._get_cik_from_ticker(ticker)
        if not padded_cik:
            logger.error(f"Could not find CIK for {ticker}")
            return {}
        
        # Get company facts (includes financial data)
        facts_data = self._fetch_company_facts(padded_cik)
        if not facts_data:
            logger.error(f"Could not retrieve financial facts for {ticker}")
            return {}
        
        # Extract data for each concept
        concept_histories = {}
        
        for concept_name in concepts:
            concept_data = self._extract_concept_data(facts_data, concept_name)
            if concept_data:
                concept_histories[concept_name] = {
                    'label': concept_data['label'],
                    'description': concept_data['description'],
                    'values': {}
                }
                
                # Extract period values
                for unit_type, units in concept_data['data'].items():
                    for unit in units:
                        end_date = unit.get('end')
                        if end_date:
                            concept_histories[concept_name]['values'][end_date] = {
                                'value': unit.get('val'),
                                'unit': unit_type,
                                'form': unit.get('form'),
                                'filed': unit.get('filed')
                            }
        
        # Identify all periods across all concepts
        all_periods = set()
        for concept in concept_histories.values():
            all_periods.update(concept['values'].keys())
        
        # Sort periods (newest first) and limit
        sorted_periods = sorted(list(all_periods), reverse=True)[:num_periods]
        
        # Create a matrix of concept values by period
        data_matrix = []
        
        for period in sorted_periods:
            period_data = {'period': period}
            
            try:
                date_obj = datetime.strptime(period, '%Y-%m-%d')
                # Determine quarter
                if date_obj.month <= 3:
                    quarter = 'Q1'
                elif date_obj.month <= 6:
                    quarter = 'Q2'
                elif date_obj.month <= 9:
                    quarter = 'Q3'
                else:
                    quarter = 'Q4'
                    
                period_data['label'] = f"{date_obj.year} {quarter}"
            except:
                period_data['label'] = period
            
            for concept_name in concepts:
                if concept_name in concept_histories:
                    if period in concept_histories[concept_name]['values']:
                        value_data = concept_histories[concept_name]['values'][period]
                        period_data[concept_name] = value_data['value']
            
            data_matrix.append(period_data)
        
        # Get metadata for each concept
        concept_metadata = {}
        for concept_name in concepts:
            if concept_name in concept_histories:
                concept_metadata[concept_name] = {
                    'label': concept_histories[concept_name]['label'],
                    'description': concept_histories[concept_name]['description']
                }
        
        result = {
            'ticker': ticker,
            'concepts': concept_metadata,
            'periods': data_matrix
        }
        
        return result

# Test the module if run directly
if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(level=logging.INFO)
    
    # Create fetcher
    fetcher = SECDataFetcher()
    
    # Example 1: List all available metrics
    print("FETCHING AVAILABLE METRICS...")
    ticker = "BIIB"  # Change to the ticker you want to test
    metrics = fetcher.list_available_metrics(ticker)
    
    print(f"Found {len(metrics['all_metrics'])} metrics for {ticker}")
    print("\nBiotech-specific metrics:")
    for metric in metrics['categories']['biotech_specific'][:10]:  # Show first 10
        print(f"- {metric}")
    
    # Example 2: Fetch specific concepts
    print("\nFETCHING SPECIFIC CONCEPTS...")
    concept_data = fetcher.fetch_multiple_concepts(
        ticker, 
        ['Revenue', 'ResearchAndDevelopmentExpense', 'Assets', 'Liabilities'],
        num_periods=6
    )
    
    # Print concept data as a table
    print(f"\nHistorical data for {ticker}:")
    print("-" * 80)
    header = "Period"
    for concept in concept_data['concepts']:
        header += f" | {concept_data['concepts'][concept]['label']}"
    print(header)
    print("-" * 80)
    
    for period in concept_data['periods']:
        row = period['label']
        for concept in concept_data['concepts']:
            value = period.get(concept, 'N/A')
            if isinstance(value, (int, float)) and value > 1000000:
                row += f" | ${value/1000000:.1f}M"
            else:
                row += f" | {value}"
        print(row)
    
    # Example 3: Custom metrics with simplified output
    print("\nFETCHING CUSTOM METRICS...")
    custom_data = fetcher.fetch_financial_data(
        ticker,
        metrics=['CashAndCashEquivalentsAtCarryingValue', 'Assets', 'Revenue', 
                'NetIncomeLoss', 'ResearchAndDevelopmentExpense'],
        num_periods=4,
        simplify=True
    )
    
    # Save all data to a JSON file for further analysis
    with open(f"{ticker}_sec_data.json", "w") as f:
        json.dump(custom_data, f, indent=2, default=str)
    
    print(f"Full data saved to {ticker}_sec_data.json")