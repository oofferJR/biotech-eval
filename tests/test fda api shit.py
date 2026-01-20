#!/usr/bin/env python3
"""
Debug script to isolate and fix FDA API issues.
This script tests individual API endpoints and functions from the FDADataFetcher class.
"""

import sys
import logging
import requests
import json
import time
import argparse
from bs4 import BeautifulSoup
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("fda_debug")

# Define the companies to test
TEST_COMPANIES = ['Biogen', 'Amgen', 'Gilead']

class FDAApiDebugger:
    """Class to debug FDA API issues."""
    
    def __init__(self, verbose=True):
        """Initialize debugger."""
        self.verbose = verbose
        self.openfda_base_url = "https://api.fda.gov"
        self.fda_web_base_url = "https://www.fda.gov"
        self.session = requests.Session()
        # Set reasonable timeouts
        self.timeout = (10, 30)  # (connect timeout, read timeout)
        
        # Create a User-Agent that won't be blocked
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Connection': 'keep-alive'
        }
    
    def log(self, message, level="info"):
        """Log message based on verbose setting."""
        if self.verbose:
            if level == "info":
                logger.info(message)
            elif level == "debug":
                logger.debug(message)
            elif level == "warning":
                logger.warning(message)
            elif level == "error":
                logger.error(message)
    
    def test_openfda_connection(self):
        """Test basic connection to OpenFDA API."""
        self.log("Testing basic OpenFDA connection...")
        try:
            response = self.session.get(
                f"{self.openfda_base_url}/drug/label.json?limit=1", 
                headers=self.headers,
                timeout=self.timeout
            )
            if response.status_code == 200:
                self.log(f"✅ OpenFDA connection successful: status {response.status_code}")
                return True
            else:
                self.log(f"❌ OpenFDA connection failed: status {response.status_code}", "error")
                return False
        except Exception as e:
            self.log(f"❌ OpenFDA connection error: {str(e)}", "error")
            return False
    
    def test_fda_website_connection(self):
        """Test basic connection to FDA website."""
        self.log("Testing FDA website connection...")
        try:
            response = self.session.get(
                self.fda_web_base_url,
                headers=self.headers,
                timeout=self.timeout
            )
            if response.status_code == 200:
                self.log(f"✅ FDA website connection successful: status {response.status_code}")
                return True
            else:
                self.log(f"❌ FDA website connection failed: status {response.status_code}", "error")
                return False
        except Exception as e:
            self.log(f"❌ FDA website connection error: {str(e)}", "error")
            return False
    
    def test_drug_approvals_endpoint(self, company_name):
        """Test drug approvals endpoint for a specific company."""
        self.log(f"Testing drug approvals endpoint for {company_name}...")
        
        # Try different query formats
        queries = [
            f'openfda.manufacturer_name:"{company_name}"',
            f'sponsor_name:"{company_name}"'
        ]
        
        success = False
        
        for query in queries:
            try:
                url = f"{self.openfda_base_url}/drug/drugsfda.json"
                params = {
                    'search': query,
                    'limit': 10
                }
                
                self.log(f"Sending request to {url} with search={query}")
                response = self.session.get(
                    url,
                    params=params,
                    headers=self.headers,
                    timeout=self.timeout
                )
                
                if response.status_code == 200:
                    data = response.json()
                    result_count = len(data.get('results', []))
                    self.log(f"✅ Drug approvals API successful: found {result_count} results for {company_name}")
                    self.log(f"Response: {json.dumps(data, indent=2)[:500]}...")
                    success = True
                    break
                else:
                    self.log(f"❌ Drug approvals API failed: status {response.status_code}", "error")
                    
                    # Check the response content for more details
                    try:
                        error_data = response.json()
                        self.log(f"Error details: {json.dumps(error_data, indent=2)}", "error")
                    except:
                        self.log(f"Raw response: {response.text[:500]}", "error")
            
            except Exception as e:
                self.log(f"❌ Drug approvals API error: {str(e)}", "error")
        
        return success
    
    def test_warning_letters_endpoint(self, company_name):
        """Test warning letters endpoint and website scraping."""
        self.log(f"Testing warning letters for {company_name}...")
        
        # Test the enforcement API first
        try:
            url = f"{self.openfda_base_url}/food/enforcement.json"
            params = {
                'search': f'company:"{company_name}"',
                'limit': 10
            }
            
            self.log(f"Sending request to enforcement API at {url}")
            response = self.session.get(
                url,
                params=params,
                headers=self.headers,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                result_count = len(data.get('results', []))
                self.log(f"✅ Enforcement API successful: found {result_count} results for {company_name}")
            else:
                self.log(f"❌ Enforcement API failed: status {response.status_code}", "warning")
                
                # Try a different query
                params = {
                    'search': f'recalling_firm:"{company_name}"',
                    'limit': 10
                }
                
                self.log(f"Trying alternate query with recalling_firm...")
                response = self.session.get(
                    url,
                    params=params,
                    headers=self.headers,
                    timeout=self.timeout
                )
                
                if response.status_code == 200:
                    data = response.json()
                    result_count = len(data.get('results', []))
                    self.log(f"✅ Alternate enforcement API successful: found {result_count} results")
                else:
                    self.log(f"❌ Alternate enforcement API failed: status {response.status_code}", "warning")
        
        except Exception as e:
            self.log(f"❌ Enforcement API error: {str(e)}", "error")
        
        # Now test the FDA website warning letters search
        try:
            search_url = f"{self.fda_web_base_url}/inspections-compliance-enforcement-and-criminal-investigations/warning-letters"
            
            self.log(f"Testing FDA website warning letters search for {company_name}")
            full_url = f"{search_url}?search_api_fulltext={company_name}"
            
            self.log(f"Sending request to {full_url}")
            response = self.session.get(
                full_url,
                headers=self.headers,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                self.log(f"✅ FDA website warning letters search successful")
                
                # Parse with BeautifulSoup to check for results
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # Try various selectors to find warning letter entries
                selectors = [
                    'div.view-content article',
                    'div.view-content .views-row',
                    '.view-warning-letters .views-row'
                ]
                
                for selector in selectors:
                    entries = soup.select(selector)
                    if entries:
                        self.log(f"Found {len(entries)} entries with selector '{selector}'")
                        
                        # Print the first entry for inspection
                        if entries:
                            first_entry = entries[0]
                            self.log(f"First entry HTML: {first_entry}")
                            
                            # Try to extract title
                            title_elem = first_entry.select_one('h2 a') or first_entry.select_one('.field-content a')
                            if title_elem:
                                self.log(f"First entry title: {title_elem.text.strip()}")
                        
                        break
                else:
                    self.log("No warning letter entries found with any selector", "warning")
            else:
                self.log(f"❌ FDA website warning letters search failed: status {response.status_code}", "error")
        
        except Exception as e:
            self.log(f"❌ FDA website warning letters search error: {str(e)}", "error")
    
    def test_recalls_endpoint(self, company_name):
        """Test recalls endpoint for a specific company."""
        self.log(f"Testing recalls endpoint for {company_name}...")
        
        endpoints = [
            ('food/enforcement.json', 'Food'),
            ('drug/enforcement.json', 'Drug'),
            ('device/enforcement.json', 'Device')
        ]
        
        success = False
        
        for endpoint, category in endpoints:
            try:
                url = f"{self.openfda_base_url}/{endpoint}"
                params = {
                    'search': f'recalling_firm:"{company_name}"',
                    'limit': 10
                }
                
                self.log(f"Sending request to {category} recalls at {url}")
                response = self.session.get(
                    url,
                    params=params,
                    headers=self.headers,
                    timeout=self.timeout
                )
                
                if response.status_code == 200:
                    data = response.json()
                    result_count = len(data.get('results', []))
                    self.log(f"✅ {category} recalls API successful: found {result_count} results for {company_name}")
                    if result_count > 0:
                        self.log(f"First recall: {json.dumps(data['results'][0], indent=2)}")
                    success = True
                else:
                    self.log(f"❌ {category} recalls API failed: status {response.status_code}", "warning")
                    
                    # Try an alternate query format
                    params = {
                        'search': f'openfda.manufacturer_name:"{company_name}"',
                        'limit': 10
                    }
                    
                    self.log(f"Trying alternate query for {category} recalls...")
                    response = self.session.get(
                        url,
                        params=params,
                        headers=self.headers,
                        timeout=self.timeout
                    )
                    
                    if response.status_code == 200:
                        data = response.json()
                        result_count = len(data.get('results', []))
                        self.log(f"✅ Alternate {category} recalls API successful: found {result_count} results")
                        if result_count > 0:
                            success = True
                    else:
                        self.log(f"❌ Alternate {category} recalls API failed: status {response.status_code}", "warning")
            
            except Exception as e:
                self.log(f"❌ {category} recalls API error: {str(e)}", "warning")
        
        return success
    
    def run_all_tests(self, company_name=None):
        """Run all tests for a specific company or all test companies."""
        self.log("\n===== STARTING FDA API TESTS =====\n")
        
        # Test basic connectivity first
        api_conn = self.test_openfda_connection()
        web_conn = self.test_fda_website_connection()
        
        if not api_conn and not web_conn:
            self.log("⛔ CRITICAL: Cannot connect to either OpenFDA API or FDA website.", "error")
            self.log("Please check your internet connection and try again.")
            return False
        
        # If a company was specified, test only that one
        if company_name:
            companies = [company_name]
        else:
            companies = TEST_COMPANIES
        
        # Test each company
        for company in companies:
            self.log(f"\n----- Testing {company} -----\n")
            self.test_drug_approvals_endpoint(company)
            self.test_warning_letters_endpoint(company)
            self.test_recalls_endpoint(company)
        
        self.log("\n===== FDA API TESTS COMPLETE =====\n")
        return True

def main():
    """Main function to parse arguments and run tests."""
    parser = argparse.ArgumentParser(description='Debug FDA API issues')
    parser.add_argument('--company', '-c', type=str, help='Test a specific company')
    parser.add_argument('--verbose', '-v', action='store_true', help='Enable verbose output')
    args = parser.parse_args()
    
    debugger = FDAApiDebugger(verbose=args.verbose)
    debugger.run_all_tests(args.company)

if __name__ == "__main__":
    main()