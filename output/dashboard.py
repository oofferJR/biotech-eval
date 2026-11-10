"""
Web Dashboard Module

This module provides a web-based dashboard to view biotech company evaluations
using Flask or Dash.
"""

import os
import logging
import pandas as pd
import numpy as np
from datetime import datetime
import dash
from dash import dcc, html, dash_table
from dash.dependencies import Input, Output, State
from data_pipeline.utils import format_currency 
import plotly.express as px
import plotly.graph_objects as go
import flask
from flask import Flask, render_template, send_from_directory

logger = logging.getLogger(__name__)

def run_dashboard(results, config):
    """
    Run a web dashboard to view biotech company evaluations.
    
    Args:
        results: List of company evaluation results
        config: Dashboard configuration
    """
    logger.info("Running biotech evaluation dashboard")
    
    try:
        # Use Dash for interactive dashboard
        app = dash.Dash(__name__, 
                       title="Biotech Evaluation Dashboard",
                       meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}])
        
        # Create dashboard layout
        app.layout = create_dashboard_layout(results)
        
        # Add callbacks
        register_callbacks(app, results)
        
        # Run the server
        logger.info(f"Starting dashboard on {config.get('host', '0.0.0.0')}:{config.get('port', 8050)}")
        app.run_server(
            host=config.get('host', '0.0.0.0'),
            port=config.get('port', 8050),
            debug=False
        )
        
    except Exception as e:
        logger.error(f"Error running dashboard: {str(e)}")

def create_dashboard_layout(results):
    """
    Create the Dash app layout.
    
    Args:
        results: List of company evaluation results
        
    Returns:
        Dash layout
    """
    # Extract company names
    companies = [r['company'] for r in results]
    
    # Create layout
    layout = html.Div([
        # Header
        html.Div([
            html.H1("Biotech Company Evaluation Dashboard", className="header-title"),
            html.P(f"Generated on {datetime.now().strftime('%Y-%m-%d')}", className="header-date")
        ], className="header"),
        
        # Main content
        html.Div([
            # Sidebar
            html.Div([
                html.H4("Select Company"),
                dcc.Dropdown(
                    id='company-dropdown',
                    options=[{'label': company, 'value': i} for i, company in enumerate(companies)],
                    value=0 if companies else None
                ),
                html.Hr(),
                html.Div(id='score-summary')
            ], className="sidebar"),
            
            # Content area
            html.Div([
                # Overall Score
                html.Div([
                    html.H3("Overall Evaluation", className="panel-title"),
                    html.Div(id='overall-score-panel', className="score-panel")
                ], className="panel"),
                
                # Category Scores
                html.Div([
                    html.H3("Category Scores", className="panel-title"),
                    dcc.Graph(id='radar-chart')
                ], className="panel"),
                
                # Financial and Pipeline panels
                html.Div([
                    # Financial Panel
                    html.Div([
                        html.H3("Financial Health", className="panel-title"),
                        html.Div(id='financial-panel', className="inner-panel")
                    ], className="half-panel"),
                    
                    # Pipeline Panel
                    html.Div([
                        html.H3("Pipeline Strength", className="panel-title"),
                        html.Div(id='pipeline-panel', className="inner-panel")
                    ], className="half-panel")
                ], className="panel-row"),
                
                # SWOT Analysis
                html.Div([
                    html.H3("SWOT Analysis", className="panel-title"),
                    html.Div(id='swot-panel', className="swot-panel")
                ], className="panel"),
                
                # Lead Candidates
                html.Div([
                    html.H3("Lead Drug Candidates", className="panel-title"),
                    html.Div(id='candidates-panel')
                ], className="panel"),

                # Catalyst calendar across every company loaded (the watchlist)
                html.Div([
                    html.H3("Catalyst Calendar (all companies)", className="panel-title"),
                    create_catalyst_panel(results)
                ], className="panel")
            ], className="content")
        ], className="main-container")
    ], className="dashboard-container")
    
    return layout

