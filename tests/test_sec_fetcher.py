# test_sec_fetcher.py
import sys
import logging
import json
from datetime import datetime
import argparse

# Configure logging
logging.basicConfig(level=logging.INFO, 
                   format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Import the SEC data fetcher
from data_pipeline.fetch_sec_data import SECDataFetcher

def format_financial_value(value):
    """Format a financial value with appropriate units (M, B)"""
    if value is None:
        return "N/A"
    
    try:
        value = float(value)
        if abs(value) >= 1e9:
            return f"${value/1e9:.2f}B"
        elif abs(value) >= 1e6:
            return f"${value/1e6:.2f}M"
        elif abs(value) >= 1e3:
            return f"${value/1e3:.2f}K"
        else:
            return f"${value:.2f}"
    except:
        return str(value)

def scenario_list_metrics(fetcher, ticker):
    """Scenario 1: List all available metrics for a company"""
    logger.info(f"SCENARIO 1: Listing available metrics for {ticker}")
    
    metrics = fetcher.list_available_metrics(ticker)
    
    print(f"\nFound {len(metrics['all_metrics'])} metrics for {ticker}")
    
    # Show metrics by category
    for category, category_metrics in metrics['categories'].items():
        if category_metrics:
            print(f"\n{category.replace('_', ' ').title()} ({len(category_metrics)} metrics):")
            for metric in category_metrics[:5]:  # Show first 5 in each category
                # Find the label in all_metrics
                label = next((m['label'] for m in metrics['all_metrics'] if m['name'] == metric), metric)
                print(f"- {metric}: {label}")
            if len(category_metrics) > 5:
                print(f"  ... and {len(category_metrics) - 5} more")
    
    # Save full list to JSON
    with open(f"{ticker}_available_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    
    print(f"\nFull metrics list saved to {ticker}_available_metrics.json")

def scenario_accounts_receivable(fetcher, ticker, years=4):
    """Scenario 2: Fetch accounts receivable for X years"""
    logger.info(f"SCENARIO 2: Fetching accounts receivable for {ticker} over {years} years")
    
    # Estimate periods needed based on quarterly reporting
    periods = years * 4
    
    receivables_data = fetcher.fetch_specific_concept(
        ticker=ticker, 
        concept_name="AccountsReceivableNetCurrent",
        num_periods=periods
    )
    
    if 'error' in receivables_data:
        print(f"\nError: {receivables_data['error']}")
        return
    
    print(f"\nAccounts Receivable for {ticker}:")
    print(f"Concept: {receivables_data['label']}")
    print(f"Description: {receivables_data['description'][:100]}...")
    
    print("\nHistorical Data:")
    print(f"{'Date':<12} | {'Amount':<12} | {'Form':<6} | {'Filing Date':<12}")
    print("-" * 50)
    
    for entry in receivables_data['history']:
        date = entry['end_date']
        amount = format_financial_value(entry['value'])
        form = entry['form']
        filed = entry.get('filed', 'N/A')
        print(f"{date:<12} | {amount:<12} | {form:<6} | {filed:<12}")
    
    # Save data to JSON
    with open(f"{ticker}_accounts_receivable.json", "w") as f:
        json.dump(receivables_data, f, indent=2)
    
    print(f"\nFull data saved to {ticker}_accounts_receivable.json")

def scenario_financial_ratios(fetcher, ticker, periods=4):
    """Scenario 3: Calculate financial ratios from raw metrics"""
    logger.info(f"SCENARIO 3: Calculating financial ratios for {ticker} over {periods} periods")
    
    # Fetch multiple metrics needed for ratio calculations
    metrics_needed = [
        'Assets', 
        'Liabilities',
        'StockholdersEquity',
        'Revenue',
        'NetIncomeLoss',
        'CashAndCashEquivalentsAtCarryingValue',
        'AccountsReceivableNetCurrent',
        'Inventory',
        'PropertyPlantAndEquipmentNet',
        'AccountsPayableCurrent',
        'LongTermDebt'
    ]
    
    data = fetcher.fetch_multiple_concepts(ticker, metrics_needed, num_periods=periods)
    
    print(f"\nFinancial Ratios for {ticker}:")
    print(f"{'Period':<10} | {'ROA':<8} | {'D/E Ratio':<10} | {'Current Ratio':<14} | {'Profit Margin':<14}")
    print("-" * 65)
    
    for period in data['periods']:
        # Calculate Return on Assets (ROA)
        if 'Assets' in period and 'NetIncomeLoss' in period:
            roa = period['NetIncomeLoss'] / period['Assets'] * 100
            roa_str = f"{roa:.2f}%"
        else:
            roa_str = "N/A"
        
        # Calculate Debt to Equity Ratio
        if 'Liabilities' in period and 'StockholdersEquity' in period and period['StockholdersEquity'] != 0:
            de_ratio = period['Liabilities'] / period['StockholdersEquity']
            de_str = f"{de_ratio:.2f}"
        else:
            de_str = "N/A"
        
        # Calculate Current Ratio
        current_assets = 0
        if 'CashAndCashEquivalentsAtCarryingValue' in period:
            current_assets += period['CashAndCashEquivalentsAtCarryingValue']
        if 'AccountsReceivableNetCurrent' in period:
            current_assets += period['AccountsReceivableNetCurrent']
        if 'Inventory' in period:
            current_assets += period['Inventory']
            
        current_liabilities = 0
        if 'AccountsPayableCurrent' in period:
            current_liabilities += period['AccountsPayableCurrent']
            
        if current_liabilities != 0:
            current_ratio = current_assets / current_liabilities
            current_ratio_str = f"{current_ratio:.2f}"
        else:
            current_ratio_str = "N/A"
        
        # Calculate Profit Margin
        if 'Revenue' in period and 'NetIncomeLoss' in period and period['Revenue'] != 0:
            profit_margin = period['NetIncomeLoss'] / period['Revenue'] * 100
            profit_margin_str = f"{profit_margin:.2f}%"
        else:
            profit_margin_str = "N/A"
        
        print(f"{period['label']:<10} | {roa_str:<8} | {de_str:<10} | {current_ratio_str:<14} | {profit_margin_str:<14}")
    
    # Save data to JSON
    with open(f"{ticker}_financial_ratios.json", "w") as f:
        json.dump(data, f, indent=2)
    
    print(f"\nFull data saved to {ticker}_financial_ratios.json")

def scenario_compare_biotech(fetcher, tickers, metric):
    """Scenario 4: Compare a specific metric across multiple biotech companies"""
    logger.info(f"SCENARIO 4: Comparing {metric} across multiple biotech companies")
    
    results = {}
    
    for ticker in tickers:
        data = fetcher.fetch_specific_concept(ticker, metric, num_periods=4)
        if 'error' not in data:
            results[ticker] = data
    
    print(f"\nComparison of {metric} across biotech companies:")
    
    # Find the label for the metric from the first ticker with data
    if results:
        first_ticker = next(iter(results))
        metric_label = results[first_ticker]['label']
    else:
        metric_label = metric
    
    print(f"Metric: {metric_label}")
    
    # Create a table header with ticker names
    header = "Period"
    for ticker in tickers:
        if ticker in results:
            header += f" | {ticker}"
    
    print("\n" + header)
    print("-" * (10 + 10 * len(results)))
    
    # Get all unique periods across all tickers
    all_periods = set()
    for ticker_data in results.values():
        for entry in ticker_data['history']:
            all_periods.add(entry['end_date'])
    
    # Sort periods (newest first)
    sorted_periods = sorted(list(all_periods), reverse=True)[:4]  # Show latest 4 periods
    
    # Print each period row
    for period in sorted_periods:
        row = period
        
        for ticker in tickers:
            if ticker in results:
                # Find the value for this period
                value = next((entry['value'] for entry in results[ticker]['history'] if entry['end_date'] == period), None)
                row += f" | {format_financial_value(value)}"
            else:
                row += f" | N/A"
        
        print(row)
    
    # Save data to JSON
    with open(f"biotech_comparison_{metric}.json", "w") as f:
        json.dump(results, f, indent=2)
    
    print(f"\nFull data saved to biotech_comparison_{metric}.json")

def scenario_rd_intensity(fetcher, ticker, periods=8):
    """Scenario 5: Calculate R&D intensity over time for a biotech company"""
    logger.info(f"SCENARIO 5: Calculating R&D intensity for {ticker} over {periods} periods")
    
    # Fetch R&D expenses and Revenue
    metrics = ['ResearchAndDevelopmentExpense', 'Revenue']
    
    data = fetcher.fetch_multiple_concepts(ticker, metrics, num_periods=periods)
    
    print(f"\nR&D Intensity for {ticker} (R&D as % of Revenue):")
    print(f"{'Period':<10} | {'Revenue':<12} | {'R&D Expense':<12} | {'R&D Intensity':<12}")
    print("-" * 55)
    
    for period in data['periods']:
        rd_expense = period.get('ResearchAndDevelopmentExpense', None)
        revenue = period.get('Revenue', None)
        
        if rd_expense is not None and revenue is not None and revenue != 0:
            rd_intensity = (rd_expense / revenue) * 100
            print(f"{period['label']:<10} | {format_financial_value(revenue):<12} | {format_financial_value(rd_expense):<12} | {rd_intensity:.2f}%")
        else:
            print(f"{period['label']:<10} | {format_financial_value(revenue):<12} | {format_financial_value(rd_expense):<12} | N/A")
    
    # Save data to JSON
    with open(f"{ticker}_rd_intensity.json", "w") as f:
        json.dump(data, f, indent=2)
    
    print(f"\nFull data saved to {ticker}_rd_intensity.json")

def main():
    """Main function to run test scenarios."""
    parser = argparse.ArgumentParser(description='Test SEC data fetcher with different scenarios')
    parser.add_argument('--ticker', '-t', type=str, default='AAPL', help='Company ticker symbol')
    parser.add_argument('--scenario', '-s', type=int, default=0, help='Scenario to run (0 for all)')
    parser.add_argument('--years', '-y', type=int, default=4, help='Number of years of data to fetch')
    
    args = parser.parse_args()
    
    # Create fetcher
    fetcher = SECDataFetcher()
    
    if args.scenario == 0 or args.scenario == 1:
        scenario_list_metrics(fetcher, args.ticker)
    
    if args.scenario == 0 or args.scenario == 2:
        scenario_accounts_receivable(fetcher, args.ticker, args.years)
    
    if args.scenario == 0 or args.scenario == 3:
        scenario_financial_ratios(fetcher, args.ticker)
    
    if args.scenario == 0 or args.scenario == 4:
        # Compare multiple biotech companies' R&D expenses
        biotech_tickers = ['BIIB', 'AMGN', 'GILD', 'REGN', 'VRTX']
        scenario_compare_biotech(fetcher, biotech_tickers, 'ResearchAndDevelopmentExpense')
    
    if args.scenario == 0 or args.scenario == 5:
        # For biotech companies, R&D intensity is a key metric
        biotech_ticker = 'BIIB'  # Or use args.ticker if it's a biotech company
        scenario_rd_intensity(fetcher, biotech_ticker)

if __name__ == "__main__":
    main()