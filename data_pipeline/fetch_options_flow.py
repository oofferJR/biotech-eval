"""
Module for fetching options flow data to detect unusual options activity in biotech stocks.
Tracks call/put ratios, open interest changes, and unusual volume patterns to find smart money moves.
"""

import requests
import pandas as pd
import numpy as np
import logging
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Union
import time
import random
import os
import sys
import math

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class OptionsFlowFetcher:
    """Fetches and analyzes options flow data for biotech stocks."""
    
    def __init__(self, api_key: str = None, cache_dir: str = None):
        """Initialize the options flow fetcher.
        
        Args:
            api_key: API key for options data provider
            cache_dir: Directory to cache downloaded data
        """
        self.api_key = api_key  # In real implementation, this would be required
        self.cache_dir = cache_dir
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Accept": "application/json",
        }
        
        # Define thresholds for unusual activity
        self.thresholds = {
            "volume_multiple": 3.0,      # Volume 3x average is unusual
            "open_interest_change": 0.2,  # 20% change in open interest is unusual
            "call_put_ratio_bullish": 2.0,  # Call/put ratio > 2.0 is bullish
            "call_put_ratio_bearish": 0.5   # Call/put ratio < 0.5 is bearish
        }
        
        # Create cache directory if it doesn't exist
        if cache_dir and not os.path.exists(cache_dir):
            os.makedirs(cache_dir)
    
    def get_options_chain(self, ticker: str) -> Dict:
        """Get the full options chain for a ticker.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with options chain data
        """
        logger.info(f"Fetching options chain for {ticker}")
        
        # In a real implementation, this would call an options data API
        # For example, using something like Tradier, Interactive Brokers, or TD Ameritrade
        
        # For this example, we'll simulate options data
        if self.api_key:
            # With a real API key, call the API
            return self._fetch_real_options_chain(ticker)
        else:
            # Without an API key, generate simulated data
            return self._simulate_options_chain(ticker)
    
    def _fetch_real_options_chain(self, ticker: str) -> Dict:
        """Fetch options chain from a real API.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with options chain data
        """
        # This is a placeholder for an actual API implementation
        # The actual implementation would depend on the chosen data provider
        
        # Example using a REST API
        try:
            # Example using Tradier API format (actual implementation would vary)
            url = f"https://api.example.com/v1/markets/options/chains"
            params = {
                "symbol": ticker,
                "expiration": "all",  # Get all expirations
                "greeks": "true"
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json"
            }
            
            response = requests.get(url, params=params, headers=headers)
            
            if response.status_code != 200:
                logger.warning(f"API returned status {response.status_code} for {ticker}")
                return {}
            
            data = response.json()
            
            # Process and transform the data as needed
            # This would depend on the specific API's response format
            
            return data
            
        except Exception as e:
            logger.error(f"Error fetching options chain for {ticker}: {str(e)}")
            return {}
    
    def _simulate_options_chain(self, ticker: str) -> Dict:
        """Generate simulated options chain data for testing.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with simulated options chain data
        """
        # Seed random number generator for consistent results by ticker
        np.random.seed(hash(ticker) % 10000)
        
        # Simulate current stock price (different for each ticker)
        stock_price = round(np.random.uniform(20, 100), 2)
        
        # Generate expiration dates
        today = datetime.now()
        expirations = []
        
        # Weekly expirations for next 4 weeks
        for i in range(1, 5):
            expiry_date = today + timedelta(days=7*i)
            expirations.append(expiry_date.strftime("%Y-%m-%d"))
        
        # Monthly expirations for next 3 months
        for i in range(1, 4):
            expiry_date = today + timedelta(days=30*i)
            # Make sure it's the third Friday
            while expiry_date.weekday() != 4:  # 4 is Friday
                expiry_date = expiry_date + timedelta(days=1)
            expiry_date = expiry_date.replace(day=min(15 + (expiry_date.weekday() + 2) % 7, expiry_date.day))
            
            # Add if not already in list
            expiry_str = expiry_date.strftime("%Y-%m-%d")
            if expiry_str not in expirations:
                expirations.append(expiry_str)
        
        # Quarterly and LEAPS
        for i in range(3, 9, 3):
            expiry_date = today + timedelta(days=30*i)
            expiry_str = expiry_date.strftime("%Y-%m-%d")
            if expiry_str not in expirations:
                expirations.append(expiry_str)
        
        # LEAPS (longer-term options)
        for i in range(12, 25, 6):
            expiry_date = today + timedelta(days=30*i)
            expiry_str = expiry_date.strftime("%Y-%m-%d")
            if expiry_str not in expirations:
                expirations.append(expiry_str)
        
        # Sort expirations
        expirations.sort()
        
        # Generate options chain
        options_chain = {
            "ticker": ticker,
            "stock_price": stock_price,
            "expirations": expirations,
            "calls": {},
            "puts": {}
        }
        
        # Generate options for each expiration
        for expiration in expirations:
            # Calculate days to expiration
            expiry_date = datetime.strptime(expiration, "%Y-%m-%d")
            days_to_expiry = (expiry_date - today).days
            
            # Generate strike prices (centered around current price)
            num_strikes = min(15, max(5, days_to_expiry // 30 + 5))  # More strikes for longer-dated options
            min_strike = round(stock_price * 0.7, 1)
            max_strike = round(stock_price * 1.3, 1)
            
            strike_step = (max_strike - min_strike) / (num_strikes - 1)
            strikes = [round(min_strike + i * strike_step, 1) for i in range(num_strikes)]
            
            # Generate call options
            calls = []
            for strike in strikes:
                # Calculate option attributes
                intrinsic = max(0, stock_price - strike)
                time_value_factor = min(1, days_to_expiry / 365)
                
                # More time value for at-the-money options
                moneyness = abs(stock_price - strike) / stock_price
                time_value = time_value_factor * strike * 0.1 * (1 - moneyness)
                
                price = max(0.01, intrinsic + time_value)
                
                # Generate volume and open interest
                base_volume = np.random.randint(10, 500)
                base_oi = np.random.randint(base_volume, base_volume * 10)
                
                # ATM options have more volume and OI
                if abs(strike - stock_price) < strike_step:
                    base_volume *= 5
                    base_oi *= 3
                
                # Adjust for days to expiry (shorter = higher volume)
                volume_factor = max(0.1, min(2, 30 / max(1, days_to_expiry)))
                volume = int(base_volume * volume_factor)
                
                # Create option data
                option = {
                    "strike": strike,
                    "expiration": expiration,
                    "days_to_expiry": days_to_expiry,
                    "last_price": round(price, 2),
                    "bid": round(price * 0.95, 2),
                    "ask": round(price * 1.05, 2),
                    "volume": volume,
                    "open_interest": base_oi,
                    "implied_volatility": round(np.random.uniform(0.3, 0.8), 2),
                    "delta": round(min(1, max(0, 0.5 + (stock_price - strike) / stock_price)), 2),
                    "theta": round(-price / days_to_expiry, 3) if days_to_expiry > 0 else 0,
                    "vega": round(price * 0.1, 2),
                    "gamma": round(0.1 / abs(stock_price - strike) if strike != stock_price else 0.1, 3)
                }
                
                calls.append(option)
            
            # Generate put options (similar logic)
            puts = []
            for strike in strikes:
                # Calculate option attributes
                intrinsic = max(0, strike - stock_price)
                time_value_factor = min(1, days_to_expiry / 365)
                
                # More time value for at-the-money options
                moneyness = abs(stock_price - strike) / stock_price
                time_value = time_value_factor * strike * 0.1 * (1 - moneyness)
                
                price = max(0.01, intrinsic + time_value)
                
                # Generate volume and open interest
                base_volume = np.random.randint(10, 500)
                base_oi = np.random.randint(base_volume, base_volume * 10)
                
                # ATM options have more volume and OI
                if abs(strike - stock_price) < strike_step:
                    base_volume *= 5
                    base_oi *= 3
                
                # Adjust for days to expiry (shorter = higher volume)
                volume_factor = max(0.1, min(2, 30 / max(1, days_to_expiry)))
                volume = int(base_volume * volume_factor)
                
                # Create option data
                option = {
                    "strike": strike,
                    "expiration": expiration,
                    "days_to_expiry": days_to_expiry,
                    "last_price": round(price, 2),
                    "bid": round(price * 0.95, 2),
                    "ask": round(price * 1.05, 2),
                    "volume": volume,
                    "open_interest": base_oi,
                    "implied_volatility": round(np.random.uniform(0.3, 0.8), 2),
                    "delta": round(min(0, max(-1, -0.5 - (stock_price - strike) / stock_price)), 2),
                    "theta": round(-price / days_to_expiry, 3) if days_to_expiry > 0 else 0,
                    "vega": round(price * 0.1, 2),
                    "gamma": round(0.1 / abs(stock_price - strike) if strike != stock_price else 0.1, 3)
                }
                
                puts.append(option)
            
            # Store options for this expiration
            options_chain["calls"][expiration] = calls
            options_chain["puts"][expiration] = puts
        
        return options_chain
    
    def get_historical_options_data(self, ticker: str, days_back: int = 30) -> Dict:
        """Get historical options data for a ticker.
        
        Args:
            ticker: Stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            Dictionary with historical options data
        """
        logger.info(f"Fetching historical options data for {ticker} over past {days_back} days")
        
        # In a real implementation, this would call an options history API
        # For example, using something like CBOE DataShop or a similar service
        
        # For this example, we'll simulate historical options data
        if self.api_key:
            # With a real API key, call the API
            return self._fetch_real_historical_options(ticker, days_back)
        else:
            # Without an API key, generate simulated data
            return self._simulate_historical_options(ticker, days_back)
    
    def _fetch_real_historical_options(self, ticker: str, days_back: int) -> Dict:
        """Fetch historical options data from a real API.
        
        Args:
            ticker: Stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            Dictionary with historical options data
        """
        # This is a placeholder for an actual API implementation
        # The actual implementation would depend on the chosen data provider
        
        # Example using a REST API
        try:
            # Example using a generic API format
            url = f"https://api.example.com/v1/markets/options/history"
            params = {
                "symbol": ticker,
                "days": days_back
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json"
            }
            
            response = requests.get(url, params=params, headers=headers)
            
            if response.status_code != 200:
                logger.warning(f"API returned status {response.status_code} for {ticker}")
                return {}
            
            data = response.json()
            
            # Process and transform the data as needed
            # This would depend on the specific API's response format
            
            return data
            
        except Exception as e:
            logger.error(f"Error fetching historical options data for {ticker}: {str(e)}")
            return {}
    
    def _simulate_historical_options(self, ticker: str, days_back: int) -> Dict:
        """Generate simulated historical options data for testing.
        
        Args:
            ticker: Stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            Dictionary with simulated historical options data
        """
        # Seed random number generator for consistent results by ticker
        np.random.seed(hash(ticker) % 10000)
        
        # Generate daily data
        today = datetime.now()
        dates = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days_back)]
        dates.reverse()  # Oldest to newest
        
        # Simulate stock price movement
        start_price = np.random.uniform(20, 100)
        daily_returns = np.random.normal(0, 0.02, days_back)  # 2% daily volatility
        prices = start_price * np.cumprod(1 + daily_returns)
        
        # For biotech, simulate some more volatile days (e.g., trial results, FDA decisions)
        # Add 1-3 significant moves
        num_events = np.random.randint(1, 4)
        for _ in range(num_events):
            event_day = np.random.randint(5, days_back - 5)  # Not too early or late
            event_size = np.random.choice([-0.2, -0.15, -0.1, 0.1, 0.15, 0.2])  # -20% to +20%
            
            # Apply the event and adjust subsequent prices
            prices[event_day:] *= (1 + event_size)
        
        # Round prices to 2 decimal places
        prices = [round(price, 2) for price in prices]
        
        # Generate option data for each day
        historical_data = {
            "ticker": ticker,
            "dates": dates,
            "prices": prices,
            "daily_data": []
        }
        
        # Base volumes and open interest
        base_call_volume = np.random.randint(500, 5000)
        base_put_volume = np.random.randint(500, 5000)
        base_call_oi = base_call_volume * np.random.randint(5, 15)
        base_put_oi = base_put_volume * np.random.randint(5, 15)
        
        # Generate trend in call/put ratio
        # For biotech, model this based on stock trend and some anticipation
        trend_direction = np.random.choice([-1, 1], p=[0.4, 0.6])  # Slightly favor bullish
        call_put_ratio_trend = np.linspace(1, 1 + 0.5 * trend_direction, days_back)
        
        # Add anticipation effect for events
        for i in range(num_events):
            event_day = np.random.randint(5, days_back - 5)
            anticipation_days = 5  # Start seeing unusual activity 5 days before event
            
            # Determine if the insider activity correctly anticipates the move
            if np.random.random() < 0.7:  # 70% chance insiders are correct
                # If event is positive, call volume increases before; if negative, put volume increases
                event_size = prices[event_day] / prices[event_day - 1] - 1
                anticipation_sign = 1 if event_size > 0 else -1
            else:
                # Wrong direction (happens sometimes)
                anticipation_sign = -1 if event_size > 0 else 1
            
            # Adjust call/put ratio to show anticipation
            for j in range(max(0, event_day - anticipation_days), event_day):
                days_from_event = event_day - j
                anticipation_factor = (anticipation_days - days_from_event) / anticipation_days * 0.5
                
                if anticipation_sign > 0:
                    # More calls (anticipating good news)
                    call_put_ratio_trend[j] *= (1 + anticipation_factor)
                else:
                    # More puts (anticipating bad news)
                    call_put_ratio_trend[j] *= (1 - anticipation_factor)
        
        # Generate daily data
        for i, date in enumerate(dates):
            price = prices[i]
            
            # Volumes vary by +/- 30% day to day
            daily_variation = np.random.uniform(0.7, 1.3)
            
            # Volume tends to be higher on big move days
            price_change = abs(prices[i] / prices[i-1] - 1) if i > 0 else 0
            volume_factor = 1 + 5 * price_change  # e.g., a 10% move means 1.5x volume
            
            call_volume = int(base_call_volume * daily_variation * volume_factor)
            put_volume = int(base_put_volume * daily_variation * volume_factor)
            
            # Adjust for call/put ratio trend
            ratio = call_put_ratio_trend[i]
            volume_sum = call_volume + put_volume
            
            # Redistribute volume based on ratio while keeping sum the same
            call_volume = int(volume_sum * ratio / (1 + ratio))
            put_volume = volume_sum - call_volume
            
            # Open interest changes more slowly (maybe 5% daily change)
            if i > 0:
                prev_call_oi = historical_data["daily_data"][i-1]["call_open_interest"]
                prev_put_oi = historical_data["daily_data"][i-1]["put_open_interest"]
                
                oi_change_call = np.random.uniform(-0.05, 0.15)  # Slightly biased toward increases
                oi_change_put = np.random.uniform(-0.05, 0.15)
                
                call_oi = int(prev_call_oi * (1 + oi_change_call))
                put_oi = int(prev_put_oi * (1 + oi_change_put))
            else:
                call_oi = base_call_oi
                put_oi = base_put_oi
            
            # Generate daily option Greeks (approximate)
            implied_vol = np.random.uniform(0.3, 0.8)  # 30-80% IV
            
            # Higher IV on big move days or days before events
            for event_day in range(5, days_back - 5):
                if abs(i - event_day) < 3:  # Close to event
                    implied_vol *= 1.2  # Spike 20% before/after events
            
            daily_data = {
                "date": date,
                "stock_price": price,
                "call_volume": call_volume,
                "put_volume": put_volume,
                "call_open_interest": call_oi,
                "put_open_interest": put_oi,
                "call_put_volume_ratio": call_volume / put_volume if put_volume > 0 else float('inf'),
                "call_put_oi_ratio": call_oi / put_oi if put_oi > 0 else float('inf'),
                "implied_volatility": round(implied_vol, 2),
                "average_call_premium": round(price * 0.05 * implied_vol, 2),  # Simplified approximation
                "average_put_premium": round(price * 0.05 * implied_vol, 2)
            }
            
            historical_data["daily_data"].append(daily_data)
        
        return historical_data
    
    def analyze_options_flow(self, ticker: str, days_back: int = 30) -> Dict:
        """Analyze options flow for unusual activity.
        
        Args:
            ticker: Stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            Dictionary with options flow analysis
        """
        logger.info(f"Analyzing options flow for {ticker} over past {days_back} days")
        
        try:
            # Get historical options data
            historical_data = self.get_historical_options_data(ticker, days_back)
            
            if not historical_data or "daily_data" not in historical_data:
                return {"ticker": ticker, "status": "no_data", "message": "No options data found"}
            
            daily_data = historical_data["daily_data"]
            
            # Calculate baselines (average of first half of data)
            mid_point = len(daily_data) // 2
            
            baseline_call_volume = sum(d["call_volume"] for d in daily_data[:mid_point]) / mid_point
            baseline_put_volume = sum(d["put_volume"] for d in daily_data[:mid_point]) / mid_point
            baseline_call_oi = sum(d["call_open_interest"] for d in daily_data[:mid_point]) / mid_point
            baseline_put_oi = sum(d["put_open_interest"] for d in daily_data[:mid_point]) / mid_point
            baseline_cp_ratio = sum(d["call_put_volume_ratio"] for d in daily_data[:mid_point]) / mid_point
            
            # Find unusual days
            unusual_days = []
            
            for day in daily_data:
                # Check for unusual volume
                call_volume_ratio = day["call_volume"] / baseline_call_volume if baseline_call_volume > 0 else 1
                put_volume_ratio = day["put_volume"] / baseline_put_volume if baseline_put_volume > 0 else 1
                
                # Check for unusual open interest changes
                if daily_data.index(day) > 0:
                    prev_day = daily_data[daily_data.index(day) - 1]
                    call_oi_change = (day["call_open_interest"] - prev_day["call_open_interest"]) / prev_day["call_open_interest"] if prev_day["call_open_interest"] > 0 else 0
                    put_oi_change = (day["put_open_interest"] - prev_day["put_open_interest"]) / prev_day["put_open_interest"] if prev_day["put_open_interest"] > 0 else 0
                else:
                    call_oi_change = 0
                    put_oi_change = 0
                
                # Check for unusual call/put ratio
                cp_ratio = day["call_put_volume_ratio"]
                cp_ratio_unusual = cp_ratio > self.thresholds["call_put_ratio_bullish"] or cp_ratio < self.thresholds["call_put_ratio_bearish"]
                
                # Determine if day is unusual
                is_unusual = (
                    call_volume_ratio > self.thresholds["volume_multiple"] or
                    put_volume_ratio > self.thresholds["volume_multiple"] or
                    abs(call_oi_change) > self.thresholds["open_interest_change"] or
                    abs(put_oi_change) > self.thresholds["open_interest_change"] or
                    cp_ratio_unusual
                )
                
                if is_unusual:
                    unusual_type = "bullish" if cp_ratio > self.thresholds["call_put_ratio_bullish"] or call_volume_ratio > put_volume_ratio else "bearish"
                    
                    unusual_days.append({
                        "date": day["date"],
                        "unusual_type": unusual_type,
                        "call_volume": day["call_volume"],
                        "put_volume": day["put_volume"],
                        "call_volume_ratio": call_volume_ratio,
                        "put_volume_ratio": put_volume_ratio,
                        "call_put_ratio": cp_ratio,
                        "call_oi_change": call_oi_change,
                        "put_oi_change": put_oi_change,
                        "stock_price": day["stock_price"]
                    })
            
            # Analyze recent trends
            recent_days = daily_data[-5:]  # Last 5 days
            
            recent_call_volume = sum(d["call_volume"] for d in recent_days) / len(recent_days)
            recent_put_volume = sum(d["put_volume"] for d in recent_days) / len(recent_days)
            recent_cp_ratio = recent_call_volume / recent_put_volume if recent_put_volume > 0 else float('inf')
            
            # Determine if recent trend is unusual
            recent_call_volume_change = recent_call_volume / baseline_call_volume - 1 if baseline_call_volume > 0 else 0
            recent_put_volume_change = recent_put_volume / baseline_put_volume - 1 if baseline_put_volume > 0 else 0
            
            recent_trend = "neutral"
            if recent_cp_ratio > self.thresholds["call_put_ratio_bullish"] and recent_call_volume_change > 0.5:
                recent_trend = "strongly_bullish"
            elif recent_cp_ratio > 1.2:
                recent_trend = "bullish"
            elif recent_cp_ratio < self.thresholds["call_put_ratio_bearish"] and recent_put_volume_change > 0.5:
                recent_trend = "strongly_bearish"
            elif recent_cp_ratio < 0.8:
                recent_trend = "bearish"
            
            # Calculate activity metrics
            total_volume = sum(d["call_volume"] + d["put_volume"] for d in daily_data)
            call_percentage = sum(d["call_volume"] for d in daily_data) / total_volume if total_volume > 0 else 0
            put_percentage = sum(d["put_volume"] for d in daily_data) / total_volume if total_volume > 0 else 0
            
            implied_volatility = daily_data[-1]["implied_volatility"] if daily_data else 0
            
            # Compile options flow analysis
            result = {
                "ticker": ticker,
                "status": "success",
                "period_days": days_back,
                "unusual_days": unusual_days,
                "unusual_days_count": len(unusual_days),
                "recent_trend": recent_trend,
                "call_volume_baseline": int(baseline_call_volume),
                "put_volume_baseline": int(baseline_put_volume),
                "recent_call_volume": int(recent_call_volume),
                "recent_put_volume": int(recent_put_volume),
                "recent_call_put_ratio": recent_cp_ratio,
                "call_percentage": call_percentage,
                "put_percentage": put_percentage,
                "current_implied_volatility": implied_volatility,
                "average_daily_option_volume": int(sum(d["call_volume"] + d["put_volume"] for d in daily_data) / len(daily_data)),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed options flow analysis for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing options flow for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def find_unusual_strikes(self, ticker: str) -> Dict:
        """Find options strikes with unusual activity.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with unusual strikes analysis
        """
        logger.info(f"Finding unusual options strikes for {ticker}")
        
        try:
            # Get options chain
            options_chain = self.get_options_chain(ticker)
            
            if not options_chain:
                return {"ticker": ticker, "status": "no_data", "message": "No options data found"}
            
            stock_price = options_chain["stock_price"]
            unusual_calls = []
            unusual_puts = []
            
            # Analyze each expiration
            for expiration in options_chain["expirations"]:
                calls = options_chain["calls"].get(expiration, [])
                puts = options_chain["puts"].get(expiration, [])
                
                # Skip if no options for this expiration
                if not calls or not puts:
                    continue
                
                # Calculate average volume and open interest for this expiration
                avg_call_volume = sum(c["volume"] for c in calls) / len(calls)
                avg_put_volume = sum(p["volume"] for p in puts) / len(puts)
                avg_call_oi = sum(c["open_interest"] for c in calls) / len(calls)
                avg_put_oi = sum(p["open_interest"] for p in puts) / len(puts)
                
                # Check each call option
                for call in calls:
                    # Calculate volume and OI ratios
                    volume_ratio = call["volume"] / avg_call_volume if avg_call_volume > 0 else 0
                    oi_ratio = call["open_interest"] / avg_call_oi if avg_call_oi > 0 else 0
                    
                    # Check if unusual
                    is_unusual = volume_ratio > self.thresholds["volume_multiple"]
                    
                    if is_unusual:
                        # Calculate moneyness (how far in/out of the money)
                        moneyness = (call["strike"] - stock_price) / stock_price
                        
                        unusual_calls.append({
                            "expiration": expiration,
                            "strike": call["strike"],
                            "volume": call["volume"],
                            "open_interest": call["open_interest"],
                            "volume_ratio": volume_ratio,
                            "oi_ratio": oi_ratio,
                            "moneyness": moneyness,
                            "days_to_expiry": call["days_to_expiry"],
                            "implied_volatility": call["implied_volatility"],
                            "is_out_of_money": call["strike"] > stock_price
                        })
                
                # Check each put option
                for put in puts:
                    # Calculate volume and OI ratios
                    volume_ratio = put["volume"] / avg_put_volume if avg_put_volume > 0 else 0
                    oi_ratio = put["open_interest"] / avg_put_oi if avg_put_oi > 0 else 0
                    
                    # Check if unusual
                    is_unusual = volume_ratio > self.thresholds["volume_multiple"]
                    
                    if is_unusual:
                        # Calculate moneyness (how far in/out of the money)
                        moneyness = (stock_price - put["strike"]) / stock_price
                        
                        unusual_puts.append({
                            "expiration": expiration,
                            "strike": put["strike"],
                            "volume": put["volume"],
                            "open_interest": put["open_interest"],
                            "volume_ratio": volume_ratio,
                            "oi_ratio": oi_ratio,
                            "moneyness": moneyness,
                            "days_to_expiry": put["days_to_expiry"],
                            "implied_volatility": put["implied_volatility"],
                            "is_out_of_money": put["strike"] < stock_price
                        })
            
            # Sort by volume ratio (highest first)
            unusual_calls.sort(key=lambda x: x["volume_ratio"], reverse=True)
            unusual_puts.sort(key=lambda x: x["volume_ratio"], reverse=True)
            
            # Limit to top 10 each
            unusual_calls = unusual_calls[:10]
            unusual_puts = unusual_puts[:10]
            
            # Analyze call/put mix and determine trend
            call_count = len(unusual_calls)
            put_count = len(unusual_puts)
            
            otm_calls = sum(1 for c in unusual_calls if c["is_out_of_money"])
            otm_puts = sum(1 for p in unusual_puts if p["is_out_of_money"])
            
            # Determine unusual activity trend
            if call_count > put_count * 2:
                if otm_calls > call_count / 2:
                    trend = "strongly_bullish"  # Heavy call buying, mostly OTM (speculative)
                else:
                    trend = "bullish"  # Heavy call buying, mix of ITM/OTM
            elif put_count > call_count * 2:
                if otm_puts > put_count / 2:
                    trend = "strongly_bearish"  # Heavy put buying, mostly OTM (speculative)
                else:
                    trend = "bearish"  # Heavy put buying, mix of ITM/OTM
            elif call_count > put_count:
                trend = "slightly_bullish"
            elif put_count > call_count:
                trend = "slightly_bearish"
            else:
                trend = "neutral"
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "stock_price": stock_price,
                "unusual_calls": unusual_calls,
                "unusual_puts": unusual_puts,
                "unusual_call_count": call_count,
                "unusual_put_count": put_count,
                "otm_call_percentage": otm_calls / call_count if call_count > 0 else 0,
                "otm_put_percentage": otm_puts / put_count if put_count > 0 else 0,
                "activity_trend": trend,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed unusual strikes analysis for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error finding unusual strikes for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def detect_options_sweeps(self, ticker: str, days_back: int = 5) -> Dict:
        """Detect options sweeps (large, aggressive options orders).
        
        Args:
            ticker: Stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            Dictionary with options sweeps detection
        """
        logger.info(f"Detecting options sweeps for {ticker} over past {days_back} days")
        
        # In a real implementation, this would require intraday options data
        # with trade by trade information to detect sweeps
        
        # For this example, we'll simulate sweep detection based on volume spikes
        
        try:
            # Get historical options data
            historical_data = self.get_historical_options_data(ticker, days_back)
            
            if not historical_data or "daily_data" not in historical_data:
                return {"ticker": ticker, "status": "no_data", "message": "No options data found"}
            
            # Simulate sweep detection
            # In reality, sweeps are large orders that cross multiple exchanges and price levels
            # This simulation just identifies days with unusually high volume relative to open interest
            
            daily_data = historical_data["daily_data"]
            sweeps = []
            
            for day in daily_data:
                # Calculate volume/OI ratios
                call_vol_oi_ratio = day["call_volume"] / day["call_open_interest"] if day["call_open_interest"] > 0 else 0
                put_vol_oi_ratio = day["put_volume"] / day["put_open_interest"] if day["put_open_interest"] > 0 else 0
                
                # High volume/OI ratio suggests aggressive trading (potential sweeps)
                call_sweep_detected = call_vol_oi_ratio > 0.2  # 20% of open interest traded in one day
                put_sweep_detected = put_vol_oi_ratio > 0.2
                
                if call_sweep_detected or put_sweep_detected:
                    # Determine if bullish or bearish
                    if call_sweep_detected and not put_sweep_detected:
                        direction = "bullish"
                    elif put_sweep_detected and not call_sweep_detected:
                        direction = "bearish"
                    else:
                        # Both detected, determine by larger ratio
                        direction = "bullish" if call_vol_oi_ratio > put_vol_oi_ratio else "bearish"
                    
                    # Create sweep entry
                    sweep = {
                        "date": day["date"],
                        "direction": direction,
                        "call_volume": day["call_volume"],
                        "put_volume": day["put_volume"],
                        "call_vol_oi_ratio": call_vol_oi_ratio,
                        "put_vol_oi_ratio": put_vol_oi_ratio,
                        "stock_price": day["stock_price"],
                        "implied_volatility": day["implied_volatility"]
                    }
                    
                    sweeps.append(sweep)
            
            # Determine overall trend from sweeps
            if not sweeps:
                sweep_trend = "none"
            else:
                bullish_sweeps = sum(1 for s in sweeps if s["direction"] == "bullish")
                bearish_sweeps = len(sweeps) - bullish_sweeps
                
                if bullish_sweeps > bearish_sweeps * 2:
                    sweep_trend = "strongly_bullish"
                elif bullish_sweeps > bearish_sweeps:
                    sweep_trend = "bullish"
                elif bearish_sweeps > bullish_sweeps * 2:
                    sweep_trend = "strongly_bearish"
                elif bearish_sweeps > bullish_sweeps:
                    sweep_trend = "bearish"
                else:
                    sweep_trend = "mixed"
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "period_days": days_back,
                "sweeps_detected": len(sweeps),
                "sweep_trend": sweep_trend,
                "sweeps": sweeps,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed options sweeps detection for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error detecting options sweeps for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def calculate_implied_movement(self, ticker: str) -> Dict:
        """Calculate implied movement from options prices.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with implied movement calculation
        """
        logger.info(f"Calculating implied movement for {ticker}")
        
        try:
            # Get options chain
            options_chain = self.get_options_chain(ticker)
            
            if not options_chain:
                return {"ticker": ticker, "status": "no_data", "message": "No options data found"}
            
            stock_price = options_chain["stock_price"]
            
            # Calculate implied movement for different timeframes
            implied_moves = {}
            
            for expiration in options_chain["expirations"]:
                calls = options_chain["calls"].get(expiration, [])
                puts = options_chain["puts"].get(expiration, [])
                
                # Skip if no options for this expiration
                if not calls or not puts:
                    continue
                
                # Find at-the-money options (closest to current price)
                atm_call = min(calls, key=lambda x: abs(x["strike"] - stock_price))
                atm_put = min(puts, key=lambda x: abs(x["strike"] - stock_price))
                
                # Calculate days to expiration
                days_to_expiry = atm_call["days_to_expiry"]
                
                if days_to_expiry <= 0:
                    continue
                
                # Calculate straddle price (ATM call + ATM put)
                straddle_price = atm_call["last_price"] + atm_put["last_price"]
                
                # Calculate implied move (as percentage of stock price)
                implied_move_pct = straddle_price / stock_price
                
                # Annualize to get implied volatility
                annualized_iv = implied_move_pct * math.sqrt(365 / days_to_expiry)
                
                # Calculate daily and weekly move
                daily_move_pct = annualized_iv / math.sqrt(365)
                weekly_move_pct = daily_move_pct * math.sqrt(5)  # 5 trading days
                
                # Calculate implied move for this expiration
                expiry_move_pct = daily_move_pct * math.sqrt(days_to_expiry)
                
                implied_moves[expiration] = {
                    "days_to_expiry": days_to_expiry,
                    "straddle_price": straddle_price,
                    "implied_move_percent": expiry_move_pct * 100,  # Convert to percentage
                    "implied_move_dollars": expiry_move_pct * stock_price,
                    "implied_volatility": annualized_iv * 100  # Convert to percentage
                }
            
            # Calculate average implied volatility
            if implied_moves:
                avg_iv = sum(m["implied_volatility"] for m in implied_moves.values()) / len(implied_moves)
            else:
                avg_iv = 0
            
            # Find short-term implied move (closest expiration >= 7 days)
            short_term_exp = None
            for exp, move_data in implied_moves.items():
                if move_data["days_to_expiry"] >= 7:
                    if not short_term_exp or move_data["days_to_expiry"] < implied_moves[short_term_exp]["days_to_expiry"]:
                        short_term_exp = exp
            
            # Find medium-term implied move (closest to 30 days)
            medium_term_exp = None
            for exp, move_data in implied_moves.items():
                if not medium_term_exp:
                    medium_term_exp = exp
                elif abs(move_data["days_to_expiry"] - 30) < abs(implied_moves[medium_term_exp]["days_to_expiry"] - 30):
                    medium_term_exp = exp
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "stock_price": stock_price,
                "average_implied_volatility": avg_iv,
                "all_expirations": implied_moves,
                "short_term": implied_moves.get(short_term_exp, None),
                "medium_term": implied_moves.get(medium_term_exp, None),
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed implied movement calculation for {ticker}")
            return result
            
        except Exception as e:
            logger.error(f"Error calculating implied movement for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def get_options_sentiment(self, ticker: str) -> Dict:
        """Get overall options sentiment for a ticker.
        
        Args:
            ticker: Stock ticker symbol
            
        Returns:
            Dictionary with options sentiment analysis
        """
        logger.info(f"Getting options sentiment for {ticker}")
        
        try:
            # Get various options data analyses
            options_flow = self.analyze_options_flow(ticker, days_back=10)
            unusual_strikes = self.find_unusual_strikes(ticker)
            options_sweeps = self.detect_options_sweeps(ticker)
            implied_movement = self.calculate_implied_movement(ticker)
            
            # Check if any analysis failed
            if any(d.get("status") == "error" for d in [options_flow, unusual_strikes, options_sweeps, implied_movement]):
                missing_data = [k for k, v in {"flow": options_flow, "strikes": unusual_strikes, 
                                              "sweeps": options_sweeps, "movement": implied_movement}.items() 
                               if v.get("status") == "error"]
                logger.warning(f"Missing data for {ticker} options sentiment: {missing_data}")
            
            # Extract sentiment from each analysis
            flow_trend = options_flow.get("recent_trend", "neutral") if options_flow.get("status") != "error" else "neutral"
            strike_trend = unusual_strikes.get("activity_trend", "neutral") if unusual_strikes.get("status") != "error" else "neutral"
            sweep_trend = options_sweeps.get("sweep_trend", "none") if options_sweeps.get("status") != "error" else "none"
            
            # Convert trend strings to numeric scores
            trend_scores = {
                "strongly_bullish": 2,
                "bullish": 1,
                "slightly_bullish": 0.5,
                "neutral": 0,
                "slightly_bearish": -0.5,
                "bearish": -1,
                "strongly_bearish": -2,
                "mixed": 0,
                "none": 0
            }
            
            # Calculate composite score
            flow_score = trend_scores.get(flow_trend, 0)
            strike_score = trend_scores.get(strike_trend, 0)
            sweep_score = trend_scores.get(sweep_trend, 0)
            
            # Weight the scores
            composite_score = flow_score * 0.4 + strike_score * 0.4 + sweep_score * 0.2
            
            # Determine overall sentiment
            if composite_score >= 1.5:
                overall_sentiment = "strongly_bullish"
            elif composite_score >= 0.6:
                overall_sentiment = "bullish"
            elif composite_score >= 0.2:
                overall_sentiment = "slightly_bullish"
            elif composite_score > -0.2:
                overall_sentiment = "neutral"
            elif composite_score > -0.6:
                overall_sentiment = "slightly_bearish"
            elif composite_score > -1.5:
                overall_sentiment = "bearish"
            else:
                overall_sentiment = "strongly_bearish"
            
            # Get implied volatility
            implied_vol = implied_movement.get("average_implied_volatility", 0) if implied_movement.get("status") != "error" else 0
            
            # Get expected move
            short_term_move = None
            if implied_movement.get("status") != "error" and implied_movement.get("short_term"):
                short_term_move = {
                    "percent": implied_movement["short_term"]["implied_move_percent"],
                    "dollars": implied_movement["short_term"]["implied_move_dollars"],
                    "days": implied_movement["short_term"]["days_to_expiry"]
                }
            
            # Determine if volatility is high
            high_volatility = implied_vol > 50  # 50% annualized IV is fairly high
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "overall_sentiment": overall_sentiment,
                "composite_score": composite_score,
                "flow_trend": flow_trend,
                "strike_trend": strike_trend,
                "sweep_trend": sweep_trend,
                "implied_volatility": implied_vol,
                "high_volatility": high_volatility,
                "expected_move": short_term_move,
                "unusual_call_strikes": [c["strike"] for c in unusual_strikes.get("unusual_calls", [])][:5] if unusual_strikes.get("status") != "error" else [],
                "unusual_put_strikes": [p["strike"] for p in unusual_strikes.get("unusual_puts", [])][:5] if unusual_strikes.get("status") != "error" else [],
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed options sentiment analysis for {ticker}: {overall_sentiment} (score: {composite_score:.2f})")
            return result
            
        except Exception as e:
            logger.error(f"Error getting options sentiment for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}

# Example usage
if __name__ == "__main__":
    fetcher = OptionsFlowFetcher()
    
    # Example for Biogen
    ticker = "BIIB"
    
    # Get options sentiment
    sentiment = fetcher.get_options_sentiment(ticker)
    print(f"Options sentiment for {ticker}: {sentiment['overall_sentiment']}")
    
    if sentiment.get("expected_move"):
        print(f"Expected move: {sentiment['expected_move']['percent']:.2f}% over next {sentiment['expected_move']['days']} days")
    
    # Get unusual options activity
    flow = fetcher.analyze_options_flow(ticker)
    print(f"Recent options flow trend: {flow.get('recent_trend', 'unknown')}")
    
    # Print unusual days
    for day in flow.get("unusual_days", [])[:2]:
        print(f"Unusual activity on {day['date']}: {day['unusual_type']}")