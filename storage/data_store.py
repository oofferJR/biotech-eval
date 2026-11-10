"""
Data Storage Module

This module handles saving and loading biotech company data
from databases or files.
"""

import os
import logging
import json
import sqlite3
import pandas as pd
from datetime import datetime
from data_pipeline.utils import create_directory

logger = logging.getLogger(__name__)


def _json_default(obj):
    """Serialize numpy scalars, sets, and dates that json can't handle natively."""
    try:
        import numpy as np
        if isinstance(obj, np.generic):
            return obj.item()
        if isinstance(obj, np.ndarray):
            return obj.tolist()
    except ImportError:
        pass
    if isinstance(obj, (set, tuple)):
        return list(obj)
    if hasattr(obj, 'isoformat'):
        return obj.isoformat()
    return str(obj)

class DataStore:
    """
    Class to store and retrieve biotech company data.
    """
    
    def __init__(self, config):
        """
        Initialize the data store.
        
        Args:
            config: Configuration dictionary for database settings
        """
        self.config = config
        self.db_type = config.get('type', 'sqlite')
        
        if self.db_type == 'sqlite':
            self.db_path = config.get('path', 'biotech_data.db')
            self._initialize_sqlite()
        else:
            # Could implement other database types here
            raise ValueError(f"Unsupported database type: {self.db_type}")
    
    def _initialize_sqlite(self):
        """Initialize SQLite database."""
        try:
            # Create directory if needed
            db_dir = os.path.dirname(self.db_path)
            if db_dir:
                create_directory(db_dir)
            
            # Connect to database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Create tables if they don't exist
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS companies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker TEXT,
                    name TEXT,
                    data_json TEXT,
                    scores_json TEXT,
                    last_updated TEXT
                )
            ''')
            
            conn.commit()
            conn.close()
            
            logger.info(f"Initialized SQLite database at {self.db_path}")
            
        except Exception as e:
            logger.error(f"Error initializing SQLite database: {str(e)}")
    
    def save_company_data(self, company_data):
        """
        Save company data to the database.
        
        Args:
            company_data: Company data dictionary
            
        Returns:
            Success boolean
        """
        try:
            if self.db_type == 'sqlite':
                return self._save_to_sqlite(company_data)
            
            return False
            
        except Exception as e:
            logger.error(f"Error saving company data: {str(e)}")
            return False
    
    def _save_to_sqlite(self, company_data):
        """
        Save company data to SQLite database.
        
        Args:
            company_data: Company data dictionary
            
        Returns:
            Success boolean
        """
        try:
            # Extract key fields
            ticker = company_data.get('ticker', '')
            name = company_data.get('name', '')
            
            if not ticker and not name:
                logger.error("Cannot save company data without ticker or name")
                return False
            
            # Check if company already exists
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            if ticker:
                cursor.execute("SELECT id FROM companies WHERE ticker = ?", (ticker,))
            else:
                cursor.execute("SELECT id FROM companies WHERE name = ?", (name,))
                
            result = cursor.fetchone()
            
            # Convert data to JSON
            data_json = json.dumps(company_data, default=_json_default)
            scores_json = json.dumps(company_data.get('scores', {}), default=_json_default)
            now = datetime.now().isoformat()
            
            if result:
                # Update existing record
                company_id = result[0]
                cursor.execute('''
                    UPDATE companies 
                    SET ticker = ?, name = ?, data_json = ?, scores_json = ?, last_updated = ?
                    WHERE id = ?
                ''', (ticker, name, data_json, scores_json, now, company_id))
                logger.info(f"Updated company data for {ticker or name}")
            else:
                # Insert new record
                cursor.execute('''
                    INSERT INTO companies (ticker, name, data_json, scores_json, last_updated)
                    VALUES (?, ?, ?, ?, ?)
                ''', (ticker, name, data_json, scores_json, now))
                logger.info(f"Inserted new company data for {ticker or name}")
            
            conn.commit()
            conn.close()
            
            return True
            
        except Exception as e:
            logger.error(f"Error saving to SQLite: {str(e)}")
            return False
    
    def get_company_data(self, identifier):
        """
        Get company data from the database.
        
        Args:
            identifier: Company ticker or name
            
        Returns:
            Company data dictionary or None
        """
        try:
            if self.db_type == 'sqlite':
                return self._get_from_sqlite(identifier)
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting company data: {str(e)}")
            return None
    
    def _get_from_sqlite(self, identifier):
        """
        Get company data from SQLite database.
        
        Args:
            identifier: Company ticker or name
            
        Returns:
            Company data dictionary or None
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Try to match by ticker or name
            cursor.execute('''
                SELECT data_json FROM companies 
                WHERE ticker = ? OR name = ?
            ''', (identifier, identifier))
            
            result = cursor.fetchone()
            conn.close()
            
            if result:
                # Parse JSON data
                data_json = result[0]
                return json.loads(data_json)
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting from SQLite: {str(e)}")
            return None
    
    def list_companies(self):
        """
        List all companies in the database.
        
        Returns:
            List of company information dictionaries
        """
        try:
            if self.db_type == 'sqlite':
                return self._list_from_sqlite()
            
            return []
            
        except Exception as e:
            logger.error(f"Error listing companies: {str(e)}")
            return []
    
    def _list_from_sqlite(self):
        """
        List all companies from SQLite database.
        
        Returns:
            List of company information dictionaries
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, ticker, name, last_updated FROM companies
                ORDER BY last_updated DESC
            ''')
            
            results = cursor.fetchall()
            conn.close()
            
            companies = []
            for row in results:
                companies.append({
                    'id': row[0],
                    'ticker': row[1],
                    'name': row[2],
                    'last_updated': row[3]
                })
            
            return companies
            
        except Exception as e:
            logger.error(f"Error listing from SQLite: {str(e)}")
            return []
    
    def delete_company(self, identifier):
        """
        Delete a company from the database.
        
        Args:
            identifier: Company ticker, name, or ID
            
        Returns:
            Success boolean
        """
        try:
            if self.db_type == 'sqlite':
                return self._delete_from_sqlite(identifier)
            
            return False
            
        except Exception as e:
            logger.error(f"Error deleting company: {str(e)}")
            return False
    
    def _delete_from_sqlite(self, identifier):
        """
        Delete a company from SQLite database.
        
        Args:
            identifier: Company ticker, name, or ID
            
        Returns:
            Success boolean
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Try to delete by ID, ticker, or name
            if isinstance(identifier, int) or (isinstance(identifier, str) and identifier.isdigit()):
                # Delete by ID
                cursor.execute("DELETE FROM companies WHERE id = ?", (int(identifier),))
            else:
                # Delete by ticker or name
                cursor.execute("DELETE FROM companies WHERE ticker = ? OR name = ?", 
                              (identifier, identifier))
            
            if cursor.rowcount > 0:
                logger.info(f"Deleted company: {identifier}")
                conn.commit()
                conn.close()
                return True
            else:
                logger.warning(f"No company found to delete: {identifier}")
                conn.close()
                return False
            
        except Exception as e:
            logger.error(f"Error deleting from SQLite: {str(e)}")
            return False
    
    def export_to_csv(self, output_path):
        """
        Export all company data to CSV files.
        
        Args:
            output_path: Directory to save CSV files
            
        Returns:
            Success boolean
        """
        try:
            if self.db_type != 'sqlite':
                logger.error("Export to CSV is only supported for SQLite database")
                return False
            
            # Create output directory
            create_directory(output_path)
            
            # Get all companies
            companies = self._list_from_sqlite()
            
            if not companies:
                logger.warning("No companies found to export")
                return False
            
            # Create a summary CSV
            summary_df = pd.DataFrame(companies)
            summary_df.to_csv(os.path.join(output_path, 'companies_summary.csv'), index=False)
            
            # Export detailed data for each company
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            for company in companies:
                company_id = company['id']
                identifier = company['ticker'] or company['name']
                
                # Get full data
                cursor.execute("SELECT data_json FROM companies WHERE id = ?", (company_id,))
                result = cursor.fetchone()
                
                if result:
                    data_json = result[0]
                    company_data = json.loads(data_json)
                    
                    # Export to CSV
                    self._company_data_to_csv(company_data, output_path, identifier)
            
            conn.close()
            
            logger.info(f"Exported company data to {output_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error exporting to CSV: {str(e)}")
            return False
    
    def _company_data_to_csv(self, company_data, output_path, identifier):
        """
        Export a single company's data to CSV files.
        
        Args:
            company_data: Company data dictionary
            output_path: Directory to save CSV files
            identifier: Company identifier for filenames
        """
        try:
            # Create company directory
            company_dir = os.path.join(output_path, identifier)
            create_directory(company_dir)
            
            # Export financial data
            if 'financial' in company_data:
                financial = company_data['financial']
                
                # Filings
                filings = financial.get('filings', [])
                if filings:
                    filings_df = pd.DataFrame(filings)
                    filings_df.to_csv(os.path.join(company_dir, 'filings.csv'), index=False)
            
            # Export pipeline data
            if 'pipeline' in company_data:
                pipeline = company_data['pipeline']
                
                # Trials
                trials = pipeline.get('trials', [])
                if trials:
                    trials_df = pd.DataFrame(trials)
                    trials_df.to_csv(os.path.join(company_dir, 'trials.csv'), index=False)
                
                # Drug candidates
                candidates = pipeline.get('drug_candidates', [])
                if candidates:
                    candidates_df = pd.DataFrame(candidates)
                    candidates_df.to_csv(os.path.join(company_dir, 'drug_candidates.csv'), index=False)
            
            # Export regulatory data
            if 'regulatory' in company_data:
                regulatory = company_data['regulatory']
                
                # Drug approvals
                approvals = regulatory.get('drug_approvals', [])
                if approvals:
                    approvals_df = pd.DataFrame(approvals)
                    approvals_df.to_csv(os.path.join(company_dir, 'drug_approvals.csv'), index=False)
                
                # Warning letters
                warnings = regulatory.get('warning_letters', [])
                if warnings:
                    warnings_df = pd.DataFrame(warnings)
                    warnings_df.to_csv(os.path.join(company_dir, 'warning_letters.csv'), index=False)
            
            # Export market data
            if 'market' in company_data:
                market = company_data['market']
                
                # Price history
                prices = market.get('price_history', [])
                if prices:
                    prices_df = pd.DataFrame(prices)
                    prices_df.to_csv(os.path.join(company_dir, 'price_history.csv'), index=False)
                
                # Quarterly data
                quarterly = market.get('quarterly_data', [])
                if quarterly:
                    quarterly_df = pd.DataFrame(quarterly)
                    quarterly_df.to_csv(os.path.join(company_dir, 'quarterly_data.csv'), index=False)
            
            # Export scores
            if 'scores' in company_data:
                scores = company_data['scores']
                
                # Convert nested dictionaries to flattened format
                flat_scores = {}
                
                # Overall score
                flat_scores['overall_score'] = scores.get('overall_score', 0)
                flat_scores['rating'] = scores.get('rating', '')
                
                # Category scores
                for category, score_info in scores.get('category_scores', {}).items():
                    flat_scores[f'{category}_score'] = score_info.get('score', 0)
                
                # Create DataFrame with single row
                scores_df = pd.DataFrame([flat_scores])
                scores_df.to_csv(os.path.join(company_dir, 'scores.csv'), index=False)
            
            logger.info(f"Exported data for {identifier} to {company_dir}")
            
        except Exception as e:
            logger.error(f"Error exporting company data to CSV: {str(e)}")
    
    def import_from_json(self, json_path):
        """
        Import company data from a JSON file.
        
        Args:
            json_path: Path to JSON file
            
        Returns:
            Success boolean
        """
        try:
            with open(json_path, 'r') as f:
                company_data = json.load(f)
            
            # Validate data structure
            if not isinstance(company_data, dict):
                logger.error("Invalid JSON format - expected dictionary")
                return False
            
            # Check for required fields
            if not company_data.get('ticker') and not company_data.get('name'):
                logger.error("JSON must contain either ticker or name")
                return False
            
            # Save to database
            return self.save_company_data(company_data)
            
        except Exception as e:
            logger.error(f"Error importing from JSON: {str(e)}")
            return False
    
    def export_to_json(self, identifier, json_path):
        """
        Export company data to a JSON file.
        
        Args:
            identifier: Company ticker or name
            json_path: Path to save JSON file
            
        Returns:
            Success boolean
        """
        try:
            # Get company data
            company_data = self.get_company_data(identifier)
            
            if not company_data:
                logger.error(f"No data found for {identifier}")
                return False
            
            # Create directory if needed
            output_dir = os.path.dirname(json_path)
            if output_dir:
                create_directory(output_dir)
            
            # Write to JSON file
            with open(json_path, 'w') as f:
                json.dump(company_data, f, indent=2)
            
            logger.info(f"Exported {identifier} data to {json_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error exporting to JSON: {str(e)}")
            return False
    
    def backup_database(self, backup_path):
        """
        Create a backup of the database.
        
        Args:
            backup_path: Path to save backup
            
        Returns:
            Success boolean
        """
        if self.db_type != 'sqlite':
            logger.error("Backup is only supported for SQLite database")
            return False
        
        try:
            # Create directory if needed
            backup_dir = os.path.dirname(backup_path)
            if backup_dir:
                create_directory(backup_dir)
            
            # For SQLite, we can just copy the database file
            import shutil
            shutil.copy2(self.db_path, backup_path)
            
            logger.info(f"Created database backup at {backup_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error creating database backup: {str(e)}")
            return False
    
    def restore_database(self, backup_path):
        """
        Restore database from a backup.
        
        Args:
            backup_path: Path to backup file
            
        Returns:
            Success boolean
        """
        if self.db_type != 'sqlite':
            logger.error("Restore is only supported for SQLite database")
            return False
        
        try:
            # Verify backup file exists
            if not os.path.exists(backup_path):
                logger.error(f"Backup file not found: {backup_path}")
                return False
            
            # Close any open connections
            # (SQLite connections are closed after each operation in this class)
            
            # Restore from backup
            import shutil
            shutil.copy2(backup_path, self.db_path)
            
            logger.info(f"Restored database from {backup_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error restoring database: {str(e)}")
            return False