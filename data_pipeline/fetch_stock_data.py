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
from data_pipeline.utils import create_directory, rate_limit, parse_number, cache_age_days, mark_cache_fetched, cache_path


def _price_history_records(price_df):
    """DataFrame indexed by date -> list of {'date': 'YYYY-MM-DD', open/high/low/close/volume}."""
    if price_df is None or price_df.empty:
        return []
    cols = [c for c in ('open', 'high', 'low', 'close', 'volume') if c in price_df.columns]
    records = []
    for idx, row in price_df[cols].iterrows():
        rec = {'date': idx.strftime('%Y-%m-%d') if hasattr(idx, 'strftime') else str(idx)}
        rec.update({c: float(row[c]) for c in cols if not pd.isna(row[c])})
        records.append(rec)
    return records


def _tiingo_record(r):
    """
    One Tiingo EOD row as split/dividend-adjusted OHLCV. Raw prices jump at
    every split; small biotechs reverse-split often, which would turn into
    fake +900% / -90% returns.
    """
    def pick(key):
        v = r.get('adj' + key[0].upper() + key[1:])
        return v if v is not None else r.get(key)
    rec = {'date': r['date'][:10]}
    for key in ('open', 'high', 'low', 'close', 'volume'):
        v = pick(key)
        if v is not None:
            rec[key] = v
    return rec


def _records_to_price_df(records):
    """Inverse of _price_history_records."""
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records)
    df['date'] = pd.to_datetime(df['date'])
    return df.set_index('date').sort_index()


def _free_cash_flow(operating_cash_flow, capital_expenditure):
    """Operating cash flow minus capex, or None if either is missing/unparseable."""
    ocf = parse_number(operating_cash_flow)
    capex = parse_number(capital_expenditure)
    if ocf is None or capex is None:
        return None
    return ocf - capex

logger = logging.getLogger(__name__)

# What each market-data source's terms allow. Shown in reports, and used to
# refuse personal-use-only sources when `require_licensed` is set.
DATA_LICENSES = {
    'tiingo': {'label': 'Tiingo', 'commercial': True,
               'note': 'Licensed under your Tiingo plan (internal commercial use; redistribution needs the redistribution tier)'},
    'yfinance': {'label': 'Yahoo Finance via yfinance', 'commercial': False,
                 'note': 'Personal, non-commercial use only (Yahoo terms)'},
    'alphavantage': {'label': 'Alpha Vantage (free tier)', 'commercial': False,
                     'note': 'Personal use only without a commercial agreement'},
}

