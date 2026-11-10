"""
Report Generation Module

This module generates PDF and Excel reports for biotech company evaluation.
"""

import os
import logging
import pandas as pd
import numpy as np
from datetime import datetime
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from fpdf import FPDF
import xlsxwriter
from data_pipeline.utils import create_directory, format_currency, format_percentage
from output.attribution import DISCLAIMER, MODEL_VERSION, personal_use_only

logger = logging.getLogger(__name__)

class ReportGenerator:
    """
    Class to generate reports for biotech company evaluation.
    """
    
    def __init__(self, config):
        """
        Initialize the report generator.
        
        Args:
            config: Configuration dictionary for output settings
        """
        self.config = config
        
        # Set up output directories
        self.reports_dir = config.get('reports_dir', 'output/reports')
        create_directory(self.reports_dir)
    
    def generate_report(self, company_data, scores, charts=None):
        """
        Generate evaluation report for a company.
        
        Args:
            company_data: Complete company data dictionary
            scores: Scoring results dictionary
            charts: Dictionary of chart paths (optional)
            
        Returns:
            Path to generated report
        """
        logger.info("Generating company evaluation report")
        
        try:
            # Get company identifiers
            company_name = company_data.get('name', '')
            ticker = company_data.get('ticker', '')
            
            identifier = ticker if ticker else company_name.replace(' ', '_')
            timestamp = datetime.now().strftime('%Y%m%d')
            
            # Generate PDF report
            pdf_path = self._generate_pdf_report(company_data, scores, charts, identifier, timestamp)
            
            # Generate Excel report with detailed data
            excel_path = self._generate_excel_report(company_data, scores, identifier, timestamp)
            
            # Return paths to generated reports
            return {
                'pdf': pdf_path,
                'excel': excel_path
            }
            
        except Exception as e:
            logger.error(f"Error generating report: {str(e)}")
            return None
    
    def _generate_pdf_report(self, company_data, scores, charts, identifier, timestamp):
        """
        Generate PDF report with charts and analysis.
        
        Args:
            company_data: Company data dictionary
            scores: Scoring results dictionary
            charts: Dictionary of chart paths
            identifier: Company identifier for filename
            timestamp: Timestamp for filename
            
        Returns:
            Path to generated PDF
        """
        logger.info("Generating PDF report")
        
        # Get company identifiers
        company_name = company_data.get('name', '')
        ticker = company_data.get('ticker', '')
        
        # Create PDF file
        pdf_path = os.path.join(self.reports_dir, f"{identifier}_{timestamp}_report.pdf")
        
        # Custom PDF class with header/footer
        class BiotechPDF(FPDF):
            # The built-in PDF fonts only cover Latin-1. Trial titles and FDA
            # text regularly contain characters like '≥' or '•', which made
            # report generation crash. Swap the common ones, '?' for the rest.
            _REPLACEMENTS = {
                '•': '-', '–': '-', '—': '-', '‘': "'", '’': "'",
                '“': '"', '”': '"', '…': '...', '≥': '>=', '≤': '<=',
                ' ': ' ', '→': '->', '±': '+/-',
            }

            def normalize_text(self, text):
                text = str(text)
                for bad, good in self._REPLACEMENTS.items():
                    text = text.replace(bad, good)
                text = text.encode('latin-1', 'replace').decode('latin-1')
                return super().normalize_text(text)

            def header(self):
                # Logo or company name
                self.set_font('Arial', 'B', 12)
                title = f"Biotech Evaluation Report: {company_name}"
                if ticker:
                    title += f" ({ticker})"
                
                # Calculate width of title and position
                w = self.get_string_width(title) + 6
                self.set_x((210 - w) / 2)
                
                # Colors for title
                self.set_draw_color(0, 80, 180)
                self.set_fill_color(230, 230, 230)
                self.set_text_color(0, 0, 0)
                
                # Title
                self.cell(w, 9, title, 1, 1, 'C', 1)
                
                # Line break
                self.ln(10)
            
            def footer(self):
                # Position at 1.5 cm from bottom
                self.set_y(-15)
                self.set_font('Arial', 'I', 8)
                # Page number
                report_date = datetime.now().strftime('%Y-%m-%d')
                self.cell(0, 10, f'Generated on {report_date} - Page {self.page_no()}/{{nb}}', 0, 0, 'C')
        
        # Create PDF instance
        pdf = BiotechPDF()
        pdf.alias_nb_pages()
        pdf.add_page()
        
        # Add title
        pdf.set_font('Arial', 'B', 16)
        pdf.cell(0, 10, "Biotech Company Evaluation Report", 0, 1, 'C')
        
        # Add overall score
        overall_score = scores.get('overall_score', 0)
        rating = scores.get('rating', 'N/A')
        
        pdf.set_font('Arial', 'B', 14)
        
        # Set score text color based on rating
        signal = scores.get('rating_signal', rating)
        if signal in ['Strong Buy', 'Buy']:
            pdf.set_text_color(0, 128, 0)  # Green
        elif signal in ['Moderate Sell', 'Sell', 'Strong Sell']:
            pdf.set_text_color(220, 0, 0)  # Red
        else:
            pdf.set_text_color(255, 165, 0)  # Orange
            
        pdf.cell(0, 10, f"Overall Score: {overall_score:.1f}/100 - {rating}", 0, 1, 'C')
        pdf.set_text_color(0, 0, 0)  # Reset text color
        
        # Add SWOT analysis
        pdf.ln(5)
        pdf.set_font('Arial', 'B', 14)
        pdf.cell(0, 10, "SWOT Analysis", 0, 1, 'L')
        
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(95, 10, "Strengths", 0, 0, 'L')
        pdf.cell(95, 10, "Weaknesses", 0, 1, 'L')
        
        # Add strengths and weaknesses
        pdf.set_font('Arial', '', 10)
        
        # Get strengths and weaknesses
        strengths = scores.get('strengths', ["No significant strengths identified"])
        weaknesses = scores.get('weaknesses', ["No significant weaknesses identified"])
        
        # Calculate max items for equal rows
        max_items = max(len(strengths), len(weaknesses))
        
        y_start = pdf.get_y()
        x_middle = 105
        
        # Add strengths
        pdf.set_xy(10, y_start)
        for strength in strengths[:5]:  # Limit to 5
            pdf.multi_cell(95, 6, f"• {strength}", 0, 'L')
        
        # Add weaknesses
        pdf.set_xy(x_middle, y_start)
        for weakness in weaknesses[:5]:  # Limit to 5
            pdf.multi_cell(95, 6, f"• {weakness}", 0, 'L')
        
        # Move to position below both columns
        pdf.ln(5)
        
        # Add opportunities and threats
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(95, 10, "Opportunities", 0, 0, 'L')
        pdf.cell(95, 10, "Threats", 0, 1, 'L')
        
        # Get opportunities and threats
        opportunities = scores.get('opportunities', ["No significant opportunities identified"])
        threats = scores.get('threats', ["No significant threats identified"])
        
        y_start = pdf.get_y()
        
        # Add opportunities
        pdf.set_xy(10, y_start)
        for opportunity in opportunities[:5]:  # Limit to 5
            pdf.multi_cell(95, 6, f"• {opportunity}", 0, 'L')
        
        # Add threats
        pdf.set_xy(x_middle, y_start)
        for threat in threats[:5]:  # Limit to 5
            pdf.multi_cell(95, 6, f"• {threat}", 0, 'L')
        
        # Move to position below both columns
        max_y = max(pdf.get_y(), y_start + len(threats) * 6)
        pdf.set_y(max_y + 10)
        
        # Add category scores
        pdf.set_font('Arial', 'B', 14)
        pdf.cell(0, 10, "Category Scores", 0, 1, 'L')
        
        # Create table for category scores
        category_names = {
            'financial': 'Financial Health',
            'pipeline': 'Pipeline Strength',
            'regulatory': 'Regulatory Profile',
            'market': 'Market Position',
            'management': 'Management Team'
        }
        
        # Table header
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(80, 8, "Category", 1, 0, 'C', 0)
        pdf.cell(30, 8, "Score", 1, 0, 'C', 0)
        pdf.cell(80, 8, "Assessment", 1, 1, 'C', 0)
        
        # Table content
        pdf.set_font('Arial', '', 10)
        
        for category, label in category_names.items():
            if category in scores.get('category_scores', {}):
                score_info = scores['category_scores'][category]
                score = score_info.get('score', 0)
                explanation = score_info.get('explanation', '')
                
                # Set color based on score
                if score >= 70:
                    pdf.set_text_color(0, 128, 0)  # Green
                elif score <= 40:
                    pdf.set_text_color(220, 0, 0)  # Red
                else:
                    pdf.set_text_color(0, 0, 0)  # Black
                
                # Add row
                pdf.cell(80, 8, label, 1, 0, 'L', 0)
                pdf.cell(30, 8, f"{score:.1f}/100", 1, 0, 'C', 0)
                
                # Reset text color for explanation
                pdf.set_text_color(0, 0, 0)
                
                # Handle multi-line explanation
                if len(explanation) > 40:
                    pdf.cell(80, 8, explanation[:40] + "...", 1, 1, 'L', 0)
                else:
                    pdf.cell(80, 8, explanation, 1, 1, 'L', 0)
        
        # Add charts if available
        if charts:
            pdf.add_page()
            pdf.set_font('Arial', 'B', 14)
            pdf.cell(0, 10, "Visualization Charts", 0, 1, 'L')
            
            # Add dashboard chart if available
            if 'dashboard' in charts and os.path.exists(charts['dashboard']):
                pdf.image(charts['dashboard'], x=10, y=pdf.get_y(), w=190)
                pdf.ln(140)  # Approximate height of the chart
            
            # Add other charts if not already in dashboard
            chart_types = ['financial', 'pipeline', 'stock', 'npv']
            for chart_type in chart_types:
                if chart_type in charts and os.path.exists(charts[chart_type]):
                    # Check if we need to add a new page
                    if pdf.get_y() > 180:
                        pdf.add_page()
                    
                    # Add chart title
                    pdf.set_font('Arial', 'B', 12)
                    title_map = {
                        'financial': 'Financial Analysis',
                        'pipeline': 'Pipeline Analysis',
                        'stock': 'Stock Performance',
                        'npv': 'Risk-Adjusted NPV Analysis'
                    }
                    pdf.cell(0, 10, title_map.get(chart_type, chart_type.title()), 0, 1, 'L')
                    
                    # Add chart image
                    pdf.image(charts[chart_type], x=10, y=pdf.get_y(), w=190)
                    pdf.ln(100)  # Approximate height of the chart
        
        # Add qualitative assessment
        pdf.add_page()
        pdf.set_font('Arial', 'B', 14)
        pdf.cell(0, 10, "Qualitative Assessment", 0, 1, 'L')
        
        # Get qualitative assessment
        assessment = scores.get('qualitative_assessment', {})
        
        if assessment:
            # Add summary
            pdf.set_font('Arial', 'B', 12)
            pdf.cell(0, 10, "Executive Summary", 0, 1, 'L')
            
            pdf.set_font('Arial', '', 10)
            pdf.multi_cell(0, 6, assessment.get('summary', 'No summary available.'), 0, 'L')
            pdf.ln(5)
            
            # Add outlook sections
            sections = [
                ('financial_outlook', 'Financial Outlook'),
                ('pipeline_outlook', 'Pipeline Outlook'),
                ('regulatory_outlook', 'Regulatory Outlook'),
                ('market_outlook', 'Market Outlook')
            ]
            
            for key, title in sections:
                if key in assessment and assessment[key]:
                    pdf.set_font('Arial', 'B', 12)
                    pdf.cell(0, 10, title, 0, 1, 'L')
                    
                    pdf.set_font('Arial', '', 10)
                    pdf.multi_cell(0, 6, assessment[key], 0, 'L')
                    pdf.ln(5)
            
            # Add investment thesis
            if 'investment_thesis' in assessment and assessment['investment_thesis']:
                pdf.set_font('Arial', 'B', 12)
                pdf.cell(0, 10, "Investment Thesis", 0, 1, 'L')
                
                pdf.set_font('Arial', '', 10)
                pdf.multi_cell(0, 6, assessment['investment_thesis'], 0, 'L')
        else:
            pdf.set_font('Arial', '', 10)
            pdf.cell(0, 10, "No qualitative assessment available.", 0, 1, 'L')
        
        # Sources, attributions and disclaimer
        pdf.add_page()

        def para(h, text):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, h, text)
            pdf.set_x(pdf.l_margin)

        pdf.set_font('Arial', 'B', 14)
        pdf.cell(0, 10, "Data Sources and Attribution", 0, 1, 'L')
        provenance = company_data.get('provenance') or []
        for row in provenance:
            pdf.set_font('Arial', 'B', 10)
            para(6, f"{row['name']} - retrieved {row['retrieved']}")
            pdf.set_font('Arial', '', 9)
            para(5, row['terms'] + (f" ({row['url']})" if row.get('url') else ''))
            pdf.ln(2)
        if personal_use_only(provenance):
            pdf.set_font('Arial', 'B', 10)
            pdf.set_text_color(200, 0, 0)
            para(6, "This report uses market data licensed for personal use only. "
                                 "Do not sell or redistribute it.")
            pdf.set_text_color(0, 0, 0)
        pdf.set_font('Arial', '', 9)
        para(5, f"Model version {MODEL_VERSION}.")
        pdf.ln(4)

        pdf.set_font('Arial', 'B', 14)
        pdf.cell(0, 10, "Disclaimer", 0, 1, 'L')
        pdf.set_font('Arial', '', 10)
        para(6, DISCLAIMER)

        # Save PDF
        pdf.output(pdf_path)
        
        return pdf_path
    
    def _generate_excel_report(self, company_data, scores, identifier, timestamp):
        """
        Generate Excel report with detailed data.
        
        Args:
            company_data: Company data dictionary
            scores: Scoring results dictionary
            identifier: Company identifier for filename
            timestamp: Timestamp for filename
            
        Returns:
            Path to generated Excel file
        """
        logger.info("Generating Excel report")
        
        # Create Excel file
        excel_path = os.path.join(self.reports_dir, f"{identifier}_{timestamp}_data.xlsx")
        
        # Create workbook and add worksheets
        workbook = xlsxwriter.Workbook(excel_path)
        
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        percent_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '0.00%'
        })
        
        date_format = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'border': 1,
            'num_format': 'yyyy-mm-dd'
        })
        
        # Create summary sheet
        summary_sheet = workbook.add_worksheet('Summary')
        
        # Add company information
        company_name = company_data.get('name', '')
        ticker = company_data.get('ticker', '')
        
        summary_sheet.merge_range('A1:F1', 'Biotech Company Evaluation Report', header_format)
        summary_sheet.write('A2', 'Company Name:', subheader_format)
        summary_sheet.merge_range('B2:F2', company_name, cell_format)
        summary_sheet.write('A3', 'Ticker:', subheader_format)
        summary_sheet.merge_range('B3:F3', ticker, cell_format)
        
        # Add overall score
        overall_score = scores.get('overall_score', 0)
        rating = scores.get('rating', 'N/A')
        
        summary_sheet.write('A5', 'Overall Score:', subheader_format)
        summary_sheet.write('B5', overall_score / 100, percent_format)  # Convert to percentage
        summary_sheet.write('C5', 'Rating:', subheader_format)
        summary_sheet.merge_range('D5:F5', rating, cell_format)
        
        # Add category scores
        summary_sheet.merge_range('A7:F7', 'Category Scores', header_format)
        
        row = 7
        summary_sheet.write(row, 0, 'Category', subheader_format)
        summary_sheet.write(row, 1, 'Score', subheader_format)
        summary_sheet.merge_range(row, 2, row, 5, 'Assessment', subheader_format)
        
        categories = {
            'financial': 'Financial Health',
            'pipeline': 'Pipeline Strength',
            'regulatory': 'Regulatory Profile',
            'market': 'Market Position',
            'management': 'Management Team'
        }
        
        for category, label in categories.items():
            row += 1
            if category in scores.get('category_scores', {}):
                score_info = scores['category_scores'][category]
                score = score_info.get('score', 0)
                explanation = score_info.get('explanation', '')
                
                summary_sheet.write(row, 0, label, cell_format)
                summary_sheet.write(row, 1, score / 100, percent_format)  # Convert to percentage
                summary_sheet.merge_range(row, 2, row, 5, explanation, cell_format)
        
        # Add SWOT analysis
        row += 2
        summary_sheet.merge_range(row, 0, row, 5, 'SWOT Analysis', header_format)
        
        # Strengths and Weaknesses
        row += 1
        summary_sheet.merge_range(row, 0, row, 2, 'Strengths', subheader_format)
        summary_sheet.merge_range(row, 3, row, 5, 'Weaknesses', subheader_format)
        
        strengths = scores.get('strengths', [])
        weaknesses = scores.get('weaknesses', [])
        max_items = max(len(strengths), len(weaknesses))
        
        for i in range(max_items):
            row += 1
            if i < len(strengths):
                summary_sheet.merge_range(row, 0, row, 2, strengths[i], cell_format)
            else:
                summary_sheet.merge_range(row, 0, row, 2, '', cell_format)
                
            if i < len(weaknesses):
                summary_sheet.merge_range(row, 3, row, 5, weaknesses[i], cell_format)
            else:
                summary_sheet.merge_range(row, 3, row, 5, '', cell_format)
        
        # Opportunities and Threats
        row += 2
        summary_sheet.merge_range(row, 0, row, 2, 'Opportunities', subheader_format)
        summary_sheet.merge_range(row, 3, row, 5, 'Threats', subheader_format)
        
        opportunities = scores.get('opportunities', [])
        threats = scores.get('threats', [])
        max_items = max(len(opportunities), len(threats))
        
        for i in range(max_items):
            row += 1
            if i < len(opportunities):
                summary_sheet.merge_range(row, 0, row, 2, opportunities[i], cell_format)
            else:
                summary_sheet.merge_range(row, 0, row, 2, '', cell_format)
                
            if i < len(threats):
                summary_sheet.merge_range(row, 3, row, 5, threats[i], cell_format)
            else:
                summary_sheet.merge_range(row, 3, row, 5, '', cell_format)
        
        # Set column widths
        summary_sheet.set_column('A:A', 20)
        summary_sheet.set_column('B:B', 15)
        summary_sheet.set_column('C:C', 15)
        summary_sheet.set_column('D:F', 20)
        
        # Create financial sheet if data available
        if 'financial' in company_data and company_data['financial']:
            financial_sheet = workbook.add_worksheet('Financial Data')
            self._add_financial_sheet(financial_sheet, company_data['financial'], workbook)
        
        # Create pipeline sheet if data available
        if 'pipeline' in company_data and company_data['pipeline']:
            pipeline_sheet = workbook.add_worksheet('Pipeline Data')
            self._add_pipeline_sheet(pipeline_sheet, company_data['pipeline'], workbook)
        
        # Create regulatory sheet if data available
        if 'regulatory' in company_data and company_data['regulatory']:
            regulatory_sheet = workbook.add_worksheet('Regulatory Data')
            self._add_regulatory_sheet(regulatory_sheet, company_data['regulatory'], workbook)
        
        # Create market sheet if data available
        if 'market' in company_data and company_data['market']:
            market_sheet = workbook.add_worksheet('Market Data')
            self._add_market_sheet(market_sheet, company_data['market'], workbook)
        
        # Create NPV sheet if data available
        if 'pipeline_npv' in company_data and company_data['pipeline_npv']:
            npv_sheet = workbook.add_worksheet('NPV Analysis')
            self._add_npv_sheet(npv_sheet, company_data['pipeline_npv'], workbook)
        
        # Sources & disclaimer sheet (attribution terms travel with the data)
        src_sheet = workbook.add_worksheet('Sources & Disclaimer')
        bold = workbook.add_format({'bold': True})
        wrap = workbook.add_format({'text_wrap': True, 'valign': 'top'})
        src_sheet.write_row(0, 0, ['Source', 'Retrieved', 'Terms / attribution', 'URL'], bold)
        provenance = company_data.get('provenance') or []
        for i, row in enumerate(provenance, start=1):
            src_sheet.write_row(i, 0, [row['name'], row['retrieved'], row['terms'], row.get('url', '')], wrap)
        r = len(provenance) + 2
        if personal_use_only(provenance):
            src_sheet.write(r, 0, 'Market data in this file is licensed for personal use only. Do not redistribute.', bold)
            r += 1
        src_sheet.write(r, 0, f'Model version {MODEL_VERSION}', bold)
        src_sheet.merge_range(r + 1, 0, r + 6, 3, DISCLAIMER, wrap)
        src_sheet.set_column('A:A', 45)
        src_sheet.set_column('B:B', 12)
        src_sheet.set_column('C:C', 70)
        src_sheet.set_column('D:D', 30)

        # Close the workbook
        workbook.close()
        
        return excel_path
    
    def _add_financial_sheet(self, sheet, financial_data, workbook):
        """Add financial data to Excel worksheet."""
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        date_format = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'border': 1,
            'num_format': 'yyyy-mm-dd'
        })
        
        # Add title
        sheet.merge_range('A1:G1', 'Financial Data', header_format)
        
        # Add key financial metrics
        row = 2
        sheet.write(row, 0, 'Metric', subheader_format)
        sheet.write(row, 1, 'Value', subheader_format)
        sheet.write(row, 2, 'Description', subheader_format)
        
        # Define metrics to display
        metrics = [
            ('cash_and_equivalents', 'Cash & Equivalents', 'Cash and short-term investments'),
            ('total_assets', 'Total Assets', 'Total assets from balance sheet'),
            ('total_liabilities', 'Total Liabilities', 'Total liabilities from balance sheet'),
            ('r_and_d_expenses', 'R&D Expenses', 'Research and development expenses'),
            ('operating_expenses', 'Operating Expenses', 'Total operating expenses'),
            ('cash_burn_rate_monthly', 'Monthly Cash Burn', 'Average monthly cash outflow'),
            ('cash_runway_months', 'Cash Runway (Months)', 'Months of operations remaining with current cash'),
            ('debt_to_asset_ratio', 'Debt to Asset Ratio', 'Total liabilities divided by total assets'),
            ('r_and_d_intensity', 'R&D Intensity', 'R&D as percentage of operating expenses'),
            ('financial_health_score', 'Financial Health Score', 'Overall financial health assessment')
        ]
        
        for metric, label, description in metrics:
            row += 1
            value = financial_data.get(metric)
            
            sheet.write(row, 0, label, cell_format)
            
            if value is not None:
                if metric in ['debt_to_asset_ratio', 'r_and_d_intensity']:
                    # Format as percentage
                    sheet.write(row, 1, value, workbook.add_format({
                        'align': 'right',
                        'valign': 'vcenter',
                        'border': 1,
                        'num_format': '0.00%'
                    }))
                elif metric == 'financial_health_score':
                    # Format as score out of 100
                    sheet.write(row, 1, f"{value:.1f}/100", cell_format)
                else:
                    # Format as number
                    sheet.write(row, 1, value, number_format)
            else:
                sheet.write(row, 1, 'N/A', cell_format)
                
            sheet.write(row, 2, description, cell_format)
        
        # Add filing history if available
        filings = financial_data.get('filings', [])
        
        if filings:
            row += 2
            sheet.merge_range(row, 0, row, 6, 'SEC Filing History', header_format)
            
            row += 1
            sheet.write(row, 0, 'Filing Type', subheader_format)
            sheet.write(row, 1, 'Filing Date', subheader_format)
            sheet.write(row, 2, 'Cash & Equivalents', subheader_format)
            sheet.write(row, 3, 'R&D Expenses', subheader_format)
            sheet.write(row, 4, 'Operating Expenses', subheader_format)
            sheet.write(row, 5, 'Cash Burn Rate', subheader_format)
            sheet.write(row, 6, 'Cash Runway (Months)', subheader_format)
            
            for filing in filings:
                row += 1
                sheet.write(row, 0, filing.get('filing_type', ''), cell_format)
                
                filing_date = filing.get('filing_date')
                if filing_date:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(filing_date, str):
                            filing_date = datetime.strptime(filing_date, '%Y-%m-%d')
                        sheet.write(row, 1, filing_date, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 1, filing_date, cell_format)
                else:
                    sheet.write(row, 1, 'N/A', cell_format)
                
                sheet.write(row, 2, filing.get('cash_and_equivalents'), number_format)
                sheet.write(row, 3, filing.get('r_and_d_expenses'), number_format)
                sheet.write(row, 4, filing.get('operating_expenses'), number_format)
                sheet.write(row, 5, filing.get('cash_burn_rate'), number_format)
                sheet.write(row, 6, filing.get('cash_runway_months'), number_format)
        
        # Set column widths
        sheet.set_column('A:A', 25)
        sheet.set_column('B:B', 15)
        sheet.set_column('C:G', 20)
    
    def _add_pipeline_sheet(self, sheet, pipeline_data, workbook):
        """Add pipeline data to Excel worksheet."""
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        date_format = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'border': 1,
            'num_format': 'yyyy-mm-dd'
        })
        
        # Add title
        sheet.merge_range('A1:G1', 'Pipeline Data', header_format)
        
        # Add pipeline summary
        row = 2
        sheet.write(row, 0, 'Metric', subheader_format)
        sheet.write(row, 1, 'Value', subheader_format)
        sheet.write(row, 2, 'Description', subheader_format)
        
        # Summary metrics
        metrics = [
            ('total_trials', 'Total Trials', 'Total number of clinical trials'),
            ('pipeline_maturity_score', 'Pipeline Maturity Score', 'Score based on pipeline phase distribution'),
            ('pipeline_diversity_score', 'Pipeline Diversity Score', 'Score based on pipeline diversity')
        ]
        
        for metric, label, description in metrics:
            row += 1
            value = pipeline_data.get(metric)
            
            sheet.write(row, 0, label, cell_format)
            
            if value is not None:
                if 'score' in metric:
                    # Format as score out of 100
                    sheet.write(row, 1, f"{value:.1f}/100", cell_format)
                else:
                    # Format as number
                    sheet.write(row, 1, value, number_format)
            else:
                sheet.write(row, 1, 'N/A', cell_format)
                
            sheet.write(row, 2, description, cell_format)
        
        # Add phase distribution
        row += 2
        sheet.merge_range(row, 0, row, 2, 'Phase Distribution', header_format)
        
        row += 1
        sheet.write(row, 0, 'Phase', subheader_format)
        sheet.write(row, 1, 'Count', subheader_format)
        sheet.write(row, 2, 'Percentage', subheader_format)
        
        phase_distribution = pipeline_data.get('phase_distribution', {})
        total_trials = sum(phase_distribution.values())
        
        # Define phase order
        phase_order = [
            'Phase 1', 'Phase 1/2', 'Phase 2', 'Phase 2/3', 
            'Phase 3', 'Phase 4', 'NDA/BLA', 'Approved', 'Unknown'
        ]
        
        # Add phases in order
        for phase in phase_order:
            if phase in phase_distribution:
                row += 1
                count = phase_distribution[phase]
                percentage = count / total_trials if total_trials > 0 else 0
                
                sheet.write(row, 0, phase, cell_format)
                sheet.write(row, 1, count, number_format)
                sheet.write(row, 2, percentage, workbook.add_format({
                    'align': 'right',
                    'valign': 'vcenter',
                    'border': 1,
                    'num_format': '0.00%'
                }))
        
        # Add drug candidates
        row += 2
        sheet.merge_range(row, 0, row, 6, 'Drug Candidates', header_format)
        
        row += 1
        sheet.write(row, 0, 'Name', subheader_format)
        sheet.write(row, 1, 'Highest Phase', subheader_format)
        sheet.write(row, 2, 'Conditions', subheader_format)
        sheet.write(row, 3, 'Status', subheader_format)
        sheet.write(row, 4, 'Trials', subheader_format)
        
        drug_candidates = pipeline_data.get('drug_candidates', [])
        
        for drug in drug_candidates:
            row += 1
            sheet.write(row, 0, drug.get('name', 'Unknown'), cell_format)
            sheet.write(row, 1, drug.get('highest_phase_str', 'Unknown'), cell_format)
            sheet.write(row, 2, ', '.join(drug.get('conditions', [])), cell_format)
            sheet.write(row, 3, drug.get('status', 'Unknown'), cell_format)
            sheet.write(row, 4, len(drug.get('trials', [])), number_format)
        
        # Add trials
        row += 2
        sheet.merge_range(row, 0, row, 7, 'Clinical Trials', header_format)
        
        row += 1
        sheet.write(row, 0, 'Title', subheader_format)
        sheet.write(row, 1, 'Phase', subheader_format)
        sheet.write(row, 2, 'Status', subheader_format)
        sheet.write(row, 3, 'Start Date', subheader_format)
        sheet.write(row, 4, 'Completion Date', subheader_format)
        sheet.write(row, 5, 'Conditions', subheader_format)
        sheet.write(row, 6, 'Interventions', subheader_format)
        sheet.write(row, 7, 'Progress', subheader_format)
        
        trials = pipeline_data.get('trials', [])
        
        for trial in trials:
            row += 1
            sheet.write(row, 0, trial.get('title', 'Unknown'), cell_format)
            sheet.write(row, 1, trial.get('phase', 'Unknown'), cell_format)
            sheet.write(row, 2, trial.get('status', 'Unknown'), cell_format)
            
            # Handle dates
            start_date = trial.get('start_date')
            if start_date:
                try:
                    # Convert string to datetime if needed
                    if isinstance(start_date, str):
                        start_date = datetime.strptime(start_date, '%Y-%m-%d')
                    sheet.write(row, 3, start_date, date_format)
                except (ValueError, TypeError):
                    sheet.write(row, 3, start_date, cell_format)
            else:
                sheet.write(row, 3, 'N/A', cell_format)
                
            completion_date = trial.get('completion_date')
            if completion_date:
                try:
                    # Convert string to datetime if needed
                    if isinstance(completion_date, str):
                        completion_date = datetime.strptime(completion_date, '%Y-%m-%d')
                    sheet.write(row, 4, completion_date, date_format)
                except (ValueError, TypeError):
                    sheet.write(row, 4, completion_date, cell_format)
            else:
                sheet.write(row, 4, 'N/A', cell_format)
            
            sheet.write(row, 5, ', '.join(trial.get('conditions', [])), cell_format)
            sheet.write(row, 6, ', '.join(trial.get('intervention_names', [])), cell_format)
            
            progress = trial.get('progress')
            if progress is not None:
                sheet.write(row, 7, f"{progress:.0f}%", cell_format)
            else:
                sheet.write(row, 7, 'N/A', cell_format)
        
        # Set column widths
        sheet.set_column('A:A', 35)
        sheet.set_column('B:B', 12)
        sheet.set_column('C:C', 15)
        sheet.set_column('D:E', 15)
        sheet.set_column('F:F', 25)
        sheet.set_column('G:G', 25)
        sheet.set_column('H:H', 10)
    
    def _add_regulatory_sheet(self, sheet, regulatory_data, workbook):
        """Add regulatory data to Excel worksheet."""
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        date_format = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'border': 1,
            'num_format': 'yyyy-mm-dd'
        })
        
        # Add title
        sheet.merge_range('A1:F1', 'Regulatory Data', header_format)
        
        # Add regulatory summary
        row = 2
        sheet.write(row, 0, 'Metric', subheader_format)
        sheet.write(row, 1, 'Value', subheader_format)
        sheet.write(row, 2, 'Description', subheader_format)
        
        # Summary metrics
        metrics = [
            ('approval_count', 'Drug Approvals', 'Total number of approved drugs'),
            ('warning_letter_count', 'Warning Letters', 'FDA warning letters received'),
            ('clinical_hold_count', 'Clinical Holds', 'FDA clinical holds on trials'),
            ('recall_count', 'Recalls', 'Product recalls'),
            ('crl_count', 'Complete Response Letters', 'FDA Complete Response Letters received'),
            ('regulatory_score', 'Regulatory Score', 'Overall regulatory profile assessment')
        ]
        
        for metric, label, description in metrics:
            row += 1
            
            if metric == 'regulatory_score':
                # Get score from regulatory_score object if available
                reg_score = regulatory_data.get('regulatory_score', {})
                value = reg_score.get('score') if isinstance(reg_score, dict) else reg_score
            else:
                value = regulatory_data.get(metric)
            
            sheet.write(row, 0, label, cell_format)
            
            if value is not None:
                if metric == 'regulatory_score':
                    # Format as score out of 100
                    sheet.write(row, 1, f"{value:.1f}/100", cell_format)
                else:
                    # Format as number
                    sheet.write(row, 1, value, number_format)
            else:
                sheet.write(row, 1, 'N/A', cell_format)
                
            sheet.write(row, 2, description, cell_format)
        
        # Add drug approvals
        approvals = regulatory_data.get('drug_approvals', [])
        
        if approvals:
            row += 2
            sheet.merge_range(row, 0, row, 5, 'Drug Approvals', header_format)
            
            row += 1
            sheet.write(row, 0, 'Application Number', subheader_format)
            sheet.write(row, 1, 'Brand Name', subheader_format)
            sheet.write(row, 2, 'Generic Name', subheader_format)
            sheet.write(row, 3, 'Approval Date', subheader_format)
            sheet.write(row, 4, 'Dosage Form', subheader_format)
            sheet.write(row, 5, 'Route', subheader_format)
            
            for approval in approvals:
                row += 1
                sheet.write(row, 0, approval.get('application_number', ''), cell_format)
                sheet.write(row, 1, approval.get('brand_name', ''), cell_format)
                sheet.write(row, 2, approval.get('generic_name', ''), cell_format)
                
                # Handle approval date
                approval_date = approval.get('approval_date')
                if approval_date:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(approval_date, str):
                            approval_date = datetime.strptime(approval_date, '%Y-%m-%d')
                        sheet.write(row, 3, approval_date, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 3, approval_date, cell_format)
                else:
                    sheet.write(row, 3, 'N/A', cell_format)
                
                sheet.write(row, 4, approval.get('dosage_form', ''), cell_format)
                sheet.write(row, 5, approval.get('route', ''), cell_format)
        
        # Add warning letters
        warnings = regulatory_data.get('warning_letters', [])
        
        if warnings:
            row += 2
            sheet.merge_range(row, 0, row, 3, 'Warning Letters', header_format)
            
            row += 1
            sheet.write(row, 0, 'Title', subheader_format)
            sheet.write(row, 1, 'Date', subheader_format)
            sheet.write(row, 2, 'URL', subheader_format)
            sheet.write(row, 3, 'Summary', subheader_format)
            
            for warning in warnings:
                row += 1
                sheet.write(row, 0, warning.get('title', ''), cell_format)
                
                # Handle date
                warning_date = warning.get('date')
                if warning_date:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(warning_date, str):
                            warning_date = datetime.strptime(warning_date, '%Y-%m-%d')
                        sheet.write(row, 1, warning_date, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 1, warning_date, cell_format)
                else:
                    sheet.write(row, 1, 'N/A', cell_format)
                
                sheet.write(row, 2, warning.get('url', ''), cell_format)
                sheet.write(row, 3, warning.get('summary', ''), cell_format)
        
        # Add upcoming FDA dates
        upcoming_dates = regulatory_data.get('upcoming_fda_dates', [])
        
        if upcoming_dates:
            row += 2
            sheet.merge_range(row, 0, row, 3, 'Upcoming FDA Dates', header_format)
            
            row += 1
            sheet.write(row, 0, 'Date', subheader_format)
            sheet.write(row, 1, 'Drug Name', subheader_format)
            sheet.write(row, 2, 'Event Type', subheader_format)
            sheet.write(row, 3, 'Indication', subheader_format)
            
            for date_item in upcoming_dates:
                row += 1
                
                # Handle date
                fda_date = date_item.get('date')
                if fda_date:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(fda_date, str):
                            fda_date = datetime.strptime(fda_date, '%Y-%m-%d')
                        sheet.write(row, 0, fda_date, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 0, fda_date, cell_format)
                else:
                    sheet.write(row, 0, 'N/A', cell_format)
                
                sheet.write(row, 1, date_item.get('drug_name', ''), cell_format)
                sheet.write(row, 2, date_item.get('event_type', ''), cell_format)
                sheet.write(row, 3, date_item.get('indication', ''), cell_format)
        
        # Set column widths
        sheet.set_column('A:A', 20)
        sheet.set_column('B:B', 20)
        sheet.set_column('C:C', 20)
        sheet.set_column('D:D', 15)
        sheet.set_column('E:F', 15)
    
    def _add_market_sheet(self, sheet, market_data, workbook):
        """Add market data to Excel worksheet."""
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        currency_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '$#,##0.00'
        })
        
        percent_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '0.00%'
        })
        
        date_format = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'border': 1,
            'num_format': 'yyyy-mm-dd'
        })
        
        # Add title
        sheet.merge_range('A1:F1', 'Market Data', header_format)
        
        # Add market summary
        row = 2
        sheet.write(row, 0, 'Metric', subheader_format)
        sheet.write(row, 1, 'Value', subheader_format)
        sheet.write(row, 2, 'Description', subheader_format)
        
        # Summary metrics
        metrics = [
            ('current_price', 'Current Price', 'Current stock price', currency_format),
            ('market_cap', 'Market Cap', 'Market capitalization', currency_format),
            ('pe_ratio', 'P/E Ratio', 'Price to earnings ratio', number_format),
            ('eps', 'EPS', 'Earnings per share', currency_format),
            ('beta', 'Beta', 'Stock beta (volatility vs. market)', number_format),
            ('volatility_30d', 'Volatility (30-day)', '30-day volatility', percent_format),
            ('market_performance_score', 'Market Performance Score', 'Overall market performance assessment', None)
        ]
        
        financial_metrics = market_data.get('financial_metrics', {})
        market_metrics = market_data.get('market_metrics', {})
        
        for metric, label, description, format_obj in metrics:
            row += 1
            
            # Get value from appropriate location
            if metric in financial_metrics:
                value = financial_metrics.get(metric)
            elif metric in market_metrics:
                value = market_metrics.get(metric)
            else:
                value = market_data.get(metric)
            
            sheet.write(row, 0, label, cell_format)
            
            if value is not None:
                if metric == 'market_performance_score':
                    # Format as score out of 100
                    sheet.write(row, 1, f"{value:.1f}/100", cell_format)
                elif format_obj:
                    # Use specified format
                    sheet.write(row, 1, value, format_obj)
                else:
                    # Default format
                    sheet.write(row, 1, value, number_format)
            else:
                sheet.write(row, 1, 'N/A', cell_format)
                
            sheet.write(row, 2, description, cell_format)
        
        # Add price changes
        price_changes = market_data.get('price_changes', {})
        
        if price_changes:
            row += 2
            sheet.merge_range(row, 0, row, 2, 'Price Changes', header_format)
            
            row += 1
            sheet.write(row, 0, 'Period', subheader_format)
            sheet.write(row, 1, 'Change (%)', subheader_format)
            sheet.write(row, 2, 'Description', subheader_format)
            
            periods = {'1d': '1 Day', '1w': '1 Week', '1m': '1 Month', '3m': '3 Months', '1y': '1 Year'}
            
            for period_key, period_label in periods.items():
                if period_key in price_changes:
                    row += 1
                    change = price_changes[period_key]
                    
                    sheet.write(row, 0, period_label, cell_format)
                    sheet.write(row, 1, change / 100 if change is not None else 'N/A', percent_format)
                    sheet.write(row, 2, f"Price change over {period_label.lower()}", cell_format)
        
        # Add quarterly data
        quarterly_data = market_data.get('quarterly_data', [])
        
        if quarterly_data:
            row += 2
            sheet.merge_range(row, 0, row, 6, 'Quarterly Financial Data', header_format)
            
            row += 1
            sheet.write(row, 0, 'Fiscal Date', subheader_format)
            sheet.write(row, 1, 'Revenue', subheader_format)
            sheet.write(row, 2, 'Gross Profit', subheader_format)
            sheet.write(row, 3, 'Net Income', subheader_format)
            sheet.write(row, 4, 'R&D', subheader_format)
            sheet.write(row, 5, 'Cash & Equivalents', subheader_format)
            sheet.write(row, 6, 'Operating Cash Flow', subheader_format)
            
            for quarter in quarterly_data:
                row += 1
                
                # Handle fiscal date
                fiscal_date = quarter.get('fiscal_date')
                if fiscal_date:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(fiscal_date, str):
                            fiscal_date = datetime.strptime(fiscal_date, '%Y-%m-%d')
                        sheet.write(row, 0, fiscal_date, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 0, fiscal_date, cell_format)
                else:
                    sheet.write(row, 0, 'N/A', cell_format)
                
                sheet.write(row, 1, quarter.get('revenue'), currency_format)
                sheet.write(row, 2, quarter.get('gross_profit'), currency_format)
                sheet.write(row, 3, quarter.get('net_income'), currency_format)
                sheet.write(row, 4, quarter.get('r_and_d'), currency_format)
                sheet.write(row, 5, quarter.get('cash_and_equivalents'), currency_format)
                sheet.write(row, 6, quarter.get('operating_cash_flow'), currency_format)
        
        # Add price history
        price_history = market_data.get('price_history', [])
        
        if price_history:
            row += 2
            sheet.merge_range(row, 0, row, 5, 'Stock Price History', header_format)
            
            row += 1
            sheet.write(row, 0, 'Date', subheader_format)
            sheet.write(row, 1, 'Open', subheader_format)
            sheet.write(row, 2, 'High', subheader_format)
            sheet.write(row, 3, 'Low', subheader_format)
            sheet.write(row, 4, 'Close', subheader_format)
            sheet.write(row, 5, 'Volume', subheader_format)
            
            # Sort by date (most recent first)
            sorted_history = sorted(price_history, key=lambda x: x.get('date', ''), reverse=True)
            
            # Limit to 100 most recent data points to avoid excessive rows
            for price_point in sorted_history[:100]:
                row += 1
                
                # Handle date
                date_val = price_point.get('date')
                if date_val:
                    try:
                        # Convert string to datetime if needed
                        if isinstance(date_val, str):
                            date_val = datetime.strptime(date_val, '%Y-%m-%d')
                        sheet.write(row, 0, date_val, date_format)
                    except (ValueError, TypeError):
                        sheet.write(row, 0, date_val, cell_format)
                else:
                    sheet.write(row, 0, 'N/A', cell_format)
                
                sheet.write(row, 1, price_point.get('open'), currency_format)
                sheet.write(row, 2, price_point.get('high'), currency_format)
                sheet.write(row, 3, price_point.get('low'), currency_format)
                sheet.write(row, 4, price_point.get('close'), currency_format)
                sheet.write(row, 5, price_point.get('volume'), number_format)
        
        # Set column widths
        sheet.set_column('A:A', 15)
        sheet.set_column('B:F', 15)
    
    def _add_npv_sheet(self, sheet, npv_data, workbook):
        """Add NPV analysis to Excel worksheet."""
        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'fg_color': '#D9D9D9',
            'border': 1
        })
        
        subheader_format = workbook.add_format({
            'bold': True,
            'align': 'left',
            'valign': 'vcenter',
            'fg_color': '#E6E6E6',
            'border': 1
        })
        
        cell_format = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'border': 1
        })
        
        number_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '#,##0.00'
        })
        
        currency_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '$#,##0.00'
        })
        
        currency_millions_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '$#,##0.00 "M"'
        })
        
        percent_format = workbook.add_format({
            'align': 'right',
            'valign': 'vcenter',
            'border': 1,
            'num_format': '0.00%'
        })
        
        # Add title
        sheet.merge_range('A1:G1', 'Risk-Adjusted NPV Analysis', header_format)
        
        # Add overall NPV
        total_rnpv = npv_data.get('total_rnpv', 0) / 1e6  # Convert to millions
        
        row = 2
        sheet.write(row, 0, 'Total Risk-Adjusted NPV:', subheader_format)
        sheet.write(row, 1, total_rnpv, currency_millions_format)
        
        # Add calculation parameters
        row += 2
        sheet.merge_range(row, 0, row, 6, 'Calculation Parameters', header_format)
        
        params = npv_data.get('calculation_parameters', {})
        
        row += 1
        sheet.write(row, 0, 'Parameter', subheader_format)
        sheet.write(row, 1, 'Value', subheader_format)
        sheet.write(row, 2, 'Description', subheader_format)
        
        # Add discount rate
        row += 1
        discount_rate = params.get('discount_rate', 0.12)
        sheet.write(row, 0, 'Discount Rate', cell_format)
        sheet.write(row, 1, discount_rate, percent_format)
        sheet.write(row, 2, 'Annual discount rate for NPV calculations', cell_format)
        
        # Add success probabilities
        success_probs = params.get('success_probability', {})
        
        for phase, prob in success_probs.items():
            row += 1
            sheet.write(row, 0, f"Success Probability - {phase.title()}", cell_format)
            sheet.write(row, 1, prob, percent_format)
            sheet.write(row, 2, f"Probability of success from {phase} to approval", cell_format)
        
        # Add drug candidate NPVs
        drug_npvs = npv_data.get('drug_npvs', [])
        
        if drug_npvs:
            row += 2
            sheet.merge_range(row, 0, row, 7, 'Drug Candidate NPVs', header_format)
            
            row += 1
            sheet.write(row, 0, 'Drug Name', subheader_format)
            sheet.write(row, 1, 'Highest Phase', subheader_format)
            sheet.write(row, 2, 'Success Probability', subheader_format)
            sheet.write(row, 3, 'Years to Market', subheader_format)
            sheet.write(row, 4, 'Peak Sales', subheader_format)
            sheet.write(row, 5, 'NPV', subheader_format)
            sheet.write(row, 6, 'Risk-Adjusted NPV', subheader_format)
            sheet.write(row, 7, 'Indications', subheader_format)
            
            for drug in drug_npvs:
                row += 1
                sheet.write(row, 0, drug.get('name', 'Unknown'), cell_format)
                sheet.write(row, 1, drug.get('highest_phase', 'Unknown'), cell_format)
                sheet.write(row, 2, drug.get('success_probability', 0), percent_format)
                sheet.write(row, 3, drug.get('years_to_market', 0), number_format)
                
                # Get peak sales from market potential if available
                market_potential = drug.get('market_potential', {})
                peak_sales = market_potential.get('peak_annual_sales', 0) / 1e6  # Convert to millions
                sheet.write(row, 4, peak_sales, currency_millions_format)
                
                # NPV and rNPV
                npv = drug.get('npv', 0) / 1e6  # Convert to millions
                rnpv = drug.get('rnpv', 0) / 1e6  # Convert to millions
                
                sheet.write(row, 5, npv, currency_millions_format)
                sheet.write(row, 6, rnpv, currency_millions_format)
                
                # Indications
                indications = ', '.join(drug.get('indications', []))
                sheet.write(row, 7, indications, cell_format)
        
        # Add NPV breakdown
        npv_breakdown = npv_data.get('npv_breakdown', {})
        
        if npv_breakdown:
            # By phase
            by_phase = npv_breakdown.get('by_phase', {})
            
            if by_phase:
                row += 2
                sheet.merge_range(row, 0, row, 2, 'NPV Breakdown by Phase', header_format)
                
                row += 1
                sheet.write(row, 0, 'Phase', subheader_format)
                sheet.write(row, 1, 'Risk-Adjusted NPV', subheader_format)
                sheet.write(row, 2, 'Percentage', subheader_format)
                
                for phase, value in by_phase.items():
                    row += 1
                    value_in_millions = value / 1e6  # Convert to millions
                    percentage = value / npv_data.get('total_rnpv', 1) if npv_data.get('total_rnpv') else 0
                    
                    sheet.write(row, 0, phase, cell_format)
                    sheet.write(row, 1, value_in_millions, currency_millions_format)
                    sheet.write(row, 2, percentage, percent_format)
            
            # By indication
            by_indication = npv_breakdown.get('by_indication', {})
            
            if by_indication:
                row += 2
                sheet.merge_range(row, 0, row, 2, 'NPV Breakdown by Indication', header_format)
                
                row += 1
                sheet.write(row, 0, 'Indication', subheader_format)
                sheet.write(row, 1, 'Risk-Adjusted NPV', subheader_format)
                sheet.write(row, 2, 'Percentage', subheader_format)
                
                for indication, value in by_indication.items():
                    row += 1
                    value_in_millions = value / 1e6  # Convert to millions
                    percentage = value / npv_data.get('total_rnpv', 1) if npv_data.get('total_rnpv') else 0
                    
                    sheet.write(row, 0, indication, cell_format)
                    sheet.write(row, 1, value_in_millions, currency_millions_format)
                    sheet.write(row, 2, percentage, percent_format)
        
        # Set column widths
        sheet.set_column('A:A', 25)
        sheet.set_column('B:B', 15)
        sheet.set_column('C:C', 20)