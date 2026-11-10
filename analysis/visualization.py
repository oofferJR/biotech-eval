"""
Data Visualization Module

This module generates visualizations for biotech company data,
including financial metrics, pipeline analysis, and scoring results.
"""

import os
import logging
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.cm as cm
from matplotlib.patches import Patch
import seaborn as sns
from datetime import datetime, timedelta
import textwrap

# Import utility functions
try:
    from data_pipeline.utils import create_directory, format_currency, format_percentage
except ImportError:
    # Fallback if relative import fails
    import sys
    import os.path
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from data_pipeline.utils import create_directory, format_currency, format_percentage

logger = logging.getLogger(__name__)

def fit_text(text, width_chars, max_lines=2):
    """Wrap text to `width_chars` per line, at most `max_lines` lines, ending in an ellipsis if cut."""
    width_chars = max(4, int(width_chars))
    lines = textwrap.wrap(str(text or ''), width=width_chars, break_long_words=True) or ['']
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:max(1, width_chars - 1)].rstrip() + '\u2026'
    return '\n'.join(lines)


def column_chars(ax, fraction, fontsize):
    """Roughly how many characters fit in a column taking `fraction` of the axes width."""
    fig = ax.get_figure()
    width_in = ax.get_position().width * fig.get_figwidth() * fraction
    return width_in * 72 / (fontsize * 0.6) - 2      # ~0.6 em per character, minus cell padding


