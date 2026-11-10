"""
Risk-Adjusted NPV Calculator Module

This module calculates risk-adjusted net present value (rNPV) for biotech
drug candidates, taking into account clinical success probabilities,
market potential, and time to market.
"""

import logging
import numpy as np
from datetime import datetime, timedelta
from data_pipeline.utils import estimate_success_probability

logger = logging.getLogger(__name__)


def _is_marketed(normalized_phase):
    """True for phases that mean the drug is already approved (Phase 4 = post-marketing)."""
    return any(tag in normalized_phase for tag in ('phase4', 'phase3/4', 'approved'))

class NPVCalculator:
    """
    Class to calculate risk-adjusted NPV for biotech drug candidates.
    """
    
    def __init__(self, config=None):
        """
        Initialize the NPV calculator.
        
        Args:
            config: Configuration parameters for NPV calculations
        """
        # Default parameters
        self.default_params = {
            'success_probability': {
                'preclinical': 0.05,
                'phase1': 0.10,
                'phase2': 0.25,
                'phase3': 0.50,
                'nda_bla': 0.85,
                'approved': 1.0
            },
            'discount_rate': 0.12,  # 12% discount rate
            'tax_rate': 0.21,       # 21% corporate tax rate
            'phase_duration': {
                'preclinical': 1.0,  # 1 year
                'phase1': 1.5,       # 1.5 years
                'phase2': 2.0,       # 2 years
                'phase3': 2.5,       # 2.5 years
                'nda_bla': 1.0       # 1 year
            },
            'cost_per_phase': {
                'preclinical': 5e6,   # $5M
                'phase1': 15e6,       # $15M
                'phase2': 30e6,       # $30M
                'phase3': 80e6,       # $80M
                'nda_bla': 5e6        # $5M
            },
            'market_parameters': {
                'peak_sales_year': 5,       # Years after launch to reach peak sales
                'market_exclusivity': 10,    # Years of market exclusivity
                'annual_sales_decline': 0.2  # 20% annual decline after exclusivity
            },
            'profit_margin': 0.70  # 70% profit margin (common in branded pharmaceuticals)
        }
        
        # Override defaults with provided config
        if config and 'success_probability' in config:
            self.default_params['success_probability'].update(config['success_probability'])
            
        if config and 'discount_rate' in config:
            self.default_params['discount_rate'] = config['discount_rate']
    
    def calculate_pipeline_npv(self, pipeline_features):
        """
        Calculate risk-adjusted NPV for a company's pipeline.
        
        Args:
            pipeline_features: Pipeline features dictionary
            
        Returns:
            Dictionary with NPV calculations
        """
        logger.info("Calculating pipeline NPV")
        
        if not pipeline_features:
            return {
                'total_rnpv': 0,
                'drug_npvs': [],
                'npv_breakdown': {},
                'calculation_parameters': self.default_params
            }
        
        # Get drug candidates
        drug_candidates = pipeline_features.get('drug_candidates', [])
        
        if not drug_candidates:
            logger.warning("No drug candidates found for NPV calculation")
            return {
                'total_rnpv': 0,
                'drug_npvs': [],
                'npv_breakdown': {},
                'calculation_parameters': self.default_params
            }
        
        drug_npvs = []
        total_rnpv = 0
        
        # Calculate rNPV for each drug candidate
        for drug in drug_candidates:
            try:
                # Basic drug info
                drug_data = {
                    'name': drug.get('name', 'Unknown'),
                    'highest_phase': drug.get('highest_phase_str', 'Unknown'),
                    'indications': drug.get('conditions', []),
                    'trials': len(drug.get('trials', [])),
                }
                
                # Estimate market potential based on therapeutic area
                market_potential = self._estimate_market_potential(drug)
                drug_data['market_potential'] = market_potential
                
                # Calculate years to market
                years_to_market = self._calculate_years_to_market(drug.get('highest_phase_str', 'Unknown'))
                drug_data['years_to_market'] = years_to_market
                
                # Calculate probability of success
                success_prob = self._calculate_success_probability(drug.get('highest_phase_str', 'Unknown'))
                drug_data['success_probability'] = success_prob
                
                # Calculate development costs
                dev_costs = self._calculate_remaining_development_costs(drug.get('highest_phase_str', 'Unknown'))
                drug_data['development_costs'] = dev_costs
                
                # Calculate NPV components
                npv_components = self._calculate_npv_components(
                    market_potential,
                    years_to_market,
                    dev_costs
                )
                drug_data.update(npv_components)
                
                # Calculate risk-adjusted NPV
                rnpv = npv_components['npv'] * success_prob
                drug_data['rnpv'] = rnpv
                
                # Add to total and list
                total_rnpv += rnpv
                drug_npvs.append(drug_data)
                
            except Exception as e:
                logger.error(f"Error calculating NPV for {drug.get('name', 'Unknown')}: {str(e)}")
        
        # Sort drug NPVs by value (descending)
        drug_npvs = sorted(drug_npvs, key=lambda x: x.get('rnpv', 0), reverse=True)
        
        # Create NPV breakdown
        npv_breakdown = {
            'total_rnpv': total_rnpv,
            'by_phase': {},
            'by_indication': {}
        }
        
        # Breakdown by phase
        for drug in drug_npvs:
            phase = drug.get('highest_phase', 'Unknown')
            if phase not in npv_breakdown['by_phase']:
                npv_breakdown['by_phase'][phase] = 0
            npv_breakdown['by_phase'][phase] += drug.get('rnpv', 0)
            
            # Breakdown by indication
            for indication in drug.get('indications', [])[:1]:  # Take first indication
                if indication not in npv_breakdown['by_indication']:
                    npv_breakdown['by_indication'][indication] = 0
                npv_breakdown['by_indication'][indication] += drug.get('rnpv', 0)
        
        # Return the complete NPV data
        return {
            'total_rnpv': total_rnpv,
            'drug_npvs': drug_npvs,
            'npv_breakdown': npv_breakdown,
            'calculation_parameters': self.default_params
        }
    
    def _estimate_market_potential(self, drug):
        """
        Estimate market potential for a drug candidate.
        In a real implementation, this would use market size data,
        patient populations, pricing, etc.
        
        Args:
            drug: Drug candidate dictionary
            
        Returns:
            Market potential estimation
        """
        # This is a simplified version - in a real implementation,
        # this would leverage market data, competitive analysis, etc.
        
        # Default market parameters for different therapeutic areas
        market_sizes = {
            "oncology": 1000e6,            # $1B peak sales
            "cancer": 1000e6,              # $1B peak sales
            "rare disease": 500e6,         # $500M peak sales
            "orphan": 400e6,               # $400M peak sales
            "cardiovascular": 800e6,       # $800M peak sales
            "heart": 800e6,                # $800M peak sales
            "neurology": 700e6,            # $700M peak sales
            "psychiatry": 600e6,           # $600M peak sales
            "immunology": 900e6,           # $900M peak sales
            "infectious disease": 500e6,   # $500M peak sales
            "respiratory": 600e6,          # $600M peak sales
            "gastrointestinal": 400e6,     # $400M peak sales
            "metabolic": 500e6,            # $500M peak sales
            "diabetes": 700e6,             # $700M peak sales
            "pain": 300e6,                 # $300M peak sales
            "dermatology": 250e6,          # $250M peak sales
            "ophthalmology": 300e6,        # $300M peak sales
            "hematology": 400e6,           # $400M peak sales
            "default": 250e6                # $250M peak sales (default)
        }
        
        # Check if drug has indications that match our market size database
        peak_sales = market_sizes['default']
        for condition in drug.get('conditions', []):
            condition_lower = condition.lower()
            
            # Check for partial matches in the keys
            for market_area, market_size in market_sizes.items():
                if market_area in condition_lower:
                    # Found a match - use this market size
                    peak_sales = market_size
                    break
        
        # Apply phase-based adjustment (early phase drugs have more uncertainty)
        phase_adjustment = {
            'Preclinical': 0.5,  # 50% of estimated peak
            'Phase 0': 0.5, 
            'Phase 1': 0.6,      # 60% of estimated peak
            'Phase 1/2': 0.7,
            'Phase 2': 0.8,      # 80% of estimated peak
            'Phase 2/3': 0.9,
            'Phase 3': 1.0,      # 100% of estimated peak
            'Phase 4': 1.0,
            'NDA/BLA': 1.0,
            'Approved': 1.0,
            'Unknown': 0.5
        }
        
        # Get the adjustment factor based on phase
        phase = drug.get('highest_phase_str', 'Unknown')
        adjustment = phase_adjustment.get(phase, 0.5)
        
        # Calculate adjusted peak sales
        adjusted_peak_sales = peak_sales * adjustment
        
        # Estimate ramp-up and decline
        market_params = self.default_params['market_parameters']
        profit_margin = self.default_params['profit_margin']
        
        return {
            'peak_annual_sales': adjusted_peak_sales,
            'peak_sales_year': market_params['peak_sales_year'],
            'market_exclusivity_years': market_params['market_exclusivity'],
            'annual_sales_decline': market_params['annual_sales_decline'],
            'profit_margin': profit_margin
        }
    
    def _calculate_years_to_market(self, phase):
        """
        Calculate expected years to market based on current phase.
        
        Args:
            phase: Current clinical phase
            
        Returns:
            Years to market
        """
        # Define phase durations
        phase_durations = self.default_params['phase_duration']
        
        # Calculate remaining time
        remaining_years = 0
        
        # Normalize phase name
        phase = phase.lower().replace(' ', '') if isinstance(phase, str) else 'unknown'
        
        if _is_marketed(phase):
            remaining_years = 0  # Already on the market
        elif 'preclinical' in phase or 'phase0' in phase or 'unknown' in phase:
            remaining_years = (
                phase_durations['preclinical'] + 
                phase_durations['phase1'] + 
                phase_durations['phase2'] + 
                phase_durations['phase3'] + 
                phase_durations['nda_bla']
            )
        elif 'phase1' in phase and 'phase2' in phase:  # Phase 1/2
            remaining_years = (
                phase_durations['phase2'] * 0.5 +  # Half of Phase 2 remaining
                phase_durations['phase3'] + 
                phase_durations['nda_bla']
            )
        elif 'phase1' in phase:  # Phase 1
            remaining_years = (
                phase_durations['phase2'] + 
                phase_durations['phase3'] + 
                phase_durations['nda_bla']
            )
        elif 'phase2' in phase and 'phase3' in phase:  # Phase 2/3
            remaining_years = (
                phase_durations['phase3'] * 0.5 +  # Half of Phase 3 remaining
                phase_durations['nda_bla']
            )
        elif 'phase2' in phase:  # Phase 2
            remaining_years = (
                phase_durations['phase3'] + 
                phase_durations['nda_bla']
            )
        elif 'phase3' in phase:  # Phase 3
            remaining_years = phase_durations['nda_bla']
        elif 'nda' in phase or 'bla' in phase:  # NDA/BLA
            remaining_years = phase_durations['nda_bla'] * 0.5  # Half of approval process
        else:  # Default - unknown
            remaining_years = 7.0  # Average full development cycle
        
        return remaining_years
    
    def _calculate_success_probability(self, phase):
        """
        Calculate cumulative probability of success based on current phase.
        
        Args:
            phase: Current clinical phase
            
        Returns:
            Probability of success (0-1)
        """
        # Get phase success probabilities
        success_probs = self.default_params['success_probability']
        
        # Normalize phase name
        phase = phase.lower().replace(' ', '') if isinstance(phase, str) else 'unknown'
        
        # Calculate cumulative probability
        if _is_marketed(phase):
            return success_probs['approved']
        elif 'preclinical' in phase or 'phase0' in phase:
            return success_probs['preclinical']
        elif 'phase1' in phase and 'phase2' not in phase:
            return success_probs['phase1']
        elif 'phase1' in phase and 'phase2' in phase:
            return (success_probs['phase1'] + success_probs['phase2']) / 2
        elif 'phase2' in phase and 'phase3' not in phase:
            return success_probs['phase2']
        elif 'phase2' in phase and 'phase3' in phase:
            return (success_probs['phase2'] + success_probs['phase3']) / 2
        elif 'phase3' in phase:
            return success_probs['phase3']
        elif 'nda' in phase or 'bla' in phase:
            return success_probs['nda_bla']
        elif 'approved' in phase:
            return success_probs['approved']
        else:
            return success_probs['preclinical']  # Default to preclinical
    
    def _calculate_remaining_development_costs(self, phase):
        """
        Calculate remaining development costs based on current phase.
        
        Args:
            phase: Current clinical phase
            
        Returns:
            Development costs dictionary
        """
        # Get cost per phase
        phase_costs = self.default_params['cost_per_phase']
        
        # Initialize costs
        remaining_costs = {
            'preclinical': 0,
            'phase1': 0,
            'phase2': 0,
            'phase3': 0,
            'nda_bla': 0,
            'total': 0
        }
        
        # Normalize phase name
        phase = phase.lower().replace(' ', '') if isinstance(phase, str) else 'unknown'
        
        # Calculate remaining costs based on current phase
        if _is_marketed(phase):
            pass  # No development spend left
        elif 'preclinical' in phase or 'phase0' in phase or 'unknown' in phase:
            remaining_costs['preclinical'] = phase_costs['preclinical']
            remaining_costs['phase1'] = phase_costs['phase1']
            remaining_costs['phase2'] = phase_costs['phase2']
            remaining_costs['phase3'] = phase_costs['phase3']
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'phase1' in phase and 'phase2' not in phase:
            remaining_costs['phase1'] = phase_costs['phase1'] * 0.5  # Assume halfway through
            remaining_costs['phase2'] = phase_costs['phase2']
            remaining_costs['phase3'] = phase_costs['phase3']
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'phase1' in phase and 'phase2' in phase:
            remaining_costs['phase2'] = phase_costs['phase2'] * 0.5  # Assume halfway through
            remaining_costs['phase3'] = phase_costs['phase3']
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'phase2' in phase and 'phase3' not in phase:
            remaining_costs['phase2'] = phase_costs['phase2'] * 0.5  # Assume halfway through
            remaining_costs['phase3'] = phase_costs['phase3']
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'phase2' in phase and 'phase3' in phase:
            remaining_costs['phase3'] = phase_costs['phase3'] * 0.5  # Assume halfway through
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'phase3' in phase:
            remaining_costs['phase3'] = phase_costs['phase3'] * 0.5  # Assume halfway through
            remaining_costs['nda_bla'] = phase_costs['nda_bla']
        elif 'nda' in phase or 'bla' in phase:
            remaining_costs['nda_bla'] = phase_costs['nda_bla'] * 0.5  # Assume halfway through
        
        # Calculate total
        remaining_costs['total'] = sum([
            remaining_costs['preclinical'],
            remaining_costs['phase1'],
            remaining_costs['phase2'],
            remaining_costs['phase3'],
            remaining_costs['nda_bla']
        ])
        
        return remaining_costs
    
    def _calculate_npv_components(self, market_potential, years_to_market, development_costs):
        """
        Calculate NPV components for a drug candidate.
        
        Args:
            market_potential: Market potential dictionary
            years_to_market: Years to market
            development_costs: Development costs dictionary
            
        Returns:
            NPV components dictionary
        """
        # Extract parameters
        discount_rate = self.default_params['discount_rate']
        tax_rate = self.default_params['tax_rate']
        
        # Extract market parameters
        peak_sales = market_potential['peak_annual_sales']
        peak_year = market_potential['peak_sales_year']
        exclusivity = market_potential['market_exclusivity_years']
        annual_decline = market_potential['annual_sales_decline']
        profit_margin = market_potential['profit_margin']
        
        # Calculate revenue and cost streams
        revenue_stream = []
        cost_stream = []
        tax_stream = []
        cash_flow_stream = []
        discounted_cf_stream = []
        
        # Set the time horizon for the model
        model_years = int(years_to_market + exclusivity + 5)  # Add 5 years after exclusivity
        
        for year in range(model_years):
            # Costs
            year_costs = 0
            
            # Development costs in pre-market years
            if year < years_to_market:
                # Distribute development costs evenly across years to market
                if years_to_market > 0:
                    year_costs = development_costs['total'] / years_to_market
            
            # Revenue (in market years)
            year_revenue = 0
            
            if year >= years_to_market:
                market_year = year - years_to_market
                
                if market_year <= peak_year:
                    # Ramp-up period
                    year_revenue = peak_sales * (market_year / peak_year) if peak_year > 0 else peak_sales
                elif market_year <= exclusivity:
                    # Peak period
                    year_revenue = peak_sales
                else:
                    # Post-exclusivity decline
                    years_after_exclusivity = market_year - exclusivity
                    year_revenue = peak_sales * (1 - annual_decline) ** years_after_exclusivity
            
            # Profit calculation
            gross_profit = year_revenue * profit_margin - year_costs
            taxes = max(0, gross_profit * tax_rate)
            net_cash_flow = gross_profit - taxes
            
            # Discount to present value
            discount_factor = (1 + discount_rate) ** year
            discounted_cf = net_cash_flow / discount_factor
            
            # Add to streams
            revenue_stream.append(year_revenue)
            cost_stream.append(year_costs)
            tax_stream.append(taxes)
            cash_flow_stream.append(net_cash_flow)
            discounted_cf_stream.append(discounted_cf)
        
        # Calculate NPV components
        revenue_npv = sum(revenue_stream)
        cost_npv = sum(cost_stream)
        
        # Overall NPV
        npv = sum(discounted_cf_stream)
        
        return {
            'revenue_npv': revenue_npv,
            'cost_npv': cost_npv,
            'tax_npv': sum(tax_stream),
            'npv': npv,
            'yearly_revenue': revenue_stream,
            'yearly_costs': cost_stream,
            'yearly_cash_flow': cash_flow_stream,
            'yearly_discounted_cf': discounted_cf_stream
        }