#!/usr/bin/env python3
"""
Biotech Company Evaluation Tool - Main Entry Point
This script runs the complete biotech evaluation pipeline from data collection to report generation.
"""

import os
import sys
import logging
import argparse
import yaml
from datetime import datetime

# Add the project root to the Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import project modules
import data_pipeline.utils
from data_pipeline.fetch_sec_data import SECDataFetcher
from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher
from data_pipeline.fetch_fda_data import FDADataFetcher
from data_pipeline.fetch_stock_data import StockDataFetcher
from processing.clean_transform import DataCleaner
from processing.feature_engineering import FeatureEngineer
from processing.risk_adjusted_npv import NPVCalculator
from storage.data_store import DataStore
from analysis.scoring_model import BiotechScorer
from analysis.visualization import DataVisualizer
from output.generate_report import ReportGenerator
from output.dashboard import run_dashboard

def setup_logging(config):
    """Configure logging based on the config settings."""
    log_level = getattr(logging, config['logging']['level'])
    log_file = config['logging']['file']
    
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

def load_config():
    """Load configuration from YAML file."""
    with open('config.yaml', 'r') as file:
        return yaml.safe_load(file)

def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='Biotech Company Evaluation Tool')
    parser.add_argument('--ticker', '-t', type=str, help='Company ticker symbol')
    parser.add_argument('--company', '-c', type=str, help='Company name')
    parser.add_argument('--report', '-r', action='store_true', help='Generate PDF report')
    parser.add_argument('--dashboard', '-d', action='store_true', help='Launch web dashboard')
    parser.add_argument('--update', '-u', action='store_true', help='Update existing data')
    parser.add_argument('--batch', '-b', help='Process a batch of companies from a CSV file')
    
    return parser.parse_args()

def main():
    """Main function to run the biotech evaluation pipeline."""
    # Load configuration
    config = load_config()
    
    # Setup logging
    logger = setup_logging(config)
    logger.info("Starting Biotech Evaluation Tool")
    
    # Parse command line arguments
    args = parse_args()
    
    # Initialize data store
    data_store = DataStore(config['database'])
    
    # Process single company or batch
    companies_to_process = []
    
    if args.batch:
        # Load companies from CSV file
        import pandas as pd
        companies_df = pd.read_csv(args.batch)
        for _, row in companies_df.iterrows():
            companies_to_process.append({
                'ticker': row.get('ticker', ''),
                'name': row.get('name', '')
            })
    elif args.ticker or args.company:
        companies_to_process.append({
            'ticker': args.ticker or '',
            'name': args.company or ''
        })
    else:
        logger.error("No company specified. Use --ticker, --company, or --batch")
        sys.exit(1)
    
    # Process each company
    results = []
    for company in companies_to_process:
        logger.info(f"Processing company: {company['name'] or company['ticker']}")
        
        try:
            # Initialize data fetchers
            sec_fetcher = SECDataFetcher(config['api_keys']['sec_edgar'])
            trials_fetcher = ClinicalTrialsFetcher()
            fda_fetcher = FDADataFetcher(config['api_keys']['fda'])
            stock_fetcher = StockDataFetcher(config['api_keys']['alpha_vantage'])
            
            # Fetch data
            ticker = company['ticker']
            company_name = company['name']
            
            if args.update:
                # Check if we already have data for this company
                existing_data = data_store.get_company_data(ticker or company_name)
                if existing_data:
                    logger.info(f"Updating existing data for {ticker or company_name}")
                    # Update only what needs updating
                    last_update = existing_data.get('last_update')
                    # Logic to selectively update data based on last_update time
            
            # Fetch all data
            financial_data = sec_fetcher.fetch_financial_data(ticker)
            pipeline_data = trials_fetcher.fetch_trials(company_name)
            regulatory_data = fda_fetcher.fetch_regulatory_info(company_name)
            stock_data = stock_fetcher.fetch_stock_data(ticker)
            
            # Clean and transform data
            cleaner = DataCleaner()
            clean_financial = cleaner.clean_financial_data(financial_data)
            clean_pipeline = cleaner.clean_pipeline_data(pipeline_data)
            clean_regulatory = cleaner.clean_regulatory_data(regulatory_data)
            clean_stock = cleaner.clean_stock_data(stock_data)
            
            # Feature engineering
            engineer = FeatureEngineer()
            financial_features = engineer.extract_financial_features(clean_financial)
            pipeline_features = engineer.extract_pipeline_features(clean_pipeline)
            regulatory_features = engineer.extract_regulatory_features(clean_regulatory)
            market_features = engineer.extract_market_features(clean_stock)
            
            # Calculate risk-adjusted NPV
            npv_calculator = NPVCalculator(config['model']['pipeline'])
            pipeline_npv = npv_calculator.calculate_pipeline_npv(pipeline_features)
            
            # Store processed data
            company_data = {
                'ticker': ticker,
                'name': company_name,
                'financial': financial_features,
                'pipeline': pipeline_features,
                'regulatory': regulatory_features,
                'market': market_features,
                'pipeline_npv': pipeline_npv,
                'last_update': datetime.now().isoformat()
            }
            data_store.save_company_data(company_data)
            
            # Score the company
            scorer = BiotechScorer(config['model'])
            scores = scorer.score_company(company_data)
            
            # Generate visualizations
            visualizer = DataVisualizer()
            charts = visualizer.generate_charts(company_data, scores)
            
            # Add results for this company
            results.append({
                'company': company_name or ticker,
                'data': company_data,
                'scores': scores,
                'charts': charts
            })
            
            # Generate individual report if requested
            if args.report:
                report_gen = ReportGenerator(config['output'])
                report_path = report_gen.generate_report(company_data, scores, charts)
                logger.info(f"Report generated: {report_path}")
        
        except Exception as e:
            logger.error(f"Error processing {company['name'] or company['ticker']}: {e}")
            import traceback
            logger.debug(traceback.format_exc())
    
    # Run dashboard if requested
    if args.dashboard:
        logger.info("Launching dashboard")
        run_dashboard(results, config['output']['dashboard'])
    
    logger.info("Biotech Evaluation Tool completed successfully")

if __name__ == "__main__":
    main()