class DataVisualizer:
    """
    Class to create data visualizations for biotech company analysis.
    """
    
    def __init__(self, output_dir=None):
        """
        Initialize the data visualizer.
        
        Args:
            output_dir: Directory to save visualization images
        """
        if output_dir:
            self.output_dir = output_dir
        else:
            self.output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'output', 'charts')
        
        create_directory(self.output_dir)
        
        # Set visualization style
        try:
            plt.style.use('seaborn-v0_8-whitegrid')
        except ValueError:
            # Fallback for newer matplotlib versions
            plt.style.use('seaborn-whitegrid')
        
        # Set consistent color palette
        self.colors = {
            'primary': '#3366CC',    # Primary blue
            'secondary': '#FF9900',  # Orange
            'tertiary': '#33CC99',   # Teal
            'negative': '#CC3366',   # Red
            'positive': '#66CC33',   # Green
            'neutral': '#CCCCCC',    # Gray
            'highlight': '#9933CC',  # Purple
            'pipeline': {
                'Phase 1': '#AACCFF',       # Light blue
                'Phase 1/2': '#66AAFF',     # Medium-light blue
                'Phase 2': '#3366CC',       # Medium blue
                'Phase 2/3': '#0044AA',     # Medium-dark blue
                'Phase 3': '#002266',       # Dark blue
                'NDA/BLA': '#33CC99',       # Teal
                'Approved': '#66CC33',      # Green
                'Preclinical': '#CCCCCC',   # Gray
                'Unknown': '#999999'        # Dark gray
            },
            'scores': {
                'financial': '#3366CC',     # Blue
                'pipeline': '#33CC99',      # Teal
                'regulatory': '#9933CC',    # Purple
                'market': '#FF9900',        # Orange
                'management': '#66CC33'     # Green
            }
        }
    
    def generate_charts(self, company_data, scores):
        """
        Generate a set of charts for company analysis.
        
        Args:
            company_data: Complete company data dictionary
            scores: Scoring results dictionary
            
        Returns:
            Dictionary of chart paths
        """
        logger.info("Generating data visualizations")
        
        company_name = company_data.get('name', '') or company_data.get('ticker', '')
        ticker = company_data.get('ticker', '')
        
        # Create a unique identifier for chart filenames
        identifier = ticker if ticker else company_name.replace(' ', '_')
        timestamp = datetime.now().strftime('%Y%m%d')
        file_prefix = f"{identifier}_{timestamp}"
        
        charts = {}
        
        pipeline = company_data.get('pipeline') or {}
        market = company_data.get('market') or {}
        jobs = [
            ('financial', lambda: self._generate_financial_chart(company_data.get('financial') or {}, file_prefix)),
            ('pipeline', lambda: self._generate_pipeline_chart(pipeline, file_prefix) if pipeline else None),
            ('pipeline_timeline', lambda: self._generate_pipeline_timeline(pipeline, file_prefix) if pipeline else None),
            ('stock', lambda: self._generate_stock_chart(market, file_prefix) if market.get('price_history') else None),
            ('npv', lambda: self._generate_npv_chart(company_data.get('pipeline_npv') or {}, file_prefix)),
            ('scores', lambda: self._generate_radar_chart(scores, file_prefix)),
            ('dashboard', lambda: self._generate_dashboard(company_data, scores, file_prefix)),
        ]
        # Each chart is independent: one failing shouldn't lose the others
        for name, job in jobs:
            try:
                path = job()
                if path:
                    charts[name] = path
            except Exception as e:
                logger.error(f"Error generating {name} chart: {e}")
            finally:
                plt.close('all')

        return charts
    
    def _save(self, fig, file_prefix, name):
        path = os.path.join(self.output_dir, f"{file_prefix}_{name}.png")
        fig.savefig(path, dpi=150, bbox_inches='tight')
        plt.close(fig)
        return path

    def _generate_pipeline_timeline(self, pipeline_data, file_prefix):
        """Horizontal bars of active trials from start to (primary) completion."""
        trials = [t for t in pipeline_data.get('trials', []) or []
                  if t.get('start_date') and (t.get('primary_completion_date') or t.get('completion_date'))]
        rows = []
        for t in trials:
            try:
                start = datetime.strptime(t['start_date'][:10], '%Y-%m-%d')
                end = datetime.strptime((t.get('primary_completion_date') or t['completion_date'])[:10], '%Y-%m-%d')
            except ValueError:
                continue
            if end >= datetime.now() - timedelta(days=365):
                rows.append((start, end, t))
        if not rows:
            return None
        rows = sorted(rows, key=lambda r: r[1])[:25]

        fig, ax = plt.subplots(figsize=(12, max(3, 0.35 * len(rows) + 1)))
        for i, (start, end, t) in enumerate(rows):
            phase = t.get('phase') or 'Unknown'
            color = self.colors['pipeline'].get(phase, self.colors['pipeline']['Unknown'])
            ax.barh(i, (end - start).days, left=start, color=color, edgecolor='white')
            label = (t.get('title') or t.get('nct_id') or '')[:60]
            ax.text(start, i, f" {t.get('nct_id', '')}  {label}", va='center', fontsize=7)
        ax.axvline(datetime.now(), color=self.colors['negative'], linestyle='--', linewidth=1, label='Today')
        ax.set_yticks([])
        ax.set_title('Clinical Trial Timeline (start -> primary completion)', fontsize=13, fontweight='bold')
        phases = sorted({r[2].get('phase') or 'Unknown' for r in rows})
        handles = [Patch(color=self.colors['pipeline'].get(ph, self.colors['pipeline']['Unknown']), label=ph) for ph in phases]
        ax.legend(handles=handles + [ax.get_lines()[0]], loc='lower right', fontsize=8)
        return self._save(fig, file_prefix, 'pipeline_timeline')

    def _generate_stock_chart(self, market_data, file_prefix):
        """Close price with 20/50-day moving averages."""
        history = [p for p in market_data.get('price_history', []) or [] if p.get('close') is not None and p.get('date')]
        if len(history) < 2:
            return None
        df = pd.DataFrame(history)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').set_index('date')

        fig, ax = plt.subplots(figsize=(12, 5))
        ax.plot(df.index, df['close'], color=self.colors['primary'], linewidth=1.5, label='Close')
        for window, color in ((20, self.colors['secondary']), (50, self.colors['highlight'])):
            if len(df) >= window:
                ax.plot(df.index, df['close'].rolling(window).mean(), color=color, linewidth=1, label=f'{window}d MA')
        ticker = market_data.get('ticker', '')
        ax.set_title(f'{ticker} Share Price', fontsize=13, fontweight='bold')
        ax.set_ylabel('USD')
        ax.legend(loc='upper left', fontsize=9)
        return self._save(fig, file_prefix, 'stock')

    def _generate_npv_chart(self, npv_data, file_prefix):
        """Top drug candidates by risk-adjusted NPV."""
        drugs = [d for d in npv_data.get('drug_npvs', []) or [] if d.get('rnpv') is not None][:15]
        if not drugs:
            return None
        drugs = drugs[::-1]  # largest at top
        values = [d['rnpv'] / 1e6 for d in drugs]
        colors = [self.colors['pipeline'].get(d.get('highest_phase'), self.colors['pipeline']['Unknown']) for d in drugs]

        fig, ax = plt.subplots(figsize=(10, max(3, 0.4 * len(drugs) + 1)))
        ax.barh([f"{d['name'][:30]} ({d.get('highest_phase', '?')})" for d in drugs], values, color=colors)
        ax.axvline(0, color='black', linewidth=0.8)
        ax.set_xlabel('rNPV ($M, model estimate)')
        total = npv_data.get('total_rnpv', 0) / 1e6
        ax.set_title(f'Risk-adjusted NPV by Candidate (total ${total:,.0f}M)', fontsize=13, fontweight='bold')
        return self._save(fig, file_prefix, 'npv')

    def _generate_radar_chart(self, scores, file_prefix):
        """Category scores (0-100) on a radar chart; categories without data are skipped."""
        cats = {c: i for c, i in (scores.get('category_scores') or {}).items() if i.get('has_data', True)}
        if len(cats) < 3:
            return None
        labels = list(cats)
        values = [cats[c].get('score', 0) for c in labels]
        angles = np.linspace(0, 2 * np.pi, len(labels), endpoint=False).tolist()
        values += values[:1]
        angles += angles[:1]

        fig, ax = plt.subplots(figsize=(6, 6), subplot_kw={'polar': True})
        ax.plot(angles, values, color=self.colors['primary'], linewidth=2)
        ax.fill(angles, values, color=self.colors['primary'], alpha=0.25)
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels([c.capitalize() for c in labels])
        ax.set_ylim(0, 100)
        overall = scores.get('overall_score', 0)
        ax.set_title(f"Score Profile - overall {overall:.0f} ({scores.get('rating', '')})", fontsize=12, fontweight='bold', pad=20)
        return self._save(fig, file_prefix, 'scores')

    def _generate_financial_chart(self, financial_data, file_prefix):
        """
        Generate financial metrics chart.
        
        Args:
            financial_data: Financial data dictionary
            file_prefix: Filename prefix
            
        Returns:
            Path to saved chart or None
        """
        logger.info("Generating financial chart")
        
        try:
            # Check if we have the necessary data
            if not financial_data or 'cash_runway_months' not in financial_data:
                return None
            
            # Create figure
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 6))
            
            # Plot 1: Cash Runway
            runway_months = financial_data.get('cash_runway_months')
            
            if runway_months:
                # Create a gauge chart for cash runway
                runway_color = self._get_runway_color(runway_months)
                
                # Plot gauge (semi-circle)
                gauge_max = max(36, runway_months * 1.2)  # Ensure gauge is large enough
                theta = np.linspace(0, np.pi, 100)
                r = 1
                x = r * np.cos(theta)
                y = r * np.sin(theta)
                
                ax1.plot(x, y, color='black', linewidth=2)
                
                # Plot the filled gauge based on runway
                runway_theta = min(np.pi * runway_months / gauge_max, np.pi)
                runway_x = r * np.cos(np.linspace(0, runway_theta, 100))
                runway_y = r * np.sin(np.linspace(0, runway_theta, 100))
                
                ax1.fill_between(runway_x, 0, runway_y, color=runway_color, alpha=0.7)
                
                # Add runway value text
                ax1.text(0, 0.5, f"{runway_months:.1f}\nmonths", 
                         fontsize=16, fontweight='bold', ha='center', va='center')
                
                # Add gauge labels
                ax1.text(-1, 0, "0", fontsize=12, ha='center', va='center')
                ax1.text(0, 1.1, f"{gauge_max/2:.0f}", fontsize=12, ha='center', va='center')
                ax1.text(1, 0, f"{gauge_max:.0f}", fontsize=12, ha='center', va='center')
                
                # Set plot properties
                ax1.set_xlim(-1.2, 1.2)
                ax1.set_ylim(-0.2, 1.2)
                ax1.axis('equal')
                ax1.axis('off')
                
                # Add title
                ax1.set_title('Cash Runway (Months)', fontsize=14, fontweight='bold')
                
                # Add a description of cash runway
                if runway_months >= 24:
                    ax1.text(0, -0.2, "Strong cash position", ha='center', va='center', fontsize=12)
                elif runway_months >= 12:
                    ax1.text(0, -0.2, "Adequate cash position", ha='center', va='center', fontsize=12)
                else:
                    ax1.text(0, -0.2, "Limited cash position", ha='center', va='center', fontsize=12)
            else:
                ax1.text(0.5, 0.5, "No cash runway data available", 
                         ha='center', va='center', fontsize=12)
                ax1.axis('off')
            
            # Plot 2: Financial Metrics
            metrics = {
                'Cash & Equivalents': financial_data.get('cash_and_equivalents'),
                'R&D Expenses': financial_data.get('r_and_d_expenses'),
                'Total Assets': financial_data.get('total_assets'),
                'Total Liabilities': financial_data.get('total_liabilities')
            }
            
            # Filter out None values
            metrics = {k: v for k, v in metrics.items() if v is not None}
            
            if metrics:
                # Create horizontal bar chart
                y_pos = np.arange(len(metrics))
                values = list(metrics.values())
                labels = list(metrics.keys())
                
                bars = ax2.barh(y_pos, values, color=self.colors['primary'], alpha=0.7)
                
                # Add value labels
                for i, bar in enumerate(bars):
                    width = bar.get_width()
                    label_x = width
                    ax2.text(label_x, bar.get_y() + bar.get_height()/2, 
                             format_currency(width), va='center', fontsize=10)
                
                # Set labels and title
                ax2.set_yticks(y_pos)
                ax2.set_yticklabels(labels, fontsize=12)
                ax2.set_xlabel('Amount ($)', fontsize=12)
                ax2.set_title('Key Financial Metrics', fontsize=14, fontweight='bold')
                
                # Add financial health score if available
                health_score = financial_data.get('financial_health_score')
                if health_score is not None:
                    ax2.text(0.95, 0.05, f"Financial Health Score: {health_score:.0f}/100", 
                             transform=ax2.transAxes, ha='right', va='bottom', 
                             fontsize=12, fontweight='bold',
                             bbox=dict(facecolor='white', alpha=0.7, boxstyle='round,pad=0.5'))
            else:
                ax2.text(0.5, 0.5, "No financial metrics available", 
                         ha='center', va='center', fontsize=12)
                ax2.axis('off')
            
            # Adjust layout
            plt.tight_layout()
            
            # Save and return the chart path
            chart_path = os.path.join(self.output_dir, f"{file_prefix}_financial.png")
            plt.savefig(chart_path, dpi=300, bbox_inches='tight')
            plt.close(fig)
            
            return chart_path
            
        except Exception as e:
            logger.error(f"Error generating financial chart: {str(e)}")
            return None
    
    def _get_runway_color(self, runway_months):
        """Get color based on cash runway."""
        if runway_months >= 24:
            return self.colors['positive']
        elif runway_months >= 12:
            return self.colors['secondary']
        else:
            return self.colors['negative']
    
    def _generate_pipeline_chart(self, pipeline_data, file_prefix):
        """
        Generate pipeline analysis chart.
        
        Args:
            pipeline_data: Pipeline data dictionary
            file_prefix: Filename prefix
            
        Returns:
            Path to saved chart or None
        """
        logger.info("Generating pipeline chart")
        
        try:
            # Check if we have the necessary data
            if not pipeline_data or 'drug_candidates' not in pipeline_data:
                return None
            
            # Create figure
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 6))
            
            # Plot 1: Pipeline by Phase
            phase_distribution = pipeline_data.get('phase_distribution', {})
            
            if phase_distribution:
                # Prepare data
                phases = []
                counts = []
                colors = []
                
                # Define phase order
                phase_order = [
                    'Phase 1', 'Phase 1/2', 'Phase 2', 'Phase 2/3', 
                    'Phase 3', 'Phase 4', 'NDA/BLA', 'Approved'
                ]
                
                # Add phases in order
                for phase in phase_order:
                    if phase in phase_distribution:
                        phases.append(phase)
                        counts.append(phase_distribution[phase])
                        colors.append(self.colors['pipeline'].get(phase, self.colors['neutral']))
                
                # Add any remaining phases
                for phase, count in phase_distribution.items():
                    if phase not in phase_order:
                        phases.append(phase)
                        counts.append(count)
                        colors.append(self.colors['pipeline'].get('Unknown', self.colors['neutral']))
                
                # Create pie chart
                if counts:
                    wedges, texts, autotexts = ax1.pie(
                        counts, 
                        labels=phases,
                        autopct='%1.1f%%',
                        startangle=90,
                        colors=colors
                    )
                    
                    # Style the chart
                    for text in texts:
                        text.set_fontsize(10)
                    for autotext in autotexts:
                        autotext.set_fontsize(9)
                        autotext.set_fontweight('bold')
                    
                    # Equal aspect ratio ensures that pie is drawn as a circle
                    ax1.axis('equal')
                    ax1.set_title('Pipeline by Phase', fontsize=14, fontweight='bold')
                else:
                    ax1.text(0.5, 0.5, "No phase distribution data available", 
                             ha='center', va='center', fontsize=12)
                    ax1.axis('off')
            else:
                ax1.text(0.5, 0.5, "No phase distribution data available", 
                         ha='center', va='center', fontsize=12)
                ax1.axis('off')
            
            # Plot 2: Top Drug Candidates
            drug_candidates = pipeline_data.get('drug_candidates', [])
            
            if drug_candidates:
                # Sort by highest phase
                sorted_candidates = sorted(
                    drug_candidates,
                    key=lambda x: (x.get('highest_phase', 0), len(x.get('trials', []))),
                    reverse=True
                )
                
                # Take top 5 candidates
                top_candidates = sorted_candidates[:5]
                
                # Prepare data
                names = [c.get('name', 'Unknown')[:20] for c in top_candidates]  # Truncate long names
                phases = [c.get('highest_phase_str', 'Unknown') for c in top_candidates]
                colors = [self.colors['pipeline'].get(phase, self.colors['neutral']) for phase in phases]
                
                # Create horizontal bar chart based on numerical phase value
                y_pos = np.arange(len(top_candidates))
                values = [c.get('highest_phase', 0) * 20 for c in top_candidates]  # Scale for better visualization
                
                bars = ax2.barh(y_pos, values, color=colors, alpha=0.8)
                
                # Add phase labels
                for i, bar in enumerate(bars):
                    ax2.text(bar.get_width() + 1, bar.get_y() + bar.get_height()/2, 
                             phases[i], va='center', fontsize=10)
                
                # Set labels and title
                ax2.set_yticks(y_pos)
                ax2.set_yticklabels(names, fontsize=11)
                ax2.set_title('Top Drug Candidates', fontsize=14, fontweight='bold')
                ax2.set_xlim(0, 100)  # Fixed scale for consistency
                ax2.set_xticks([])  # Hide x-axis ticks
                
                # Add pipeline maturity score if available
                maturity_score = pipeline_data.get('pipeline_maturity_score')
                if maturity_score is not None:
                    ax2.text(0.95, 0.05, f"Pipeline Maturity Score: {maturity_score:.0f}/100", 
                             transform=ax2.transAxes, ha='right', va='bottom', 
                             fontsize=12, fontweight='bold',
                             bbox=dict(facecolor='white', alpha=0.7, boxstyle='round,pad=0.5'))
            else:
                ax2.text(0.5, 0.5, "No drug candidate data available", 
                         ha='center', va='center', fontsize=12)
                ax2.axis('off')
            
            # Adjust layout
            plt.tight_layout()
            
            # Save and return the chart path
            chart_path = os.path.join(self.output_dir, f"{file_prefix}_pipeline.png")
            plt.savefig(chart_path, dpi=300, bbox_inches='tight')
            plt.close(fig)
            
            return chart_path
            
        except Exception as e:
            logger.error(f"Error generating pipeline chart: {str(e)}")
            return None
