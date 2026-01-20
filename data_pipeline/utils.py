"""
Utility functions for the biotech evaluation tool.
"""

import os
import time
import logging
import functools
from datetime import datetime
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)

def create_directory(directory):
    """
    Create a directory if it doesn't exist.
    
    Args:
        directory: Path to the directory
    """
    if not os.path.exists(directory):
        os.makedirs(directory)
        logger.debug(f"Created directory: {directory}")

def format_currency(value, decimals=2):
    """
    Format a value as currency.
    
    Args:
        value: Numeric value
        decimals: Number of decimal places
        
    Returns:
        Formatted currency string
    """
    if value is None:
        return 'N/A'
    
    # Convert to float if needed
    try:
        value = float(value)
    except (ValueError, TypeError):
        return 'N/A'
    
    # Format with commas for thousands
    if abs(value) >= 1e9:
        return f"${value/1e9:.{decimals}f}B"
    elif abs(value) >= 1e6:
        return f"${value/1e6:.{decimals}f}M"
    elif abs(value) >= 1e3:
        return f"${value/1e3:.{decimals}f}K"
    else:
        return f"${value:.{decimals}f}"


def rate_limit(max_per_minute):
    """
    Decorator to rate limit API calls.
    
    Args:
        max_per_minute: Maximum number of calls per minute
    
    Returns:
        Decorated function
    """
    min_interval = 60.0 / max_per_minute
    
    def decorator(func):
        last_time_called = [0.0]  # Use list for nonlocal access
        
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            elapsed = time.time() - last_time_called[0]
            wait_time = min_interval - elapsed
            
            if wait_time > 0:
                logger.debug(f"Rate limiting: waiting {wait_time:.2f} seconds")
                time.sleep(wait_time)
                
            result = func(*args, **kwargs)
            last_time_called[0] = time.time()
            return result
            
        return wrapper
        
    return decorator

def parse_number(value):
    """
    Parse a numeric value from various formats.
    
    Args:
        value: String or numeric value
        
    Returns:
        Numeric value or None
    """
    if value is None:
        return None
        
    if isinstance(value, (int, float)):
        return value
        
    # Handle string values
    if isinstance(value, str):
        # Remove currency symbols, commas, and whitespace
        value = value.replace('$', '').replace(',', '').replace(' ', '')
        
        # Handle parentheses for negative values
        if '(' in value and ')' in value:
            value = value.replace('(', '-').replace(')', '')
            
        # Handle percentage
        if '%' in value:
            value = value.replace('%', '')
            try:
                return float(value) / 100
            except ValueError:
                return None
                
        # Handle B/M abbreviations for billions/millions
        multiplier = 1
        if value.upper().endswith('B'):
            multiplier = 1e9
            value = value[:-1]
        elif value.upper().endswith('M'):
            multiplier = 1e6
            value = value[:-1]
        elif value.upper().endswith('K'):
            multiplier = 1e3
            value = value[:-1]
            
        try:
            return float(value) * multiplier
        except ValueError:
            return None
            
    return None

def safe_divide(numerator, denominator):
    """
    Safely divide two numbers, avoiding division by zero.
    
    Args:
        numerator: Numerator value
        denominator: Denominator value
        
    Returns:
        Division result or None
    """
    try:
        numerator = parse_number(numerator)
        denominator = parse_number(denominator)
        
        if numerator is None or denominator is None:
            return None
            
        if denominator == 0:
            return None
            
        return numerator / denominator
    except Exception:
        return None

def format_currency(value, decimals=2):
    """
    Format a value as currency.
    
    Args:
        value: Numeric value
        decimals: Number of decimal places
        
    Returns:
        Formatted currency string
    """
    if value is None:
        return 'N/A'
        
    value = parse_number(value)
    if value is None:
        return 'N/A'
        
    # Format with commas for thousands
    if abs(value) >= 1e9:
        return f"${value/1e9:.{decimals}f}B"
    elif abs(value) >= 1e6:
        return f"${value/1e6:.{decimals}f}M"
    elif abs(value) >= 1e3:
        return f"${value/1e3:.{decimals}f}K"
    else:
        return f"${value:.{decimals}f}"

def format_percentage(value, decimals=2):
    """
    Format a value as percentage.
    
    Args:
        value: Numeric value
        decimals: Number of decimal places
        
    Returns:
        Formatted percentage string
    """
    if value is None:
        return 'N/A'
        
    value = parse_number(value)
    if value is None:
        return 'N/A'
        
    return f"{value*100:.{decimals}f}%"

def calculate_cagr(start_value, end_value, years):
    """
    Calculate Compound Annual Growth Rate.
    
    Args:
        start_value: Starting value
        end_value: Ending value
        years: Number of years
        
    Returns:
        CAGR as a decimal
    """
    if start_value <= 0 or years <= 0:
        return None
        
    return (end_value / start_value) ** (1 / years) - 1

def calculate_statistics(series):
    """
    Calculate statistics for a series of values.
    
    Args:
        series: List or pandas Series
        
    Returns:
        Dictionary of statistics
    """
    if len(series) == 0:
        return {}
        
    # Convert to pandas Series if needed
    if not isinstance(series, pd.Series):
        series = pd.Series(series)
        
    # Remove NaNs
    series = series.dropna()
    
    if len(series) == 0:
        return {}
        
    return {
        'mean': series.mean(),
        'median': series.median(),
        'std': series.std(),
        'min': series.min(),
        'max': series.max(),
        'q1': series.quantile(0.25),
        'q3': series.quantile(0.75)
    }

def calculate_change(old_value, new_value):
    """
    Calculate percentage change between two values.
    
    Args:
        old_value: Previous value
        new_value: Current value
        
    Returns:
        Percentage change as decimal
    """
    if old_value == 0:
        return None
        
    return (new_value - old_value) / abs(old_value)

def estimate_success_probability(phase):
    """
    Estimate probability of success based on clinical trial phase.
    Based on historical industry data.
    
    Args:
        phase: Clinical trial phase
        
    Returns:
        Probability as decimal
    """
    probabilities = {
        'preclinical': 0.05,
        'phase 0': 0.05,
        'phase 1': 0.10,
        'phase 1/2': 0.15,
        'phase 2': 0.25,
        'phase 2/3': 0.35,
        'phase 3': 0.50,
        'nda': 0.85,
        'bla': 0.85,
        'approved': 1.0
    }
    
    if isinstance(phase, str):
        phase = phase.lower()
        
    return probabilities.get(phase, 0.0)

def days_between(date1, date2):
    """
    Calculate days between two dates.
    
    Args:
        date1: First date (string YYYY-MM-DD or datetime)
        date2: Second date (string YYYY-MM-DD or datetime)
        
    Returns:
        Number of days
    """
    if isinstance(date1, str):
        date1 = datetime.strptime(date1, '%Y-%m-%d')
    
    if isinstance(date2, str):
        date2 = datetime.strptime(date2, '%Y-%m-%d')
        
    return abs((date2 - date1).days)