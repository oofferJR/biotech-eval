"""
Data Cleaning and Transformation Module

This module handles cleaning and transforming raw data from various sources
to prepare it for feature engineering and analysis.
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime
import re
from data_pipeline.utils import parse_number, safe_divide

logger = logging.getLogger(__name__)

# XBRL concept names to try, in order, for each standardized field.
# Companies tag the same line item differently, so we fall back through aliases.
SEC_CONCEPT_ALIASES = {
    'cash_and_equivalents': [
        'CashAndCashEquivalentsAtCarryingValue',
        'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents',
        'Cash',
    ],
    'short_term_investments': [
        'ShortTermInvestments',
        'MarketableSecuritiesCurrent',
        'AvailableForSaleSecuritiesDebtSecuritiesCurrent',
    ],
    'total_assets': ['Assets'],
    'total_liabilities': ['Liabilities'],
    'long_term_debt': ['LongTermDebt'],
    'stockholders_equity': ['StockholdersEquity'],
    'revenue': ['Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenue'],
    'r_and_d_expenses': [
        'ResearchAndDevelopmentExpense',
        'ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost',
    ],
    'sg_and_a_expenses': ['SellingGeneralAndAdministrativeExpense'],
    'operating_expenses': ['OperatingExpenses', 'CostsAndExpenses'],
    'operating_income': ['OperatingIncomeLoss'],
    'net_income': ['NetIncomeLoss'],
    'operating_cash_flow': ['NetCashProvidedByUsedInOperatingActivities'],
}


def _months_between(start, end):
    """Approximate number of months in an XBRL duration (None if unknown)."""
    try:
        d0 = datetime.strptime(start, '%Y-%m-%d')
        d1 = datetime.strptime(end, '%Y-%m-%d')
    except (TypeError, ValueError):
        return None
    months = round((d1 - d0).days / 30.44)
    return months if months > 0 else None


def sec_periods_to_filings(periods):
    """
    Convert SECDataFetcher 'periods' output into flat filing dicts.

    Each period maps XBRL concept -> {'value', 'start', 'form', ...}. Flow
    items in 10-Qs are usually year-to-date, so the monthly burn rate is
    derived from operating cash flow divided by that item's own duration.

    Args:
        periods: Dict of period end date -> metrics dict

    Returns:
        List of filing dicts with standardized keys
    """
    filings = []
    for end_date, metrics in (periods or {}).items():
        if not isinstance(metrics, dict):
            continue

        filing = {'filing_date': metrics.get('end_date', end_date), 'filing_type': ''}
        forms = set()

        for field, concepts in SEC_CONCEPT_ALIASES.items():
            for concept in concepts:
                entry = metrics.get(concept)
                if entry is None:
                    continue
                if isinstance(entry, dict):
                    filing[field] = parse_number(entry.get('value'))
                    if entry.get('form'):
                        forms.add(entry['form'])
                    if field == 'operating_cash_flow':
                        filing['operating_cash_flow_months'] = _months_between(
                            entry.get('start'), metrics.get('end_date', end_date)
                        )
                else:
                    filing[field] = parse_number(entry)
                break

        filing['filing_type'] = '10-K' if '10-K' in forms else (sorted(forms)[0] if forms else '')

        # Cash runway should count marketable securities, not just cash:
        # biotechs typically hold most of their liquidity in short-term securities.
        if filing.get('cash_and_equivalents') is not None:
            filing['liquid_assets'] = filing['cash_and_equivalents'] + (filing.get('short_term_investments') or 0)

        ocf = filing.get('operating_cash_flow')
        months = filing.get('operating_cash_flow_months') or (12 if filing['filing_type'] == '10-K' else 3)
        if ocf is not None:
            if ocf < 0:
                filing['cash_burn_rate'] = abs(ocf) / months
                filing['is_cash_flow_positive'] = False
            else:
                filing['cash_burn_rate'] = 0.0
                filing['is_cash_flow_positive'] = True

        filings.append(filing)

    return filings


class DataCleaner:
    """
    Class to clean and transform biotech company data from various sources.
    """
    
    def __init__(self):
        """Initialize the data cleaner."""
        pass
    
    def clean_financial_data(self, financial_data):
        """
        Clean and standardize financial data from SEC filings.
        
        Args:
            financial_data: Raw financial data from SEC
            
        Returns:
            Cleaned financial data dictionary
        """
        logger.info("Cleaning financial data")
        
        if not financial_data:
            return {}
            
        cleaned_data = {
            'ticker': financial_data.get('ticker', ''),
            'filings': []
        }

        # SECDataFetcher returns XBRL values under 'periods' and only filing
        # metadata (accession numbers, dates) under 'filings'. Convert the
        # periods into the flat per-filing shape used below.
        if financial_data.get('periods'):
            raw_filings = sec_periods_to_filings(financial_data['periods'])
            cleaned_data['filing_history'] = financial_data.get('filings', [])
        else:
            raw_filings = financial_data.get('filings', [])

        # Extract data from each filing
        for filing in raw_filings:
            cleaned_filing = {
                'filing_type': filing.get('filing_type', ''),
                'filing_date': filing.get('filing_date', ''),
                'filing_url': filing.get('filing_url', '')
            }

            # Clean financial metrics
            for key, value in filing.items():
                if key not in ['filing_type', 'filing_date', 'filing_url']:
                    cleaned_value = parse_number(value) if not isinstance(value, bool) else value
                    cleaned_filing[key] = cleaned_value

            # Add calculated metrics
            cash = cleaned_filing.get('liquid_assets', cleaned_filing.get('cash_and_equivalents'))
            burn = cleaned_filing.get('cash_burn_rate')
            if cash is not None and burn is not None and burn > 0:
                cleaned_filing['cash_runway_months'] = cash / burn

            cleaned_data['filings'].append(cleaned_filing)
        
        # Add latest filing data to top level
        if cleaned_data['filings']:
            latest_filing = max(cleaned_data['filings'], key=lambda x: x.get('filing_date', ''))
            cleaned_data['latest_filing'] = latest_filing
            
            # Add key metrics
            cleaned_data['cash_and_equivalents'] = latest_filing.get('cash_and_equivalents')
            cleaned_data['liquid_assets'] = latest_filing.get('liquid_assets')
            cleaned_data['r_and_d_expenses'] = latest_filing.get('r_and_d_expenses')
            cleaned_data['cash_burn_rate'] = latest_filing.get('cash_burn_rate')
            cleaned_data['cash_runway_months'] = latest_filing.get('cash_runway_months')
            cleaned_data['total_assets'] = latest_filing.get('total_assets')
            cleaned_data['total_liabilities'] = latest_filing.get('total_liabilities')
            cleaned_data['operating_expenses'] = latest_filing.get('operating_expenses')
            cleaned_data['net_income'] = latest_filing.get('net_income')
            cleaned_data['is_cash_flow_positive'] = latest_filing.get('is_cash_flow_positive')

            # Calculate additional ratios
            if cleaned_data['total_assets'] and cleaned_data['total_liabilities']:
                cleaned_data['debt_to_asset_ratio'] = safe_divide(
                    cleaned_data['total_liabilities'], 
                    cleaned_data['total_assets']
                )
            
            if cleaned_data['r_and_d_expenses'] and cleaned_data['operating_expenses']:
                cleaned_data['r_and_d_intensity'] = safe_divide(
                    cleaned_data['r_and_d_expenses'], 
                    cleaned_data['operating_expenses']
                )
        
        return cleaned_data
    
    def clean_pipeline_data(self, pipeline_data):
        """
        Clean and standardize clinical trial and pipeline data.
        
        Args:
            pipeline_data: Raw pipeline data from ClinicalTrials.gov
            
        Returns:
            Cleaned pipeline data dictionary
        """
        logger.info("Cleaning pipeline data")
        
        if not pipeline_data:
            return {}
        
        cleaned_data = {
            'company_name': pipeline_data.get('company_name', ''),
            'total_trials': pipeline_data.get('total_trials', 0),
            'trials': [],
            'drug_candidates': [],
            'lead_sponsor_trials': pipeline_data.get('lead_sponsor_trials'),
        }
        
        # Clean trials data
        for trial in pipeline_data.get('trials', []):
            cleaned_trial = {
                'nct_id': trial.get('nct_id', ''),
                'title': trial.get('title', ''),
                'phase': trial.get('phase_normalized', 'Unknown'),
                'status': trial.get('status', ''),
                'start_date': trial.get('start_date', ''),
                'completion_date': trial.get('completion_date', ''),
                'conditions': trial.get('conditions', []),
                'intervention_names': trial.get('intervention_names', []),
                'progress': trial.get('progress', 0),
                'primary_completion_date': trial.get('primary_completion_date', ''),
                'lead_sponsor': trial.get('lead_sponsor'),
                'is_lead_sponsor': trial.get('is_lead_sponsor'),
            }
            
            # Convert dates to consistent format
            for date_field in ['start_date', 'completion_date', 'primary_completion_date']:
                if cleaned_trial[date_field]:
                    try:
                        date_value = cleaned_trial[date_field]
                        if isinstance(date_value, str) and len(date_value) >= 10:
                            cleaned_trial[date_field] = date_value[:10]  # Get YYYY-MM-DD portion
                    except Exception as e:
                        logger.warning(f"Error cleaning date {date_field}: {str(e)}")
            
            cleaned_data['trials'].append(cleaned_trial)
        
        # Clean drug candidates data
        for drug in pipeline_data.get('drug_candidates', []):
            cleaned_drug = {
                'name': drug.get('name', ''),
                'type': drug.get('type', ''),
                'highest_phase': drug.get('highest_phase', 0),
                'highest_phase_str': drug.get('highest_phase_str', 'Unknown'),
                'conditions': drug.get('conditions', []),
                'status': drug.get('status', 'Unknown'),
                'trials': drug.get('trials', []),
                'is_active': drug.get('is_active', True),
                'last_activity': drug.get('last_activity'),
                'aliases': drug.get('aliases', []),
            }
            
            cleaned_data['drug_candidates'].append(cleaned_drug)
        
        # Add phase distribution
        cleaned_data['phase_distribution'] = pipeline_data.get('phase_distribution', {})
        
        # Add status distribution
        cleaned_data['status_distribution'] = pipeline_data.get('status_distribution', {})
        
        # Process therapeutic areas
        therapeutic_areas = {}
        for trial in cleaned_data['trials']:
            for condition in trial.get('conditions', []):
                if condition:
                    condition = condition.lower()
                    therapeutic_areas[condition] = therapeutic_areas.get(condition, 0) + 1
        
        # Sort by frequency and take top 10
        sorted_areas = sorted(therapeutic_areas.items(), key=lambda x: x[1], reverse=True)
        cleaned_data['therapeutic_areas'] = dict(sorted_areas[:10])
        
        return cleaned_data
    
    def clean_regulatory_data(self, regulatory_data):
        """
        Clean and standardize FDA regulatory data.
        
        Args:
            regulatory_data: Raw regulatory data
            
        Returns:
            Cleaned regulatory data dictionary
        """
        logger.info("Cleaning regulatory data")
        
        if not regulatory_data:
            return {}
        
        cleaned_data = {
            'company_name': regulatory_data.get('company_name', ''),
            'drug_approvals': [],
            'warning_letters': [],
            'clinical_holds': [],
            'recalls': [],
            'complete_response_letters': [],
            'upcoming_fda_dates': [],
            'regulatory_score': {}
        }
        
        # Clean drug approvals
        for approval in regulatory_data.get('drug_approvals', []):
            cleaned_approval = {
                'application_number': approval.get('application_number', ''),
                'brand_name': approval.get('brand_name', ''),
                'generic_name': approval.get('generic_name', ''),
                'approval_date': approval.get('approval_date', ''),
                'dosage_form': approval.get('dosage_form', ''),
                'route': approval.get('route', '')
            }
            
            cleaned_data['drug_approvals'].append(cleaned_approval)
        
        # Clean warning letters
        for warning in regulatory_data.get('warning_letters', []) or []:
            cleaned_warning = {
                'title': warning.get('title', ''),
                'date': warning.get('date', ''),
                'url': warning.get('url', ''),
                'summary': warning.get('summary', ''),
                'issuing_office': warning.get('issuing_office', ''),
                'is_closed': bool(warning.get('is_closed', False)),
            }

            cleaned_data['warning_letters'].append(cleaned_warning)

        # Clinical holds disclosed in SEC filings
        cleaned_data['clinical_holds'] = list(regulatory_data.get('clinical_holds', []) or [])
        cleaned_data['failed_sources'] = regulatory_data.get('failed_sources', []) or []
        
        # Clean recalls
        for recall in regulatory_data.get('recalls', []):
            cleaned_recall = {
                'recall_number': recall.get('recall_number', ''),
                'product_description': recall.get('product_description', ''),
                'reason_for_recall': recall.get('reason_for_recall', ''),
                'recall_initiation_date': recall.get('recall_initiation_date', ''),
                'status': recall.get('status', ''),
                'classification': recall.get('classification', '')
            }
            
            cleaned_data['recalls'].append(cleaned_recall)
        
        # CRLs (from openFDA's CRL transparency dataset)
        cleaned_data['complete_response_letters'] = regulatory_data.get('complete_response_letters', []) or []
        
        # Clean upcoming FDA dates
        for date_item in regulatory_data.get('upcoming_fda_dates', []):
            cleaned_date = {
                'date': date_item.get('date', ''),
                'drug_name': date_item.get('drug_name', ''),
                'event_type': date_item.get('event_type', ''),
                'indication': date_item.get('indication', ''),
                'date_approximate': bool(date_item.get('date_approximate', False)),
                'text': date_item.get('text', ''),
                'url': date_item.get('url', ''),
                'source': date_item.get('source', ''),
                'committee': date_item.get('committee', ''),
            }
            
            cleaned_data['upcoming_fda_dates'].append(cleaned_date)
        
        # Add regulatory score
        cleaned_data['regulatory_score'] = regulatory_data.get('regulatory_score', {})
        
        # Add counts
        cleaned_data['approval_count'] = len(cleaned_data['drug_approvals'])
        cleaned_data['warning_letter_count'] = len(cleaned_data['warning_letters'])
        cleaned_data['clinical_hold_count'] = len(cleaned_data['clinical_holds'])
        cleaned_data['recall_count'] = len(cleaned_data['recalls'])
        cleaned_data['crl_count'] = len(cleaned_data['complete_response_letters'])
        
        return cleaned_data
    
    @staticmethod
    def holds_from_trials(hold_trials, as_of=None, stale_months=18):
        """
        Clinical holds from trials whose 'why stopped' cites one.

        A suspended trial is an open hold (stale if the record hasn't been
        updated in `stale_months`); a terminated/withdrawn one is a past hold.
        """
        as_of = as_of or datetime.now()
        holds = []
        for t in hold_trials or []:
            status = (t.get('status') or '').lower()
            updated = t.get('date')
            if status == 'suspended':
                try:
                    old = (as_of - datetime.strptime(updated[:10], '%Y-%m-%d')).days > stale_months * 30.44
                except (TypeError, ValueError):
                    old = False
                state = 'stale' if old else 'open'
            else:
                state = 'lifted' if status in ('recruiting', 'active, not recruiting', 'completed') else 'past'
            holds.append({
                'date_placed': None, 'date_lifted': None, 'last_mentioned': updated,
                'is_resolved': state != 'open', 'status': state,
                'program': ', '.join(t.get('interventions') or []) or t.get('nct_id'),
                'codes': [], 'partial': 'partial' in (t.get('why_stopped') or '').lower(),
                'text': t.get('why_stopped'), 'url': f"https://clinicaltrials.gov/study/{t.get('nct_id')}",
                'source': 'ClinicalTrials.gov',
            })
        return holds

    def clean_stock_data(self, stock_data):
        """
        Clean and standardize stock market data.
        
        Args:
            stock_data: Raw stock market data
            
        Returns:
            Cleaned stock data dictionary
        """
        logger.info("Cleaning stock data")
        
        if not stock_data:
            return {}
        
        cleaned_data = {
            'ticker': stock_data.get('ticker', ''),
            'company_name': stock_data.get('company_name', ''),
            'market_metrics': {},
            'financial_metrics': {},
            'quarterly_data': [],
            'burn_rate_monthly': None,
            'cash_runway_months': None
        }
        
        # Clean market metrics
        market_metrics = stock_data.get('market_metrics', {})
        for key, value in market_metrics.items():
            cleaned_value = parse_number(value)
            if cleaned_value is not None:
                cleaned_data['market_metrics'][key] = cleaned_value
        
        # Clean financial metrics
        financial_metrics = stock_data.get('financial_metrics', {})
        for key, value in financial_metrics.items():
            if key not in ['sector', 'industry', 'description']:  # Skip non-numeric fields
                cleaned_value = parse_number(value)
                if cleaned_value is not None:
                    cleaned_data['financial_metrics'][key] = cleaned_value
            else:
                cleaned_data['financial_metrics'][key] = value
        
        # Clean quarterly data
        for quarter in stock_data.get('quarterly_data', []):
            cleaned_quarter = {'fiscal_date': quarter.get('fiscal_date', '')}
            
            for key, value in quarter.items():
                if key != 'fiscal_date':
                    cleaned_value = parse_number(value)
                    if cleaned_value is not None:
                        cleaned_quarter[key] = cleaned_value
            
            cleaned_data['quarterly_data'].append(cleaned_quarter)
        
        # Clean price history
        cleaned_data['price_history'] = []
        for price_point in stock_data.get('price_history', []):
            cleaned_price = {}
            for key, value in price_point.items():
                if key == 'date':
                    # Convert date to string format
                    if isinstance(value, datetime):
                        cleaned_price[key] = value.strftime('%Y-%m-%d')
                    else:
                        cleaned_price[key] = value
                else:
                    cleaned_value = parse_number(value)
                    if cleaned_value is not None:
                        cleaned_price[key] = cleaned_value
            
            cleaned_data['price_history'].append(cleaned_price)
        
        # Clean burn rate and cash runway
        cleaned_data['burn_rate_monthly'] = parse_number(stock_data.get('burn_rate_monthly'))
        cleaned_data['cash_runway_months'] = parse_number(stock_data.get('cash_runway_months'))
        
        # Calculate price changes if not present
        if 'price_changes' not in market_metrics and cleaned_data['price_history']:
            price_history = cleaned_data['price_history']
            price_history.sort(key=lambda x: x.get('date', ''))
            
            current_price = price_history[-1].get('close') if price_history else None
            
            if current_price:
                cleaned_data['market_metrics']['current_price'] = current_price
                
                price_changes = {}
                periods = {
                    '1d': 1,
                    '1w': 5,
                    '1m': 21,
                    '3m': 63,
                    '1y': 252
                }
                
                for period, days in periods.items():
                    if len(price_history) > days:
                        past_price = price_history[-(days+1)].get('close')
                        if past_price and past_price > 0:
                            change = ((current_price / past_price) - 1) * 100
                            price_changes[period] = change
                
                cleaned_data['market_metrics']['price_changes'] = price_changes
        
        # Add sector, industry info to top level for easier access
        if 'sector' in cleaned_data['financial_metrics']:
            cleaned_data['sector'] = cleaned_data['financial_metrics']['sector']
        
        if 'industry' in cleaned_data['financial_metrics']:
            cleaned_data['industry'] = cleaned_data['financial_metrics']['industry']
        
        return cleaned_data
    
    def clean_npv_data(self, npv_data):
        """
        Clean and standardize NPV analysis data.
        
        Args:
            npv_data: Raw NPV calculation data
            
        Returns:
            Cleaned NPV data dictionary
        """
        logger.info("Cleaning NPV data")
        
        if not npv_data:
            return {}
        
        cleaned_data = {
            'total_rnpv': parse_number(npv_data.get('total_rnpv', 0)),
            'drug_npvs': [],
            'npv_breakdown': {},
            'calculation_parameters': npv_data.get('calculation_parameters', {})
        }
        
        # Clean drug NPVs
        for drug in npv_data.get('drug_npvs', []):
            cleaned_drug = {
                'name': drug.get('name', ''),
                'highest_phase': drug.get('highest_phase', ''),
                'indications': drug.get('indications', []),
                'trials': drug.get('trials', 0),
                'success_probability': parse_number(drug.get('success_probability', 0)),
                'years_to_market': parse_number(drug.get('years_to_market', 0)),
                'npv': parse_number(drug.get('npv', 0)),
                'rnpv': parse_number(drug.get('rnpv', 0))
            }
            
            # Clean market potential
            market_potential = drug.get('market_potential', {})
            if market_potential:
                cleaned_drug['market_potential'] = {
                    'peak_annual_sales': parse_number(market_potential.get('peak_annual_sales', 0)),
                    'peak_sales_year': parse_number(market_potential.get('peak_sales_year', 0)),
                    'market_exclusivity_years': parse_number(market_potential.get('market_exclusivity_years', 0)),
                    'annual_sales_decline': parse_number(market_potential.get('annual_sales_decline', 0)),
                    'profit_margin': parse_number(market_potential.get('profit_margin', 0))
                }
            
            # Clean development costs
            dev_costs = drug.get('development_costs', {})
            if dev_costs:
                cleaned_drug['development_costs'] = {k: parse_number(v) for k, v in dev_costs.items()}
            
            cleaned_data['drug_npvs'].append(cleaned_drug)
        
        # Clean NPV breakdown
        npv_breakdown = npv_data.get('npv_breakdown', {})
        if npv_breakdown:
            cleaned_breakdown = {
                'total_rnpv': parse_number(npv_breakdown.get('total_rnpv', 0)),
                'by_phase': {},
                'by_indication': {}
            }
            
            # Clean by phase
            by_phase = npv_breakdown.get('by_phase', {})
            if by_phase:
                cleaned_breakdown['by_phase'] = {k: parse_number(v) for k, v in by_phase.items()}
            
            # Clean by indication
            by_indication = npv_breakdown.get('by_indication', {})
            if by_indication:
                cleaned_breakdown['by_indication'] = {k: parse_number(v) for k, v in by_indication.items()}
            
            cleaned_data['npv_breakdown'] = cleaned_breakdown
        
        return cleaned_data
    
    def combine_company_data(self, financial_data, pipeline_data, regulatory_data, stock_data, npv_data=None):
        """
        Combine all cleaned data sources into a single company data dictionary.
        
        Args:
            financial_data: Cleaned financial data
            pipeline_data: Cleaned pipeline data
            regulatory_data: Cleaned regulatory data
            stock_data: Cleaned stock data
            npv_data: Cleaned NPV data (optional)
            
        Returns:
            Combined company data dictionary
        """
        logger.info("Combining company data")
        
        # Get company identifiers
        ticker = None
        name = None
        
        if financial_data and 'ticker' in financial_data:
            ticker = financial_data['ticker']
        elif stock_data and 'ticker' in stock_data:
            ticker = stock_data['ticker']
        
        if pipeline_data and 'company_name' in pipeline_data:
            name = pipeline_data['company_name']
        elif regulatory_data and 'company_name' in regulatory_data:
            name = regulatory_data['company_name']
        elif stock_data and 'company_name' in stock_data:
            name = stock_data['company_name']
        
        # Create combined data dictionary
        company_data = {
            'ticker': ticker,
            'name': name,
            'financial': financial_data,
            'pipeline': pipeline_data,
            'regulatory': regulatory_data,
            'market': stock_data
        }
        
        # Add NPV data if available
        if npv_data:
            company_data['pipeline_npv'] = npv_data
        
        # Add fetch timestamp
        company_data['fetch_date'] = datetime.now().isoformat()
        
        return company_data