def create_catalyst_panel(results, horizon_days=365):
    """Table of upcoming PDUFA dates, advisory committees and trial readouts for the watchlist."""
    from output.catalyst_calendar import collect_catalysts
    events = collect_catalysts([r['data'] for r in results if r.get('data')], horizon_days=horizon_days)
    if not events:
        return html.P("No upcoming catalysts found in the next 12 months.")
    columns = [('date', 'Date'), ('days_until', 'Days'), ('ticker', 'Ticker'), ('event_type', 'Event'),
               ('product', 'Product'), ('detail', 'Detail'), ('source', 'Source')]
    rows = [dict(e, date=e['date'] + (' ~' if e.get('date_approximate') else '')) for e in events]
    return dash_table.DataTable(
        columns=[{'name': label, 'id': key} for key, label in columns],
        data=rows,
        sort_action='native',
        filter_action='native',
        page_size=15,
        style_table={'overflowX': 'auto'},
        style_cell={'textAlign': 'left', 'whiteSpace': 'normal', 'height': 'auto', 'maxWidth': 360,
                    'fontSize': 13, 'padding': '4px'},
        style_data_conditional=[
            {'if': {'filter_query': '{event_type} = "PDUFA"'}, 'backgroundColor': '#fdecea'},
            {'if': {'filter_query': '{event_type} = "Advisory Committee"'}, 'backgroundColor': '#f3e8fa'},
        ],
    )


def register_callbacks(app, results):
    """
    Register Dash callbacks for interactivity.
    
    Args:
        app: Dash app
        results: List of company evaluation results
    """
    @app.callback(
        [Output('overall-score-panel', 'children'),
         Output('radar-chart', 'figure'),
         Output('financial-panel', 'children'),
         Output('pipeline-panel', 'children'),
         Output('swot-panel', 'children'),
         Output('candidates-panel', 'children'),
         Output('score-summary', 'children')],
        [Input('company-dropdown', 'value')]
    )
    def update_dashboard(company_index):
        """Update dashboard based on selected company."""
        if company_index is None or company_index >= len(results):
            return [
                html.P("No company selected"),
                go.Figure(),
                html.P("No financial data available"),
                html.P("No pipeline data available"),
                html.P("No SWOT analysis available"),
                html.P("No drug candidates available"),
                html.P("No scores available")
            ]
        
        # Get selected company data
        company_data = results[company_index]
        scores = company_data.get('scores', {})
        data = company_data.get('data', {})
        
        # Create overall score panel
        overall_score = scores.get('overall_score', 0)
        rating = scores.get('rating', 'N/A')
        
        overall_panel = html.Div([
            html.Div(f"{overall_score:.1f}", className="score-value"),
            html.Div("/ 100", className="score-max"),
            html.Div(rating, className="score-rating")
        ])
        
        # Create radar chart
        radar_fig = create_radar_chart(scores)
        
        # Create financial panel
        financial_panel = create_financial_panel(data.get('financial', {}))
        
        # Create pipeline panel
        pipeline_panel = create_pipeline_panel(data.get('pipeline', {}))
        
        # Create SWOT panel
        swot_panel = create_swot_panel(scores)
        
        # Create candidates panel
        candidates_panel = create_candidates_panel(data.get('pipeline', {}))
        
        # Create score summary
        score_summary = create_score_summary(scores)
        
        return [
            overall_panel,
            radar_fig,
            financial_panel,
            pipeline_panel,
            swot_panel,
            candidates_panel,
            score_summary
        ]

def create_radar_chart(scores):
    """
    Create a radar chart of category scores.
    
    Args:
        scores: Scoring data
        
    Returns:
        Plotly figure
    """
    # Get category scores
    category_scores = scores.get('category_scores', {})
    categories = {
        'financial': 'Financial Health',
        'pipeline': 'Pipeline Strength',
        'regulatory': 'Regulatory Profile',
        'market': 'Market Position',
        'management': 'Management Team'
    }
    
    # Prepare data
    labels = []
    values = []
    
    for category, label in categories.items():
        if category in category_scores:
            labels.append(label)
            values.append(category_scores[category].get('score', 0))
    
    # Close the polygon
    labels.append(labels[0])
    values.append(values[0])
    
    # Create radar chart
    fig = go.Figure()
    
    fig.add_trace(go.Scatterpolar(
        r=values,
        theta=labels,
        fill='toself',
        fillcolor='rgba(51, 102, 204, 0.5)',
        line=dict(color='rgb(51, 102, 204)')
    ))
    
    fig.update_layout(
        polar=dict(
            radialaxis=dict(
                visible=True,
                range=[0, 100]
            )
        ),
        showlegend=False,
        margin=dict(l=40, r=40, t=20, b=40)
    )
    
    return fig

