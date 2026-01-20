"""
Module for fetching insider trading data from SEC Form 4 filings.
Tracks executive stock transactions to identify unusual patterns before FDA decisions.
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime, timedelta
import logging
import time
import random
from typing import Dict, List, Optional, Tuple, Union

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class InsiderTradingFetcher:
    """Fetches and analyzes insider trading data from SEC Form 4 filings."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the insider trading fetcher.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.base_url = "https://www.sec.gov/cgi-bin/browse-edgar"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.sec.gov/",
        }
        
    def _add_delay(self):
        """Add random delay to avoid rate limiting."""
        time.sleep(random.uniform(1.0, 3.0))
        
    def get_insider_trades(self, ticker: str, days_back: int = 90) -> pd.DataFrame:
        """Fetch recent insider trading data for a given ticker.
        
        Args:
            ticker: Company stock ticker symbol
            days_back: Number of days to look back
            
        Returns:
            DataFrame with insider trading data
        """
        logger.info(f"Fetching insider trades for {ticker} over past {days_back} days")
        
        try:
            # Get CIK number first
            cik = self._get_cik(ticker)
            if not cik:
                logger.warning(f"Could not find CIK for ticker {ticker}")
                return pd.DataFrame()
            
            # Get Form 4 filings
            form4_data = self._get_form4_filings(cik, days_back)
            
            # Process data into DataFrame
            trades_df = self._process_insider_filings(form4_data)
            
            logger.info(f"Found {len(trades_df)} insider trades for {ticker}")
            return trades_df
            
        except Exception as e:
            logger.error(f"Error fetching insider trades for {ticker}: {str(e)}")
            return pd.DataFrame()
    
    def _get_cik(self, ticker: str) -> Optional[str]:
        """Get CIK number for a ticker symbol.
        
        Args:
            ticker: Company stock ticker
            
        Returns:
            CIK number as string or None if not found
        """
        url = f"https://www.sec.gov/cgi-bin/browse-edgar?CIK={ticker}&Find=Search&owner=exclude&action=getcompany"
        
        try:
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            cik_text = soup.find('input', {'name': 'CIK'})
            
            if cik_text and 'value' in cik_text.attrs:
                return cik_text['value']
            return None
            
        except Exception as e:
            logger.error(f"Error getting CIK for {ticker}: {str(e)}")
            return None
    
    def _get_form4_filings(self, cik: str, days_back: int) -> List[Dict]:
        """Get Form 4 filings for a company.
        
        Args:
            cik: Company CIK number
            days_back: Number of days to look back
            
        Returns:
            List of Form 4 filing data dictionaries
        """
        filings = []
        start_date = (datetime.now() - timedelta(days=days_back)).strftime('%Y%m%d')
        
        # Query parameters
        params = {
            "action": "getcompany",
            "CIK": cik,
            "type": "4",  # Form 4
            "dateb": "",
            "owner": "include",
            "start": "0",
            "count": "100",
            "output": "atom"
        }
        
        try:
            response = requests.get(self.base_url, params=params, headers=self.headers)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'xml')
            entries = soup.find_all('entry')
            
            for entry in entries:
                filing_date = entry.find('filing-date').text
                filing_href = entry.find('filing-href').text
                
                # Skip entries older than our cutoff
                if filing_date < start_date:
                    continue
                
                # Get the name of the insider
                title_elem = entry.find('title')
                if title_elem and "- " in title_elem.text:
                    parts = title_elem.text.split(" - ")
                    if len(parts) >= 2:
                        insider_name = parts[1].strip()
                    else:
                        insider_name = "Unknown"
                else:
                    insider_name = "Unknown"
                
                # Get the form 4 details
                self._add_delay()  # Prevent rate limiting
                form_details = self._parse_form4(filing_href)
                
                if form_details:
                    filings.append({
                        "date": filing_date,
                        "name": insider_name,
                        "url": filing_href,
                        "transaction_type": form_details.get("transaction_type", "Unknown"),
                        "shares": form_details.get("shares", 0),
                        "price": form_details.get("price", 0.0),
                        "total_value": form_details.get("total_value", 0.0),
                        "is_sale": form_details.get("is_sale", False)
                    })
            
            return filings
            
        except Exception as e:
            logger.error(f"Error fetching Form 4 filings for CIK {cik}: {str(e)}")
            return []
    
    def _parse_form4(self, url: str) -> Dict:
        """Parse Form 4 filing to extract transaction details.
        
        Args:
            url: URL of the Form 4 filing
            
        Returns:
            Dictionary with transaction details
        """
        try:
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find the transaction table
            transaction_table = soup.find('table', class_='tableFile')
            if not transaction_table:
                return {}
            
            # Extract transaction details
            rows = transaction_table.find_all('tr')
            if len(rows) < 2:  # Need at least header and one data row
                return {}
            
            # Get the first non-header row (first transaction)
            data_row = rows[1]
            cells = data_row.find_all('td')
            
            if len(cells) < 6:
                return {}
            
            # Extract transaction type (column 3)
            transaction_type = cells[3].text.strip() if len(cells) > 3 else "Unknown"
            
            # Extract shares (column 5)
            shares_text = cells[5].text.strip() if len(cells) > 5 else "0"
            try:
                shares = int(shares_text.replace(',', ''))
            except ValueError:
                shares = 0
            
            # Extract price (column 4)
            price_text = cells[4].text.strip() if len(cells) > 4 else "0"
            try:
                price = float(price_text.replace('$', '').replace(',', ''))
            except ValueError:
                price = 0.0
            
            # Calculate total value
            total_value = shares * price
            
            # Determine if this is a sale
            is_sale = transaction_type in ['S', 'Sale']
            
            return {
                "transaction_type": transaction_type,
                "shares": shares,
                "price": price,
                "total_value": total_value,
                "is_sale": is_sale
            }
            
        except Exception as e:
            logger.error(f"Error parsing Form 4 at {url}: {str(e)}")
            return {}
    
    def _process_insider_filings(self, filings: List[Dict]) -> pd.DataFrame:
        """Process insider filings into a DataFrame.
        
        Args:
            filings: List of filing dictionaries
            
        Returns:
            DataFrame with processed insider trading data
        """
        if not filings:
            return pd.DataFrame()
        
        df = pd.DataFrame(filings)
        
        # Convert date to datetime
        df['date'] = pd.to_datetime(df['date'])
        
        # Sort by date (most recent first)
        df = df.sort_values('date', ascending=False)
        
        return df
    
    def analyze_insider_activity(self, ticker: str, days_back: int = 90) -> Dict:
        """Analyze insider trading activity for unusual patterns.
        
        Args:
            ticker: Company stock ticker
            days_back: Number of days to look back
            
        Returns:
            Dictionary with analysis results
        """
        trades_df = self.get_insider_trades(ticker, days_back)
        
        if trades_df.empty:
            return {
                "ticker": ticker,
                "has_activity": False,
                "total_transactions": 0,
                "sales_percentage": 0.0,
                "unusual_activity": False,
                "recent_sales_value": 0.0,
                "risk_score": 0
            }
        
        # Calculate metrics
        total_transactions = len(trades_df)
        sales_count = len(trades_df[trades_df['is_sale'] == True])
        sales_percentage = (sales_count / total_transactions) * 100 if total_transactions > 0 else 0
        
        # Calculate recent sales value (last 30 days)
        recent_cutoff = datetime.now() - timedelta(days=30)
        recent_sales = trades_df[(trades_df['is_sale'] == True) & (trades_df['date'] >= recent_cutoff)]
        recent_sales_value = recent_sales['total_value'].sum()
        
        # Determine if activity is unusual (over 70% sales or over $1M in recent sales)
        unusual_activity = (sales_percentage > 70) or (recent_sales_value > 1000000)
        
        # Calculate risk score (0-100)
        risk_score = min(100, int((sales_percentage * 0.5) + (min(recent_sales_value / 50000, 50))))
        
        return {
            "ticker": ticker,
            "has_activity": True,
            "total_transactions": total_transactions,
            "sales_percentage": sales_percentage,
            "unusual_activity": unusual_activity,
            "recent_sales_value": recent_sales_value,
            "risk_score": risk_score
        }

# Example usage
if __name__ == "__main__":
    fetcher = InsiderTradingFetcher()
    # Example for Biogen
    results = fetcher.analyze_insider_activity("BIIB", days_back=60)
    print(results)