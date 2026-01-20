"""
Module for fetching and analyzing patent data for biotech companies.
Tracks patent expirations, IP strength, and patent portfolio metrics to evaluate IP moat.
"""
import requests
import pandas as pd
import numpy as np
import logging
import json
from datetime import datetime, timedelta
import time
import re
from typing import Dict, List, Optional, Tuple, Union
from bs4 import BeautifulSoup
import os

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class PatentDataFetcher:
    """Fetches and analyzes patent data for biotech companies."""
    
    def __init__(self, api_key: str = None, cache_dir: str = None):
        """Initialize the patent data fetcher.
        
        Args:
            api_key: API key for patent data provider (e.g., USPTO API)
            cache_dir: Directory to cache downloaded data
        """
        self.api_key = api_key
        self.cache_dir = cache_dir
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Accept": "application/json",
        }
        
        # Create cache directory if needed
        if cache_dir and not os.path.exists(cache_dir):
            os.makedirs(cache_dir)
        
        # Define patent type weights (for patent strength calculation)
        self.patent_type_weights = {
            "composition_of_matter": 1.0,  # Strongest protection
            "method_of_use": 0.7,
            "formulation": 0.5,
            "process": 0.4,
            "device": 0.6
        }
        
        # Country weights (for global protection assessment)
        self.country_weights = {
            "US": 1.0,  # USPTO
            "EP": 0.9,  # European Patent Office
            "JP": 0.7,  # Japan
            "CN": 0.6,  # China
            "CA": 0.5,  # Canada
            "AU": 0.4,  # Australia
            "KR": 0.4,  # South Korea
            "BR": 0.3,  # Brazil
            "IN": 0.3,  # India
            "MX": 0.2,  # Mexico
            "OTHER": 0.1  # Other jurisdictions
        }
    
    def get_company_patents(self, company_name: str, limit: int = 100) -> Dict:
        """Get patents for a specific company.
        
        Args:
            company_name: Company name or assignee
            limit: Maximum number of patents to return
            
        Returns:
            Dictionary with company patent data
        """
        logger.info(f"Fetching patents for company: {company_name}")
        
        # In a real implementation, this would call a patent API
        # For this example, we'll use a simulated approach
        
        if self.api_key:
            # With a real API key, call the API
            return self._fetch_real_company_patents(company_name, limit)
        else:
            # Without an API key, generate simulated data
            return self._simulate_company_patents(company_name, limit)
    
    def _fetch_real_company_patents(self, company_name: str, limit: int) -> Dict:
        """Fetch patents from a real API.
        
        Args:
            company_name: Company name or assignee
            limit: Maximum number of patents to return
            
        Returns:
            Dictionary with patent data
        """
        # This is a placeholder for an actual API implementation
        # USPTO API, EPO's Open Patent Services, or commercial APIs like PatentView
        
        try:
            # Example using USPTO Patent Examination Data System
            url = "https://developer.uspto.gov/ibd-api/v1/application/grants"
            params = {
                "assigneeName": company_name,
                "start": 0,
                "rows": limit,
                "largeTextFields": "false"
            }
            headers = {
                "X-API-Key": self.api_key,
                "Accept": "application/json"
            }
            
            response = requests.get(url, params=params, headers=headers)
            
            if response.status_code != 200:
                logger.warning(f"API returned status {response.status_code} for {company_name}")
                return {}
            
            data = response.json()
            
            # Process the data into a standardized format
            # (Implementation would depend on the specific API)
            
            return data
            
        except Exception as e:
            logger.error(f"Error fetching patents for {company_name}: {str(e)}")
            return {}
    
    def _simulate_company_patents(self, company_name: str, limit: int) -> Dict:
        """Generate simulated patent data for testing.
        
        Args:
            company_name: Company name or assignee
            limit: Maximum number of patents to return
            
        Returns:
            Dictionary with simulated patent data
        """
        # Seed random number generator for consistent results by company
        np.random.seed(hash(company_name) % 10000)
        
        # Determine company size/age to scale patent portfolio
        # Using hash to make it deterministic but variable by company
        company_size_factor = (hash(company_name) % 100) / 100.0  # 0-1 scale
        
        # Number of patents (larger companies have more)
        num_patents = min(limit, int(20 + 380 * company_size_factor))
        
        # Generate portfolio age (newer companies have newer patents)
        portfolio_age = int(5 + 25 * company_size_factor)  # 5-30 years
        
        # Generate current date minus portfolio age for first patent
        now = datetime.now()
        first_patent_date = now - timedelta(days=365 * portfolio_age)
        
        # Generate patent types distribution (biotech-focused)
        patent_types = []
        for _ in range(num_patents):
            r = np.random.random()
            if r < 0.4:  # 40% chance
                patent_types.append("composition_of_matter")
            elif r < 0.7:  # 30% chance
                patent_types.append("method_of_use")
            elif r < 0.85:  # 15% chance
                patent_types.append("formulation")
            elif r < 0.95:  # 10% chance
                patent_types.append("process")
            else:  # 5% chance
                patent_types.append("device")
        
        # Generate patents
        patents = []
        
        for i in range(num_patents):
            # Generate filing and issue dates
            days_since_first = i * (365 * portfolio_age // max(1, num_patents - 1))
            filing_date = first_patent_date + timedelta(days=days_since_first)
            
            # Add some randomness to issue date (1-3 years after filing)
            issue_delay_days = np.random.randint(365, 365 * 3)
            issue_date = filing_date + timedelta(days=issue_delay_days)
            
            # Ensure issue date isn't in the future
            if issue_date > now:
                # If too recent, make it a pending application
                is_granted = False
                issue_date = None
            else:
                is_granted = True
            
            # Generate expiration date (20 years from filing or 17 from issue for older patents)
            if filing_date.year >= 1995:  # Modern patent term
                expiration_date = filing_date + timedelta(days=365 * 20)
            else:  # Pre-1995 patent term
                expiration_date = issue_date + timedelta(days=365 * 17) if issue_date else None
            
            # Generate patent extensions (rare)
            has_extension = np.random.random() < 0.1  # 10% chance
            if has_extension and expiration_date:
                extension_days = np.random.randint(180, 365 * 5)  # 6 months to 5 years
                expiration_date = expiration_date + timedelta(days=extension_days)
            
            # Generate claims
            num_claims = np.random.randint(5, 30)
            num_independent_claims = max(1, int(num_claims * 0.3))  # About 30% are independent
            
            # Generate jurisdictions (countries)
            primary_jurisdiction = "US"  # Assume US as primary
            
            # Determine how many other jurisdictions (larger/newer companies file in more countries)
            other_jurisdictions_count = int(np.random.randint(0, 10) * company_size_factor)
            other_jurisdictions = np.random.choice(
                list(self.country_weights.keys()),
                size=min(other_jurisdictions_count, len(self.country_weights) - 1),
                replace=False
            ).tolist()
            
            # Remove US if present (it's already the primary)
            if "US" in other_jurisdictions:
                other_jurisdictions.remove("US")
            
            # Generate citations (older patents tend to have more)
            years_since_issue = (now - issue_date).days / 365 if issue_date else 0
            citation_factor = min(years_since_issue / 10, 1.0)  # Normalize to 0-1
            forward_citations = int(np.random.exponential(20 * citation_factor))
            backward_citations = np.random.randint(5, 20)
            
            # Generate patent type
            patent_type = patent_types[i]
            
            # Generate a realistic title
            if patent_type == "composition_of_matter":
                title = f"{self._generate_compound_name()} compounds and compositions"
            elif patent_type == "method_of_use":
                title = f"Methods of treating {self._generate_disease_name()} using {self._generate_compound_name()}"
            elif patent_type == "formulation":
                title = f"Pharmaceutical formulations of {self._generate_compound_name()}"
            elif patent_type == "process":
                title = f"Process for preparing {self._generate_compound_name()}"
            else:  # device
                title = f"Device for delivering {self._generate_compound_name()}"
            
            # Generate a patent number
            if is_granted:
                patent_number = f"US{9000000 + i + hash(company_name) % 1000000}"
            else:
                patent_number = f"US{20000000 + i + hash(company_name) % 1000000}A1"
            
            # Create the patent object
            patent = {
                "patent_number": patent_number,
                "title": title,
                "assignee": company_name,
                "inventors": [f"Inventor {j+1}" for j in range(np.random.randint(1, 5))],
                "filing_date": filing_date.strftime("%Y-%m-%d"),
                "issue_date": issue_date.strftime("%Y-%m-%d") if issue_date else None,
                "expiration_date": expiration_date.strftime("%Y-%m-%d") if expiration_date else None,
                "is_granted": is_granted,
                "application_number": f"US{12000000 + i + hash(company_name) % 1000000}A",
                "patent_type": patent_type,
                "num_claims": num_claims,
                "num_independent_claims": num_independent_claims,
                "primary_jurisdiction": primary_jurisdiction,
                "other_jurisdictions": other_jurisdictions,
                "forward_citations": forward_citations,
                "backward_citations": backward_citations,
                "has_extension": has_extension
            }
            
            patents.append(patent)
        
        # Sort by filing date (newest first)
        patents.sort(key=lambda x: x["filing_date"], reverse=True)
        
        # Limit to requested number
        patents = patents[:limit]
        
        return {
            "company_name": company_name,
            "total_patents": len(patents),
            "patents": patents
        }
    
    def _generate_compound_name(self) -> str:
        """Generate a plausible compound name."""
        prefixes = ["ab", "bev", "can", "dex", "en", "flu", "gal", "hem", "im", "jur", 
                  "kal", "lev", "meth", "niv", "os", "pem", "quer", "riv", "sax", "tac",
                  "ul", "val", "wan", "xel", "zel"]
        
        suffixes = ["abine", "acept", "adiol", "afil", "anib", "antrone", "asvir", "azole", 
                   "bamide", "caine", "cavir", "cept", "cetam", "cidine", "conazole", 
                   "curium", "cycline", "dipine", "dronate", "elestat", "formin", "fungin",
                   "gliptin", "glitazone", "glumide", "icaine", "imab", "ivir", "kacin", 
                   "kiren", "lukast", "mab", "mantadine", "mivir", "mustine", "mycin", 
                   "nidazole", "olol", "olone", "oxacin", "parin", "phylline", "pride", 
                   "profen", "prost", "ridone", "sartan", "semide", "setron", "stable", 
                   "statin", "tidine", "tinib", "triptan", "troban", "urane", "vastatin",
                   "ximab", "zodone"]
        
        prefix = np.random.choice(prefixes)
        suffix = np.random.choice(suffixes)
        
        return prefix + suffix
    
    def _generate_disease_name(self) -> str:
        """Generate a plausible disease name."""
        disease_terms = ["cancer", "carcinoma", "leukemia", "lymphoma", "melanoma", 
                        "diabetes", "hypertension", "arthritis", "asthma", "Alzheimer's", 
                        "Parkinson's", "multiple sclerosis", "depression", "anxiety", 
                        "schizophrenia", "epilepsy", "psoriasis", "HIV", "hepatitis", 
                        "influenza", "macular degeneration", "glaucoma", "osteoporosis",
                        "rheumatoid arthritis", "Crohn's disease", "ulcerative colitis",
                        "cystic fibrosis", "COPD", "heart failure", "atherosclerosis"]
        
        modifiers = ["", "", "", "metastatic ", "advanced ", "early-stage ", "relapsed ", 
                    "refractory ", "treatment-resistant ", "pediatric ", "adult ", "type 2 ",
                    "moderate to severe ", "mild to moderate "]
        
        modifier = np.random.choice(modifiers)
        disease = np.random.choice(disease_terms)
        
        return modifier + disease
    
    def get_drug_patent_data(self, drug_name: str) -> Dict:
        """Get patents related to a specific drug.
        
        Args:
            drug_name: Name of the drug
            
        Returns:
            Dictionary with drug patent data
        """
        logger.info(f"Fetching patents for drug: {drug_name}")
        
        # In a real implementation, this would call a drug patent API
        # For example, FDA Orange Book or a specialized database
        
        # For this example, we'll simulate the data
        return self._simulate_drug_patents(drug_name)
    
    def _simulate_drug_patents(self, drug_name: str) -> Dict:
        """Generate simulated patent data for a drug.
        
        Args:
            drug_name: Name of the drug
            
        Returns:
            Dictionary with simulated drug patent data
        """
        # Seed random number generator for consistent results by drug
        np.random.seed(hash(drug_name) % 10000)
        
        # Determine drug age (newer drugs have newer patents)
        drug_age_factor = (hash(drug_name) % 100) / 100.0  # 0-1 scale
        drug_age_years = int(1 + 19 * drug_age_factor)  # 1-20 years
        
        # Generate current date minus drug age for first patent
        now = datetime.now()
        first_patent_date = now - timedelta(days=365 * (drug_age_years + 5))  # Patents typically predate drug approval
        
        # Generate number of patents for this drug
        num_patents = np.random.randint(2, 10)  # Most drugs have multiple patents
        
        # Generate different patent types for a drug
        # Typically includes composition of matter, method of use, formulation patents
        patent_types = []
        
        # First patent is usually composition of matter (strongest protection)
        patent_types.append("composition_of_matter")
        
        # Add other types
        for _ in range(num_patents - 1):
            r = np.random.random()
            if r < 0.4:
                patent_types.append("method_of_use")
            elif r < 0.7:
                patent_types.append("formulation")
            elif r < 0.9:
                patent_types.append("process")
            else:
                patent_types.append("device")
        
        # Generate patents
        patents = []
        
        for i in range(num_patents):
            # Generate filing and issue dates
            # Primary patents are filed first, secondary patents later
            days_offset = i * 365 * np.random.uniform(0.5, 2.0)
            filing_date = first_patent_date + timedelta(days=days_offset)
            
            # Add some randomness to issue date (1-3 years after filing)
            issue_delay_days = np.random.randint(365, 365 * 3)
            issue_date = filing_date + timedelta(days=issue_delay_days)
            
            # Ensure issue date isn't in the future
            if issue_date > now:
                is_granted = False
                issue_date = None
            else:
                is_granted = True
            
            # Generate expiration date (20 years from filing or 17 from issue for older patents)
            if filing_date.year >= 1995:  # Modern patent term
                expiration_date = filing_date + timedelta(days=365 * 20)
            else:  # Pre-1995 patent term
                expiration_date = issue_date + timedelta(days=365 * 17) if issue_date else None
            
            # Generate patent extensions
            # Composition of matter patents often get extensions for drugs
            has_extension = (patent_types[i] == "composition_of_matter" and np.random.random() < 0.7) or np.random.random() < 0.1
            
            if has_extension and expiration_date:
                extension_days = np.random.randint(180, 365 * 5)  # 6 months to 5 years
                expiration_date = expiration_date + timedelta(days=extension_days)
            
            # Generate a realistic title
            patent_type = patent_types[i]
            
            if patent_type == "composition_of_matter":
                title = f"{drug_name} compounds and compositions"
            elif patent_type == "method_of_use":
                title = f"Methods of treating {self._generate_disease_name()} using {drug_name}"
            elif patent_type == "formulation":
                title = f"Pharmaceutical formulations of {drug_name}"
            elif patent_type == "process":
                title = f"Process for preparing {drug_name}"
            else:  # device
                title = f"Device for delivering {drug_name}"
            
            # Generate a patent number
            if is_granted:
                patent_number = f"US{9000000 + i + hash(drug_name) % 1000000}"
            else:
                patent_number = f"US{20000000 + i + hash(drug_name) % 1000000}A1"
            
            # Create the patent object
            patent = {
                "patent_number": patent_number,
                "title": title,
                "assignee": f"Company {hash(drug_name) % 100}",  # Simulated company name
                "inventors": [f"Inventor {j+1}" for j in range(np.random.randint(1, 5))],
                "filing_date": filing_date.strftime("%Y-%m-%d"),
                "issue_date": issue_date.strftime("%Y-%m-%d") if issue_date else None,
                "expiration_date": expiration_date.strftime("%Y-%m-%d") if expiration_date else None,
                "is_granted": is_granted,
                "patent_type": patent_type,
                "has_extension": has_extension,
                "extension_type": "Patent Term Extension" if has_extension and patent_type == "composition_of_matter" else (
                    "Patent Term Adjustment" if has_extension else None
                )
            }
            
            patents.append(patent)
        
        # Sort by expiration date (latest first) - most important for drug patents
        patents.sort(key=lambda x: x.get("expiration_date", "0000-00-00"), reverse=True)
        
        # Calculate the latest expiration date (key for exclusivity)
        latest_expiration = max([p.get("expiration_date", "0000-00-00") for p in patents])
        
        # Calculate years until expiration of strongest protection
        # Find the composition of matter patent
        comp_patent = next((p for p in patents if p["patent_type"] == "composition_of_matter"), None)
        
        years_until_expiration = None
        if comp_patent and comp_patent.get("expiration_date"):
            exp_date = datetime.strptime(comp_patent["expiration_date"], "%Y-%m-%d")
            years_until_expiration = (exp_date - now).days / 365
        
        # Determine if drug is still under patent protection
        under_protection = any(p.get("expiration_date") and datetime.strptime(p["expiration_date"], "%Y-%m-%d") > now for p in patents)
        
        return {
            "drug_name": drug_name,
            "total_patents": len(patents),
            "patents": patents,
            "latest_expiration": latest_expiration,
            "years_until_key_expiration": years_until_expiration,
            "under_patent_protection": under_protection
        }
    
    def search_patents(self, query: str, limit: int = 50) -> Dict:
        """Search patents by keyword or query.
        
        Args:
            query: Search query
            limit: Maximum number of patents to return
            
        Returns:
            Dictionary with search results
        """
        logger.info(f"Searching patents with query: {query}")
        
        # In a real implementation, this would call a patent search API
        # For this example, we'll simulate the results
        
        # Treat the query as a company name for simplicity
        return self._simulate_company_patents(query, limit)
    
    def analyze_patent_portfolio(self, company_name: str) -> Dict:
        """Analyze a company's patent portfolio for strength and risk.
        
        Args:
            company_name: Company name
            
        Returns:
            Dictionary with portfolio analysis
        """
        logger.info(f"Analyzing patent portfolio for: {company_name}")
        
        try:
            # Get company patents
            company_data = self.get_company_patents(company_name)
            
            if not company_data or "patents" not in company_data:
                return {"company_name": company_name, "status": "no_data", "message": "No patent data found"}
            
            patents = company_data["patents"]
            
            # Calculate portfolio metrics
            total_patents = len(patents)
            granted_patents = sum(1 for p in patents if p.get("is_granted", False))
            
            # Calculate patent type distribution
            type_counts = {}
            for p in patents:
                patent_type = p.get("patent_type")
                if patent_type:
                    type_counts[patent_type] = type_counts.get(patent_type, 0) + 1
            
            # Calculate expiration metrics
            now = datetime.now()
            current_year = now.year
            
            patents_by_expiration_year = {}
            for p in patents:
                exp_date = p.get("expiration_date")
                if exp_date:
                    exp_year = datetime.strptime(exp_date, "%Y-%m-%d").year
                    patents_by_expiration_year[exp_year] = patents_by_expiration_year.get(exp_year, 0) + 1
            
            # Calculate patents expiring in next 5 years
            expiring_soon = sum(count for year, count in patents_by_expiration_year.items() if current_year <= year <= current_year + 5)
            
            # Calculate international coverage
            jurisdictions = set()
            for p in patents:
                jurisdictions.add(p.get("primary_jurisdiction", ""))
                jurisdictions.update(p.get("other_jurisdictions", []))
            
            # Remove None and empty values
            jurisdictions = {j for j in jurisdictions if j}
            
            # Calculate citation metrics
            forward_citations = sum(p.get("forward_citations", 0) for p in patents)
            backward_citations = sum(p.get("backward_citations", 0) for p in patents)
            avg_forward_citations = forward_citations / total_patents if total_patents > 0 else 0
            
            # Calculate portfolio age
            filing_dates = [datetime.strptime(p.get("filing_date", "2000-01-01"), "%Y-%m-%d") for p in patents]
            oldest_filing = min(filing_dates) if filing_dates else now
            newest_filing = max(filing_dates) if filing_dates else now
            portfolio_age_years = (now - oldest_filing).days / 365
            
            # Calculate portfolio strength score (0-100)
            # Factors: patent types, breadth, age, citations, geographic coverage
            
            # Score for patent types (composition of matter patents are most valuable)
            type_score = 0
            for patent_type, count in type_counts.items():
                type_score += count * self.patent_type_weights.get(patent_type, 0.5)
            type_score = min(100, type_score / max(1, total_patents) * 100)
            
            # Score for citation impact (normalized by portfolio age)
            citation_factor = min(1, portfolio_age_years / 10)  # Newer portfolios have fewer citations
            citation_score = min(100, avg_forward_citations / (10 * citation_factor) * 100) if citation_factor > 0 else 50
            
            # Score for geographic coverage
            geo_score = 0
            for jurisdiction in jurisdictions:
                geo_score += self.country_weights.get(jurisdiction, self.country_weights.get("OTHER", 0.1))
            geo_score = min(100, geo_score / max(1, len(self.country_weights)) * 100)
            
            # Score for remaining life
            life_score = 0
            for p in patents:
                exp_date = p.get("expiration_date")
                if exp_date:
                    exp_date_obj = datetime.strptime(exp_date, "%Y-%m-%d")
                    years_left = max(0, (exp_date_obj - now).days / 365)
                    patent_weight = self.patent_type_weights.get(p.get("patent_type", ""), 0.5)
                    life_score += years_left * patent_weight
            life_score = min(100, life_score / max(1, total_patents) * 5)  # Scale: 20 years * 5 = 100
            
            # Weighted overall score
            portfolio_strength = (
                type_score * 0.35 +
                life_score * 0.30 +
                geo_score * 0.20 +
                citation_score * 0.15
            )
            
            # Identify key patents (highest value)
            key_patents = []
            for p in patents:
                # Calculate individual patent score
                patent_type_weight = self.patent_type_weights.get(p.get("patent_type", ""), 0.5)
                citation_impact = p.get("forward_citations", 0) / max(1, p.get("backward_citations", 1))
                
                years_left = 0
                exp_date = p.get("expiration_date")
                if exp_date:
                    exp_date_obj = datetime.strptime(exp_date, "%Y-%m-%d")
                    years_left = max(0, (exp_date_obj - now).days / 365)
                
                geo_coverage = len(p.get("other_jurisdictions", [])) + 1  # +1 for primary
                
                # Combined score
                patent_score = (
                    patent_type_weight * 40 +
                    min(30, years_left * 1.5) +
                    min(20, citation_impact * 4) +
                    min(10, geo_coverage)
                )
                
                key_patents.append({
                    "patent_number": p.get("patent_number", ""),
                    "title": p.get("title", ""),
                    "patent_type": p.get("patent_type", ""),
                    "expiration_date": p.get("expiration_date", ""),
                    "score": patent_score
                })
            
            # Sort by score and get top 5
            key_patents.sort(key=lambda x: x["score"], reverse=True)
            key_patents = key_patents[:5]
            
            # Compile analysis results
            analysis = {
                "company_name": company_name,
                "status": "success",
                "total_patents": total_patents,
                "granted_patents": granted_patents,
                "portfolio_strength": portfolio_strength,
                "portfolio_strength_category": self._categorize_strength(portfolio_strength),
                "patent_type_distribution": type_counts,
                "geographic_coverage": list(jurisdictions),
                "forward_citations": forward_citations,
                "backward_citations": backward_citations,
                "avg_forward_citations": avg_forward_citations,
                "expiring_patents_next_5_years": expiring_soon,
                "portfolio_age_years": portfolio_age_years,
                "patents_by_expiration_year": patents_by_expiration_year,
                "key_patents": key_patents,
                "type_score": type_score,
                "life_score": life_score,
                "geo_score": geo_score,
                "citation_score": citation_score,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed patent portfolio analysis for {company_name}")
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing patent portfolio for {company_name}: {str(e)}")
            return {"company_name": company_name, "status": "error", "message": str(e)}
    
    def _categorize_strength(self, strength_score: float) -> str:
        """Categorize portfolio strength based on score.
        
        Args:
            strength_score: Portfolio strength score (0-100)
            
        Returns:
            Strength category
        """
        if strength_score >= 80:
            return "very_strong"
        elif strength_score >= 65:
            return "strong"
        elif strength_score >= 50:
            return "moderate"
        elif strength_score >= 35:
            return "weak"
        else:
            return "very_weak"
    
    def analyze_drug_patent_protection(self, drug_name: str) -> Dict:
        """Analyze a drug's patent protection and exclusivity.
        
        Args:
            drug_name: Name of the drug
            
        Returns:
            Dictionary with drug patent analysis
        """
        logger.info(f"Analyzing patent protection for drug: {drug_name}")
        
        try:
            # Get drug patent data
            drug_data = self.get_drug_patent_data(drug_name)
            
            if not drug_data or "patents" not in drug_data:
                return {"drug_name": drug_name, "status": "no_data", "message": "No patent data found"}
            
            patents = drug_data["patents"]
            now = datetime.now()
            
            # Find key patents for different aspects
            composition_patents = [p for p in patents if p.get("patent_type") == "composition_of_matter"]
            method_patents = [p for p in patents if p.get("patent_type") == "method_of_use"]
            formulation_patents = [p for p in patents if p.get("patent_type") == "formulation"]
            process_patents = [p for p in patents if p.get("patent_type") == "process"]
            
            # Find the latest expiring patent of each type
            latest_comp_patent = max(composition_patents, key=lambda x: x.get("expiration_date", "0000-00-00")) if composition_patents else None
            latest_method_patent = max(method_patents, key=lambda x: x.get("expiration_date", "0000-00-00")) if method_patents else None
            latest_form_patent = max(formulation_patents, key=lambda x: x.get("expiration_date", "0000-00-00")) if formulation_patents else None
            
            # Calculate years until expiration for key patents
            comp_expiry_years = None
            if latest_comp_patent and latest_comp_patent.get("expiration_date"):
                exp_date = datetime.strptime(latest_comp_patent["expiration_date"], "%Y-%m-%d")
                comp_expiry_years = max(0, (exp_date - now).days / 365)
            
            method_expiry_years = None
            if latest_method_patent and latest_method_patent.get("expiration_date"):
                exp_date = datetime.strptime(latest_method_patent["expiration_date"], "%Y-%m-%d")
                method_expiry_years = max(0, (exp_date - now).days / 365)
            
            form_expiry_years = None
            if latest_form_patent and latest_form_patent.get("expiration_date"):
                exp_date = datetime.strptime(latest_form_patent["expiration_date"], "%Y-%m-%d")
                form_expiry_years = max(0, (exp_date - now).days / 365)
            
            # Calculate overall expiration risk
            # Composition patents are most important for exclusivity
            if comp_expiry_years is not None:
                if comp_expiry_years > 8:
                    expiry_risk = "low"
                elif comp_expiry_years > 5:
                    expiry_risk = "medium"
                elif comp_expiry_years > 2:
                    expiry_risk = "high"
                elif comp_expiry_years > 0:
                    expiry_risk = "imminent"
                else:
                    expiry_risk = "expired"
            elif method_expiry_years is not None or form_expiry_years is not None:
                # Some protection, but weaker without composition patent
                max_years = max(filter(None, [method_expiry_years, form_expiry_years]))
                
                if max_years > 5:
                    expiry_risk = "medium_high"  # Not as good as composition protection
                elif max_years > 2:
                    expiry_risk = "high"
                elif max_years > 0:
                    expiry_risk = "imminent"
                else:
                    expiry_risk = "expired"
            else:
                expiry_risk = "expired"
            
            # Calculate protection strength
            protection_score = 0
            max_score = 0
            
            # Composition patents are worth up to 70 points
            if comp_expiry_years is not None:
                max_score += 70
                protection_score += min(70, comp_expiry_years / 20 * 70)
            
            # Method patents are worth up to 20 points
            if method_expiry_years is not None:
                max_score += 20
                protection_score += min(20, method_expiry_years / 20 * 20)
            
            # Formulation patents are worth up to 10 points
            if form_expiry_years is not None:
                max_score += 10
                protection_score += min(10, form_expiry_years / 20 * 10)
            
            # Normalize to 0-100 scale
            protection_score = protection_score / max(1, max_score) * 100 if max_score > 0 else 0
            
            # Get extensions and their impact
            extensions = [p for p in patents if p.get("has_extension")]
            extension_impact_years = 0
            
            for patent in extensions:
                if patent.get("expiration_date"):
                    # In a real implementation, would calculate actual extension length
                    # For simulation, assuming 2-5 years of extension
                    extension_impact_years += np.random.uniform(2, 5)
            
            # Compile analysis results
            analysis = {
                "drug_name": drug_name,
                "status": "success",
                "total_patents": len(patents),
                "composition_patents": len(composition_patents),
                "method_patents": len(method_patents),
                "formulation_patents": len(formulation_patents),
                "process_patents": len(process_patents),
                "latest_expiration": drug_data.get("latest_expiration"),
                "years_until_key_expiration": drug_data.get("years_until_key_expiration"),
                "under_patent_protection": drug_data.get("under_patent_protection"),
                "protection_score": protection_score,
                "protection_category": self._categorize_protection(protection_score),
                "expiry_risk": expiry_risk,
                "composition_expiry_years": comp_expiry_years,
                "method_expiry_years": method_expiry_years,
                "formulation_expiry_years": form_expiry_years,
                "patents_with_extensions": len(extensions),
                "extension_impact_years": extension_impact_years,
                "key_patents": [
                    {
                        "type": "composition_of_matter",
                        "patent": latest_comp_patent
                    } if latest_comp_patent else None,
                    {
                        "type": "method_of_use",
                        "patent": latest_method_patent
                    } if latest_method_patent else None,
                    {
                        "type": "formulation",
                        "patent": latest_form_patent
                    } if latest_form_patent else None
                ],
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            # Remove None values from key_patents
            analysis["key_patents"] = [p for p in analysis["key_patents"] if p is not None]
            
            logger.info(f"Completed drug patent protection analysis for {drug_name}")
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing drug patent protection for {drug_name}: {str(e)}")
            return {"drug_name": drug_name, "status": "error", "message": str(e)}
    
    def _categorize_protection(self, protection_score: float) -> str:
        """Categorize drug protection based on score.
        
        Args:
            protection_score: Protection score (0-100)
            
        Returns:
            Protection category
        """
        if protection_score >= 80:
            return "fortress"  # Very strong protection
        elif protection_score >= 60:
            return "strong"
        elif protection_score >= 40:
            return "moderate"
        elif protection_score >= 20:
            return "vulnerable"
        else:
            return "minimal"
    
    def analyze_patent_cliff_risk(self, company_name: str) -> Dict:
        """Analyze a company's patent cliff risk.
        
        Args:
            company_name: Company name
            
        Returns:
            Dictionary with patent cliff risk analysis
        """
        logger.info(f"Analyzing patent cliff risk for: {company_name}")
        
        try:
            # Get company patents
            company_data = self.get_company_patents(company_name)
            
            if not company_data or "patents" not in company_data:
                return {"company_name": company_name, "status": "no_data", "message": "No patent data found"}
            
            patents = company_data["patents"]
            now = datetime.now()
            current_year = now.year
            
            # Group patents by expiration year
            expirations_by_year = {}
            for p in patents:
                exp_date = p.get("expiration_date")
                if exp_date:
                    exp_year = datetime.strptime(exp_date, "%Y-%m-%d").year
                    patent_type = p.get("patent_type", "unknown")
                    
                    if exp_year not in expirations_by_year:
                        expirations_by_year[exp_year] = {"total": 0, "by_type": {}}
                    
                    expirations_by_year[exp_year]["total"] += 1
                    
                    if patent_type not in expirations_by_year[exp_year]["by_type"]:
                        expirations_by_year[exp_year]["by_type"][patent_type] = 0
                    
                    expirations_by_year[exp_year]["by_type"][patent_type] += 1
            
            # Find years with high expirations (patent cliffs)
            total_patents = len(patents)
            cliff_years = []
            
            for year, data in sorted(expirations_by_year.items()):
                # Calculate percentage of portfolio expiring
                expiry_percentage = data["total"] / total_patents * 100
                
                # Check if this is a significant expiration year (>10% of portfolio)
                if expiry_percentage >= 10:
                    # Calculate importance based on patent types
                    importance = 0
                    for patent_type, count in data["by_type"].items():
                        importance += count * self.patent_type_weights.get(patent_type, 0.5)
                    
                    cliff_years.append({
                        "year": year,
                        "patents_expiring": data["total"],
                        "percentage": expiry_percentage,
                        "importance": importance,
                        "years_away": year - current_year,
                        "types": data["by_type"]
                    })
            
            # Sort cliff years by importance and proximity
            for cliff in cliff_years:
                # Calculate overall risk (combination of importance and proximity)
                proximity_factor = max(0, 10 - cliff["years_away"]) / 10
                cliff["risk_score"] = cliff["importance"] * (0.3 + 0.7 * proximity_factor)
            
            cliff_years.sort(key=lambda x: x["risk_score"], reverse=True)
            
            # Calculate overall cliff risk
            if not cliff_years:
                overall_risk = "low"
                risk_score = 20
            else:
                # Consider top 3 cliff years
                top_cliffs = cliff_years[:min(3, len(cliff_years))]
                
                # Calculate weighted risk score
                weighted_risk = sum(cliff["risk_score"] for cliff in top_cliffs)
                
                # Normalize to 0-100 scale
                risk_score = min(100, weighted_risk)
                
                if risk_score >= 70:
                    overall_risk = "critical"
                elif risk_score >= 50:
                    overall_risk = "high"
                elif risk_score >= 30:
                    overall_risk = "moderate"
                else:
                    overall_risk = "low"
            
            # Calculate 5-year and 10-year expiration percentages
            five_year_expirations = sum(data["total"] for year, data in expirations_by_year.items() if current_year <= year <= current_year + 5)
            ten_year_expirations = sum(data["total"] for year, data in expirations_by_year.items() if current_year <= year <= current_year + 10)
            
            five_year_percentage = five_year_expirations / total_patents * 100
            ten_year_percentage = ten_year_expirations / total_patents * 100
            
            # Compile analysis results
            analysis = {
                "company_name": company_name,
                "status": "success",
                "total_patents": total_patents,
                "cliff_years": cliff_years,
                "has_patent_cliff": len(cliff_years) > 0,
                "overall_cliff_risk": overall_risk,
                "risk_score": risk_score,
                "five_year_expiration_percentage": five_year_percentage,
                "ten_year_expiration_percentage": ten_year_percentage,
                "expirations_by_year": expirations_by_year,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed patent cliff risk analysis for {company_name}")
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing patent cliff risk for {company_name}: {str(e)}")
            return {"company_name": company_name, "status": "error", "message": str(e)}
    
    def get_competitor_patent_landscape(self, company_name: str, competitors: List[str]) -> Dict:
        """Analyze patent landscape across competitors.
        
        Args:
            company_name: Primary company name
            competitors: List of competitor company names
            
        Returns:
            Dictionary with competitive landscape analysis
        """
        logger.info(f"Analyzing patent landscape for {company_name} vs. competitors")
        
        try:
            # Get company patent portfolio
            company_analysis = self.analyze_patent_portfolio(company_name)
            
            if company_analysis.get("status") != "success":
                return {"company_name": company_name, "status": "error", "message": "Could not analyze main company"}
            
            # Get competitor patent portfolios
            competitor_analyses = {}
            for competitor in competitors:
                competitor_analyses[competitor] = self.analyze_patent_portfolio(competitor)
            
            # Filter out failed analyses
            competitor_analyses = {k: v for k, v in competitor_analyses.items() if v.get("status") == "success"}
            
            if not competitor_analyses:
                return {"company_name": company_name, "status": "error", "message": "Could not analyze any competitors"}
            
            # Create comparative metrics
            comparisons = []
            
            for competitor, analysis in competitor_analyses.items():
                # Compare portfolio size
                size_ratio = company_analysis["total_patents"] / max(1, analysis["total_patents"])
                
                # Compare portfolio strength
                strength_comparison = company_analysis["portfolio_strength"] - analysis["portfolio_strength"]
                
                # Compare citation impact
                citation_comparison = company_analysis["avg_forward_citations"] - analysis["avg_forward_citations"]
                
                # Compare geographic coverage
                company_geo = set(company_analysis["geographic_coverage"])
                competitor_geo = set(analysis["geographic_coverage"])
                
                shared_geo = company_geo.intersection(competitor_geo)
                company_unique_geo = company_geo - competitor_geo
                competitor_unique_geo = competitor_geo - company_geo
                
                # Calculate a simple overlap score
                overlap_score = len(shared_geo) / max(1, len(company_geo.union(competitor_geo)))
                
                comparisons.append({
                    "competitor": competitor,
                    "portfolio_size_ratio": size_ratio,
                    "strength_difference": strength_comparison,
                    "citation_difference": citation_comparison,
                    "geographic_overlap_score": overlap_score,
                    "shared_jurisdictions": list(shared_geo),
                    "company_unique_jurisdictions": list(company_unique_geo),
                    "competitor_unique_jurisdictions": list(competitor_unique_geo)
                })
            
            # Calculate overall competitive position
            avg_size_ratio = sum(c["portfolio_size_ratio"] for c in comparisons) / len(comparisons)
            avg_strength_diff = sum(c["strength_difference"] for c in comparisons) / len(comparisons)
            
            # Determine competitive position
            if avg_size_ratio > 2 and avg_strength_diff > 15:
                competitive_position = "dominant"
            elif avg_size_ratio > 1.2 and avg_strength_diff > 5:
                competitive_position = "strong"
            elif avg_size_ratio > 0.8 and avg_strength_diff > -5:
                competitive_position = "competitive"
            elif avg_size_ratio > 0.5 and avg_strength_diff > -15:
                competitive_position = "challenged"
            else:
                competitive_position = "weak"
            
            # Compile landscape analysis
            landscape = {
                "company_name": company_name,
                "status": "success",
                "company_portfolio": {
                    "total_patents": company_analysis["total_patents"],
                    "portfolio_strength": company_analysis["portfolio_strength"],
                    "portfolio_strength_category": company_analysis["portfolio_strength_category"]
                },
                "competitors_analyzed": list(competitor_analyses.keys()),
                "comparisons": comparisons,
                "competitive_position": competitive_position,
                "average_size_ratio": avg_size_ratio,
                "average_strength_difference": avg_strength_diff,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed patent landscape analysis for {company_name}")
            return landscape
            
        except Exception as e:
            logger.error(f"Error analyzing competitor patent landscape for {company_name}: {str(e)}")
            return {"company_name": company_name, "status": "error", "message": str(e)}
    
    def check_freedom_to_operate(self, technology_area: str, company_name: str = None) -> Dict:
        """Check freedom to operate (FTO) in a technology area.
        
        Args:
            technology_area: Technology area to check
            company_name: Optional company name
            
        Returns:
            Dictionary with FTO analysis
        """
        logger.info(f"Checking freedom to operate in {technology_area}")
        
        # In a real implementation, this would use a sophisticated patent search and analysis
        # For this example, we'll simulate the results
        
        try:
            # Simulate patent search results
            # Seed random number generator for consistent results
            np.random.seed(hash(technology_area) % 10000)
            
            # Simulate finding blocking patents
            num_blocking_patents = np.random.randint(0, 10)
            
            # Generate blocking patents
            blocking_patents = []
            for i in range(num_blocking_patents):
                blocking_patents.append({
                    "patent_number": f"US{9500000 + i + hash(technology_area) % 500000}",
                    "title": f"Method and system for {technology_area}",
                    "assignee": f"Company {hash('assignee' + str(i)) % 100}",
                    "filing_date": (datetime.now() - timedelta(days=np.random.randint(365 * 3, 365 * 15))).strftime("%Y-%m-%d"),
                    "issue_date": (datetime.now() - timedelta(days=np.random.randint(365, 365 * 10))).strftime("%Y-%m-%d"),
                    "expiration_date": (datetime.now() + timedelta(days=np.random.randint(-365 * 2, 365 * 15))).strftime("%Y-%m-%d"),
                    "claim_overlap": np.random.uniform(0.3, 0.9)
                })
            
            # Sort by claim overlap (highest first)
            blocking_patents.sort(key=lambda x: x["claim_overlap"], reverse=True)
            
            # Calculate risk level
            if num_blocking_patents == 0:
                risk_level = "low"
                risk_score = 10
            elif num_blocking_patents <= 2:
                if any(p["claim_overlap"] > 0.7 for p in blocking_patents):
                    risk_level = "moderate"
                    risk_score = 40
                else:
                    risk_level = "low_to_moderate"
                    risk_score = 25
            elif num_blocking_patents <= 5:
                if any(p["claim_overlap"] > 0.8 for p in blocking_patents):
                    risk_level = "high"
                    risk_score = 70
                else:
                    risk_level = "moderate"
                    risk_score = 50
            else:
                if any(p["claim_overlap"] > 0.8 for p in blocking_patents):
                    risk_level = "very_high"
                    risk_score = 90
                else:
                    risk_level = "high"
                    risk_score = 75
            
            # Compile FTO analysis
            fto_analysis = {
                "technology_area": technology_area,
                "company_name": company_name,
                "status": "success",
                "blocking_patents_found": num_blocking_patents,
                "blocking_patents": blocking_patents,
                "risk_level": risk_level,
                "risk_score": risk_score,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed freedom to operate analysis for {technology_area}")
            return fto_analysis
            
        except Exception as e:
            logger.error(f"Error checking freedom to operate in {technology_area}: {str(e)}")
            return {"technology_area": technology_area, "status": "error", "message": str(e)}

# Example usage
if __name__ == "__main__":
    fetcher = PatentDataFetcher()
    
    # Example for a company
    company_analysis = fetcher.analyze_patent_portfolio("Biogen")
    print(f"Portfolio strength: {company_analysis['portfolio_strength']:.1f}/100 ({company_analysis['portfolio_strength_category']})")
    
    # Example for a drug
    drug_analysis = fetcher.analyze_drug_patent_protection("Tecfidera")
    print(f"Drug protection: {drug_analysis['protection_score']:.1f}/100 ({drug_analysis['protection_category']})")
    
    # Check expiry risk
    print(f"Expiry risk: {drug_analysis['expiry_risk']}")
    if drug_analysis.get('years_until_key_expiration'):
        print(f"Years until key patent expiration: {drug_analysis['years_until_key_expiration']:.1f}")