"""
Module for fetching drug chemistry data and mechanism of action information.
Used for side effect prediction and drug target analysis.
"""

import requests
import pandas as pd
import json
import logging
import time
import random
from typing import Dict, List, Optional, Tuple, Union

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class DrugChemistryFetcher:
    """Fetches drug chemistry data, targets, and mechanism of action information."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the drug chemistry fetcher.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.pubchem_base_url = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
        self.drugbank_base_url = "https://go.drugbank.com/drugs"  # Note: Scraping only public info
        
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Accept": "application/json",
        }
        
        # Common target pathways with known side effect associations
        self.risky_pathways = {
            "HERG": "cardiac arrhythmia",
            "CYP3A4": "drug-drug interactions",
            "CYP2D6": "drug-drug interactions",
            "GABAA": "sedation, dependence",
            "HTR2A": "serotonin syndrome",
            "DRD2": "movement disorders",
            "ACE": "cough, angioedema",
            "COX1": "GI bleeding, stomach ulcers",
            "COX2": "cardiovascular events",
            "CB1": "psychiatric effects",
            "NMDA": "hallucinations, dissociation",
            "PPAR-gamma": "heart failure, weight gain",
        }
        
    def _add_delay(self):
        """Add random delay to avoid rate limiting."""
        time.sleep(random.uniform(0.5, 2.0))
        
    def get_drug_info(self, drug_name: str) -> Dict:
        """Get comprehensive information about a drug.
        
        Args:
            drug_name: Name of the drug
            
        Returns:
            Dictionary with drug information
        """
        logger.info(f"Fetching drug information for {drug_name}")
        
        try:
            # Get basic info and CID from PubChem
            drug_info = self._fetch_pubchem_basic_info(drug_name)
            
            if not drug_info:
                logger.warning(f"Could not find basic info for drug {drug_name}")
                return {}
            
            # Get target information
            drug_info["targets"] = self._fetch_drug_targets(drug_name, drug_info.get("cid"))
            
            # Get pathway information
            drug_info["pathways"] = self._fetch_drug_pathways(drug_name, drug_info.get("cid"))
            
            # Get side effect risk assessment
            drug_info["side_effect_risks"] = self._assess_side_effect_risks(drug_info)
            
            logger.info(f"Successfully fetched drug information for {drug_name}")
            return drug_info
            
        except Exception as e:
            logger.error(f"Error fetching drug info for {drug_name}: {str(e)}")
            return {}
    
    def _fetch_pubchem_basic_info(self, drug_name: str) -> Dict:
        """Fetch basic drug information from PubChem.
        
        Args:
            drug_name: Name of the drug
            
        Returns:
            Dictionary with basic drug information
        """
        url = f"{self.pubchem_base_url}/compound/name/{drug_name}/JSON"
        
        try:
            response = requests.get(url, headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"PubChem returned status {response.status_code} for {drug_name}")
                return {}
            
            data = response.json()
            
            # Extract basic information
            compound = data.get("PC_Compounds", [{}])[0]
            cid = compound.get("id", {}).get("id", {}).get("cid", None)
            
            if not cid:
                return {}
            
            # Get properties
            properties = {}
            for prop in compound.get("props", []):
                if "label" in prop.get("urn", {}):
                    label = prop["urn"]["label"]
                    if "value" in prop:
                        properties[label] = prop["value"].get("sval", prop["value"].get("ival", ""))
            
            # Extract molecular formula and weight
            molecular_formula = properties.get("MolecularFormula", "")
            molecular_weight = properties.get("MolecularWeight", "")
            
            return {
                "name": drug_name,
                "cid": cid,
                "molecular_formula": molecular_formula,
                "molecular_weight": molecular_weight,
                "properties": properties
            }
            
        except Exception as e:
            logger.error(f"Error fetching PubChem basic info for {drug_name}: {str(e)}")
            return {}
    
    def _fetch_drug_targets(self, drug_name: str, cid: Optional[int]) -> List[Dict]:
        """Fetch drug targets from PubChem.
        
        Args:
            drug_name: Name of the drug
            cid: PubChem Compound ID
            
        Returns:
            List of target dictionaries
        """
        if not cid:
            return []
        
        # Delay to prevent rate limiting
        self._add_delay()
        
        url = f"{self.pubchem_base_url}/compound/cid/{cid}/assaysummary/JSON"
        
        try:
            response = requests.get(url, headers=self.headers)
            
            if response.status_code != 200:
                logger.warning(f"PubChem targets returned status {response.status_code} for {drug_name}")
                return []
            
            data = response.json()
            
            # Extract targets from assay data
            targets = []
            for assay in data.get("AssaySummaries", {}).get("AssaySummary", []):
                if "Target" in assay:
                    target_name = assay["Target"].get("name", "")
                    target_type = assay["Target"].get("type", "")
                    
                    if target_name and target_name not in [t["name"] for t in targets]:
                        targets.append({
                            "name": target_name,
                            "type": target_type,
                            "assay_id": assay.get("AID", ""),
                            "activity": assay.get("Activity", "")
                        })
            
            return targets
            
        except Exception as e:
            logger.error(f"Error fetching targets for {drug_name}: {str(e)}")
            return []
    
    def _fetch_drug_pathways(self, drug_name: str, cid: Optional[int]) -> List[Dict]:
        """Fetch drug pathway information.
        
        Args:
            drug_name: Name of the drug
            cid: PubChem Compound ID
            
        Returns:
            List of pathway dictionaries
        """
        # This is a simplified implementation as the real one would use
        # more sophisticated data sources (possibly requiring API keys)
        
        # Simulate pathway data based on targets
        pathways = []
        
        # For demonstration, we'll map known targets to pathways
        target_pathway_map = {
            "Serotonin receptor": ["Serotonergic signaling", "Mood regulation"],
            "Dopamine receptor": ["Dopaminergic signaling", "Reward pathway"],
            "GABA receptor": ["GABAergic signaling", "Neuronal inhibition"],
            "Adrenergic receptor": ["Adrenergic signaling", "Sympathetic nervous system"],
            "Muscarinic receptor": ["Cholinergic signaling", "Parasympathetic nervous system"],
            "Histamine receptor": ["Histamine signaling", "Inflammatory response"],
            "Opioid receptor": ["Opioid signaling", "Pain modulation"],
            "Cannabinoid receptor": ["Endocannabinoid signaling", "Neuromodulation"],
            "NMDA receptor": ["Glutamatergic signaling", "Synaptic plasticity"],
            "Insulin receptor": ["Insulin signaling", "Glucose metabolism"],
            "ACE": ["Renin-Angiotensin-Aldosterone system", "Blood pressure regulation"],
            "COX": ["Prostanoid synthesis", "Inflammatory response"],
            "HMG-CoA reductase": ["Cholesterol synthesis", "Lipid metabolism"],
        }
        
        # Check if targets found in pathway map
        for target in self._fetch_drug_targets(drug_name, cid):
            target_name = target["name"].lower()
            
            for known_target, associated_pathways in target_pathway_map.items():
                if known_target.lower() in target_name:
                    for pathway in associated_pathways:
                        if pathway not in [p["name"] for p in pathways]:
                            pathways.append({
                                "name": pathway,
                                "source": "Target association",
                                "related_target": known_target
                            })
        
        return pathways
    
    def _assess_side_effect_risks(self, drug_info: Dict) -> List[Dict]:
        """Assess potential side effect risks based on targets and pathways.
        
        Args:
            drug_info: Drug information dictionary
            
        Returns:
            List of side effect risk dictionaries
        """
        risks = []
        
        # Check targets against known risky targets
        for target in drug_info.get("targets", []):
            target_name = target["name"].lower()
            
            for risky_pathway, risk in self.risky_pathways.items():
                if risky_pathway.lower() in target_name:
                    risks.append({
                        "risk_type": risk,
                        "source": f"Target: {risky_pathway}",
                        "severity": "High" if "cardiac" in risk or "bleeding" in risk else "Medium",
                        "evidence": "Known target association with adverse events"
                    })
        
        # Check pathways against known risky pathways
        for pathway in drug_info.get("pathways", []):
            pathway_name = pathway["name"].lower()
            
            # Check for cardiovascular risks
            if any(term in pathway_name for term in ["cardiac", "heart", "blood pressure"]):
                risks.append({
                    "risk_type": "Cardiovascular adverse events",
                    "source": f"Pathway: {pathway['name']}",
                    "severity": "High",
                    "evidence": "Involvement in cardiovascular regulation"
                })
            
            # Check for CNS risks
            if any(term in pathway_name for term in ["serotonin", "dopamine", "gaba", "glutamate"]):
                risks.append({
                    "risk_type": "Central nervous system effects",
                    "source": f"Pathway: {pathway['name']}",
                    "severity": "Medium",
                    "evidence": "Involvement in neurotransmitter signaling"
                })
            
            # Check for liver risks
            if any(term in pathway_name for term in ["cytochrome", "liver", "metabolism"]):
                risks.append({
                    "risk_type": "Hepatotoxicity or drug interactions",
                    "source": f"Pathway: {pathway['name']}",
                    "severity": "Medium",
                    "evidence": "Involvement in drug metabolism"
                })
        
        return risks
    
    def compare_with_similar_drugs(self, drug_name: str, similar_drugs: List[str]) -> Dict:
        """Compare drug with similar drugs to identify potential issues.
        
        Args:
            drug_name: Name of the drug
            similar_drugs: List of similar drug names
            
        Returns:
            Dictionary with comparison results
        """
        logger.info(f"Comparing {drug_name} with similar drugs")
        
        try:
            # Get info for the main drug
            main_drug_info = self.get_drug_info(drug_name)
            
            if not main_drug_info:
                return {"error": f"Could not find information for {drug_name}"}
            
            # Get info for similar drugs
            similar_drug_infos = {}
            for similar_drug in similar_drugs:
                self._add_delay()  # Prevent rate limiting
                similar_drug_infos[similar_drug] = self.get_drug_info(similar_drug)
            
            # Compare targets
            main_targets = {target["name"] for target in main_drug_info.get("targets", [])}
            
            shared_targets = {}
            for similar_drug, info in similar_drug_infos.items():
                drug_targets = {target["name"] for target in info.get("targets", [])}
                shared = main_targets.intersection(drug_targets)
                if shared:
                    shared_targets[similar_drug] = list(shared)
            
            # Compare side effect risks
            main_risks = {risk["risk_type"] for risk in main_drug_info.get("side_effect_risks", [])}
            
            shared_risks = {}
            unique_risks = {}
            for similar_drug, info in similar_drug_infos.items():
                drug_risks = {risk["risk_type"] for risk in info.get("side_effect_risks", [])}
                shared = main_risks.intersection(drug_risks)
                unique = drug_risks - main_risks
                
                if shared:
                    shared_risks[similar_drug] = list(shared)
                if unique:
                    unique_risks[similar_drug] = list(unique)
            
            # Determine if similar drugs had major issues
            known_issues = {}
            for similar_drug in similar_drugs:
                # In a real implementation, this would check a database of known issues
                # For now, we'll use a placeholder logic
                if similar_drug in ["Vioxx", "Fen-Phen", "Thalidomide", "Rezulin"]:
                    known_issues[similar_drug] = "Withdrawn from market due to safety concerns"
            
            return {
                "drug": drug_name,
                "similar_drugs": similar_drugs,
                "shared_targets": shared_targets,
                "shared_risks": shared_risks,
                "unique_risks_in_similar_drugs": unique_risks,
                "known_issues_with_similar_drugs": known_issues,
                "risk_assessment": "High" if known_issues else "Medium" if shared_risks else "Low"
            }
            
        except Exception as e:
            logger.error(f"Error comparing {drug_name} with similar drugs: {str(e)}")
            return {"error": str(e)}

# Example usage
if __name__ == "__main__":
    fetcher = DrugChemistryFetcher()
    # Example for a sample drug
    drug_info = fetcher.get_drug_info("metformin")
    print(json.dumps(drug_info, indent=2))
    
    # Example comparison
    comparison = fetcher.compare_with_similar_drugs("metformin", ["rosiglitazone", "pioglitazone"])
    print(json.dumps(comparison, indent=2))