# Add overall score
            overall_score = scores.get('overall_score', 0)
            rating = scores.get('rating', 'N/A')
            
            fig.text(0.5, 0.95, f"Overall Score: {overall_score:.1f}/100 - {rating}", 
                     ha='center', fontsize=16, fontweight='bold',
                     bbox=dict(facecolor='white', alpha=0.8, boxstyle='round,pad=0.5'))
            
            # Save and return the chart path
            chart_path = os.path.join(self.output_dir, f"{file_prefix}_scores.png")
            plt.savefig(chart_path, dpi=300, bbox_inches='tight')
            plt.close(fig)
            
            return chart_path
            
        except Exception as e:
            logger.error(f"Error generating radar chart: {str(e)}")
            return None
    
    def _generate_dashboard(self, company_data, scores, file_prefix):
        """
        Generate a combined dashboard with key charts and scores.
        
        Args:
            company_data: Complete company data dictionary
            scores: Scoring results dictionary
            file_prefix: Filename prefix
            
        Returns:
            Path to saved dashboard or None
        """
        logger.info("Generating combined dashboard")
        
        try:
            # Create figure
            fig = plt.figure(figsize=(15, 10))
            
            # Define grid layout
            gs = plt.GridSpec(3, 3, figure=fig, wspace=0.3, hspace=0.4)
            
            # Set up title
            company_name = company_data.get('name', '') or company_data.get('ticker', 'Biotech Company')
            ticker = company_data.get('ticker', '')
            title = f"{company_name} ({ticker})" if ticker else company_name
            
            fig.suptitle(title, fontsize=20, fontweight='bold', y=0.98)
            
            # Add scores subtitle
            overall_score = scores.get('overall_score', 0)
            rating = scores.get('rating', 'N/A')
            plt.figtext(0.5, 0.93, f"Overall Score: {overall_score:.1f}/100 - {rating}", 
                      ha='center', fontsize=16, fontweight='bold',
                      bbox=dict(facecolor='white', alpha=0.8, boxstyle='round,pad=0.5'))
            
            # 1. Financial Summary (top left)
            ax1 = fig.add_subplot(gs[0, 0])
            self._add_financial_summary(ax1, company_data.get('financial', {}))
            
            # 2. Pipeline Summary (top middle)
            ax2 = fig.add_subplot(gs[0, 1])
            self._add_pipeline_summary(ax2, company_data.get('pipeline', {}))
            
            # 3. Score Breakdown (top right)
            ax3 = fig.add_subplot(gs[0, 2])
            self._add_score_breakdown(ax3, scores)
            
            # 4. Lead Candidates (middle left, spans 2 columns)
            ax4 = fig.add_subplot(gs[1, :2])
            self._add_lead_candidates(ax4, company_data.get('pipeline', {}))
            
            # 5. Market Data (middle right)
            ax5 = fig.add_subplot(gs[1, 2])
            self._add_market_summary(ax5, company_data.get('market', {}))
            
            # 6. SWOT Analysis (bottom, spans full width)
            ax6 = fig.add_subplot(gs[2, :])
            self._add_swot_analysis(ax6, scores)
            
            # Save and return the chart path
            chart_path = os.path.join(self.output_dir, f"{file_prefix}_dashboard.png")
            plt.savefig(chart_path, dpi=300, bbox_inches='tight')
            plt.close(fig)
            
            return chart_path
            
        except Exception as e:
            logger.error(f"Error generating dashboard: {str(e)}")
            return None
    
    def _add_financial_summary(self, ax, financial_data):
        """Add financial summary to dashboard."""
        ax.set_title('Financial Summary', fontsize=14, fontweight='bold')
        
        if not financial_data:
            ax.text(0.5, 0.5, "No financial data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Display key metrics
        cash = financial_data.get('cash_and_equivalents')
        runway = financial_data.get('cash_runway_months')
        burn_rate = financial_data.get('cash_burn_rate_monthly')
        
        text_lines = []
        
        if cash is not None:
            text_lines.append(f"Cash & Equivalents: {format_currency(cash)}")
        
        if financial_data.get('is_cash_flow_positive'):
            text_lines.append("Operating cash flow: positive (no burn)")
        elif burn_rate is not None:
            text_lines.append(f"Monthly Burn Rate: {format_currency(burn_rate)}")
        
        if runway is not None:
            # Color code the runway text
            runway_text = f"Cash Runway: {runway:.1f} months"
            
            if runway >= 24:
                color = 'green'
            elif runway >= 12:
                color = 'orange'
            else:
                color = 'red'
                
            text_lines.append({'text': runway_text, 'color': color})
        
        # Add health score
        health_score = financial_data.get('financial_health_score')
        if health_score is not None:
            text_lines.append(f"Financial Health Score: {health_score:.0f}/100")
        
        # Add the text
        y_pos = 0.9
        for line in text_lines:
            if isinstance(line, dict):
                ax.text(0.5, y_pos, line['text'], ha='center', va='top', fontsize=11, 
                       color=line['color'], fontweight='bold')
            else:
                ax.text(0.5, y_pos, line, ha='center', va='top', fontsize=11)
            y_pos -= 0.15
        
        ax.axis('off')
    
    def _add_pipeline_summary(self, ax, pipeline_data):
        """Add pipeline summary to dashboard."""
        ax.set_title('Pipeline Summary', fontsize=14, fontweight='bold')
        
        if not pipeline_data:
            ax.text(0.5, 0.5, "No pipeline data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Get trial counts by phase
        trial_counts = []
        
        phase_distribution = pipeline_data.get('phase_distribution', {})
        for phase in ['Phase 1', 'Phase 2', 'Phase 3', 'NDA/BLA']:
            count = phase_distribution.get(phase, 0)
            trial_counts.append(f"{phase}: {count}")
        
        # Get maturity and diversity scores
        maturity_score = pipeline_data.get('pipeline_maturity_score')
        diversity_score = pipeline_data.get('pipeline_diversity_score')
        
        # Add text
        y_pos = 0.9
        ax.text(0.5, y_pos, f"Total Trials: {pipeline_data.get('total_trials', 0)}", 
               ha='center', va='top', fontsize=11, fontweight='bold')
        y_pos -= 0.15
        
        for count in trial_counts:
            ax.text(0.5, y_pos, count, ha='center', va='top', fontsize=11)
            y_pos -= 0.1
        
        y_pos -= 0.05
        
        if maturity_score is not None:
            ax.text(0.5, y_pos, f"Maturity Score: {maturity_score:.0f}/100", 
                   ha='center', va='top', fontsize=11)
            y_pos -= 0.15
        
        if diversity_score is not None:
            ax.text(0.5, y_pos, f"Diversity Score: {diversity_score:.0f}/100", 
                   ha='center', va='top', fontsize=11)
        
        ax.axis('off')
    
    def _add_score_breakdown(self, ax, scores):
        """Add score breakdown to dashboard."""
        ax.set_title('Score Breakdown', fontsize=14, fontweight='bold')
        
        if not scores or 'category_scores' not in scores:
            ax.text(0.5, 0.5, "No scoring data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Get category scores
        category_scores = scores.get('category_scores', {})
        categories = {
            'financial': 'Financial Health',
            'pipeline': 'Pipeline Strength',
            'regulatory': 'Regulatory Profile',
            'market': 'Market Position',
            'management': 'Management'
        }
        
        # Prepare data for horizontal bar chart
        names = []
        values = []
        colors = []
        
        for category, label in categories.items():
            if category in category_scores:
                names.append(label)
                values.append(category_scores[category].get('score', 0))
                colors.append(self.colors['scores'].get(category, self.colors['primary']))
        
        # Create horizontal bar chart
        y_pos = np.arange(len(names))
        bars = ax.barh(y_pos, values, color=colors, alpha=0.7)
        
        # Add value labels
        for i, bar in enumerate(bars):
            width = bar.get_width()
            ax.text(width + 2, bar.get_y() + bar.get_height()/2, 
                   f"{width:.0f}", va='center', fontsize=10)
        
        # Set labels
        ax.set_yticks(y_pos)
        ax.set_yticklabels(names, fontsize=10)
        ax.set_xlim(0, 100)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xticklabels(['0', '25', '50', '75', '100'], fontsize=9)
    
    def _add_lead_candidates(self, ax, pipeline_data):
        """Add lead candidates to dashboard."""
        ax.set_title('Lead Drug Candidates', fontsize=14, fontweight='bold')
        
        if not pipeline_data or 'drug_candidates' not in pipeline_data:
            ax.text(0.5, 0.5, "No drug candidate data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Get drug candidates
        drug_candidates = pipeline_data.get('drug_candidates', [])
        
        if not drug_candidates:
            ax.text(0.5, 0.5, "No drug candidate data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Sort by highest phase
        sorted_candidates = sorted(
            drug_candidates,
            key=lambda x: (x.get('highest_phase', 0), len(x.get('trials', []))),
            reverse=True
        )
        
        # Take top candidates
        top_candidates = sorted_candidates[:5]
        
        # Create a table
        data = []
        colors = []
        
        # Conditions get the most room; every cell is wrapped to its column
        # width (2 lines max) so nothing spills into the next cell.
        colLabels = ['Drug Candidate', 'Highest Phase', 'Conditions', 'Status']
        colWidths = [0.24, 0.15, 0.43, 0.18]
        fontsize = 9
        chars = [column_chars(ax, w, fontsize) for w in colWidths]

        for drug in top_candidates:
            name = drug.get('name', 'Unknown')
            phase = drug.get('highest_phase_str', 'Unknown')
            conditions = ', '.join(drug.get('conditions', [])[:3])
            status = drug.get('status', 'Unknown')

            data.append([fit_text(v, c) for v, c in zip((name, phase, conditions, status), chars)])
            colors.append(self.colors['pipeline'].get(phase, self.colors['neutral']))

        # Pin the table to the axes area (below the title) instead of letting
        # it grow past it
        table = ax.table(
            cellText=data,
            colLabels=colLabels,
            colWidths=colWidths,
            cellLoc='center',
            bbox=[0, 0, 1, 0.9]
        )

        # Style the table
        table.auto_set_font_size(False)
        table.set_fontsize(fontsize)
        
        # Color the phase cells
        for i, color in enumerate(colors):
            table[i+1, 1].set_facecolor(color)
            table[i+1, 1].set_alpha(0.3)
        
        # Style header
        for i in range(len(colLabels)):
            table[0, i].set_fontsize(10)
            table[0, i].set_text_props(fontweight='bold')
            table[0, i].set_facecolor('#CCCCCC')
        
        ax.axis('off')
    
    def _add_market_summary(self, ax, market_data):
        """Add market summary to dashboard."""
        ax.set_title('Market Summary', fontsize=14, fontweight='bold')
        
        if not market_data:
            ax.text(0.5, 0.5, "No market data available", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Display key metrics
        current_price = market_data.get('current_price')
        market_cap = market_data.get('market_cap')
        
        text_lines = []
        
        if current_price is not None:
            text_lines.append(f"Current Price: ${current_price:.2f}")
        
        if market_cap is not None:
            if market_cap >= 1e9:
                cap_str = f"${market_cap/1e9:.2f}B"
            else:
                cap_str = f"${market_cap/1e6:.2f}M"
            text_lines.append(f"Market Cap: {cap_str}")
        
        # Add price changes
        price_changes = market_data.get('price_changes', {})
        
        for period, change in price_changes.items():
            if change is not None:
                color = 'green' if change > 0 else 'red'
                text_lines.append({
                    'text': f"{period.upper()} Change: {change:+.1f}%",
                    'color': color
                })
        
        # Add volatility if available
        volatility = market_data.get('volatility_30d')
        if volatility is not None:
            text_lines.append(f"30-Day Volatility: {volatility:.1f}%")
        
        # Add beta if available
        beta = market_data.get('beta')
        if beta is not None:
            text_lines.append(f"Beta: {beta:.2f}")
        
        # Add market performance score
        performance_score = market_data.get('market_performance_score')
        if performance_score is not None:
            text_lines.append(f"Market Performance Score: {performance_score:.0f}/100")
        
        # Add the text
        y_pos = 0.9
        for line in text_lines:
            if isinstance(line, dict):
                ax.text(0.5, y_pos, line['text'], ha='center', va='top', fontsize=11, 
                       color=line['color'])
            else:
                ax.text(0.5, y_pos, line, ha='center', va='top', fontsize=11)
            y_pos -= 0.12
        
        ax.axis('off')
    
    def _add_swot_analysis(self, ax, scores):
        """Add SWOT analysis to dashboard."""
        ax.set_title('SWOT Analysis', fontsize=14, fontweight='bold')
        
        if not scores:
            ax.text(0.5, 0.5, "No scoring data available for SWOT analysis", 
                   ha='center', va='center', fontsize=12)
            ax.axis('off')
            return
        
        # Get SWOT components
        strengths = scores.get('strengths', [])
        weaknesses = scores.get('weaknesses', [])
        opportunities = scores.get('opportunities', [])
        threats = scores.get('threats', [])
        
        # Ensure we have data for each quadrant
        if not strengths:
            strengths = ["No significant strengths identified"]
        if not weaknesses:
            weaknesses = ["No significant weaknesses identified"]
        if not opportunities:
            opportunities = ["No significant opportunities identified"]
        if not threats:
            threats = ["No significant threats identified"]
        
        # Each bullet is kept to one line at the column width
        bullet_chars = column_chars(ax, 0.5, 10) - 2

        def bullets(items):
            return "\n".join(fit_text(f"• {x}", bullet_chars, max_lines=1) for x in items[:3])

        grid_data = [
            ["Strengths", "Weaknesses"],
            [bullets(strengths), bullets(weaknesses)],
            ["Opportunities", "Threats"],
            [bullets(opportunities), bullets(threats)]
        ]

        # Pinned below the title (loc='center' plus manual row heights pushed
        # the table up over the "SWOT Analysis" heading)
        table = ax.table(
            cellText=grid_data,
            cellLoc='center',
            colWidths=[0.5, 0.5],
            bbox=[0, 0, 1, 0.92]
        )

        # Style the table
        table.auto_set_font_size(False)
        table.set_fontsize(10)
        
        # Style headers and content
        colors = [self.colors['positive'], self.colors['negative'], 
                 self.colors['secondary'], self.colors['highlight']]
        
        for i in range(2):
            for j in range(2):
                header_idx = i*2 + j          # which SWOT quadrant (color)
                header_row = i * 2             # header rows are 0 and 2
                table[header_row, j].set_fontsize(12)
                table[header_row, j].set_text_props(fontweight='bold')
                table[header_row, j].set_facecolor(colors[header_idx])
                table[header_row, j].set_alpha(0.3)
                
                # Align text to left in content cells
                table[header_row + 1, j].set_text_props(ha='left', va='center')  # matplotlib anchors cell text at mid-height
                table[header_row + 1, j].set_fontsize(10)
                table[header_row + 1, j]._loc = 'left'
                # Content rows hold up to 3 bullet lines: headers 12%, content 38% of the box
                table[header_row, j].set_height(0.12 * 0.92)
                table[header_row + 1, j].set_height(0.38 * 0.92)
        
        ax.axis('off')        