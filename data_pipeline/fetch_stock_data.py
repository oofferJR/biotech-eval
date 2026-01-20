"""
Stock Data Fetcher Module

This module handles fetching stock market data for biotech companies,
including price history, volume, market cap, and related metrics.
"""

import os
import logging
import requests
import json
import pandas as pd
from datetime import datetime, timedelta
from utils import create_directory, rate_limit

logger = logging.getLogger(__name__)

class StockDataFetcher:
    """
    Class to fetch and process stock market data for biotech companies.
    """
    
    def __init__(self, api_key):
        """
        Initialize the stock data fetcher.
        
        Args:
            api_key: Alpha Vantage API key
        """
        self.api_key = api_key
        self.base_url = "https://www.alphavantage.co/query"
        
        # Create cache directory
        self.cache_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'cache', 'stock')
        create_directory(self.cache_dir)
    
    @rate_limit(1)  # AlphaVantage has strict rate limits
    def _fetch_alpha_vantage_data(self, function, ticker, **kwargs):
        """
        Fetch data from Alpha Vantage API.
        
        Args:
            function: Alpha Vantage function name
            ticker: Company ticker symbol
            **kwargs: Additional parameters
            
        Returns:
            JSON response
        """
        params = {
            'function': function,
            'symbol': ticker,
            'apikey': self.api_key,
            **kwargs
        }
        
        response = requests.get(self.base_url, params=params)
        
        if response.status_code != 200:
            logger.error(f"Failed to fetch Alpha Vantage data: {response.status_code}")
            return {}
            
        data = response.json()
        
        # Check for error messages
        if 'Error Message' in data:
            logger.error(f"Alpha Vantage error: {data['Error Message']}")
            return {}
        
        return data
    
    def _fetch_daily_prices(self, ticker, outputsize='compact'):
        """
        Fetch daily stock prices.
        
        Args:
            ticker: Company ticker symbol
            outputsize: 'compact' for last 100 days, 'full' for 20+ years
            
        Returns:
            DataFrame of price data
        """
        logger.info(f"Fetching daily prices for {ticker}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{ticker}_daily.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 1 day old for 'compact' or 30 days for 'full'
        use_cache = (cache_age < 1 and outputsize == 'compact') or (cache_age < 30 and outputsize == 'full')
        
        if os.path.exists(cache_file) and use_cache:
            with open(cache_file, 'r') as f:
                data = json.load(f)
        else:
            # Fetch from API
            data = self._fetch_alpha_vantage_data('TIME_SERIES_DAILY', ticker, outputsize=outputsize)
            
            if data:
                # Cache the data
                with open(cache_file, 'w') as f:
                    json.dump(data, f)
        
        # Process the data
        if not data or 'Time Series (Daily)' not in data:
            logger.warning(f"No daily price data found for {ticker}")
            return pd.DataFrame()
        
        # Convert to dataframe
        time_series = data['Time Series (Daily)']
        df = pd.DataFrame.from_dict(time_series, orient='index')
        
        # Convert column names
        df.columns = [col.split('. ')[1] for col in df.columns]
        
        # Convert data types
        for col in df.columns:
            df[col] = pd.to_numeric(df[col])
        
        # Add date as column
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()
        
        return df
    
    def _fetch_company_overview(self, ticker):
        """
        Fetch company overview data.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary of company information
        """
        logger.info(f"Fetching company overview for {ticker}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{ticker}_overview.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 7 days old
        if os.path.exists(cache_file) and cache_age < 7:
            with open(cache_file, 'r') as f:
                return json.load(f)
        
        # Fetch from API
        data = self._fetch_alpha_vantage_data('OVERVIEW', ticker)
        
        if data:
            # Cache the data
            with open(cache_file, 'w') as f:
                json.dump(data, f)
        
        return data
    
    def _fetch_income_statement(self, ticker):
        """
        Fetch income statement data.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary of income statement data
        """
        logger.info(f"Fetching income statement for {ticker}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{ticker}_income.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 30 days old (quarterly reports don't change often)
        if os.path.exists(cache_file) and cache_age < 30:
            with open(cache_file, 'r') as f:
                return json.load(f)
        
        # Fetch from API
        data = self._fetch_alpha_vantage_data('INCOME_STATEMENT', ticker)
        
        if data:
            # Cache the data
            with open(cache_file, 'w') as f:
                json.dump(data, f)
        
        return data
    
    def _fetch_balance_sheet(self, ticker):
        """
        Fetch balance sheet data.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary of balance sheet data
        """
        logger.info(f"Fetching balance sheet for {ticker}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{ticker}_balance.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 30 days old
        if os.path.exists(cache_file) and cache_age < 30:
            with open(cache_file, 'r') as f:
                return json.load(f)
        
        # Fetch from API
        data = self._fetch_alpha_vantage_data('BALANCE_SHEET', ticker)
        
        if data:
            # Cache the data
            with open(cache_file, 'w') as f:
                json.dump(data, f)
        
        return data
    
    def _fetch_cash_flow(self, ticker):
        """
        Fetch cash flow data.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary of cash flow data
        """
        logger.info(f"Fetching cash flow for {ticker}")
        
        # Check cache
        cache_file = os.path.join(self.cache_dir, f"{ticker}_cash_flow.json")
        cache_age = float('inf')
        
        if os.path.exists(cache_file):
            cache_age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))).days
        
        # Use cache if less than 30 days old
        if os.path.exists(cache_file) and cache_age < 30:
            with open(cache_file, 'r') as f:
                return json.load(f)
        
        # Fetch from API
        data = self._fetch_alpha_vantage_data('CASH_FLOW', ticker)
        
        if data:
            # Cache the data
            with open(cache_file, 'w') as f:
                json.dump(data, f)
        
        return data
    
    def _calculate_volatility(self, price_df, window=30):
        """
        Calculate stock volatility.
        
        Args:
            price_df: DataFrame of price data
            window: Number of days for volatility calculation
            
        Returns:
            Volatility percentage
        """
        if price_df.empty or len(price_df) < window:
            return None
        
        # Calculate daily returns
        price_df['daily_return'] = price_df['close'].pct_change()
        
        # Calculate rolling standard deviation and annualize
        volatility = price_df['daily_return'].rolling(window=window).std() * (252 ** 0.5)  # Annualized
        
        # Get the most recent volatility
        latest_volatility = volatility.iloc[-1] if not volatility.empty else None
        
        return latest_volatility
    
    def _calculate_market_metrics(self, price_df, sp500_df=None):
        """
        Calculate market-related metrics like beta, correlation with sector, etc.
        
        Args:
            price_df: DataFrame of price data
            sp500_df: DataFrame of S&P 500 data (optional)
            
        Returns:
            Dictionary of market metrics
        """
        metrics = {}
        
        if price_df.empty:
            return metrics
        
        # Calculate simple metrics
        metrics['current_price'] = float(price_df['close'].iloc[-1])
        metrics['52w_high'] = float(price_df['high'].iloc[-252:].max() if len(price_df) >= 252 else price_df['high'].max())
        metrics['52w_low'] = float(price_df['low'].iloc[-252:].min() if len(price_df) >= 252 else price_df['low'].min())
        metrics['50d_ma'] = float(price_df['close'].rolling(window=50).mean().iloc[-1] if len(price_df) >= 50 else None)
        metrics['200d_ma'] = float(price_df['close'].rolling(window=200).mean().iloc[-1] if len(price_df) >= 200 else None)
        
        # Calculate price change
        if len(price_df) >= 2:
            metrics['1d_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-2] - 1) * 100)
        
        if len(price_df) >= 5:
            metrics['1w_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-5] - 1) * 100)
        
        if len(price_df) >= 22:
            metrics['1m_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-22] - 1) * 100)
        
        if len(price_df) >= 63:
            metrics['3m_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-63] - 1) * 100)
        
        if len(price_df) >= 252:
            metrics['1y_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-252] - 1) * 100)
        
        # Calculate volatility
        metrics['volatility_30d'] = float(self._calculate_volatility(price_df, 30) * 100) if len(price_df) >= 30 else None
        
        # Calculate beta if we have S&P 500 data
        if sp500_df is not None and not sp500_df.empty:
            # Align the dates
            combined = pd.merge(
                price_df['close'], 
                sp500_df['close'], 
                left_index=True, 
                right_index=True,
                how='inner',
                suffixes=('_stock', '_sp500')
            )
            
            if len(combined) > 30:  # Need enough data points
                # Calculate returns
                combined['return_stock'] = combined['close_stock'].pct_change()
                combined['return_sp500'] = combined['close_sp500'].pct_change()
                
                # Calculate beta
                covariance = combined['return_stock'].cov(combined['return_sp500'])
                variance = combined['return_sp500'].var()
                
                if variance != 0:
                    metrics['beta'] = float(covariance / variance)
        
        return metrics
    
    def fetch_stock_data(self, ticker):
        """
        Fetch comprehensive stock market data for a company.
        
        Args:
            ticker: Company ticker symbol
            
        Returns:
            Dictionary of stock data and metrics
        """
        logger.info(f"Fetching stock data for {ticker}")
        
        try:
            # Fetch various data components
            price_df = self._fetch_daily_prices(ticker)
            overview = self._fetch_company_overview(ticker)
            income_statement = self._fetch_income_statement(ticker)
            balance_sheet = self._fetch_balance_sheet(ticker)
            cash_flow = self._fetch_cash_flow(ticker)
            
            # Fetch S&P 500 data for comparison (if needed)
            sp500_df = self._fetch_daily_prices('SPY')  # Use SPY ETF as proxy
            
            # Calculate market metrics
            market_metrics = self._calculate_market_metrics(price_df, sp500_df)
            
            # Extract key financial metrics
            financial_metrics = {}
            
            if overview:
                financial_metrics.update({
                    'market_cap': overview.get('MarketCapitalization'),
                    'pe_ratio': overview.get('PERatio'),
                    'eps': overview.get('EPS'),
                    'dividend_yield': overview.get('DividendYield'),
                    'beta': overview.get('Beta'),
                    'sector': overview.get('Sector'),
                    'industry': overview.get('Industry'),
                    'description': overview.get('Description')
                })
            
            # Extract recent quarterly data
            quarterly_data = []
            
            if income_statement and 'quarterlyReports' in income_statement:
                for report in income_statement['quarterlyReports'][:4]:  # Last 4 quarters
                    quarter = {
                        'fiscal_date': report.get('fiscalDateEnding'),
                        'revenue': report.get('totalRevenue'),
                        'gross_profit': report.get('grossProfit'),
                        'net_income': report.get('netIncome'),
                        'r_and_d': report.get('researchAndDevelopment')
                    }
                    
                    # Add balance sheet data if available
                    if balance_sheet and 'quarterlyReports' in balance_sheet:
                        for bs_report in balance_sheet['quarterlyReports']:
                            if bs_report.get('fiscalDateEnding') == quarter['fiscal_date']:
                                quarter.update({
                                    'total_assets': bs_report.get('totalAssets'),
                                    'total_liabilities': bs_report.get('totalLiabilities'),
                                    'cash_and_equivalents': bs_report.get('cashAndCashEquivalentsAtCarryingValue'),
                                    'short_term_debt': bs_report.get('shortTermDebt'),
                                    'long_term_debt': bs_report.get('longTermDebt')
                                })
                                break
                    
                    # Add cash flow data if available
                    if cash_flow and 'quarterlyReports' in cash_flow:
                        for cf_report in cash_flow['quarterlyReports']:
                            if cf_report.get('fiscalDateEnding') == quarter['fiscal_date']:
                                quarter.update({
                                    'operating_cash_flow': cf_report.get('operatingCashflow'),
                                    'capital_expenditure': cf_report.get('capitalExpenditures'),
                                    'free_cash_flow': (
                                        float(cf_report.get('operatingCashflow', 0)) - 
                                        float(cf_report.get('capitalExpenditures', 0))
                                    ) if cf_report.get('operatingCashflow') and cf_report.get('capitalExpenditures') else None
                                })
                                break
                    
                    quarterly_data.append(quarter)
            
            # Calculate burn rate and cash runway if we have the necessary data
            cash_runway = None
            burn_rate = None
            
            if quarterly_data and len(quarterly_data) >= 2:
                # Get the most recent quarter
                latest_quarter = quarterly_data[0]
                
                if latest_quarter.get('cash_and_equivalents') and latest_quarter.get('operating_cash_flow'):
                    # Calculate monthly burn rate (convert quarterly to monthly)
                    burn_rate = abs(float(latest_quarter['operating_cash_flow'])) / 3
                    
                    # Calculate cash runway in months
                    if burn_rate > 0:
                        cash_runway = float(latest_quarter['cash_and_equivalents']) / burn_rate
            
            # Compile the results
            result = {
                'ticker': ticker,
                'company_name': overview.get('Name') if overview else None,
                'market_metrics': market_metrics,
                'financial_metrics': financial_metrics,
                'quarterly_data': quarterly_data,
                'price_history': price_df.reset_index().to_dict('records') if not price_df.empty else [],
                'burn_rate_monthly': burn_rate,
                'cash_runway_months': cash_runway,
                'fetch_date': datetime.now().isoformat()
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Error fetching stock data for {ticker}: {str(e)}")
            return {
                'ticker': ticker,
                'error': str(e),
                'fetch_date': datetime.now().isoformat()
            }