class StockDataFetcher:
    """
    Class to fetch and process stock market data for biotech companies.
    """
    
    TIINGO_URL = "https://api.tiingo.com/tiingo/daily/{ticker}/prices"

    def __init__(self, api_key, source='auto', fetch_fundamentals=False, tiingo_key=None,
                 require_licensed=False):
        """
        Initialize the stock data fetcher.

        Args:
            api_key: Alpha Vantage API key
            source: 'auto' (Tiingo if a key is set, else yfinance, else
                    Alpha Vantage), 'tiingo', 'yfinance' or 'alphavantage'
            tiingo_key: Tiingo API token (the licensed option for commercial use)
            require_licensed: Refuse sources whose terms are personal-use only
                    (yfinance, Alpha Vantage free tier)
            fetch_fundamentals: Also pull Alpha Vantage income/balance/cash-flow
                    statements (3 extra calls per ticker). Off by default: SEC
                    filings already cover these and the free tier allows
                    only 25 calls/day.
        """
        self.api_key = api_key
        self.tiingo_key = tiingo_key or os.environ.get('TIINGO_API_KEY')
        self.source = source
        self.require_licensed = require_licensed
        self.fetch_fundamentals = fetch_fundamentals
        self.base_url = "https://www.alphavantage.co/query"
        
        # Create cache directory
        self.cache_dir = cache_path('stock')
        create_directory(self.cache_dir)
    
    @rate_limit(5)  # Alpha Vantage free tier: 5 calls/minute, 25/day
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
        
        if not self.api_key:
            logger.error("No Alpha Vantage API key configured (set ALPHA_VANTAGE_API_KEY)")
            return {}
        
        try:
            response = requests.get(self.base_url, params=params, timeout=30)
        except requests.RequestException as e:
            logger.error(f"Alpha Vantage request failed: {e}")
            return {}
        
        if response.status_code != 200:
            logger.error(f"Failed to fetch Alpha Vantage data: {response.status_code}")
            return {}
            
        try:
            data = response.json()
        except ValueError:
            logger.error("Alpha Vantage returned a non-JSON response")
            return {}
        
        # Check for error messages. Rate-limit and quota notices come back as
        # 200 responses with a 'Note' or 'Information' key; treat them as errors
        # so they never get written to the cache as if they were real data.
        for error_key in ('Error Message', 'Note', 'Information'):
            if error_key in data:
                logger.error(f"Alpha Vantage {error_key}: {data[error_key]}")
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
            cache_age = cache_age_days(cache_file)
        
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
                mark_cache_fetched(cache_file)
        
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
            cache_age = cache_age_days(cache_file)
        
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
            mark_cache_fetched(cache_file)
        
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
            cache_age = cache_age_days(cache_file)
        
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
            mark_cache_fetched(cache_file)
        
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
            cache_age = cache_age_days(cache_file)
        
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
            mark_cache_fetched(cache_file)
        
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
            cache_age = cache_age_days(cache_file)
        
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
            mark_cache_fetched(cache_file)
        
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
        metrics['50d_ma'] = float(price_df['close'].rolling(window=50).mean().iloc[-1]) if len(price_df) >= 50 else None
        metrics['200d_ma'] = float(price_df['close'].rolling(window=200).mean().iloc[-1]) if len(price_df) >= 200 else None
        
        # Calculate price change
        if len(price_df) >= 2:
            metrics['1d_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-2] - 1) * 100)
        
        if len(price_df) >= 5:
            metrics['1w_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-5] - 1) * 100)
        
        if len(price_df) >= 22:
            metrics['1m_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-22] - 1) * 100)
        
        if len(price_df) >= 63:
            metrics['3m_change'] = float((price_df['close'].iloc[-1] / price_df['close'].iloc[-63] - 1) * 100)
        
        # A "1y" history has ~250 rows (holidays vary), so go by calendar span
        if len(price_df) >= 2 and (price_df.index[-1] - price_df.index[0]).days >= 360:
            year_ago = price_df['close'][price_df.index <= price_df.index[-1] - pd.Timedelta(days=365)]
            base = year_ago.iloc[-1] if len(year_ago) else price_df['close'].iloc[0]
            metrics['1y_change'] = float((price_df['close'].iloc[-1] / base - 1) * 100)
        
        # Calculate volatility
        vol = self._calculate_volatility(price_df, 30)
        metrics['volatility_30d'] = float(vol * 100) if vol is not None and not pd.isna(vol) else None
        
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
    
    def _allowed(self, source):
        if self.require_licensed and not DATA_LICENSES[source]['commercial']:
            logger.warning(f"Skipping {DATA_LICENSES[source]['label']}: {DATA_LICENSES[source]['note']} "
                           f"(market_data.require_licensed is on)")
            return False
        return True

    @rate_limit(50)  # Tiingo allows thousands/hour on paid plans; stay polite
    def _fetch_tiingo(self, ticker, max_age_days=1, days=366):
        """
        One year of daily prices from Tiingo (needs TIINGO_API_KEY).

        Returns:
            (price DataFrame indexed by date with open/high/low/close/volume, overview dict)
        """
        cache_file = os.path.join(self.cache_dir, f"{ticker}_tiingo.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r') as f:
                cached = json.load(f)
            return _records_to_price_df(cached.get('prices', [])), cached.get('overview', {})

        params = {'startDate': (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d'),
                  'token': self.tiingo_key, 'format': 'json'}
        try:
            response = requests.get(self.TIINGO_URL.format(ticker=ticker.lower()), params=params, timeout=30,
                                    headers={'Content-Type': 'application/json'})
            if response.status_code == 404:
                return pd.DataFrame(), {}
            response.raise_for_status()
            rows = response.json()
        except Exception as e:
            logger.error(f"Tiingo price fetch failed for {ticker}: {e}")
            return pd.DataFrame(), {}
        if not isinstance(rows, list) or not rows:
            return pd.DataFrame(), {}

        records = [_tiingo_record(r) for r in rows if r.get('date')]
        records = [{k: v for k, v in r.items() if v is not None} for r in records]
        price_df = _records_to_price_df(records)
        overview = {}
        if not price_df.empty:
            overview = {'52WeekHigh': float(price_df['high'].max()), '52WeekLow': float(price_df['low'].min())}
        with open(cache_file, 'w') as f:
            json.dump({'prices': records, 'overview': overview}, f)
        mark_cache_fetched(cache_file)
        return price_df, overview

    def _fetch_prices_and_overview(self, ticker):
        """
        Get (price_df, overview, spy_df, source_name) from the best available source.
        The overview dict uses Alpha Vantage OVERVIEW key names either way.
        """
        if self.source == 'tiingo' or (self.source == 'auto' and self.tiingo_key):
            if not self.tiingo_key:
                logger.warning("market_data.source is 'tiingo' but TIINGO_API_KEY is not set")
            else:
                price_df, overview = self._fetch_tiingo(ticker)
                if not price_df.empty:
                    spy_df, _ = self._fetch_tiingo('SPY')
                    return price_df, overview, spy_df, 'tiingo'
            if self.source == 'tiingo':
                return pd.DataFrame(), {}, pd.DataFrame(), 'tiingo'
            logger.info(f"Tiingo had no data for {ticker}; trying other sources")

        if self.source in ('auto', 'yfinance') and self._allowed('yfinance'):
            price_df, overview = self._fetch_yfinance(ticker)
            if not price_df.empty:
                spy_df, _ = self._fetch_yfinance('SPY')
                return price_df, overview, spy_df, 'yfinance'
            if self.source == 'yfinance' or not self.api_key:
                logger.warning(f"No price data for {ticker} (yfinance found nothing; no Alpha Vantage key to fall back on)")
                return pd.DataFrame(), {}, pd.DataFrame(), 'yfinance'
            logger.info(f"yfinance had no data for {ticker}; falling back to Alpha Vantage")

        if not self._allowed('alphavantage'):
            return pd.DataFrame(), {}, pd.DataFrame(), 'none'
        price_df = self._fetch_daily_prices(ticker)
        # OVERVIEW is premium-only on Alpha Vantage now; don't burn a call on it
        overview = self._fetch_company_overview(ticker) if self.fetch_fundamentals else {}
        spy_df = self._fetch_daily_prices('SPY') if not price_df.empty else pd.DataFrame()
        return price_df, overview, spy_df, 'alphavantage'

    def _fetch_yfinance(self, ticker, max_age_days=1):
        """
        One year of daily prices plus overview fields from Yahoo Finance (no key needed).

        Returns:
            (price DataFrame indexed by date with open/high/low/close/volume, overview dict)
        """
        cache_file = os.path.join(self.cache_dir, f"{ticker}_yf.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r') as f:
                cached = json.load(f)
            return _records_to_price_df(cached.get('prices', [])), cached.get('overview', {})

        try:
            import yfinance as yf
        except ImportError:
            logger.info("yfinance not installed")
            return pd.DataFrame(), {}

        try:
            t = yf.Ticker(ticker)
            hist = t.history(period='1y', auto_adjust=True)      # split-adjusted: reverse splits are common
        except Exception as e:
            logger.error(f"yfinance price fetch failed for {ticker}: {e}")
            return pd.DataFrame(), {}

        if hist is None or hist.empty:
            return pd.DataFrame(), {}

        hist = hist.rename(columns=str.lower)[['open', 'high', 'low', 'close', 'volume']]
        hist.index = pd.to_datetime(hist.index).tz_localize(None).normalize()

        overview = {}
        try:
            fi = t.fast_info
            overview.update({
                'MarketCapitalization': fi.get('marketCap') if hasattr(fi, 'get') else fi['marketCap'],
                '52WeekHigh': fi['yearHigh'],
                '52WeekLow': fi['yearLow'],
                '50DayMovingAverage': fi['fiftyDayAverage'],
                '200DayMovingAverage': fi['twoHundredDayAverage'],
            })
        except Exception as e:
            logger.debug(f"yfinance fast_info failed for {ticker}: {e}")
        try:
            info = t.info or {}
            overview.update({
                'Name': info.get('longName') or info.get('shortName'),
                'Sector': info.get('sector'),
                'Industry': info.get('industry'),
                'Beta': info.get('beta'),
                'PERatio': info.get('trailingPE'),
                'EPS': info.get('trailingEps'),
            })
        except Exception as e:
            logger.debug(f"yfinance info failed for {ticker}: {e}")

        overview = {k: v for k, v in overview.items() if v is not None}
        with open(cache_file, 'w') as f:
            json.dump({'prices': _price_history_records(hist), 'overview': overview}, f)
        mark_cache_fetched(cache_file)
        return hist, overview

    def fetch_price_history(self, ticker, start, end=None, max_age_days=1):
        """
        Daily prices between two dates (for backtests), from Tiingo if a key
        is set, else yfinance unless require_licensed is on.

        Args:
            start, end: 'YYYY-MM-DD' strings (end defaults to today)

        Returns:
            (price DataFrame indexed by date, source name)
        """
        end = end or datetime.now().strftime('%Y-%m-%d')
        use_tiingo = self.source == 'tiingo' or (self.source == 'auto' and self.tiingo_key)
        source = 'tiingo' if use_tiingo and self.tiingo_key else 'yfinance'
        if source == 'yfinance' and not self._allowed('yfinance'):
            return pd.DataFrame(), 'none'
        cache_file = os.path.join(self.cache_dir, f"{ticker}_{start}_{end}_{source}_adj_hist.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r') as f:
                return _records_to_price_df(json.load(f)), source

        records = []
        try:
            if source == 'tiingo':
                params = {'startDate': start, 'endDate': end, 'token': self.tiingo_key, 'format': 'json'}
                response = requests.get(self.TIINGO_URL.format(ticker=ticker.lower()), params=params, timeout=60,
                                        headers={'Content-Type': 'application/json'})
                response.raise_for_status()
                records = [_tiingo_record(r) for r in response.json() or [] if r.get('date')]
            else:
                import yfinance as yf
                hist = yf.Ticker(ticker).history(start=start, end=end, auto_adjust=True)
                if hist is not None and not hist.empty:
                    hist = hist.rename(columns=str.lower)[['open', 'high', 'low', 'close', 'volume']]
                    hist.index = pd.to_datetime(hist.index).tz_localize(None).normalize()
                    records = _price_history_records(hist)
        except Exception as e:
            logger.error(f"Price history fetch failed for {ticker} ({source}): {e}")
            return pd.DataFrame(), source

        with open(cache_file, 'w') as f:
            json.dump(records, f)
        mark_cache_fetched(cache_file)
        return _records_to_price_df(records), source

    def stock_result_from_prices(self, ticker, price_df, spy_df=None, source='unknown'):
        """
        The fetch_stock_data() payload rebuilt from a price history alone,
        e.g. one truncated to a past date for a point-in-time backtest.
        """
        if price_df is None or price_df.empty:
            return {'ticker': ticker, 'error': 'No price data available'}
        last_year = price_df[price_df.index >= price_df.index.max() - pd.Timedelta(days=365)]
        return {
            'ticker': ticker,
            'market_metrics': self._calculate_market_metrics(price_df, spy_df if spy_df is not None else pd.DataFrame()),
            'financial_metrics': {'52w_high': float(last_year['high'].max()) if 'high' in last_year else None,
                                  '52w_low': float(last_year['low'].min()) if 'low' in last_year else None},
            'quarterly_data': [],
            'price_history': _price_history_records(price_df),
            'data_source': source,
            'data_license': DATA_LICENSES.get(source, {}),
        }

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
            price_df, overview, sp500_df, source = self._fetch_prices_and_overview(ticker)
            if price_df.empty:
                return {'ticker': ticker, 'error': 'No price data available',
                        'fetch_date': datetime.now().isoformat()}

            income_statement = balance_sheet = cash_flow = {}
            if self.fetch_fundamentals and self.api_key:
                income_statement = self._fetch_income_statement(ticker)
                balance_sheet = self._fetch_balance_sheet(ticker)
                cash_flow = self._fetch_cash_flow(ticker)
            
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
                    '52w_high': overview.get('52WeekHigh'),
                    '52w_low': overview.get('52WeekLow'),
                    '50d_ma': overview.get('50DayMovingAverage'),
                    '200d_ma': overview.get('200DayMovingAverage'),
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
                                    'free_cash_flow': _free_cash_flow(
                                        cf_report.get('operatingCashflow'),
                                        cf_report.get('capitalExpenditures')
                                    )
                                })
                                break
                    
                    quarterly_data.append(quarter)
            
            # Calculate burn rate and cash runway if we have the necessary data
            cash_runway = None
            burn_rate = None
            
            if quarterly_data and len(quarterly_data) >= 2:
                # Get the most recent quarter
                latest_quarter = quarterly_data[0]
                
                cash = parse_number(latest_quarter.get('cash_and_equivalents'))
                ocf = parse_number(latest_quarter.get('operating_cash_flow'))
                # Only a negative operating cash flow is a burn. A company with
                # positive operating cash flow isn't burning cash at all.
                if cash is not None and ocf is not None and ocf < 0:
                    burn_rate = abs(ocf) / 3  # quarterly -> monthly
                    cash_runway = cash / burn_rate
            
            # Compile the results
            result = {
                'ticker': ticker,
                'company_name': overview.get('Name') if overview else None,
                'market_metrics': market_metrics,
                'financial_metrics': financial_metrics,
                'quarterly_data': quarterly_data,
                'price_history': _price_history_records(price_df),
                'burn_rate_monthly': burn_rate,
                'cash_runway_months': cash_runway,
                'data_source': source,
                'data_license': DATA_LICENSES.get(source, {}),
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