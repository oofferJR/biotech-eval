"""
Feature Engineering Module

This module extracts and computes relevant features from cleaned data
for use in the biotech company evaluation model.
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from data_pipeline.utils import safe_divide, estimate_success_probability, days_between

logger = logging.getLogger(__name__)

class FeatureEngineer:
    """
    Class to extract and engineer features from cleaned biotech data.
    """
    
    def __init__(self):
        """Initialize the feature engineer."""
        pass
    
    def extract_financial_features(self, financial_data):
        """
        Extract key financial features from cleaned financial data.
        
        Args:
            financial_data: Cleaned financial data
            
        Returns:
            Dictionary of financial features
        """
        logger.info("Extracting financial features")
        
        if not financial_data:
            return {}
        
        features = {
            'ticker': financial_data.get('ticker', ''),
            'latest_filing_date': None,
            'cash_and_equivalents': None,
            'total_assets': None,
            'total_liabilities': None,
            'r_and_d_expenses': None,
            'operating_expenses': None,
            'net_loss': None,
            'cash_burn_rate_monthly': None,
            'cash_runway_months': None,
            'debt_to_asset_ratio': None,
            'r_and_d_intensity': None,
            'financial_health_score': None
        }
        
        # Get latest filing data
        latest_filing = financial_data.get('latest_filing', {})
        
        if latest_filing:
            features['latest_filing_date'] = latest_filing.get('filing_date')
            features['cash_and_equivalents'] = latest_filing.get('cash_and_equivalents')
            features['total_assets'] = latest_filing.get('total_assets')
            features['total_liabilities'] = latest_filing.get('total_liabilities')
            features['r_and_d_expenses'] = latest_filing.get('r_and_d_expenses')
            features['operating_expenses'] = latest_filing.get('operating_expenses')
            features['net_loss'] = latest_filing.get('net_loss')
            features['cash_burn_rate_monthly'] = latest_filing.get('cash_burn_rate')
            features['cash_runway_months'] = latest_filing.get('cash_runway_months')
            
            # Calculate debt to asset ratio
            if features['total_assets'] and features['total_liabilities']:
                if features['total_assets'] > 0:
                    features['debt_to_asset_ratio'] = features['total_liabilities'] / features['total_assets']
            
            # Calculate R&D intensity (R&D as percentage of operating expenses)
            if features['r_and_d_expenses'] and features['operating_expenses']:
                if features['operating_expenses'] > 0:
                    features['r_and_d_intensity'] = features['r_and_d_expenses'] / features['operating_expenses']
        
        # Calculate financial health score (0-100)
        features['financial_health_score'] = self._calculate_financial_health_score(features)
        
        # Track filing history trends if multiple filings exist
        if len(financial_data.get('filings', [])) > 1:
            # Sort filings by date (oldest first)
            filings = sorted(financial_data.get('filings', []), key=lambda x: x.get('filing_date', ''))
            
            # Calculate trends for key metrics
            features['cash_trend'] = self._calculate_trend([f.get('cash_and_equivalents') for f in filings])
            features['r_and_d_trend'] = self._calculate_trend([f.get('r_and_d_expenses') for f in filings])
            features['burn_rate_trend'] = self._calculate_trend([f.get('cash_burn_rate') for f in filings])
        
        return features
    
    def _calculate_financial_health_score(self, features):
        """
        Calculate a financial health score (0-100) based on key financial metrics.
        
        Args:
            features: Financial features dictionary
            
        Returns:
            Financial health score (0-100)
        """
        score = 50  # Start with neutral score
        
        # Cash runway scoring
        runway_months = features.get('cash_runway_months')
        if runway_months:
            if runway_months >= 24:
                score += 30  # Strong cash position
            elif runway_months >= 18:
                score += 20  # Good cash position
            elif runway_months >= 12:
                score += 10  # Adequate cash position
            elif runway_months >= 6:
                score -= 10  # Concerning cash position
            else:
                score -= 30  # Critical cash position
        else:
            score -= 10  # Unknown cash runway is concerning
        
        # Debt to asset ratio scoring
        debt_ratio = features.get('debt_to_asset_ratio')
        if debt_ratio is not None:
            if debt_ratio < 0.3:
                score += 10  # Low debt
            elif debt_ratio < 0.5:
                score += 0  # Moderate debt
            elif debt_ratio < 0.7:
                score -= 10  # High debt
            else:
                score -= 20  # Very high debt
        
        # R&D intensity scoring
        rd_intensity = features.get('r_and_d_intensity')
        if rd_intensity is not None:
            if rd_intensity > 0.7:
                score += 10  # High R&D focus is good for biotech
            elif rd_intensity > 0.5:
                score += 5  # Good R&D focus
        
        # Ensure score is in 0-100 range
        return max(0, min(100, score))
    
    def _calculate_trend(self, values):
        """
        Calculate trend from a series of values.
        
        Args:
            values: List of values
            
        Returns:
            Trend information dictionary
        """
        # Filter out None values
        values = [v for v in values if v is not None]
        
        if len(values) < 2:
            return {'direction': 'stable', 'rate': 0, 'is_improving': False}
        
        # Calculate percentage changes
        changes = []
        for i in range(1, len(values)):
            if values[i-1] != 0:
                pct_change = (values[i] - values[i-1]) / abs(values[i-1])
                changes.append(pct_change)
        
        if not changes:
            return {'direction': 'stable', 'rate': 0, 'is_improving': False}
        
        # Calculate average change
        avg_change = sum(changes) / len(changes)
        
        # Determine direction
        if abs(avg_change) < 0.05:  # Less than 5% change
            direction = 'stable'
        elif avg_change > 0:
            direction = 'increasing'
        else:
            direction = 'decreasing'
        
        # For financial metrics, determine if trend is improving
        # (e.g., increasing cash, decreasing burn rate)
        is_improving = False
        
        return {
            'direction': direction,
            'rate': avg_change,
            'is_improving': is_improving
        }