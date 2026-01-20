"""
Module for predicting potential side effects of drugs based on their mechanism of action,
chemical structure, and historical data from similar compounds.
"""

import pandas as pd
import numpy as np
import logging
import json
from typing import Dict, List, Optional, Tuple, Union
from datetime import datetime
import re
import requests
from bs4 import BeautifulSoup
import sys
import os

# Add parent directory to path to import from data_pipeline
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from data_pipeline.fetch_drug_chemistry import DrugChemistryFetcher

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class SideEffectPredictor:
    """Predicts potential side effects for drug candidates based on various data sources."""
    
    def __init__(self, cache_dir: str = None):
        """Initialize the side effect predictor.
        
        Args:
            cache_dir: Directory to cache downloaded data
        """
        self.cache_dir = cache_dir
        self.drug_chemistry_fetcher = DrugChemistryFetcher(cache_dir)
        
        # Load side effect knowledge base
        self.side_effect_db = self._load_side_effect_database()
        
        # Common mechanism-to-side-effect mappings
        self.mechanism_side_effects = {
            "SSRI": ["nausea", "insomnia", "sexual dysfunction", "dizziness", "anxiety"],
            "SNRI": ["nausea", "dry mouth", "insomnia", "sweating", "constipation"],
            "Benzodiazepine": ["drowsiness", "dependence", "memory impairment", "ataxia"],
            "Opioid": ["constipation", "respiratory depression", "nausea", "dependence"],
            "NSAID": ["stomach ulcers", "bleeding", "kidney damage", "cardiovascular risk"],
            "ACE inhibitor": ["cough", "angioedema", "hyperkalemia", "rash"],
            "Beta blocker": ["fatigue", "bradycardia", "sexual dysfunction", "hypotension"],
            "Calcium channel blocker": ["edema", "constipation", "headache", "dizziness"],
            "Statin": ["muscle pain", "liver enzyme elevation", "cognitive effects"],
            "Antihistamine": ["drowsiness", "dry mouth", "blurred vision", "urinary retention"],
            "PDE5 inhibitor": ["headache", "flushing", "vision changes", "nasal congestion"],
            "TNF inhibitor": ["injection site reactions", "infection risk", "lupus-like syndrome"],
            "GLP-1 agonist": ["nausea", "vomiting", "diarrhea", "pancreatitis risk"],
            "DPP-4 inhibitor": ["upper respiratory infection", "headache", "pancreatitis risk"],
            "Thiazolidinedione": ["weight gain", "edema", "heart failure risk", "bone fracture"],
            "Monoclonal antibody": ["injection reactions", "immunogenicity", "infection risk"],
            "mTOR inhibitor": ["stomatitis", "rash", "fatigue", "metabolic effects"],
            "Tyrosine kinase inhibitor": ["rash", "diarrhea", "liver toxicity", "fatigue"],
            "HDAC inhibitor": ["fatigue", "nausea", "thrombocytopenia", "QT prolongation"],
            "PARP inhibitor": ["nausea", "fatigue", "anemia", "neutropenia"],
            "CDK inhibitor": ["neutropenia", "fatigue", "nausea", "diarrhea"],
            "Checkpoint inhibitor": ["autoimmune effects", "fatigue", "skin reactions", "colitis"]
        }
        
        # Common target-to-side-effect mappings
        self.target_side_effects = {
            "HER2": ["cardiotoxicity", "skin rash"],
            "EGFR": ["skin rash", "diarrhea", "paronychia"],
            "VEGF": ["hypertension", "proteinuria", "bleeding risk"],
            "BCR-ABL": ["myelosuppression", "fluid retention", "QT prolongation"],
            "ALK": ["liver toxicity", "visual disturbances", "edema"],
            "BRAF": ["skin reactions", "photosensitivity", "secondary malignancies"],
            "BTK": ["bleeding risk", "atrial fibrillation", "infections"],
            "PI3K": ["hyperglycemia", "rash", "diarrhea"],
            "mTOR": ["stomatitis", "pneumonitis", "metabolic abnormalities"],
            "PARP": ["myelosuppression", "fatigue", "nausea"],
            "PD-1/PD-L1": ["immune-related adverse events", "pneumonitis", "colitis"],
            "CTLA-4": ["severe immune-related adverse events", "colitis", "hypophysitis"],
            "CD19": ["cytokine release syndrome", "neurotoxicity", "B-cell aplasia"],
            "JAK": ["infections", "thrombocytopenia", "anemia"],
            "Serotonin receptor": ["nausea", "sexual dysfunction", "headache"],
            "Dopamine receptor": ["extrapyramidal symptoms", "hyperprolactinemia"],
            "GABA receptor": ["sedation", "dependence", "memory impairment"],
            "Opioid receptor": ["respiratory depression", "constipation", "dependence"],
            "NMDA receptor": ["psychosis", "dissociation", "hypertension"],
            "Cannabinoid receptor": ["psychoactive effects", "appetite changes", "dizziness"],
            "Cholinergic receptor": ["dry mouth", "constipation", "blurred vision"],
            "Adrenergic receptor": ["hypertension", "tachycardia", "tremor"],
            "Histamine receptor": ["sedation", "weight gain", "anticholinergic effects"],
            "COX": ["gastrointestinal bleeding", "cardiovascular events", "renal effects"],
            "ACE": ["cough", "angioedema", "hyperkalemia"],
            "HMG-CoA reductase": ["myopathy", "liver enzyme elevation", "diabetes risk"],
            "Sodium channel": ["dizziness", "ataxia", "cardiac conduction abnormalities"],
            "Potassium channel": ["QT prolongation", "torsades de pointes"],
            "Calcium channel": ["edema", "constipation", "gingival hyperplasia"],
            "Proton pump": ["vitamin deficiencies", "fracture risk", "C. difficile infection"]
        }
    
    def _load_side_effect_database(self) -> Dict:
        """Load side effect database from stored files or default to empty database.
        
        Returns:
            Dictionary with side effect database
        """
        # In a real implementation, this would load from a file or database
        # For this example, we'll return a simple structure
        
        return {
            "common_warnings": {
                "cardiac": ["QT prolongation", "arrhythmia", "tachycardia", "heart failure", "myocardial infarction"],
                "hepatic": ["elevated liver enzymes", "hepatitis", "liver failure", "jaundice"],
                "renal": ["nephrotoxicity", "renal failure", "proteinuria", "electrolyte disturbances"],
                "nervous_system": ["seizures", "headache", "dizziness", "paresthesia", "neuropathy"],
                "psychiatric": ["depression", "anxiety", "suicidal ideation", "psychosis", "mania"],
                "gastrointestinal": ["nausea", "vomiting", "diarrhea", "constipation", "GI bleeding"],
                "hematologic": ["neutropenia", "thrombocytopenia", "anemia", "leukopenia", "bleeding"],
                "dermatologic": ["rash", "Stevens-Johnson syndrome", "photosensitivity", "angioedema"],
                "metabolic": ["hyperglycemia", "weight gain", "dyslipidemia", "hyperkalemia"],
                "respiratory": ["cough", "dyspnea", "pneumonitis", "respiratory depression"],
                "musculoskeletal": ["myalgia", "arthralgia", "rhabdomyolysis", "fracture risk"],
                "reproductive": ["teratogenicity", "sexual dysfunction", "infertility"],
                "sensory": ["vision changes", "hearing loss", "taste alterations"],
                "immunologic": ["infection risk", "autoimmune reactions", "anaphylaxis"],
                "withdrawal": ["withdrawal syndrome", "rebound effects", "dependence"]
            },
            
            "drug_class_warnings": {
                "SSRI": ["serotonin syndrome", "sexual dysfunction", "bleeding risk"],
                "NSAID": ["gastrointestinal bleeding", "cardiovascular events", "renal toxicity"],
                "Opioid": ["respiratory depression", "physical dependence", "opioid-induced hyperalgesia"],
                "Benzodiazepine": ["dependence", "cognitive impairment", "paradoxical reactions"],
                "Antipsychotic": ["extrapyramidal symptoms", "metabolic syndrome", "QT prolongation"],
                "Anticoagulant": ["bleeding risk", "drug interactions", "dietary restrictions"],
                "Antiepileptic": ["Stevens-Johnson syndrome", "suicidal ideation", "cognitive effects"],
                "Statin": ["myopathy", "rhabdomyolysis", "liver enzyme elevations", "diabetes risk"],
                "TNF inhibitor": ["infection risk", "demyelinating disorders", "lupus-like syndrome"],
                "Anticholinergic": ["confusion", "constipation", "urinary retention", "blurred vision"],
                "Antidiabetic": ["hypoglycemia", "weight effects", "lactic acidosis", "vitamin B12 deficiency"],
                "Immunosuppressant": ["infection risk", "malignancy risk", "nephrotoxicity", "neurotoxicity"],
                "Tyrosine kinase inhibitor": ["diarrhea", "skin rash", "hepatotoxicity", "cardiac effects"],
                "Monoclonal antibody": ["infusion reactions", "immunogenicity", "infection risk"],
                "Checkpoint inhibitor": ["immune-related adverse events", "pneumonitis", "colitis", "endocrinopathies"]
            },
            
            "famous_failures": {
                "Rofecoxib (Vioxx)": {
                    "class": "NSAID (COX-2 inhibitor)",
                    "indications": ["arthritis", "acute pain"],
                    "failure_reason": "Increased risk of heart attacks and strokes",
                    "withdrawal_year": 2004
                },
                "Cerivastatin (Baycol)": {
                    "class": "Statin",
                    "indications": ["hypercholesterolemia"],
                    "failure_reason": "Increased risk of rhabdomyolysis and deaths",
                    "withdrawal_year": 2001
                },
                "Troglitazone (Rezulin)": {
                    "class": "Thiazolidinedione",
                    "indications": ["type 2 diabetes"],
                    "failure_reason": "Severe liver toxicity",
                    "withdrawal_year": 2000
                },
                "Fenfluramine/Phentermine (Fen-Phen)": {
                    "class": "Anorectic/Appetite suppressant",
                    "indications": ["obesity"],
                    "failure_reason": "Heart valve disease and pulmonary hypertension",
                    "withdrawal_year": 1997
                },
                "Terfenadine (Seldane)": {
                    "class": "Antihistamine",
                    "indications": ["allergies"],
                    "failure_reason": "Fatal cardiac arrhythmias due to QT prolongation",
                    "withdrawal_year": 1998
                },
                "Mibefradil (Posicor)": {
                    "class": "Calcium channel blocker",
                    "indications": ["hypertension", "angina"],
                    "failure_reason": "Dangerous drug interactions via CYP3A4 inhibition",
                    "withdrawal_year": 1998
                },
                "Valdecoxib (Bextra)": {
                    "class": "NSAID (COX-2 inhibitor)",
                    "indications": ["arthritis", "pain"],
                    "failure_reason": "Cardiovascular risk and severe skin reactions",
                    "withdrawal_year": 2005
                },
                "Pemoline (Cylert)": {
                    "class": "CNS stimulant",
                    "indications": ["ADHD"],
                    "failure_reason": "Liver failure risk",
                    "withdrawal_year": 2005
                },
                "Sibutramine (Meridia)": {
                    "class": "Appetite suppressant",
                    "indications": ["obesity"],
                    "failure_reason": "Cardiovascular risks",
                    "withdrawal_year": 2010
                },
                "Tegaserod (Zelnorm)": {
                    "class": "5-HT4 agonist",
                    "indications": ["IBS-C"],
                    "failure_reason": "Cardiovascular ischemic events",
                    "withdrawal_year": 2007
                }
            }
        }
    
    def predict_side_effects(self, drug_name: str, drug_class: str = None, mechanism: str = None, targets: List[str] = None) -> Dict:
        """Predict potential side effects for a drug candidate.
        
        Args:
            drug_name: Name of the drug
            drug_class: Class of the drug (e.g., SSRI, NSAID)
            mechanism: Mechanism of action
            targets: List of drug targets
            
        Returns:
            Dictionary with predicted side effects
        """
        logger.info(f"Predicting side effects for {drug_name}")
        
        try:
            # Get drug chemistry information
            drug_info = self.drug_chemistry_fetcher.get_drug_info(drug_name)
            
            # Compile list of side effects from different sources
            all_side_effects = []
            side_effect_sources = {}
            
            # 1. Check drug class
            if drug_class:
                class_effects = self._get_class_side_effects(drug_class)
                for effect in class_effects:
                    all_side_effects.append(effect)
                    side_effect_sources[effect] = f"Drug class: {drug_class}"
            
            # 2. Check mechanism of action
            if mechanism:
                mechanism_effects = self._get_mechanism_side_effects(mechanism)
                for effect in mechanism_effects:
                    if effect not in all_side_effects:
                        all_side_effects.append(effect)
                        side_effect_sources[effect] = f"Mechanism: {mechanism}"
            
            # 3. Check targets
            if targets:
                target_effects = self._get_target_side_effects(targets)
                for effect in target_effects:
                    if effect not in all_side_effects:
                        all_side_effects.append(effect)
                        side_effect_sources[effect] = f"Target interaction"
            
            # 4. Check from drug info
            if drug_info:
                # Add side effects from drug chemistry data
                for risk in drug_info.get("side_effect_risks", []):
                    risk_type = risk.get("risk_type")
                    if risk_type and risk_type not in all_side_effects:
                        all_side_effects.append(risk_type)
                        side_effect_sources[risk_type] = risk.get("source", "Chemical structure")
                
                # Add target-based side effects from fetched data
                for target in drug_info.get("targets", []):
                    target_name = target.get("name", "").lower()
                    for known_target, effects in self.target_side_effects.items():
                        if known_target.lower() in target_name:
                            for effect in effects:
                                if effect not in all_side_effects:
                                    all_side_effects.append(effect)
                                    side_effect_sources[effect] = f"Target: {known_target}"
            
            # 5. Check for similar drugs and their known issues
            similar_drugs = self._identify_similar_drugs(drug_name, drug_class, mechanism)
            similar_drug_issues = self._get_similar_drug_issues(similar_drugs)
            
            for issue in similar_drug_issues:
                if issue not in all_side_effects:
                    all_side_effects.append(issue)
                    side_effect_sources[issue] = f"Similar drug precedent"
            
            # 6. Check for chemical structure warnings
            structure_warnings = self._get_structural_warnings(drug_info)
            for warning in structure_warnings:
                if warning not in all_side_effects:
                    all_side_effects.append(warning)
                    side_effect_sources[warning] = "Chemical structure"
            
            # Categorize side effects by severity
            high_severity = []
            medium_severity = []
            low_severity = []
            
            # These are high severity side effects to watch for
            high_severity_terms = [
                "death", "fatal", "life-threatening", "heart attack", "stroke", "arrhythmia", 
                "liver failure", "kidney failure", "renal failure", "respiratory depression",
                "anaphylaxis", "Stevens-Johnson", "toxic epidermal necrolysis", "cancer",
                "malignancy", "thrombosis", "embolism", "hemorrhage", "seizure", "psychosis",
                "suicidal", "birth defect", "teratogenic"
            ]
            
            # Medium severity side effects
            medium_severity_terms = [
                "hepatitis", "nephritis", "hypertension", "hypotension", "cardiac", "tachycardia",
                "bradycardia", "angioedema", "severe", "infection", "bleeding", "thrombocytopenia",
                "neutropenia", "anemia", "pain", "neuropathy", "myopathy", "rhabdomyolysis",
                "pancreatitis", "colitis", "pneumonitis", "arthritis", "depression", "anxiety",
                "dependency", "withdrawal", "syndrome"
            ]
            
            # Categorize each side effect
            for effect in all_side_effects:
                effect_lower = effect.lower()
                
                if any(term in effect_lower for term in high_severity_terms):
                    high_severity.append(effect)
                elif any(term in effect_lower for term in medium_severity_terms):
                    medium_severity.append(effect)
                else:
                    low_severity.append(effect)
            
            # Compile results
            results = {
                "drug_name": drug_name,
                "drug_class": drug_class,
                "mechanism": mechanism,
                "targets": targets,
                "all_side_effects": all_side_effects,
                "side_effect_sources": side_effect_sources,
                "high_severity_effects": high_severity,
                "medium_severity_effects": medium_severity,
                "low_severity_effects": low_severity,
                "overall_risk_assessment": self._calculate_overall_risk(high_severity, medium_severity, low_severity),
                "similar_drugs": similar_drugs,
                "similar_drug_issues": similar_drug_issues,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
            logger.info(f"Completed side effect prediction for {drug_name}")
            return results
            
        except Exception as e:
            logger.error(f"Error predicting side effects for {drug_name}: {str(e)}")
            return {"error": str(e)}
    
    def _get_class_side_effects(self, drug_class: str) -> List[str]:
        """Get side effects associated with a drug class.
        
        Args:
            drug_class: Class of the drug
            
        Returns:
            List of side effects
        """
        # Check exact match
        if drug_class in self.side_effect_db["drug_class_warnings"]:
            return self.side_effect_db["drug_class_warnings"][drug_class]
        
        # Check partial match
        for known_class, effects in self.side_effect_db["drug_class_warnings"].items():
            if known_class.lower() in drug_class.lower() or drug_class.lower() in known_class.lower():
                return effects
        
        # Check mechanistic match
        for mech, effects in self.mechanism_side_effects.items():
            if mech.lower() in drug_class.lower() or drug_class.lower() in mech.lower():
                return effects
        
        return []
    
    def _get_mechanism_side_effects(self, mechanism: str) -> List[str]:
        """Get side effects associated with a mechanism of action.
        
        Args:
            mechanism: Mechanism of action
            
        Returns:
            List of side effects
        """
        # Check exact match
        if mechanism in self.mechanism_side_effects:
            return self.mechanism_side_effects[mechanism]
        
        # Check partial match
        mechanism_lower = mechanism.lower()
        side_effects = []
        
        for known_mech, effects in self.mechanism_side_effects.items():
            if known_mech.lower() in mechanism_lower or mechanism_lower in known_mech.lower():
                side_effects.extend(effects)
        
        # Remove duplicates
        return list(set(side_effects))
    
    def _get_target_side_effects(self, targets: List[str]) -> List[str]:
        """Get side effects associated with drug targets.
        
        Args:
            targets: List of drug targets
            
        Returns:
            List of side effects
        """
        side_effects = []
        
        for target in targets:
            # Check exact match
            if target in self.target_side_effects:
                side_effects.extend(self.target_side_effects[target])
                continue
            
            # Check partial match
            target_lower = target.lower()
            for known_target, effects in self.target_side_effects.items():
                if known_target.lower() in target_lower or target_lower in known_target.lower():
                    side_effects.extend(effects)
        
        # Remove duplicates
        return list(set(side_effects))
    
    def _identify_similar_drugs(self, drug_name: str, drug_class: str = None, mechanism: str = None) -> List[str]:
        """Identify similar drugs based on class, mechanism, or structure.
        
        Args:
            drug_name: Name of the drug
            drug_class: Class of the drug
            mechanism: Mechanism of action
            
        Returns:
            List of similar drugs
        """
        # In a full implementation, this would use a database of drug information
        # Here we'll simulate with a simplified approach
        
        similar_drugs = []
        
        # Hard-coded drug similarities based on class
        class_similarities = {
            "SSRI": ["fluoxetine", "sertraline", "paroxetine", "escitalopram", "citalopram"],
            "SNRI": ["venlafaxine", "duloxetine", "desvenlafaxine", "levomilnacipran"],
            "Benzodiazepine": ["diazepam", "alprazolam", "lorazepam", "clonazepam", "temazepam"],
            "Statin": ["atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin"],
            "ACE inhibitor": ["lisinopril", "enalapril", "ramipril", "benazepril", "captopril"],
            "ARB": ["losartan", "valsartan", "olmesartan", "irbesartan", "candesartan"],
            "Beta blocker": ["metoprolol", "atenolol", "carvedilol", "propranolol", "bisoprolol"],
            "NSAID": ["ibuprofen", "naproxen", "diclofenac", "celecoxib", "meloxicam"],
            "Opioid": ["oxycodone", "hydrocodone", "morphine", "fentanyl", "tramadol"],
            "PPI": ["omeprazole", "esomeprazole", "pantoprazole", "lansoprazole", "rabeprazole"],
            "GLP-1 agonist": ["semaglutide", "liraglutide", "dulaglutide", "exenatide", "lixisenatide"],
            "DPP-4 inhibitor": ["sitagliptin", "linagliptin", "saxagliptin", "alogliptin", "vildagliptin"],
            "SGLT2 inhibitor": ["empagliflozin", "dapagliflozin", "canagliflozin", "ertugliflozin"],
            "TKI": ["imatinib", "erlotinib", "gefitinib", "sunitinib", "sorafenib"],
            "PD-1/PD-L1 inhibitor": ["pembrolizumab", "nivolumab", "atezolizumab", "durvalumab", "avelumab"],
            "TNF inhibitor": ["adalimumab", "etanercept", "infliximab", "golimumab", "certolizumab"]
        }
        
        # Look for class-based similarities
        if drug_class:
            for known_class, drugs in class_similarities.items():
                if drug_class.lower() in known_class.lower() or known_class.lower() in drug_class.lower():
                    for drug in drugs:
                        if drug.lower() != drug_name.lower() and drug not in similar_drugs:
                            similar_drugs.append(drug)
        
        # Look for mechanism-based similarities
        if mechanism:
            for known_class, drugs in class_similarities.items():
                if mechanism.lower() in known_class.lower() or known_class.lower() in mechanism.lower():
                    for drug in drugs:
                        if drug.lower() != drug_name.lower() and drug not in similar_drugs:
                            similar_drugs.append(drug)
        
        # If we have no results, try name pattern matching
        if not similar_drugs:
            drug_name_lower = drug_name.lower()
            # Look for drugs with similar suffixes (-pril, -sartan, -statin, etc.)
            for suffix in ["-pril", "-sartan", "-statin", "-olol", "-oxib", "-prazole", "-flozin", "-gliptin", "-glutide"]:
                if drug_name_lower.endswith(suffix[1:]):  # Remove the leading dash for matching
                    for known_class, drugs in class_similarities.items():
                        for drug in drugs:
                            if drug.lower().endswith(suffix[1:]) and drug.lower() != drug_name_lower and drug not in similar_drugs:
                                similar_drugs.append(drug)
        
        # Limit to top 5 similar drugs
        return similar_drugs[:5]
    
    def _get_similar_drug_issues(self, similar_drugs: List[str]) -> List[str]:
        """Get known issues with similar drugs.
        
        Args:
            similar_drugs: List of similar drugs
            
        Returns:
            List of issues found with similar drugs
        """
        issues = []
        
        # Check famous drug withdrawals
        for similar_drug in similar_drugs:
            # Look for exact match in famous failures
            for failure_name, failure_info in self.side_effect_db["famous_failures"].items():
                if similar_drug.lower() in failure_name.lower():
                    issues.append(f"{failure_info['failure_reason']} (similar to withdrawn drug {failure_name})")
            
            # Look for drug class match in famous failures
            for failure_name, failure_info in self.side_effect_db["famous_failures"].items():
                for similar_drug_2 in similar_drugs:
                    if similar_drug_2.lower() in failure_info["class"].lower():
                        if failure_info["failure_reason"] not in issues:
                            issues.append(failure_info["failure_reason"])
        
        return issues
    
    def _get_structural_warnings(self, drug_info: Dict) -> List[str]:
        """Get warnings based on chemical structure.
        
        Args:
            drug_info: Drug information dictionary
            
        Returns:
            List of structural warnings
        """
        warnings = []
        
        # In a real implementation, this would analyze the chemical structure
        # using cheminformatics tools like RDKit or similar
        # For this example, we'll use the side effect risks already identified
        
        if drug_info:
            for risk in drug_info.get("side_effect_risks", []):
                if risk.get("severity") in ["High", "Medium"]:
                    warnings.append(risk.get("risk_type"))
        
        return warnings
    
    def _calculate_overall_risk(self, high_severity: List[str], medium_severity: List[str], low_severity: List[str]) -> Dict:
        """Calculate overall risk assessment.
        
        Args:
            high_severity: List of high severity side effects
            medium_severity: List of medium severity side effects
            low_severity: List of low severity side effects
            
        Returns:
            Dictionary with risk assessment
        """
        # Calculate weighted score
        score = len(high_severity) * 10 + len(medium_severity) * 3 + len(low_severity)
        
        # Cap at 100
        score = min(score, 100)
        
        # Determine risk level
        if score >= 70:
            risk_level = "High"
        elif score >= 40:
            risk_level = "Medium"
        elif score >= 20:
            risk_level = "Low-Medium"
        else:
            risk_level = "Low"
        
        # Identify primary concerns
        primary_concerns = high_severity[:3]  # Top 3 high severity concerns
        
        # Special flags
        flags = []
        
        if any("liver" in effect.lower() for effect in high_severity):
            flags.append("Potential hepatotoxicity")
        
        if any("kidney" in effect.lower() or "renal" in effect.lower() for effect in high_severity):
            flags.append("Potential nephrotoxicity")
        
        if any("heart" in effect.lower() or "cardiac" in effect.lower() or "cardiovascular" in effect.lower() for effect in high_severity):
            flags.append("Potential cardiovascular risk")
        
        if any("cancer" in effect.lower() or "malignancy" in effect.lower() or "tumor" in effect.lower() for effect in high_severity):
            flags.append("Potential carcinogenicity")
        
        return {
            "score": score,
            "level": risk_level,
            "primary_concerns": primary_concerns,
            "flags": flags
        }
    
    def compare_with_fda_approved_drugs(self, drug_name: str, indication: str) -> Dict:
        """Compare drug with FDA-approved drugs for the same indication.
        
        Args:
            drug_name: Name of the drug
            indication: Therapeutic indication
            
        Returns:
            Dictionary with comparison results
        """
        logger.info(f"Comparing {drug_name} with FDA-approved drugs for {indication}")
        
        try:
            # Predict side effects for this drug
            drug_side_effects = self.predict_side_effects(drug_name)
            
            # In a real implementation, this would query an FDA database
            # Here we'll simulate with a simplified approach
            fda_approved = self._get_approved_drugs_for_indication(indication)
            
            comparisons = []
            for approved_drug in fda_approved:
                # Get side effects for the approved drug
                approved_side_effects = self.predict_side_effects(approved_drug["name"])
                
                # Compare side effect profiles
                comparison = {
                    "approved_drug": approved_drug["name"],
                    "approval_year": approved_drug["year"],
                    "unique_to_candidate": [],
                    "unique_to_approved": [],
                    "shared": [],
                    "comparative_risk": "Unknown"
                }
                
                # Find unique and shared side effects
                candidate_effects = drug_side_effects.get("all_side_effects", [])
                approved_effects = approved_side_effects.get("all_side_effects", [])
                
                for effect in candidate_effects:
                    if effect in approved_effects:
                        comparison["shared"].append(effect)
                    else:
                        comparison["unique_to_candidate"].append(effect)
                
                for effect in approved_effects:
                    if effect not in candidate_effects:
                        comparison["unique_to_approved"].append(effect)
                
                # Assess comparative risk
                candidate_risk_score = drug_side_effects.get("overall_risk_assessment", {}).get("score", 50)
                approved_risk_score = approved_side_effects.get("overall_risk_assessment", {}).get("score", 50)
                
                if candidate_risk_score > approved_risk_score + 20:
                    comparison["comparative_risk"] = "Higher"
                elif candidate_risk_score < approved_risk_score - 20:
                    comparison["comparative_risk"] = "Lower"
                else:
                    comparison["comparative_risk"] = "Similar"
                
                comparisons.append(comparison)
            
            return {
                "drug_name": drug_name,
                "indication": indication,
                "fda_approved_comparisons": comparisons,
                "analysis_timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error comparing {drug_name} with FDA-approved drugs: {str(e)}")
            return {"error": str(e)}
    
    def _get_approved_drugs_for_indication(self, indication: str) -> List[Dict]:
        """Get FDA-approved drugs for a specific indication.
        
        Args:
            indication: Therapeutic indication
            
        Returns:
            List of approved drugs
        """
        # In a real implementation, this would query an FDA database
        # Here we'll simulate with a simplified approach
        
        # Common indications and approved drugs (simplified)
        indication_drugs = {
            "hypertension": [
                {"name": "lisinopril", "year": 1987},
                {"name": "amlodipine", "year": 1992},
                {"name": "losartan", "year": 1995},
                {"name": "metoprolol", "year": 1978},
                {"name": "hydrochlorothiazide", "year": 1959}
            ],
            "diabetes": [
                {"name": "metformin", "year": 1995},
                {"name": "sitagliptin", "year": 2006},
                {"name": "empagliflozin", "year": 2014},
                {"name": "liraglutide", "year": 2010},
                {"name": "insulin glargine", "year": 2000}
            ],
            "depression": [
                {"name": "fluoxetine", "year": 1987},
                {"name": "sertraline", "year": 1991},
                {"name": "venlafaxine", "year": 1993},
                {"name": "bupropion", "year": 1985},
                {"name": "escitalopram", "year": 2002}
            ],
            "cancer": [
                {"name": "pembrolizumab", "year": 2014},
                {"name": "nivolumab", "year": 2014},
                {"name": "imatinib", "year": 2001},
                {"name": "trastuzumab", "year": 1998},
                {"name": "bevacizumab", "year": 2004}
            ],
            "arthritis": [
                {"name": "adalimumab", "year": 2002},
                {"name": "etanercept", "year": 1998},
                {"name": "methotrexate", "year": 1988},
                {"name": "celecoxib", "year": 1998},
                {"name": "prednisone", "year": 1955}
            ]
        }
        
        # Look for exact match
        if indication in indication_drugs:
            return indication_drugs[indication]
        
        # Look for partial match
        indication_lower = indication.lower()
        for known_indication, drugs in indication_drugs.items():
            if known_indication.lower() in indication_lower or indication_lower in known_indication.lower():
                return drugs
        
        return []

# Example usage
if __name__ == "__main__":
    predictor = SideEffectPredictor()
    # Example for metformin
    results = predictor.predict_side_effects(
        drug_name="metformin", 
        drug_class="Biguanide", 
        mechanism="AMP-activated protein kinase (AMPK) activator",
        targets=["Mitochondrial respiratory chain complex I"]
    )
    print(json.dumps(results, indent=2))
    
    # Example for comparing with FDA-approved drugs
    comparison = predictor.compare_with_fda_approved_drugs("semaglutide", "diabetes")
    print(json.dumps(comparison, indent=2))
