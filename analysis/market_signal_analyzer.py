"""
Module for analyzing market signals related to biotech companies.
Combines data on insider trading, options flow, and institutional holdings to detect smart money movement.
"""

import pandas as pd
import numpy as np
import logging
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Union
import sys
import os
import requests
from bs4 import BeautifulSoup
import re

# Add parent directory to path to import from data_pipeline
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from data_pipeline.fetch_insider_trading import InsiderTradingFetcher

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class MarketSignalAnalyzer:
    """Analyzes market signals for biotech companies."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the market signal analyzer.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.insider_trading_fetcher = InsiderTradingFetcher(cache_dir)
        
        # Define signal thresholds
        self.signal_thresholds = {
            "insider_trading": {
                "high_selling": -0.7,       # Net selling ratio below -0.7 is high selling
                "moderate_selling": -0.3,   # Net selling ratio between -0.7 and -0.3 is moderate selling
                "neutral": 0.3,             # Net trading ratio between -0.3 and 0.3 is neutral
                "moderate_buying": 0.7,     # Net buying ratio between 0.3 and 0.7 is moderate buying
                "high_buying": 1.0          # Net buying ratio above 0.7 is high buying
            },
            "options_flow": {
                "unusual_volume_ratio": 5.0,        # 5x normal volume is unusual
                "bullish_call_put_ratio": 2.0,      # Call/put ratio above 2.0 is bullish
                "bearish_call_put_ratio": 0.5,      # Call/put ratio below 0.5 is bearish
                "unusual_open_interest_change": 0.3 # 30% change in open interest is unusual
            },
            "institutional_holdings": {
                "significant_increase": 0.1,        # 10% increase in holdings is significant
                "significant_decrease": -0.1,       # 10% decrease in holdings is significant
                "new_position_threshold": 0.05,     # New position of 5% or more of market cap is significant
                "closed_position_threshold": 0.05   # Closed position of 5% or more of market cap is significant
            }
        }
    
    def analyze_insider_trading(self, ticker: str, days_back: int = 90) -> Dict:
        """Analyze insider trading activity.
        
        Args:
            ticker: Company stock ticker
            days_back: Number of days to look back
            
        Returns:
            Dictionary with insider trading analysis
        """
        logger.info(f"Analyzing insider trading for {ticker} over past {days_back} days")
        
        try:
            # Fetch insider trading data
            trades_df = self.insider_trading_fetcher.get_insider_trades(ticker, days_back)
            
            if trades_df.empty:
                return {"ticker": ticker, "status": "no_data", "message": "No insider trading data found"}
            
            # Calculate metrics
            total_transactions = len(trades_df)
            buy_transactions = len(trades_df[trades_df['transaction_type'].str.contains('Buy|buy|PURCHASE', na=False)])
            sell_transactions = len(trades_df[trades_df['transaction_type'].str.contains('Sell|sell|SALE', na=False)])
            other_transactions = total_transactions - buy_transactions - sell_transactions
            
            # Calculate total shares and value by type
            buy_shares = trades_df[trades_df['transaction_type'].str.contains('Buy|buy|PURCHASE', na=False)]['shares'].sum()
            sell_shares = trades_df[trades_df['transaction_type'].str.contains('Sell|sell|SALE', na=False)]['shares'].sum()
            
            buy_value = trades_df[trades_df['transaction_type'].str.contains('Buy|buy|PURCHASE', na=False)]['total_value'].sum()
            sell_value = trades_df[trades_df['transaction_type'].str.contains('Sell|sell|SALE', na=False)]['total_value'].sum()
            
            # Calculate net ratios
            net_transaction_ratio = (buy_transactions - sell_transactions) / total_transactions if total_transactions > 0 else 0
            net_shares_ratio = (buy_shares - sell_shares) / (buy_shares + sell_shares) if (buy_shares + sell_shares) > 0 else 0
            net_value_ratio = (buy_value - sell_value) / (buy_value + sell_value) if (buy_value + sell_value) > 0 else 0
            
            # Determine signal type based on net value ratio
            thresholds = self.signal_thresholds["insider_trading"]
            
            if net_value_ratio <= thresholds["high_selling"]:
                signal_type = "high_insider_selling"
                signal_strength = "high"
            elif net_value_ratio <= thresholds["moderate_selling"]:
                signal_type = "moderate_insider_selling"
                signal_strength = "moderate"
            elif net_value_ratio <= thresholds["neutral"]:
                signal_type = "neutral_insider_activity"
                signal_strength = "low"
            elif net_value_ratio <= thresholds["moderate_buying"]:
                signal_type = "moderate_insider_buying"
                signal_strength = "moderate"
            else:
                signal_type = "high_insider_buying"
                signal_strength = "high"
            
            # Get recent significant transactions
            significant_value_threshold = 100000  # $100k
            significant_transactions = trades_df[trades_df['total_value'] >= significant_value_threshold].to_dict('records')
            
            # Calculate cluster buying/selling (multiple insiders in short period)
            recent_days = 30
            recent_cutoff = datetime.now() - timedelta(days=recent_days)
            recent_trades = trades_df[trades_df['date'] >= recent_cutoff]
            
            unique_buyers = len(recent_trades[recent_trades['transaction_type'].str.contains('Buy|buy|PURCHASE', na=False)]['name'].unique())
            unique_sellers = len(recent_trades[recent_trades['transaction_type'].str.contains('Sell|sell|SALE', na=False)]['name'].unique())
            
            has_cluster_buying = unique_buyers >= 3
            has_cluster_selling = unique_sellers >= 3
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "period_days": days_back,
                "total_transactions": total_transactions,
                "buy_transactions": buy_transactions,
                "sell_transactions": sell_transactions,
                "other_transactions": other_transactions,
                "buy_shares": int(buy_shares),
                "sell_shares": int(sell_shares),
                "buy_value": float(buy_value),
                "sell_value": float(sell_value),
                "net_transaction_ratio": net_transaction_ratio,
                "net_shares_ratio": net_shares_ratio,
                "net_value_ratio": net_value_ratio,
                "signal_type": signal_type,
                "signal_strength": signal_strength,
                "has_cluster_buying": has_cluster_buying,
                "has_cluster_selling": has_cluster_selling,
                "unique_buyers_30d": unique_buyers,
                "unique_sellers_30d": unique_sellers,
                "significant_transactions": significant_transactions[:5],  # Limit to top 5
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed insider trading analysis for {ticker}: {signal_type} ({signal_strength})")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing insider trading for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def analyze_options_flow(self, ticker: str, days_back: int = 30) -> Dict:
        """Analyze options flow activity.
        
        Args:
            ticker: Company stock ticker
            days_back: Number of days to look back
            
        Returns:
            Dictionary with options flow analysis
        """
        logger.info(f"Analyzing options flow for {ticker} over past {days_back} days")
        
        # In a real implementation, this would fetch options data from an API
        # For this example, we'll simulate options data
        
        try:
            # Simulate options data
            options_data = self._simulate_options_data(ticker, days_back)
            
            if not options_data:
                return {"ticker": ticker, "status": "no_data", "message": "No options data found"}
            
            # Calculate call/put ratio
            total_call_volume = sum(day["call_volume"] for day in options_data)
            total_put_volume = sum(day["put_volume"] for day in options_data)
            
            call_put_ratio = total_call_volume / total_put_volume if total_put_volume > 0 else float('inf')
            
            # Calculate volume ratios
            avg_daily_call_volume = total_call_volume / len(options_data)
            avg_daily_put_volume = total_put_volume / len(options_data)
            
            # Check for unusual days
            unusual_days = []
            for day in options_data:
                call_volume_ratio = day["call_volume"] / avg_daily_call_volume if avg_daily_call_volume > 0 else 0
                put_volume_ratio = day["put_volume"] / avg_daily_put_volume if avg_daily_put_volume > 0 else 0
                
                if call_volume_ratio >= self.signal_thresholds["options_flow"]["unusual_volume_ratio"]:
                    unusual_days.append({
                        "date": day["date"],
                        "type": "unusual_call_volume",
                        "volume": day["call_volume"],
                        "volume_ratio": call_volume_ratio,
                        "open_interest_change": day["call_oi_change"]
                    })
                
                if put_volume_ratio >= self.signal_thresholds["options_flow"]["unusual_volume_ratio"]:
                    unusual_days.append({
                        "date": day["date"],
                        "type": "unusual_put_volume",
                        "volume": day["put_volume"],
                        "volume_ratio": put_volume_ratio,
                        "open_interest_change": day["put_oi_change"]
                    })
            
            # Check for unusual open interest changes
            unusual_oi_days = []
            for day in options_data:
                if abs(day["call_oi_change"]) >= self.signal_thresholds["options_flow"]["unusual_open_interest_change"]:
                    unusual_oi_days.append({
                        "date": day["date"],
                        "type": "unusual_call_oi_change",
                        "oi_change": day["call_oi_change"],
                        "volume": day["call_volume"]
                    })
                
                if abs(day["put_oi_change"]) >= self.signal_thresholds["options_flow"]["unusual_open_interest_change"]:
                    unusual_oi_days.append({
                        "date": day["date"],
                        "type": "unusual_put_oi_change",
                        "oi_change": day["put_oi_change"],
                        "volume": day["put_volume"]
                    })
            
            # Determine signal type
            thresholds = self.signal_thresholds["options_flow"]
            
            if call_put_ratio >= thresholds["bullish_call_put_ratio"] and len(unusual_days) > 0:
                signal_type = "strongly_bullish_options_flow"
                signal_strength = "high"
            elif call_put_ratio >= thresholds["bullish_call_put_ratio"]:
                signal_type = "bullish_options_flow"
                signal_strength = "moderate"
            elif call_put_ratio <= thresholds["bearish_call_put_ratio"] and len(unusual_days) > 0:
                signal_type = "strongly_bearish_options_flow"
                signal_strength = "high"
            elif call_put_ratio <= thresholds["bearish_call_put_ratio"]:
                signal_type = "bearish_options_flow"
                signal_strength = "moderate"
            else:
                signal_type = "neutral_options_flow"
                signal_strength = "low"
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "period_days": days_back,
                "total_call_volume": total_call_volume,
                "total_put_volume": total_put_volume,
                "call_put_ratio": call_put_ratio,
                "signal_type": signal_type,
                "signal_strength": signal_strength,
                "unusual_volume_days": unusual_days,
                "unusual_oi_change_days": unusual_oi_days,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed options flow analysis for {ticker}: {signal_type} ({signal_strength})")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing options flow for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def _simulate_options_data(self, ticker: str, days_back: int) -> List[Dict]:
        """Simulate options data for testing purposes.
        
        Args:
            ticker: Company stock ticker
            days_back: Number of days to look back
            
        Returns:
            List of dictionaries with simulated options data
        """
        # This is a placeholder function that returns simulated data
        # In a real implementation, this would fetch from an options data API
        
        # Seed random number generator for consistent results by ticker
        np.random.seed(hash(ticker) % 10000)
        
        data = []
        today = datetime.now()
        
        # Base volumes - different by ticker
        base_call_volume = np.random.randint(500, 5000)
        base_put_volume = np.random.randint(300, 3000)
        
        # Trending direction - different by ticker
        trend_direction = np.random.choice([-1, 1], p=[0.4, 0.6])  # Slightly more likely to be bullish
        
        # Generate data for each day
        for i in range(days_back):
            date = today - timedelta(days=i)
            date_str = date.strftime("%Y-%m-%d")
            
            # Add trend and randomness
            trend_factor = 1 + (trend_direction * i * 0.01)
            random_factor = np.random.normal(1, 0.3)
            
            call_volume = int(base_call_volume * trend_factor * random_factor)
            put_volume = int(base_put_volume * (2 - trend_factor) * random_factor)
            
            # Random spikes on some days
            if np.random.random() < 0.1:  # 10% chance of spike
                spike_factor = np.random.randint(3, 8)
                if np.random.random() < 0.7:  # 70% chance spike is in calls
                    call_volume *= spike_factor
                else:
                    put_volume *= spike_factor
            
            # Open interest changes
            call_oi_change = np.random.normal(0, 0.15)  # -15% to +15% change typically
            put_oi_change = np.random.normal(0, 0.15)
            
            # Add to data
            data.append({
                "date": date_str,
                "call_volume": call_volume,
                "put_volume": put_volume,
                "call_oi": int(call_volume * np.random.uniform(3, 7)),  # OI is typically 3-7x daily volume
                "put_oi": int(put_volume * np.random.uniform(3, 7)),
                "call_oi_change": call_oi_change,
                "put_oi_change": put_oi_change
            })
        
        return data
    
    def analyze_institutional_holdings(self, ticker: str) -> Dict:
        """Analyze institutional holdings changes.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with institutional holdings analysis
        """
        logger.info(f"Analyzing institutional holdings for {ticker}")
        
        # In a real implementation, this would fetch 13F data from an API
        # For this example, we'll simulate institutional holdings data
        
        try:
            # Simulate institutional holdings data
            holdings_data = self._simulate_institutional_holdings(ticker)
            
            if not holdings_data:
                return {"ticker": ticker, "status": "no_data", "message": "No institutional holdings data found"}
            
            # Calculate metrics
            total_institutions = len(holdings_data)
            
            increasing_positions = [h for h in holdings_data if h["change_percentage"] > 0]
            decreasing_positions = [h for h in holdings_data if h["change_percentage"] < 0]
            new_positions = [h for h in holdings_data if h["is_new_position"]]
            closed_positions = [h for h in holdings_data if h["is_closed_position"]]
            
            # Calculate significant changes
            threshold = self.signal_thresholds["institutional_holdings"]
            
            significant_increases = [h for h in holdings_data if h["change_percentage"] >= threshold["significant_increase"]]
            significant_decreases = [h for h in holdings_data if h["change_percentage"] <= threshold["significant_decrease"]]
            significant_new_positions = [h for h in holdings_data if h["is_new_position"] and h["ownership_percentage"] >= threshold["new_position_threshold"]]
            significant_closed_positions = [h for h in holdings_data if h["is_closed_position"] and h["previous_ownership_percentage"] >= threshold["closed_position_threshold"]]
            
            # Calculate net change
            total_shares_current = sum(h["current_shares"] for h in holdings_data)
            total_shares_previous = sum(h["previous_shares"] for h in holdings_data)
            
            net_share_change = total_shares_current - total_shares_previous
            net_percentage_change = net_share_change / total_shares_previous if total_shares_previous > 0 else 0
            
            # Determine signal type
            if net_percentage_change >= threshold["significant_increase"] and len(significant_increases) > len(significant_decreases):
                signal_type = "strong_institutional_buying"
                signal_strength = "high"
            elif net_percentage_change >= threshold["significant_increase"]:
                signal_type = "institutional_buying"
                signal_strength = "moderate"
            elif net_percentage_change <= threshold["significant_decrease"] and len(significant_decreases) > len(significant_increases):
                signal_type = "strong_institutional_selling"
                signal_strength = "high"
            elif net_percentage_change <= threshold["significant_decrease"]:
                signal_type = "institutional_selling"
                signal_strength = "moderate"
            else:
                signal_type = "neutral_institutional_activity"
                signal_strength = "low"
            
            # Compile results
            result = {
                "ticker": ticker,
                "status": "success",
                "total_institutions": total_institutions,
                "institutions_increasing": len(increasing_positions),
                "institutions_decreasing": len(decreasing_positions),
                "new_positions": len(new_positions),
                "closed_positions": len(closed_positions),
                "significant_increases": len(significant_increases),
                "significant_decreases": len(significant_decreases),
                "significant_new_positions": len(significant_new_positions),
                "significant_closed_positions": len(significant_closed_positions),
                "net_share_change": net_share_change,
                "net_percentage_change": net_percentage_change,
                "signal_type": signal_type,
                "signal_strength": signal_strength,
                "top_holders": sorted(holdings_data, key=lambda x: x["current_shares"], reverse=True)[:10],
                "largest_increases": sorted(increasing_positions, key=lambda x: x["change_shares"], reverse=True)[:5],
                "largest_decreases": sorted(decreasing_positions, key=lambda x: x["change_shares"])[:5],
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed institutional holdings analysis for {ticker}: {signal_type} ({signal_strength})")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing institutional holdings for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}
    
    def _simulate_institutional_holdings(self, ticker: str) -> List[Dict]:
        """Simulate institutional holdings data for testing purposes.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            List of dictionaries with simulated institutional holdings data
        """
        # This is a placeholder function that returns simulated data
        # In a real implementation, this would fetch from a 13F filings database
        
        # Seed random number generator for consistent results by ticker
        np.random.seed(hash(ticker) % 10000)
        
        # Number of institutions
        num_institutions = np.random.randint(50, 200)
        
        # Company shares outstanding (different by ticker)
        shares_outstanding = np.random.randint(50000000, 500000000)
        
        # Institutional sentiment (different by ticker)
        institutional_sentiment = np.random.normal(0, 1)  # Positive means bullish, negative means bearish
        
        # Famous institutions
        famous_institutions = [
            "BlackRock", "Vanguard", "State Street", "Fidelity", "T. Rowe Price",
            "Wellington Management", "Capital Research", "JPMorgan", "Goldman Sachs",
            "Morgan Stanley", "Invesco", "Dimensional Fund Advisors", "Geode Capital",
            "Renaissance Technologies", "D.E. Shaw", "Two Sigma", "AQR Capital",
            "Point72 Asset Management", "Citadel", "Millennium Management"
        ]
        
        data = []
        
        # Generate data for each institution
        for i in range(num_institutions):
            # Determine if this is a famous institution
            is_famous = i < len(famous_institutions)
            institution_name = famous_institutions[i] if is_famous else f"Institution {i+1}"
            
            # Determine if this is a new position, closed position, or continuing position
            position_type = np.random.choice(["new", "closed", "continuing"], p=[0.1, 0.1, 0.8])
            
            # Base holdings (larger for famous institutions)
            base_holdings_percentage = np.random.uniform(0.001, 0.02) * (3 if is_famous else 1)
            
            if position_type == "new":
                # New position
                current_shares = int(shares_outstanding * base_holdings_percentage)
                previous_shares = 0
                is_new_position = True
                is_closed_position = False
                current_percentage = current_shares / shares_outstanding
                previous_percentage = 0
            elif position_type == "closed":
                # Closed position
                current_shares = 0
                previous_shares = int(shares_outstanding * base_holdings_percentage)
                is_new_position = False
                is_closed_position = True
                current_percentage = 0
                previous_percentage = previous_shares / shares_outstanding
            else:
                # Continuing position
                previous_shares = int(shares_outstanding * base_holdings_percentage)
                
                # Determine change direction based on institutional sentiment
                if institutional_sentiment > 0:
                    # More likely to increase if bullish sentiment
                    change_direction = np.random.choice([1, -1], p=[0.7, 0.3])
                else:
                    # More likely to decrease if bearish sentiment
                    change_direction = np.random.choice([1, -1], p=[0.3, 0.7])
                
                # Change amount
                change_percentage = np.random.uniform(0.05, 0.3) * change_direction
                
                # Calculate current shares
                current_shares = int(previous_shares * (1 + change_percentage))
                current_shares = max(0, current_shares)  # Ensure non-negative
                
                is_new_position = False
                is_closed_position = False
                current_percentage = current_shares / shares_outstanding
                previous_percentage = previous_shares / shares_outstanding
            
            # Calculate changes
            change_shares = current_shares - previous_shares
            change_percentage = change_shares / previous_shares if previous_shares > 0 else float('inf')
            
            data.append({
                "institution": institution_name,
                "current_shares": current_shares,
                "previous_shares": previous_shares,
                "change_shares": change_shares,
                "change_percentage": change_percentage,
                "ownership_percentage": current_percentage,
                "previous_ownership_percentage": previous_percentage,
                "is_new_position": is_new_position,
                "is_closed_position": is_closed_position,
                "filing_date": (datetime.now() - timedelta(days=np.random.randint(1, 90))).strftime("%Y-%m-%d")
            })
        
        return data
    
    def consolidate_market_signals(self, ticker: str) -> Dict:
        """Consolidate all market signals for a company.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            Dictionary with consolidated market signals
        """
        logger.info(f"Consolidating market signals for {ticker}")
        
        try:
            # Get signals from each source
            insider_signals = self.analyze_insider_trading(ticker)
            options_signals = self.analyze_options_flow(ticker)
            institutional_signals = self.analyze_institutional_holdings(ticker)
            
            # Check if any signals failed
            if insider_signals.get("status") == "error":
                insider_signals = {"signal_type": "unknown", "signal_strength": "unknown"}
            
            if options_signals.get("status") == "error":
                options_signals = {"signal_type": "unknown", "signal_strength": "unknown"}
                
            if institutional_signals.get("status") == "error":
                institutional_signals = {"signal_type": "unknown", "signal_strength": "unknown"}
            
            # Define signal strengths for scoring
            strength_scores = {
                "high": 3,
                "moderate": 2,
                "low": 1,
                "unknown": 0
            }
            
            # Define signal types for scoring
            signal_type_scores = {
                # Bullish signals
                "high_insider_buying": 3,
                "moderate_insider_buying": 2,
                "strongly_bullish_options_flow": 3,
                "bullish_options_flow": 2,
                "strong_institutional_buying": 3,
                "institutional_buying": 2,
                
                # Neutral signals
                "neutral_insider_activity": 0,
                "neutral_options_flow": 0,
                "neutral_institutional_activity": 0,
                
                # Bearish signals
                "high_insider_selling": -3,
                "moderate_insider_selling": -2,
                "strongly_bearish_options_flow": -3,
                "bearish_options_flow": -2,
                "strong_institutional_selling": -3,
                "institutional_selling": -2,
                
                # Unknown
                "unknown": 0
            }
            
            # Calculate overall score
            insider_score = signal_type_scores.get(insider_signals.get("signal_type", "unknown"), 0)
            options_score = signal_type_scores.get(options_signals.get("signal_type", "unknown"), 0)
            institutional_score = signal_type_scores.get(institutional_signals.get("signal_type", "unknown"), 0)
            
            # Weight by strength
            insider_weight = strength_scores.get(insider_signals.get("signal_strength", "unknown"), 0)
            options_weight = strength_scores.get(options_signals.get("signal_strength", "unknown"), 0)
            institutional_weight = strength_scores.get(institutional_signals.get("signal_strength", "unknown"), 0)
            
            # Calculate weighted score
            total_weight = insider_weight + options_weight + institutional_weight
            
            if total_weight > 0:
                weighted_score = (
                    (insider_score * insider_weight) +
                    (options_score * options_weight) +
                    (institutional_score * institutional_weight)
                ) / total_weight
            else:
                weighted_score = 0
            
            # Determine overall signal
            if weighted_score >= 2:
                overall_signal = "strongly_bullish"
            elif weighted_score >= 1:
                overall_signal = "bullish"
            elif weighted_score > -1:
                overall_signal = "neutral"
            elif weighted_score > -2:
                overall_signal = "bearish"
            else:
                overall_signal = "strongly_bearish"
            
            # Determine if signals are conflicting
            signal_directions = []
            
            if insider_score > 0:
                signal_directions.append("bullish")
            elif insider_score < 0:
                signal_directions.append("bearish")
                
            if options_score > 0:
                signal_directions.append("bullish")
            elif options_score < 0:
                signal_directions.append("bearish")
                
            if institutional_score > 0:
                signal_directions.append("bullish")
            elif institutional_score < 0:
                signal_directions.append("bearish")
            
            has_conflicting_signals = "bullish" in signal_directions and "bearish" in signal_directions
            
            # Compile results
            result = {
                "ticker": ticker,
                "overall_signal": overall_signal,
                "weighted_score": weighted_score,
                "has_conflicting_signals": has_conflicting_signals,
                "insider_signal": {
                    "type": insider_signals.get("signal_type", "unknown"),
                    "strength": insider_signals.get("signal_strength", "unknown"),
                    "score": insider_score
                },
                "options_signal": {
                    "type": options_signals.get("signal_type", "unknown"),
                    "strength": options_signals.get("signal_strength", "unknown"),
                    "score": options_score
                },
                "institutional_signal": {
                    "type": institutional_signals.get("signal_type", "unknown"),
                    "strength": institutional_signals.get("signal_strength", "unknown"),
                    "score": institutional_score
                },
                "detailed_signals": {
                    "insider": insider_signals,
                    "options": options_signals,
                    "institutional": institutional_signals
                },
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Consolidated market signals for {ticker}: {overall_signal} (score: {weighted_score:.2f})")
            return result
            
        except Exception as e:
            logger.error(f"Error consolidating market signals for {ticker}: {str(e)}")
            return {"ticker": ticker, "status": "error", "message": str(e)}

# Example usage
if __name__ == "__main__":
    analyzer = MarketSignalAnalyzer()
    
    # Analyze a stock
    ticker = "BIIB"
    
    # Analyze individual signals
    insider_analysis = analyzer.analyze_insider_trading(ticker)
    options_analysis = analyzer.analyze_options_flow(ticker)
    institutional_analysis = analyzer.analyze_institutional_holdings(ticker)
    
    # Print individual signal types
    print(f"Insider Signal: {insider_analysis.get('signal_type', 'unknown')}")
    print(f"Options Signal: {options_analysis.get('signal_type', 'unknown')}")
    print(f"Institutional Signal: {institutional_analysis.get('signal_type', 'unknown')}")
    
    # Consolidate signals
    consolidated = analyzer.consolidate_market_signals(ticker)
    print(f"Consolidated Signal: {consolidated.get('overall_signal', 'unknown')}")
    print(f"Weighted Score: {consolidated.get('weighted_score', 0):.2f}")

            