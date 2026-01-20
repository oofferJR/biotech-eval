"""
File Handler Module

This module handles saving and loading data from files in various formats
including CSV, JSON, Excel, etc.
"""

import os
import logging
import json
import csv
import pandas as pd
from datetime import datetime
from data_pipeline.utils import create_directory

logger = logging.getLogger(__name__)

class FileHandler:
    """
    Class to handle file operations for biotech data.
    """
    
    def __init__(self):
        """Initialize the file handler."""
        pass
    
    def save_to_json(self, data, file_path):
        """
        Save data to a JSON file.
        
        Args:
            data: Data to save
            file_path: Path to save the file
            
        Returns:
            Success boolean
        """
        try:
            # Create directory if needed
            directory = os.path.dirname(file_path)
            if directory:
                create_directory(directory)
            
            # Convert datetime objects to strings
            def json_serialize(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                return str(obj)
            
            # Write to file
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, default=json_serialize)
            
            logger.info(f"Saved data to JSON file: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error saving to JSON: {str(e)}")
            return False
    
    def load_from_json(self, file_path):
        """
        Load data from a JSON file.
        
        Args:
            file_path: Path to the JSON file
            
        Returns:
            Loaded data or None on error
        """
        try:
            # Check if file exists
            if not os.path.exists(file_path):
                logger.error(f"JSON file not found: {file_path}")
                return None
            
            # Read from file
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            logger.info(f"Loaded data from JSON file: {file_path}")
            return data
            
        except Exception as e:
            logger.error(f"Error loading from JSON: {str(e)}")
            return None
    
    def save_to_csv(self, data, file_path):
        """
        Save data to a CSV file.
        
        Args:
            data: Data to save (list of dictionaries or pandas DataFrame)
            file_path: Path to save the file
            
        Returns:
            Success boolean
        """
        try:
            # Create directory if needed
            directory = os.path.dirname(file_path)
            if directory:
                create_directory(directory)
            
            # Convert to DataFrame if needed
            if isinstance(data, pd.DataFrame):
                df = data
            elif isinstance(data, list) and data and isinstance(data[0], dict):
                df = pd.DataFrame(data)
            else:
                logger.error("Data must be a DataFrame or list of dictionaries")
                return False
            
            # Save to CSV
            df.to_csv(file_path, index=False)
            
            logger.info(f"Saved data to CSV file: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error saving to CSV: {str(e)}")
            return False
    
    def load_from_csv(self, file_path, as_dict=False):
        """
        Load data from a CSV file.
        
        Args:
            file_path: Path to the CSV file
            as_dict: Whether to return a list of dictionaries (True) or DataFrame (False)
            
        Returns:
            Loaded data or None on error
        """
        try:
            # Check if file exists
            if not os.path.exists(file_path):
                logger.error(f"CSV file not found: {file_path}")
                return None
            
            # Read CSV into DataFrame
            df = pd.read_csv(file_path)
            
            # Convert to list of dictionaries if requested
            if as_dict:
                data = df.to_dict('records')
                logger.info(f"Loaded data from CSV file as dictionaries: {file_path}")
                return data
            
            logger.info(f"Loaded data from CSV file as DataFrame: {file_path}")
            return df
            
        except Exception as e:
            logger.error(f"Error loading from CSV: {str(e)}")
            return None
    
    def save_to_excel(self, data_dict, file_path):
        """
        Save data to an Excel file with multiple sheets.
        
        Args:
            data_dict: Dictionary mapping sheet names to data
            file_path: Path to save the Excel file
            
        Returns:
            Success boolean
        """
        try:
            # Create directory if needed
            directory = os.path.dirname(file_path)
            if directory:
                create_directory(directory)
            
            # Create Excel writer
            with pd.ExcelWriter(file_path, engine='xlsxwriter') as writer:
                # Write each sheet
                for sheet_name, data in data_dict.items():
                    # Convert to DataFrame if needed
                    if isinstance(data, pd.DataFrame):
                        df = data
                    elif isinstance(data, list) and data and isinstance(data[0], dict):
                        df = pd.DataFrame(data)
                    else:
                        logger.warning(f"Skipping sheet {sheet_name}: Data must be a DataFrame or list of dictionaries")
                        continue
                    
                    # Write to Excel sheet
                    df.to_excel(writer, sheet_name=sheet_name, index=False)
            
            logger.info(f"Saved data to Excel file: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error saving to Excel: {str(e)}")
            return False
    
    def load_from_excel(self, file_path, sheet_name=None, as_dict=False):
        """
        Load data from an Excel file.
        
        Args:
            file_path: Path to the Excel file
            sheet_name: Specific sheet to load (None for all)
            as_dict: Whether to return dict of lists (True) or dict of DataFrames (False)
            
        Returns:
            Loaded data or None on error
        """
        try:
            # Check if file exists
            if not os.path.exists(file_path):
                logger.error(f"Excel file not found: {file_path}")
                return None
            
            # Read Excel into DataFrame(s)
            if sheet_name is None:
                # Read all sheets
                dfs = pd.read_excel(file_path, sheet_name=None)
                
                # Convert to dictionaries if requested
                if as_dict:
                    result = {name: df.to_dict('records') for name, df in dfs.items()}
                else:
                    result = dfs
            else:
                # Read specific sheet
                df = pd.read_excel(file_path, sheet_name=sheet_name)
                
                # Convert to dictionaries if requested
                if as_dict:
                    result = df.to_dict('records')
                else:
                    result = df
            
            logger.info(f"Loaded data from Excel file: {file_path}")
            return result
            
        except Exception as e:
            logger.error(f"Error loading from Excel: {str(e)}")
            return None
    
    def merge_csv_files(self, input_files, output_file, merge_on=None):
        """
        Merge multiple CSV files into a single file.
        
        Args:
            input_files: List of input CSV file paths
            output_file: Path to the output CSV file
            merge_on: Column(s) to merge on (None for concatenation)
            
        Returns:
            Success boolean
        """
        try:
            if not input_files:
                logger.error("No input files provided")
                return False
            
            # Check if all input files exist
            for file_path in input_files:
                if not os.path.exists(file_path):
                    logger.error(f"Input file not found: {file_path}")
                    return False
            
            # Create directory if needed
            directory = os.path.dirname(output_file)
            if directory:
                create_directory(directory)
            
            # Load each CSV file
            dfs = []
            for file_path in input_files:
                df = pd.read_csv(file_path)
                dfs.append(df)
            
            # Merge or concatenate the DataFrames
            if merge_on is not None:
                # Merge DataFrames on specified column(s)
                result_df = dfs[0]
                for df in dfs[1:]:
                    result_df = pd.merge(result_df, df, on=merge_on, how='outer')
            else:
                # Concatenate DataFrames
                result_df = pd.concat(dfs, ignore_index=True)
            
            # Save to output file
            result_df.to_csv(output_file, index=False)
            
            logger.info(f"Merged {len(input_files)} CSV files into: {output_file}")
            return True
            
        except Exception as e:
            logger.error(f"Error merging CSV files: {str(e)}")
            return False
    
    def export_report(self, data, format_type, file_path):
        """
        Export data as a report in various formats.
        
        Args:
            data: Data to export
            format_type: Type of format ('json', 'csv', 'excel', 'html')
            file_path: Path to save the report
            
        Returns:
            Success boolean
        """
        try:
            # Create directory if needed
            directory = os.path.dirname(file_path)
            if directory:
                create_directory(directory)
            
            # Export based on format type
            if format_type.lower() == 'json':
                return self.save_to_json(data, file_path)
            
            elif format_type.lower() == 'csv':
                return self.save_to_csv(data, file_path)
            
            elif format_type.lower() == 'excel':
                # If data is not already in sheet format, wrap it
                if not isinstance(data, dict):
                    data = {'Data': data}
                return self.save_to_excel(data, file_path)
            
            elif format_type.lower() == 'html':
                # Convert to DataFrame if needed
                if isinstance(data, list) and data and isinstance(data[0], dict):
                    df = pd.DataFrame(data)
                elif isinstance(data, pd.DataFrame):
                    df = data
                else:
                    logger.error("Data must be a DataFrame or list of dictionaries for HTML export")
                    return False
                
                # Save as HTML
                html = df.to_html(index=False)
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(html)
                
                logger.info(f"Exported data to HTML report: {file_path}")
                return True
            
            else:
                logger.error(f"Unsupported export format: {format_type}")
                return False
            
        except Exception as e:
            logger.error(f"Error exporting report: {str(e)}")
            return False