def create_financial_panel(financial_data):
    """
    Create financial health panel.
    
    Args:
        financial_data: Financial data
        
    Returns:
        Dash component
    """
    if not financial_data:
        return html.P("No financial data available")
    
    # Key metrics
    cash = financial_data.get('cash_and_equivalents')
    burn_rate = financial_data.get('cash_burn_rate_monthly')
    runway = financial_data.get('cash_runway_months')
    health_score = financial_data.get('financial_health_score')
    
    # Create metrics display
    metrics = []
    
    if cash is not None:
        metrics.append(html.Div([
            html.Div("Cash & Equivalents", className="metric-label"),
            html.Div(format_currency(cash), className="metric-value")
        ], className="metric"))
    
    if burn_rate is not None:
        metrics.append(html.Div([
            html.Div("Monthly Burn Rate", className="metric-label"),
            html.Div(format_currency(burn_rate), className="metric-value")
        ], className="metric"))
    
    if runway is not None:
        # Choose class based on runway length
        runway_class = "metric-value"
        if runway < 12:
            runway_class += " critical"
        elif runway < 18:
            runway_class += " warning"
        else:
            runway_class += " positive"
            
        metrics.append(html.Div([
            html.Div("Cash Runway", className="metric-label"),
            html.Div(f"{runway:.1f} months", className=runway_class)
        ], className="metric"))
    
    if health_score is not None:
        metrics.append(html.Div([
            html.Div("Financial Health Score", className="metric-label"),
            html.Div(f"{health_score:.0f}/100", className="metric-value")
        ], className="metric"))
    
    if not metrics:
        return html.P("No financial metrics available")
    
    return html.Div(metrics, className="metrics-container")

def create_pipeline_panel(pipeline_data):
    """
    Create pipeline strength panel.
    
    Args:
        pipeline_data: Pipeline data
        
    Returns:
        Dash component
    """
    if not pipeline_data:
        return html.P("No pipeline data available")
    
    # Key metrics
    total_trials = pipeline_data.get('total_trials', 0)
    maturity_score = pipeline_data.get('pipeline_maturity_score')
    diversity_score = pipeline_data.get('pipeline_diversity_score')
    
    # Create metrics display
    metrics = []
    
    metrics.append(html.Div([
        html.Div("Total Trials", className="metric-label"),
        html.Div(str(total_trials), className="metric-value")
    ], className="metric"))
    
    if maturity_score is not None:
        metrics.append(html.Div([
            html.Div("Pipeline Maturity", className="metric-label"),
            html.Div(f"{maturity_score:.0f}/100", className="metric-value")
        ], className="metric"))
    
    if diversity_score is not None:
        metrics.append(html.Div([
            html.Div("Pipeline Diversity", className="metric-label"),
            html.Div(f"{diversity_score:.0f}/100", className="metric-value")
        ], className="metric"))
    
    # Get phase distribution
    phase_distribution = pipeline_data.get('phase_distribution', {})
    
    if phase_distribution:
        # Create a mini bar chart for phase distribution
        phases = []
        counts = []
        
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
        
        if phases and counts:
            # Create bar chart
            fig = go.Figure(go.Bar(
                x=phases,
                y=counts,
                marker_color='rgb(51, 153, 255)'
            ))
            
            fig.update_layout(
                title="Trials by Phase",
                margin=dict(l=30, r=30, t=40, b=40),
                height=200
            )
            
            metrics.append(html.Div([
                dcc.Graph(figure=fig)
            ], className="phase-chart"))
    
    if not metrics:
        return html.P("No pipeline metrics available")
    
    return html.Div(metrics, className="metrics-container")

def create_swot_panel(scores):
    """
    Create SWOT analysis panel.
    
    Args:
        scores: Scoring data
        
    Returns:
        Dash component
    """
    # Get SWOT components
    strengths = scores.get('strengths', ["No significant strengths identified"])
    weaknesses = scores.get('weaknesses', ["No significant weaknesses identified"])
    opportunities = scores.get('opportunities', ["No significant opportunities identified"])
    threats = scores.get('threats', ["No significant threats identified"])
    
    # Create SWOT grid
    return html.Div([
        # Top row
        html.Div([
            # Strengths
            html.Div([
                html.H4("Strengths", className="swot-header strengths"),
                html.Ul([html.Li(s) for s in strengths[:5]], className="swot-list")
            ], className="swot-quadrant"),
            
            # Weaknesses
            html.Div([
                html.H4("Weaknesses", className="swot-header weaknesses"),
                html.Ul([html.Li(w) for w in weaknesses[:5]], className="swot-list")
            ], className="swot-quadrant")
        ], className="swot-row"),
        
        # Bottom row
        html.Div([
            # Opportunities
            html.Div([
                html.H4("Opportunities", className="swot-header opportunities"),
                html.Ul([html.Li(o) for o in opportunities[:5]], className="swot-list")
            ], className="swot-quadrant"),
            
            # Threats
            html.Div([
                html.H4("Threats", className="swot-header threats"),
                html.Ul([html.Li(t) for t in threats[:5]], className="swot-list")
            ], className="swot-quadrant")
        ], className="swot-row")
    ], className="swot-grid")

