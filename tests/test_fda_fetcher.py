#!/usr/bin/env python
"""
Comprehensive Test Script for FDADataFetcher

This script tests all methods of the FDADataFetcher class 
with detailed logging and output.
"""

import os
import json
import logging
import pprint
from datetime import datetime
from data_pipeline.fetch_fda_data import FDADataFetcher

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("fda_fetcher_test.log"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger("FDA_Fetcher_Test")

def save_to_json(data, filename):
    """Save data to a pretty-printed JSON file"""
    with open(filename, 'w') as f:
        json.dump(data, f, indent=4)
    logger.info(f"Saved data to {filename}")

def print_section(title):
    """Print a section header"""
    print("\n" + "=" * 80)
    print(f" {title} ".center(80, "="))
    print("=" * 80)

def test_drug_approvals(fetcher, company):
    """Test fetching drug approvals"""
    print_section(f"DRUG APPROVALS FOR {company}")
    
    approvals = fetcher._fetch_drug_approvals(company)
    
    print(f"Found {len(approvals)} drug approvals")
    
    if approvals:
        # Print summary table
        print("\nApproval Summary:")
        print(f"{'Brand Name':<30} {'Generic Name':<30} {'Approval Date':<15} {'Type':<10}")
        print("-" * 85)
        
        for approval in approvals[:5]:  # Show first 5
            brand = approval.get('brand_name', 'N/A')
            generic = approval.get('generic_name', 'N/A')
            date = approval.get('approval_date', 'N/A')
            app_type = approval.get('application_type', 'N/A')
            
            print(f"{brand[:30]:<30} {generic[:30]:<30} {date:<15} {app_type:<10}")
        
        if len(approvals) > 5:
            print(f"... and {len(approvals) - 5} more approvals")
        
        # Print detailed info for first approval
        if approvals:
            print("\nDetailed information for first approval:")
            pprint.pprint(approvals[0])
    
        # Save to file
        save_to_json(approvals, f"{company}_approvals.json")
    
    return approvals

def test_warning_letters(fetcher, company):
    """Test fetching warning letters"""
    print_section(f"WARNING LETTERS FOR {company}")
    
    warnings = fetcher._fetch_warning_letters(company)
    
    print(f"Found {len(warnings)} warning letters")
    
    if warnings:
        print("\nWarning Letter Summary:")
        print(f"{'Date':<15} {'Subject':<50} {'Severity':<10}")
        print("-" * 75)
        
        for warning in warnings[:5]:  # Show first 5
            date = warning.get('date', 'N/A')
            subject = warning.get('title', 'N/A')
            severity = warning.get('severity', 'N/A')
            
            print(f"{date:<15} {subject[:50]:<50} {severity:<10}")
        
        if len(warnings) > 5:
            print(f"... and {len(warnings) - 5} more warning letters")
        
        # Save to file
        save_to_json(warnings, f"{company}_warnings.json")
    
    return warnings

def test_recalls(fetcher, company):
    """Test fetching product recalls"""
    print_section(f"PRODUCT RECALLS FOR {company}")
    
    recalls = fetcher._fetch_recalls(company)
    
    print(f"Found {len(recalls)} product recalls")
    
    if recalls:
        print("\nRecall Summary:")
        print(f"{'Date':<15} {'Product':<40} {'Reason':<30} {'Severity':<10}")
        print("-" * 95)
        
        for recall in recalls[:5]:  # Show first 5
            date = recall.get('recall_initiation_date', 'N/A')
            product = recall.get('product_description', 'N/A')
            reason = recall.get('reason_for_recall', 'N/A')
            severity = recall.get('severity', 'N/A')
            
            print(f"{date:<15} {product[:40]:<40} {reason[:30]:<30} {severity:<10}")
        
        if len(recalls) > 5:
            print(f"... and {len(recalls) - 5} more recalls")
        
        # Print detailed info for first recall
        if recalls:
            print("\nDetailed information for first recall:")
            pprint.pprint(recalls[0])
        
        # Save to file
        save_to_json(recalls, f"{company}_recalls.json")
    
    return recalls

def test_clinical_holds(fetcher, company):
    """Test fetching clinical holds"""
    print_section(f"CLINICAL HOLDS FOR {company}")
    
    holds = fetcher._fetch_clinical_holds(company)
    
    print(f"Found {len(holds)} clinical holds")
    
    if holds:
        print("\nClinical Hold Summary:")
        print(f"{'Date':<15} {'Drug':<40} {'Reason':<30}")
        print("-" * 85)
        
        for hold in holds[:5]:  # Show first 5
            date = hold.get('date', 'N/A')
            drug = hold.get('drug_name', 'N/A')
            reason = hold.get('reason', 'N/A')
            
            print(f"{date:<15} {drug[:40]:<40} {reason[:30]:<30}")
        
        if len(holds) > 5:
            print(f"... and {len(holds) - 5} more clinical holds")
        
        # Save to file
        save_to_json(holds, f"{company}_clinical_holds.json")
    
    return holds

def test_complete_response_letters(fetcher, company):
    """Test fetching complete response letters"""
    print_section(f"COMPLETE RESPONSE LETTERS FOR {company}")
    
    crls = fetcher._fetch_complete_response_letters(company)
    
    print(f"Found {len(crls)} complete response letters")
    
    if crls:
        print("\nCRL Summary:")
        print(f"{'Date':<15} {'Drug':<40} {'Issues':<30}")
        print("-" * 85)
        
        for crl in crls[:5]:  # Show first 5
            date = crl.get('date', 'N/A')
            drug = crl.get('drug_name', 'N/A')
            issues = crl.get('issues', 'N/A')
            
            print(f"{date:<15} {drug[:40]:<40} {issues[:30]:<30}")
        
        if len(crls) > 5:
            print(f"... and {len(crls) - 5} more CRLs")
        
        # Save to file
        save_to_json(crls, f"{company}_crls.json")
    
    return crls

def test_upcoming_fda_dates(fetcher, company):
    """Test fetching upcoming FDA dates"""
    print_section(f"UPCOMING FDA DATES FOR {company}")
    
    dates = fetcher._fetch_upcoming_fda_dates(company)
    
    print(f"Found {len(dates)} upcoming FDA dates")
    
    if dates:
        print("\nUpcoming FDA Dates:")
        print(f"{'Date':<15} {'Event Type':<20} {'Drug':<40}")
        print("-" * 75)
        
        for date_info in dates:
            date = date_info.get('date', 'N/A')
            event = date_info.get('event_type', 'N/A')
            drug = date_info.get('drug_name', 'N/A')
            
            print(f"{date:<15} {event:<20} {drug[:40]:<40}")
        
        # Save to file
        save_to_json(dates, f"{company}_upcoming_dates.json")
    
    return dates

def test_advisory_committee_meetings(fetcher, company):
    """Test fetching advisory committee meetings"""
    print_section(f"ADVISORY COMMITTEE MEETINGS FOR {company}")
    
    meetings = fetcher._fetch_advisory_committee_meetings(company)
    
    print(f"Found {len(meetings)} advisory committee meetings")
    
    if meetings:
        print("\nAdvisory Committee Meetings:")
        print(f"{'Date':<15} {'Committee':<30} {'Topic':<40}")
        print("-" * 85)
        
        for meeting in meetings:
            date = meeting.get('date', 'N/A')
            committee = meeting.get('committee', 'N/A')
            topic = meeting.get('title', 'N/A')
            
            print(f"{date:<15} {committee[:30]:<30} {topic[:40]:<40}")
        
        # Save to file
        save_to_json(meetings, f"{company}_adcomm_meetings.json")
    
    return meetings

def test_orphan_drug_designations(fetcher, company):
    """Test fetching orphan drug designations"""
    print_section(f"ORPHAN DRUG DESIGNATIONS FOR {company}")
    
    orphans = fetcher._fetch_orphan_drug_designations(company)
    
    print(f"Found {len(orphans)} orphan drug designations")
    
    if orphans:
        print("\nOrphan Drug Designations:")
        print(f"{'Date':<15} {'Drug':<40} {'Indication':<30}")
        print("-" * 85)
        
        for orphan in orphans[:5]:  # Show first 5
            date = orphan.get('designation_date', 'N/A')
            drug = orphan.get('drug_name', 'N/A')
            indication = orphan.get('indication', 'N/A')
            
            print(f"{date:<15} {drug[:40]:<40} {indication[:30]:<30}")
        
        if len(orphans) > 5:
            print(f"... and {len(orphans) - 5} more orphan drug designations")
        
        # Save to file
        save_to_json(orphans, f"{company}_orphan_drugs.json")
    
    return orphans

def test_regulatory_timeline(fetcher, company, regulatory_data):
    """Test generating regulatory timeline"""
    print_section(f"REGULATORY TIMELINE FOR {company}")
    
    timeline = fetcher._generate_regulatory_timeline(regulatory_data)
    
    print(f"Generated timeline with {len(timeline)} events")
    
    if timeline:
        print("\nRegulatory Timeline:")
        print(f"{'Date':<15} {'Event Type':<20} {'Description':<50}")
        print("-" * 85)
        
        # Sort by date if possible
        try:
            sorted_timeline = sorted(timeline, key=lambda x: x.get('date', ''))
        except Exception:
            sorted_timeline = timeline
        
        for event in sorted_timeline[:10]:  # Show first 10
            date = event.get('date', 'N/A')
            event_type = event.get('type', 'N/A')
            description = event.get('description', 'N/A')
            
            print(f"{date:<15} {event_type:<20} {description[:50]:<50}")
        
        if len(timeline) > 10:
            print(f"... and {len(timeline) - 10} more events")
        
        # Save to file
        save_to_json(timeline, f"{company}_timeline.json")
    
    return timeline

def test_regulatory_score(fetcher, company, regulatory_data):
    """Test calculating regulatory score"""
    print_section(f"REGULATORY SCORE FOR {company}")
    
    score_data = fetcher._calculate_regulatory_score(regulatory_data)
    
    print(f"Regulatory Score: {score_data.get('score', 'N/A')}/100")
    
    print("\nScore Factors:")
    for factor in score_data.get('explanations', []):
        print(f"- {factor}")
    
    print("\nPositive Factors:")
    for factor in score_data.get('positive_factors', []):
        print(f"+ {factor}")
    
    print("\nWarning Factors:")
    for factor in score_data.get('warning_factors', []):
        print(f"! {factor}")
    
    return score_data

def test_therapeutic_focus(fetcher, company):
    """Test getting therapeutic focus"""
    print_section(f"THERAPEUTIC FOCUS FOR {company}")
    
    focus_data = fetcher.get_company_therapeutic_focus(company)
    
    print(f"Primary Focus Areas: {', '.join(focus_data.get('primary_focus', ['None']))}")
    
    print("\nAll Therapeutic Areas:")
    for area, percentage in focus_data.get('all_therapeutic_areas', {}).items():
        print(f"- {area}: {percentage:.1f}%")
    
    # Save to file
    save_to_json(focus_data, f"{company}_therapeutic_focus.json")
    
    return focus_data

def test_regulatory_risks(fetcher, company):
    """Test analyzing regulatory risks"""
    print_section(f"REGULATORY RISKS FOR {company}")
    
    risk_data = fetcher.analyze_regulatory_risks(company)
    
    print(f"Risk Level: {risk_data.get('risk_level', 'N/A')}")
    print(f"Risk Score: {risk_data.get('risk_score', 'N/A')}")
    
    print("\nRisk Factors:")
    for factor in risk_data.get('risk_factors', []):
        severity = factor.get('severity', '').upper()
        desc = factor.get('description', '')
        print(f"[{severity}] {desc}")
    
    # Save to file
    save_to_json(risk_data, f"{company}_risk_assessment.json")
    
    return risk_data

def test_upcoming_catalysts(fetcher, company):
    """Test generating upcoming catalysts"""
    print_section(f"UPCOMING CATALYSTS FOR {company}")
    
    catalyst_data = fetcher.generate_upcoming_catalysts(company)
    
    catalysts = catalyst_data.get('catalysts', [])
    print(f"Found {len(catalysts)} upcoming catalysts")
    
    if catalysts:
        print("\nUpcoming Catalysts:")
        print(f"{'Date':<15} {'Type':<15} {'Impact':<10} {'Description':<50}")
        print("-" * 90)
        
        for catalyst in catalysts:
            date = catalyst.get('date', 'N/A')
            cat_type = catalyst.get('type', 'N/A')
            impact = catalyst.get('impact', 'N/A').upper()
            desc = catalyst.get('description', 'N/A')
            
            print(f"{date:<15} {cat_type:<15} {impact:<10} {desc[:50]:<50}")
    
    # Save to file
    save_to_json(catalyst_data, f"{company}_catalysts.json")
    
    return catalyst_data

def test_approval_success_metrics(fetcher, company):
    """Test getting approval success metrics"""
    print_section(f"APPROVAL SUCCESS METRICS FOR {company}")
    
    metrics = fetcher.get_approval_success_metrics(company)
    
    print(f"Annual Approval Rate: {metrics.get('annual_approval_rate', 'N/A'):.2f}")
    print(f"Industry Average: {metrics.get('industry_avg_approval_rate', 'N/A'):.2f}")
    print(f"Relative Performance: {metrics.get('relative_approval_performance', 'N/A'):.2f}x industry average")
    
    print(f"\nExpedited Pathway Percentage: {metrics.get('expedited_pathway_percentage', 'N/A'):.1f}%")
    print(f"Industry Average: {metrics.get('industry_avg_expedited', 'N/A'):.1f}%")
    
    print(f"\nApproval Trend: {metrics.get('approval_trend', 'N/A')}")
    
    # Save to file
    save_to_json(metrics, f"{company}_approval_metrics.json")
    
    return metrics

def run_comprehensive_test(companies):
    """Run all tests for each company"""
    fetcher = FDADataFetcher()
    
    for company in companies:
        print("\n\n")
        print("#" * 100)
        print(f" COMPREHENSIVE FDA DATA ANALYSIS FOR {company} ".center(100, "#"))
        print("#" * 100)
        
        start_time = datetime.now()
        logger.info(f"Starting comprehensive test for {company}")
        
        # Fetch regulatory info (this calls many of the individual methods)
        print_section(f"FETCHING REGULATORY INFO FOR {company}")
        regulatory_data = fetcher.fetch_regulatory_info(company)
        
        # Save full regulatory data
        save_to_json(regulatory_data, f"{company}_full_regulatory_data.json")
        
        # Print summary
        print("\nSUMMARY:")
        print(f"Drug Approvals: {regulatory_data.get('approval_count', 0)}")
        print(f"Warning Letters: {regulatory_data.get('warning_letter_count', 0)}")
        print(f"Clinical Holds: {regulatory_data.get('clinical_hold_count', 0)}")
        print(f"Product Recalls: {regulatory_data.get('recall_count', 0)}")
        print(f"Complete Response Letters: {regulatory_data.get('crl_count', 0)}")
        
        # Now test individual components in depth
        approvals = test_drug_approvals(fetcher, company)
        warnings = test_warning_letters(fetcher, company)
        recalls = test_recalls(fetcher, company)
        holds = test_clinical_holds(fetcher, company)
        crls = test_complete_response_letters(fetcher, company)
        dates = test_upcoming_fda_dates(fetcher, company)
        meetings = test_advisory_committee_meetings(fetcher, company)
        orphans = test_orphan_drug_designations(fetcher, company)
        
        # Test analytical methods
        timeline = test_regulatory_timeline(fetcher, company, regulatory_data)
        score = test_regulatory_score(fetcher, company, regulatory_data)
        focus = test_therapeutic_focus(fetcher, company)
        risks = test_regulatory_risks(fetcher, company)
        catalysts = test_upcoming_catalysts(fetcher, company)
        metrics = test_approval_success_metrics(fetcher, company)
        
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        print_section("TEST COMPLETE")
        print(f"Analysis for {company} completed in {duration:.2f} seconds")
        logger.info(f"Comprehensive test for {company} completed in {duration:.2f} seconds")

if __name__ == "__main__":
    # List of companies to test
    companies = [
        "Biogen",
        "Pfizer",
        "Novartis",
        "Merck",
        "AbbVie"
    ]
    
    # For a quicker test with just one company, uncomment this:
    # companies = ["Biogen"]
    
    try:
        run_comprehensive_test(companies)
    except Exception as e:
        logger.exception(f"Error in test script: {str(e)}")
        raise