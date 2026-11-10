import math
"""
Biotech Company Scoring Model

This module implements the scoring system for evaluating biotech companies
based on various factors including finances, pipeline, regulatory profile,
market position, and management.
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime
import json

logger = logging.getLogger(__name__)

class BiotechScorer:
    """
    Class to calculate scores and evaluate biotech companies.
    """
    
    def __init__(self, config=None):
        """
        Initialize the biotech scoring model.
        
        Args:
            config: Configuration dictionary with scoring weights and parameters
        """
        # Default scoring weights
        self.default_weights = {
            'financial': 20,
            'pipeline': 30,
            'regulatory': 15,
            'market': 20,
            'management': 15
        }
        
        # Set weights from config or use defaults
        self.weights = dict(self.default_weights)
        if config and 'weights' in config:
            self.weights.update(config['weights'])
            
        # Normalize weights to ensure they sum to 100
        weight_sum = sum(self.weights.values())
        if weight_sum != 100:
            for key in self.weights:
                self.weights[key] = (self.weights[key] / weight_sum) * 100
                
        # Minimum share of (weighted) categories backed by data before a
        # Buy/Hold/Sell rating is given
        self.min_coverage_for_rating = (config or {}).get('min_coverage_for_rating', 0.65)
        # 'buy_sell' (default) or 'neutral' wording; see NEUTRAL_RATINGS
        self.rating_style = (config or {}).get('rating_style') or 'buy_sell'
        
        # Financial metrics thresholds
        self.financial_thresholds = {
            'cash_runway_months': {
                'excellent': 24,  # >24 months runway
                'good': 18,       # 18-24 months
                'fair': 12,       # 12-18 months
                'poor': 6,        # 6-12 months
                'critical': 0     # <6 months
            }
        }
        
        # Override thresholds from config
        if config and 'financial' in config:
            for key, value in config['financial'].items():
                if key in self.financial_thresholds:
                    self.financial_thresholds[key].update(value)
    
    def score_company(self, company_data):
        """
        Calculate overall score for a biotech company.
        
        Args:
            company_data: Complete company data dictionary
            
        Returns:
            Scoring results dictionary
        """
        logger.info(f"Scoring company: {company_data.get('name', company_data.get('ticker', 'Unknown'))}")
        
        # Initialize scores dictionary
        scores = {
            'company_name': company_data.get('name', ''),
            'ticker': company_data.get('ticker', ''),
            'scores': {},
            'category_scores': {},
            'qualitative_assessment': {},
            'strengths': [],
            'weaknesses': [],
            'opportunities': [],
            'threats': [],
            'score_date': datetime.now().isoformat()
        }
        
        # Score each category
        try:
            # Financial score
            financial_score = self._score_financial(company_data.get('financial', {}))
            scores['category_scores']['financial'] = financial_score
            
            # Pipeline score
            pipeline_score = self._score_pipeline(company_data.get('pipeline', {}))
            scores['category_scores']['pipeline'] = pipeline_score
            
            # Regulatory score
            regulatory_score = self._score_regulatory(company_data.get('regulatory', {}))
            scores['category_scores']['regulatory'] = regulatory_score
            
            # Market score
            market_score = self._score_market(company_data.get('market', {}))
            scores['category_scores']['market'] = market_score
            
            # Management score - placeholder for actual management assessment
            # In a real implementation, this would analyze management team data
            management_score = self._score_management(company_data.get('management', {}))
            scores['category_scores']['management'] = management_score
            
            # Calculate weighted overall score. Categories with no data are left
            # out and the remaining weights re-normalized, so a missing source
            # (e.g. no market data API key) doesn't count as a score of zero.
            scored = {c: i for c, i in scores['category_scores'].items() if i.get('has_data', True)}
            available_weight = sum(self.weights.get(c, 0) for c in scored)
            overall_score = 0
            for category, score_info in scores['category_scores'].items():
                if category not in scored or available_weight == 0:
                    scores['scores'][category] = None
                    continue
                weight = self.weights.get(category, 0) * 100 / available_weight
                weighted_score = (score_info.get('score', 0) * weight) / 100
                overall_score += weighted_score
                scores['scores'][category] = weighted_score
            
            scores['overall_score'] = overall_score
            scores['data_coverage'] = available_weight / sum(self.weights.values()) if self.weights else 0
            scores['missing_categories'] = [c for c in scores['category_scores'] if c not in scored]
            
            # Determine score rating. With too little of the model backed by
            # real data, a Buy/Sell call would mostly reflect defaults.
            scores['rating'] = self._determine_rating(overall_score)
            if scores['data_coverage'] < self.min_coverage_for_rating:
                scores['rating'] = 'Insufficient Data'
            # rating_signal keeps the canonical tier (for colors and sorting);
            # rating is what's shown, in the configured wording
            scores['rating_signal'] = scores['rating']
            if self.rating_style == 'neutral':
                scores['rating'] = self.NEUTRAL_RATINGS.get(scores['rating'], scores['rating'])
            
            # Generate SWOT analysis
            scores['strengths'] = self._identify_strengths(scores)
            scores['weaknesses'] = self._identify_weaknesses(scores)
            scores['opportunities'] = self._identify_opportunities(company_data, scores)
            scores['threats'] = self._identify_threats(company_data, scores)
            
            # Generate qualitative assessment
            scores['qualitative_assessment'] = self._generate_qualitative_assessment(company_data, scores)
            
        except Exception as e:
            logger.error(f"Error scoring company: {str(e)}")
            scores['error'] = str(e)
        
        return scores
    
    def _score_financial(self, financial_data):
        """
        Score company's financial health.
        
        Args:
            financial_data: Financial features dictionary
            
        Returns:
            Financial score information
        """
        score_info = {
            'score': 0,
            'factors': [],
            'explanation': ''
        }
        
        if not financial_data:
            score_info['has_data'] = False
            score_info['explanation'] = "Insufficient financial data for scoring."
            return score_info
        
        base_score = 50  # Start with neutral score
        factors = []
        
        # Check cash runway
        runway_months = financial_data.get('cash_runway_months')
        if financial_data.get('is_cash_flow_positive'):
            base_score += 30
            factors.append("Cash-flow positive - operations are self-funding (+30)")
        elif runway_months is not None:
            thresholds = self.financial_thresholds['cash_runway_months']
            
            if runway_months >= thresholds['excellent']:
                base_score += 30
                factors.append(f"Strong cash position with {runway_months:.1f} months runway (+30)")
            elif runway_months >= thresholds['good']:
                base_score += 20
                factors.append(f"Good cash position with {runway_months:.1f} months runway (+20)")
            elif runway_months >= thresholds['fair']:
                base_score += 10
                factors.append(f"Adequate cash position with {runway_months:.1f} months runway (+10)")
            elif runway_months >= thresholds['poor']:
                base_score -= 10
                factors.append(f"Concerning cash position with only {runway_months:.1f} months runway (-10)")
            else:
                base_score -= 30
                factors.append(f"Critical cash position with only {runway_months:.1f} months runway (-30)")
        else:
            factors.append("No cash runway data available (0)")
        
        # Check R&D intensity
        rd_intensity = financial_data.get('r_and_d_intensity')
        if rd_intensity is not None:
            if rd_intensity > 0.7:
                base_score += 10
                factors.append(f"Strong R&D focus with {rd_intensity:.1%} of expenses in R&D (+10)")
            elif rd_intensity > 0.5:
                base_score += 5
                factors.append(f"Good R&D focus with {rd_intensity:.1%} of expenses in R&D (+5)")
            elif rd_intensity < 0.3:
                base_score -= 5
                factors.append(f"Low R&D focus with only {rd_intensity:.1%} of expenses in R&D (-5)")
        
        # Check debt ratio
        debt_ratio = financial_data.get('debt_to_asset_ratio')
        if debt_ratio is not None:
            if debt_ratio < 0.3:
                base_score += 10
                factors.append(f"Low debt ratio at {debt_ratio:.2f} (+10)")
            elif debt_ratio < 0.5:
                base_score += 5
                factors.append(f"Moderate debt ratio at {debt_ratio:.2f} (+5)")
            elif debt_ratio > 0.7:
                base_score -= 15
                factors.append(f"High debt ratio at {debt_ratio:.2f} (-15)")
            elif debt_ratio > 0.5:
                base_score -= 5
                factors.append(f"Elevated debt ratio at {debt_ratio:.2f} (-5)")
        
        # Check financial trends
        if 'cash_trend' in financial_data:
            trend = financial_data['cash_trend']
            if trend.get('direction') == 'increasing':
                base_score += 10
                factors.append(f"Increasing cash trend (+10)")
            elif trend.get('direction') == 'decreasing':
                base_score -= 10
                factors.append(f"Decreasing cash trend (-10)")
        
        if 'burn_rate_trend' in financial_data:
            trend = financial_data['burn_rate_trend']
            if trend.get('direction') == 'decreasing':
                base_score += 10
                factors.append(f"Improving (decreasing) burn rate trend (+10)")
            elif trend.get('direction') == 'increasing':
                base_score -= 10
                factors.append(f"Worsening (increasing) burn rate trend (-10)")
        
        # Check if we have a health score from the feature extractor
        if 'financial_health_score' in financial_data:
            # Use this score but give it only 50% weight
            health_score = financial_data['financial_health_score']
            base_score = (base_score + health_score) / 2
            factors.append(f"Financial health score: {health_score}")
        
        # Ensure score is in 0-100 range
        final_score = max(0, min(100, base_score))
        
        # Prepare result
        score_info['score'] = final_score
        score_info['factors'] = factors
        
        # Generate explanation
        if final_score >= 80:
            explanation = "Strong financial position with solid cash runway and healthy balance sheet."
        elif final_score >= 60:
            explanation = "Good financial position, though some aspects could be improved."
        elif final_score >= 40:
            explanation = "Adequate financial position, but with notable concerns."
        elif final_score >= 20:
            explanation = "Weak financial position with significant concerns about sustainability."
        else:
            explanation = "Critical financial position with urgent need for additional funding."
        
        score_info['explanation'] = explanation
        
        return score_info
    
    def _score_pipeline(self, pipeline_data):
        """
        Score company's drug pipeline.
        
        Args:
            pipeline_data: Pipeline features dictionary
            
        Returns:
            Pipeline score information
        """
        score_info = {
            'score': 0,
            'factors': [],
            'explanation': ''
        }
        
        if not pipeline_data:
            score_info['has_data'] = False
            score_info['explanation'] = "Insufficient pipeline data for scoring."
            return score_info
        
        # Bounded components that add up to at most 100, so a score of 100
        # takes a deep, mature, diverse pipeline rather than a handful of
        # late-stage assets (the old stepped bonuses saturated at ~8 assets).
        base_score = 0
        factors = []

        # Maturity (0-25)
        maturity_score = pipeline_data.get('pipeline_maturity_score')
        if maturity_score is not None:
            points = 0.25 * maturity_score
            base_score += points
            factors.append(f"Pipeline maturity {maturity_score:.0f}/100 (+{points:.1f})")

        # Depth (0-45): expected number of future approvals, log-scaled so
        # 1 -> 14, 2 -> 22, 4 -> 33, 8+ -> 45
        total_candidates = len(pipeline_data.get('drug_candidates', []))
        late_stage_count = pipeline_data.get('late_stage_candidate_count')
        if late_stage_count is None:
            trials_by_phase = pipeline_data.get('trials_by_phase', {})
            late_stage_count = sum(trials_by_phase.get(k, 0) for k in ('phase_2', 'phase_2_3', 'phase_3', 'nda_bla'))
        expected = pipeline_data.get('expected_approvals')
        if expected is None:
            expected = 0.35 * late_stage_count + 0.08 * max(0, total_candidates - late_stage_count)
        depth = 45 * min(1.0, math.log2(1 + expected) / math.log2(9))
        base_score += depth
        factors.append(f"{total_candidates} active candidates, ~{expected:.1f} expected approvals (+{depth:.1f})")

        # Diversity (0-15)
        diversity_score = pipeline_data.get('pipeline_diversity_score')
        if diversity_score is not None:
            points = 0.15 * diversity_score
            base_score += points
            factors.append(f"Diversity {diversity_score:.0f}/100 (+{points:.1f})")
            if diversity_score < 30:
                base_score -= 5
                factors.append("Concentrated in few indications (-5)")

        # Lead asset (0-10)
        lead_candidates = pipeline_data.get('lead_candidates', [])
        if lead_candidates:
            lead_phase = lead_candidates[0].get('highest_phase_str')
            if lead_phase in ('Phase 3', 'NDA/BLA'):
                base_score += 10
                factors.append("Lead candidate in Phase 3 or regulatory review (+10)")
            elif lead_phase in ('Phase 2', 'Phase 2/3'):
                base_score += 5
                factors.append("Lead candidate in Phase 2 (+5)")

        # Execution (0-5)
        avg_progress = pipeline_data.get('average_trial_progress')
        if avg_progress is not None and avg_progress > 70:
            base_score += 5
            factors.append("Trials well advanced toward readout (+5)")

        # Concentration risk
        if late_stage_count == 0:
            base_score -= 10
            factors.append("No late-stage candidates (Phase 2+) (-10)")
        if total_candidates <= 1:
            base_score -= 15
            factors.append(f"Single-asset pipeline ({total_candidates} candidate) (-15)")

        # Ensure score is in 0-100 range
        final_score = max(0, min(100, base_score))
        
        # Prepare result
        score_info['score'] = final_score
        score_info['factors'] = factors
        
        # Generate explanation
        if final_score >= 80:
            explanation = "Strong pipeline with multiple late-stage candidates and good diversity."
        elif final_score >= 60:
            explanation = "Solid pipeline with promising candidates, though some improvement areas exist."
        elif final_score >= 40:
            explanation = "Adequate pipeline but lacking either late-stage candidates or diversity."
        elif final_score >= 20:
            explanation = "Weak pipeline with significant concerns about maturity and diversity."
        else:
            explanation = "Critically limited pipeline with few candidates and early development stages."
        
        score_info['explanation'] = explanation
        
        return score_info
    
    def _score_regulatory(self, regulatory_data):
        """
        Score company's regulatory compliance and interactions.
        
        Args:
            regulatory_data: Regulatory features dictionary
            
        Returns:
            Regulatory score information
        """
        score_info = {
            'score': 0,
            'factors': [],
            'explanation': ''
        }
        
        if not regulatory_data:
            score_info['has_data'] = False
            score_info['explanation'] = "Insufficient regulatory data for scoring."
            return score_info
        
        base_score = 50  # Start with neutral score
        factors = []
        
        # Check regulatory profile score
        profile_score = regulatory_data.get('regulatory_profile_score')
        if profile_score is not None:
            # Weight this heavily
            weighted_profile = profile_score * 0.6  # 60% weight
            base_score = base_score * 0.4 + weighted_profile  # 40% original + 60% profile
            factors.append(f"Regulatory profile score: {profile_score:.1f}")
        
        # Check recent approvals
        approval_count = regulatory_data.get('recent_approval_count', 0)
        if approval_count > 0:
            points = min(30, approval_count * 10)
            base_score += points
            factors.append(f"{approval_count} recent drug approvals (+{points})")
        
        # Warning letters (last 3 years). A close-out letter means FDA
        # confirmed the issues were fixed, so those weigh less.
        warning_count = regulatory_data.get('recent_warning_count', 0) or 0
        if warning_count > 0:
            open_count = regulatory_data.get('open_recent_warning_count', warning_count) or 0
            closed_count = warning_count - open_count
            points = min(30, open_count * 10 + closed_count * 4)
            base_score -= points
            detail = f"{open_count} open" + (f", {closed_count} closed out" if closed_count else "")
            factors.append(f"{warning_count} recent FDA warning letters ({detail}) (-{points})")

        # Clinical holds: an active hold stops a program; a lifted one is a
        # past delay; a 'stale' one hasn't been mentioned in 18 months.
        if 'active_clinical_hold_count' in regulatory_data:
            active = regulatory_data.get('active_clinical_hold_count', 0) or 0
            lifted = regulatory_data.get('recently_lifted_hold_count', 0) or 0
            stale = regulatory_data.get('stale_clinical_hold_count', 0) or 0
            points = min(40, 20 * active) + min(10, 5 * lifted) + min(6, 3 * stale)
            if points:
                base_score -= points
                parts = [f"{n} {label}" for n, label in ((active, 'active'), (lifted, 'recently lifted'),
                                                       (stale, 'unconfirmed/stale')) if n]
                factors.append(f"Clinical holds: {', '.join(parts)} (-{points})")
        else:
            hold_count = regulatory_data.get('clinical_hold_count', 0)
            if hold_count > 0:
                points = min(40, hold_count * 20)
                base_score -= points
                factors.append(f"{hold_count} clinical holds (-{points})")
        
        # Check Complete Response Letters. A recent CRL on an application that
        # is still unapproved is a real setback; an old one that was later
        # approved is mostly history.
        crl_count = regulatory_data.get('crl_count', 0)
        if 'unresolved_recent_crl_count' in regulatory_data:
            unresolved = regulatory_data.get('unresolved_recent_crl_count', 0)
            other = max(0, crl_count - unresolved)
            points = min(40, unresolved * 15 + other * 3)
            if points:
                base_score -= points
                detail = f"{unresolved} recent unresolved" + (f", {other} older/resolved" if other else "")
                factors.append(f"Complete Response Letters: {detail} (-{points})")
        elif crl_count > 0:
            points = min(40, crl_count * 20)
            base_score -= points
            factors.append(f"{crl_count} Complete Response Letters (-{points})")
        
        # Check upcoming FDA dates - positive for having them
        upcoming_dates = regulatory_data.get('upcoming_fda_dates', [])
        if upcoming_dates:
            base_score += 10
            factors.append(f"{len(upcoming_dates)} upcoming FDA decision dates (+10)")
        
        # Ensure score is in 0-100 range
        final_score = max(0, min(100, base_score))
        
        # Prepare result
        score_info['score'] = final_score
        score_info['factors'] = factors
        
        # Generate explanation
        if final_score >= 80:
            explanation = "Excellent regulatory profile with strong track record of approvals and minimal issues."
        elif final_score >= 60:
            explanation = "Good regulatory standing with manageable compliance concerns."
        elif final_score >= 40:
            explanation = "Adequate regulatory profile, though some notable issues exist."
        elif final_score >= 20:
            explanation = "Concerning regulatory issues that could impact development timelines and approvals."
        else:
            explanation = "Significant regulatory problems indicating serious compliance or development issues."
        
        score_info['explanation'] = explanation
        
        return score_info
    
    def _score_market(self, market_data):
        """
        Score company's market position and competitive landscape.
        
        Args:
            market_data: Market features dictionary
            
        Returns:
            Market score information
        """
        score_info = {
            'score': 0,
            'factors': [],
            'explanation': ''
        }
        
        if not market_data:
            score_info['has_data'] = False
            score_info['explanation'] = "Insufficient market data for scoring."
            return score_info
        
        base_score = 50  # Start with neutral score
        factors = []
        
        # Check market performance score
        performance_score = market_data.get('market_performance_score')
        if performance_score is not None:
            # Weight this moderately
            weighted_performance = performance_score * 0.4  # 40% weight
            base_score = base_score * 0.6 + weighted_performance  # 60% original + 40% performance
            factors.append(f"Market performance score: {performance_score:.1f}")
        
        # Check market cap
        market_cap = market_data.get('market_cap')
        if market_cap is not None:
            if market_cap > 10e9:  # $10B+
                base_score += 15
                factors.append("Large cap biotech with strong market presence (+15)")
            elif market_cap > 1e9:  # $1B+
                base_score += 10
                factors.append("Mid cap biotech with established market presence (+10)")
            elif market_cap < 100e6:  # <$100M
                base_score -= 10
                factors.append("Micro cap biotech with limited market presence (-10)")
        
        # Check price momentum
        momentum = market_data.get('price_momentum', {})
        if momentum.get('is_uptrend'):
            base_score += 10
            factors.append("Positive price momentum/uptrend (+10)")
        
        if momentum.get('is_above_50d_ma') and momentum.get('is_above_200d_ma'):
            base_score += 10
            factors.append("Price above both 50-day and 200-day moving averages (+10)")
        elif momentum.get('is_above_50d_ma') is False and momentum.get('is_above_200d_ma') is False:
            base_score -= 10
            factors.append("Price below both 50-day and 200-day moving averages (-10)")
        
        if momentum.get('golden_cross'):
            base_score += 15
            factors.append("Recent golden cross (50-day MA crossed above 200-day MA) (+15)")
        elif momentum.get('death_cross'):
            base_score -= 15
            factors.append("Recent death cross (50-day MA crossed below 200-day MA) (-15)")
        
        # Check recent price changes
        price_changes = market_data.get('price_changes', {})
        
        if price_changes.get('3m') is not None:
            change_3m = price_changes.get('3m')
            if change_3m > 20:
                base_score += 10
                factors.append(f"Strong 3-month price performance: +{change_3m:.1f}% (+10)")
            elif change_3m < -20:
                base_score -= 10
                factors.append(f"Weak 3-month price performance: {change_3m:.1f}% (-10)")
        
        # Check volatility
        volatility = market_data.get('volatility_30d')
        if volatility is not None:
            if volatility > 70:
                base_score -= 10
                factors.append(f"Extremely high volatility: {volatility:.1f}% (-10)")
            elif volatility > 50:
                base_score -= 5
                factors.append(f"High volatility: {volatility:.1f}% (-5)")
        
        # Ensure score is in 0-100 range
        final_score = max(0, min(100, base_score))
        
        # Prepare result
        score_info['score'] = final_score
        score_info['factors'] = factors
        
        # Generate explanation
        if final_score >= 80:
            explanation = "Strong market position with positive price momentum and investor confidence."
        elif final_score >= 60:
            explanation = "Good market standing with generally positive investor perception."
        elif final_score >= 40:
            explanation = "Neutral market position with mixed investor sentiment."
        elif final_score >= 20:
            explanation = "Weak market position with negative price trends and investor concerns."
        else:
            explanation = "Poor market position with significant negative investor sentiment."
        
        score_info['explanation'] = explanation
        
        return score_info
    
    def _score_management(self, management_data):
        """
        Score company's management team (placeholder).
        
        Args:
            management_data: Management team data dictionary
            
        Returns:
            Management score information
        """
        score_info = {
            'score': 50,  # Default neutral score
            'factors': ["Management score is a placeholder - actual assessment would require management team data"],
            'explanation': "Management team assessment requires executive backgrounds and company history data."
        }
        
        # In a real implementation, this would analyze:
        # - Executive experience in drug development
        # - Track record of previous approvals
        # - Industry reputation
        # - Stability of leadership team
        # - Quality of scientific advisors
        
        return score_info
    
    # Descriptive tiers for audiences where buy/sell calls on named stocks are
    # regulated (UK/EU) or simply not wanted.
    NEUTRAL_RATINGS = {
        'Strong Buy': 'Very Strong', 'Buy': 'Strong', 'Moderate Buy': 'Above Average', 'Hold': 'Average',
        'Moderate Sell': 'Below Average', 'Sell': 'Weak', 'Strong Sell': 'Very Weak',
    }

    def _determine_rating(self, score):
        """
        Determine rating category based on score.
        
        Args:
            score: Overall numerical score
            
        Returns:
            Rating category
        """
        if score >= 85:
            return "Strong Buy"
        elif score >= 70:
            return "Buy"
        elif score >= 55:
            return "Moderate Buy"
        elif score >= 45:
            return "Hold"
        elif score >= 30:
            return "Moderate Sell"
        elif score >= 15:
            return "Sell"
        else:
            return "Strong Sell"
    
    def _identify_strengths(self, scores):
        """
        Identify key strengths from scoring results.
        
        Args:
            scores: Scoring results dictionary
            
        Returns:
            List of strengths
        """
        strengths = []
        
        # Look for high category scores
        for category, score_info in scores.get('category_scores', {}).items():
            if score_info.get('score', 0) >= 70:
                # Extract top factors for this category
                top_factors = [f for f in score_info.get('factors', []) if '(+' in f][:2]
                
                if top_factors:
                    strengths.extend(top_factors)
                else:
                    # If no specific factors found, use generic strength
                    if category == 'financial':
                        strengths.append("Strong financial position")
                    elif category == 'pipeline':
                        strengths.append("Promising drug pipeline")
                    elif category == 'regulatory':
                        strengths.append("Positive regulatory track record")
                    elif category == 'market':
                        strengths.append("Favorable market position")
                    elif category == 'management':
                        strengths.append("Experienced management team")
        
        return strengths[:5]  # Limit to top 5 strengths
    
    def _identify_weaknesses(self, scores):
        """
        Identify key weaknesses from scoring results.
        
        Args:
            scores: Scoring results dictionary
            
        Returns:
            List of weaknesses
        """
        weaknesses = []
        
        # Look for low category scores
        for category, score_info in scores.get('category_scores', {}).items():
            if score_info.get('has_data', True) and score_info.get('score', 0) <= 40:
                # Extract bottom factors for this category
                bottom_factors = [f for f in score_info.get('factors', []) if '(-' in f][:2]
                
                if bottom_factors:
                    weaknesses.extend(bottom_factors)
                else:
                    # If no specific factors found, use generic weakness
                    if category == 'financial':
                        weaknesses.append("Weak financial position")
                    elif category == 'pipeline':
                        weaknesses.append("Limited drug pipeline")
                    elif category == 'regulatory':
                        weaknesses.append("Regulatory challenges")
                    elif category == 'market':
                        weaknesses.append("Poor market performance")
                    elif category == 'management':
                        weaknesses.append("Inexperienced management team")
        
        return weaknesses[:5]  # Limit to top 5 weaknesses
    
    def _identify_opportunities(self, company_data, scores):
        """
        Identify key opportunities from company data.
        
        Args:
            company_data: Complete company data
            scores: Scoring results dictionary
            
        Returns:
            List of opportunities
        """
        opportunities = []
        
        # Check pipeline data for near-term catalysts
        pipeline = company_data.get('pipeline', {})
        days_to_milestone = pipeline.get('days_to_next_milestone')
        
        if days_to_milestone and days_to_milestone.get('days') < 180:
            opportunities.append(
                f"Near-term catalyst: {days_to_milestone.get('trial')} results in {days_to_milestone.get('days')} days"
            )
        
        # Check for upcoming regulatory decisions
        regulatory = company_data.get('regulatory', {})
        upcoming_fda_dates = regulatory.get('upcoming_fda_dates', [])
        
        if upcoming_fda_dates:
            for date_item in upcoming_fda_dates[:2]:
                opportunities.append(
                    f"Upcoming {date_item.get('event_type', 'FDA decision')} for {date_item.get('drug_name', 'drug candidate')}"
                )
        
        # Check for lead candidates in late-stage development
        lead_candidates = pipeline.get('lead_candidates', [])
        for candidate in lead_candidates[:2]:
            if candidate.get('highest_phase_str') in ['Phase 3', 'NDA/BLA']:
                opportunities.append(
                    f"Potential near-term approval for {candidate.get('name', 'lead candidate')}"
                )
        
        # Check financial runway for fundraising opportunities
        financial = company_data.get('financial', {})
        runway_months = financial.get('cash_runway_months')
        
        if runway_months and 6 <= runway_months <= 12:
            opportunities.append("Potential financing opportunity while runway is still adequate")
        
        # Check market trends
        market = company_data.get('market', {})
        momentum = market.get('price_momentum', {})
        
        if momentum.get('crossed_50d_ma'):
            opportunities.append("Potential price momentum following recent 50-day moving average crossing")
        
        # Generic opportunities if few specific ones found
        if len(opportunities) < 3:
            opportunities.append("Potential for strategic partnerships or licensing deals")
            opportunities.append("Opportunity for pipeline expansion through acquisitions")
        
        return opportunities[:5]  # Limit to top 5 opportunities
    
    def _identify_threats(self, company_data, scores):
        """
        Identify key threats from company data.
        
        Args:
            company_data: Complete company data
            scores: Scoring results dictionary
            
        Returns:
            List of threats
        """
        threats = []
        
        # Check financial runway for cash concerns
        financial = company_data.get('financial', {})
        runway_months = financial.get('cash_runway_months')
        
        if runway_months and runway_months < 12:
            threats.append(f"Limited cash runway of only {runway_months:.1f} months")
        
        # Check pipeline for risks
        pipeline = company_data.get('pipeline', {})
        drug_candidates = pipeline.get('drug_candidates', [])
        
        if len(drug_candidates) <= 2:
            threats.append("High dependency on limited number of drug candidates")
        
        # Calculate pipeline diversity to check for concentration risk
        diversity_score = pipeline.get('pipeline_diversity_score')
        if diversity_score and diversity_score < 30:
            threats.append("High concentration risk due to limited pipeline diversity")
        
        # Check regulatory issues
        regulatory = company_data.get('regulatory', {})
        if regulatory.get('clinical_hold_count', 0) > 0:
            threats.append("Development delays due to clinical holds")
        
        if regulatory.get('warning_letter_count', 0) > 0:
            threats.append("Regulatory compliance issues flagged by FDA")
        
        # Check market risks
        market = company_data.get('market', {})
        momentum = market.get('price_momentum', {})
        
        if momentum.get('death_cross'):
            threats.append("Bearish technical indicator (death cross) suggests potential further price decline")
        
        volatility = market.get('volatility_30d')
        if volatility and volatility > 70:
            threats.append(f"Extremely high stock volatility ({volatility:.1f}%) increases investment risk")
        
        # Generic threats if few specific ones found
        if len(threats) < 3:
            threats.append("Competitive pressures from similar drugs in development")
            threats.append("Risk of clinical trial failures")
            threats.append("Potential for regulatory delays in approvals")
        
        return threats[:5]  # Limit to top 5 threats
    
    def _generate_qualitative_assessment(self, company_data, scores):
        """
        Generate qualitative assessment based on scores and data.
        
        Args:
            company_data: Complete company data
            scores: Scoring results dictionary
            
        Returns:
            Qualitative assessment dictionary
        """
        assessment = {
            'summary': "",
            'financial_outlook': "",
            'pipeline_outlook': "",
            'regulatory_outlook': "",
            'market_outlook': "",
            'investment_thesis': ""
        }
        
        # Generate summary based on overall score
        overall_score = scores.get('overall_score', 0)
        rating = scores.get('rating', 'Hold')
        
        company_name = company_data.get('name', '') or company_data.get('ticker', 'The company')
        
        if overall_score >= 70:
            assessment['summary'] = (
                f"{company_name} shows strong performance across key biotech metrics, "
                f"particularly in {self._get_top_category(scores)} and {self._get_second_category(scores)}. "
                f"With an overall score of {overall_score:.1f}/100, our model rates it as '{rating}'."
            )
        elif overall_score >= 50:
            assessment['summary'] = (
                f"{company_name} demonstrates adequate performance in biotech evaluation metrics, "
                f"with strengths in {self._get_top_category(scores)} but weaknesses in {self._get_bottom_category(scores)}. "
                f"With an overall score of {overall_score:.1f}/100, our model rates it as '{rating}'."
            )
        else:
            assessment['summary'] = (
                f"{company_name} shows concerning performance in key biotech metrics, "
                f"particularly in {self._get_bottom_category(scores)} and {self._get_second_bottom_category(scores)}. "
                f"With an overall score of {overall_score:.1f}/100, our model rates it as '{rating}'."
            )
        
        # Generate individual outlooks
        financial_score = scores.get('category_scores', {}).get('financial', {}).get('score', 0)
        pipeline_score = scores.get('category_scores', {}).get('pipeline', {}).get('score', 0)
        regulatory_score = scores.get('category_scores', {}).get('regulatory', {}).get('score', 0)
        market_score = scores.get('category_scores', {}).get('market', {}).get('score', 0)
        
        # Financial outlook
        if financial_score >= 70:
            assessment['financial_outlook'] = scores.get('category_scores', {}).get('financial', {}).get('explanation', 
                "Strong financial position with sufficient runway to fund operations and development.")
        elif financial_score >= 40:
            assessment['financial_outlook'] = scores.get('category_scores', {}).get('financial', {}).get('explanation',
                "Adequate financial position but may need additional funding in the medium term.")
        else:
            assessment['financial_outlook'] = scores.get('category_scores', {}).get('financial', {}).get('explanation',
                "Concerning financial position with limited runway, likely requiring near-term funding.")
        
        # Pipeline outlook
        if pipeline_score >= 70:
            assessment['pipeline_outlook'] = scores.get('category_scores', {}).get('pipeline', {}).get('explanation',
                "Robust pipeline with multiple promising candidates in late-stage development.")
        elif pipeline_score >= 40:
            assessment['pipeline_outlook'] = scores.get('category_scores', {}).get('pipeline', {}).get('explanation',
                "Decent pipeline with some promising candidates but facing typical development risks.")
        else:
            assessment['pipeline_outlook'] = scores.get('category_scores', {}).get('pipeline', {}).get('explanation',
                "Limited pipeline with significant concentration risk or early-stage focus.")
        
        # Regulatory outlook
        if regulatory_score >= 70:
            assessment['regulatory_outlook'] = scores.get('category_scores', {}).get('regulatory', {}).get('explanation',
                "Strong regulatory track record with no significant compliance issues.")
        elif regulatory_score >= 40:
            assessment['regulatory_outlook'] = scores.get('category_scores', {}).get('regulatory', {}).get('explanation',
                "Adequate regulatory standing with manageable compliance requirements.")
        else:
            assessment['regulatory_outlook'] = scores.get('category_scores', {}).get('regulatory', {}).get('explanation',
                "Concerning regulatory issues that may impact development timelines and approvals.")
        
        # Market outlook
        if market_score >= 70:
            assessment['market_outlook'] = scores.get('category_scores', {}).get('market', {}).get('explanation',
                "Positive market perception with strong investor confidence and price momentum.")
        elif market_score >= 40:
            assessment['market_outlook'] = scores.get('category_scores', {}).get('market', {}).get('explanation',
                "Neutral market sentiment with typical biotech sector volatility.")
        else:
            assessment['market_outlook'] = scores.get('category_scores', {}).get('market', {}).get('explanation',
                "Negative market perception with poor price performance and investor concerns.")
        
        # Investment thesis
        if overall_score >= 70:
            assessment['investment_thesis'] = (
                f"{company_name} represents a compelling investment opportunity in the biotech sector. "
                f"With {self._highlight_strength(scores)}, the company is well-positioned for growth. "
                f"Key catalysts include {self._highlight_opportunity(scores)}. "
                f"While {self._highlight_threat(scores)}, the overall risk-reward profile appears favorable."
            )
        elif overall_score >= 50:
            assessment['investment_thesis'] = (
                f"{company_name} offers a balanced risk-reward profile for biotech investors. "
                f"Key strengths include {self._highlight_strength(scores)}, but investors should monitor {self._highlight_weakness(scores)}. "
                f"Near-term opportunities include {self._highlight_opportunity(scores)}, though {self._highlight_threat(scores)} poses risk."
            )
        else:
            assessment['investment_thesis'] = (
                f"{company_name} presents significant investment risks in the current evaluation. "
                f"Major concerns include {self._highlight_weakness(scores)} and {self._highlight_threat(scores)}. "
                f"While {self._highlight_opportunity(scores)} could provide some upside, the overall risk level appears high "
                f"relative to potential rewards."
            )
        
        return assessment
    
    def _get_top_category(self, scores):
        """Get the highest scoring category."""
        categories = {k: v for k, v in scores.get('category_scores', {}).items() if v.get('has_data', True)}
        if not categories:
            return "pipeline"
            
        top_category = max(categories.items(), key=lambda x: x[1].get('score', 0))[0]
        return top_category
    
    def _get_second_category(self, scores):
        """Get the second highest scoring category."""
        categories = {k: v for k, v in scores.get('category_scores', {}).items() if v.get('has_data', True)}
        if len(categories) < 2:
            return "financial stability"
            
        sorted_categories = sorted(categories.items(), key=lambda x: x[1].get('score', 0), reverse=True)
        return sorted_categories[1][0]
    
    def _get_bottom_category(self, scores):
        """Get the lowest scoring category."""
        categories = {k: v for k, v in scores.get('category_scores', {}).items() if v.get('has_data', True)}
        if not categories:
            return "financial stability"
            
        bottom_category = min(categories.items(), key=lambda x: x[1].get('score', 0))[0]
        return bottom_category
    
    def _get_second_bottom_category(self, scores):
        """Get the second lowest scoring category."""
        categories = {k: v for k, v in scores.get('category_scores', {}).items() if v.get('has_data', True)}
        if len(categories) < 2:
            return "pipeline diversity"
            
        sorted_categories = sorted(categories.items(), key=lambda x: x[1].get('score', 0))
        return sorted_categories[1][0]
    
    def _highlight_strength(self, scores):
        """Get a key strength to highlight."""
        strengths = scores.get('strengths', [])
        if strengths:
            return strengths[0]
        return "its promising pipeline assets"
    
    def _highlight_weakness(self, scores):
        """Get a key weakness to highlight."""
        weaknesses = scores.get('weaknesses', [])
        if weaknesses:
            return weaknesses[0]
        return "financial runway limitations"
    
    def _highlight_opportunity(self, scores):
        """Get a key opportunity to highlight."""
        opportunities = scores.get('opportunities', [])
        if opportunities:
            return opportunities[0]
        return "potential clinical trial results"
    
    def _highlight_threat(self, scores):
        """Get a key threat to highlight."""
        threats = scores.get('threats', [])
        if threats:
            return threats[0]
        return "clinical development risks remain"