def create_candidates_panel(pipeline_data):
    """
    Create lead drug candidates panel.
    
    Args:
        pipeline_data: Pipeline data
        
    Returns:
        Dash component
    """
    if not pipeline_data or 'drug_candidates' not in pipeline_data:
        return html.P("No drug candidate data available")
    
    # Get drug candidates
    drug_candidates = pipeline_data.get('drug_candidates', [])
    
    if not drug_candidates:
        return html.P("No drug candidates found")
    
    # Sort by highest phase
    sorted_candidates = sorted(
        drug_candidates,
        key=lambda x: (x.get('highest_phase', 0), len(x.get('trials', []))),
        reverse=True
    )
    
    # Take top candidates
    top_candidates = sorted_candidates[:5]
    
    # Prepare data for table
    table_data = []
    
    for drug in top_candidates:
        name = drug.get('name', 'Unknown')
        phase = drug.get('highest_phase_str', 'Unknown')
        conditions = ', '.join(drug.get('conditions', [])[:2])  # Show first 2 conditions
        status = drug.get('status', 'Unknown')
        
        table_data.append({
            'Drug': name,
            'Phase': phase,
            'Indications': conditions,
            'Status': status
        })
    
    # Create table
    return dash_table.DataTable(
        data=table_data,
        columns=[{'name': col, 'id': col} for col in ['Drug', 'Phase', 'Indications', 'Status']],
        style_table={'overflowX': 'auto'},
        style_cell={
            'textAlign': 'left',
            'padding': '10px',
            'whiteSpace': 'normal',
            'height': 'auto'
        },
        style_header={
            'backgroundColor': 'rgb(230, 230, 230)',
            'fontWeight': 'bold'
        },
        style_data_conditional=[
            {
                'if': {'column_id': 'Phase', 'filter_query': '{Phase} contains "Phase 3"'},
                'backgroundColor': 'rgba(0, 0, 128, 0.2)'
            },
            {
                'if': {'column_id': 'Phase', 'filter_query': '{Phase} contains "Phase 2"'},
                'backgroundColor': 'rgba(0, 0, 255, 0.1)'
            },
            {
                'if': {'column_id': 'Phase', 'filter_query': '{Phase} contains "Phase 1"'},
                'backgroundColor': 'rgba(173, 216, 230, 0.1)'
            }
        ]
    )

def create_score_summary(scores):
    """
    Create a summary of scores for the sidebar.
    
    Args:
        scores: Scoring data
        
    Returns:
        Dash component
    """
    # Get category scores
    category_scores = scores.get('category_scores', {})
    categories = {
        'financial': 'Financial',
        'pipeline': 'Pipeline',
        'regulatory': 'Regulatory',
        'market': 'Market',
        'management': 'Management'
    }
    
    # Create summary components
    components = [html.H5("Category Scores")]
    
    for category, label in categories.items():
        if category in category_scores:
            score = category_scores[category].get('score', 0)
            
            # Choose class based on score
            score_class = "sidebar-score"
            if score >= 70:
                score_class += " positive"
            elif score <= 40:
                score_class += " critical"
            
            components.append(html.Div([
                html.Div(label, className="sidebar-label"),
                html.Div(f"{score:.0f}", className=score_class)
            ], className="sidebar-item"))
    
    # Add overall score
    overall_score = scores.get('overall_score', 0)
    rating = scores.get('rating', 'N/A')
    
    components.append(html.Hr())
    components.append(html.Div([
        html.Div("Overall", className="sidebar-label"),
        html.Div(f"{overall_score:.0f}", className="sidebar-overall")
    ], className="sidebar-item"))
    components.append(html.Div(rating, className="sidebar-rating"))
    
    return html.Div(components, className="sidebar-scores")