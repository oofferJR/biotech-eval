"""
Feature Engineering Module

This module extracts and computes relevant features from cleaned data
for use in the biotech company evaluation model.
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from data_pipeline.utils import safe_divide, estimate_success_probability, days_between, parse_number

logger = logging.getLogger(__name__)

class FeatureEngineer:
    """
    Class to extract and engineer features from cleaned biotech data.
    """
    
    def __init__(self):
        """Initialize the feature engineer."""
        pass
    
    def extract_financial_features(self, financial_data):
        """
        Extract key financial features from cleaned financial data.
        
        Args:
            financial_data: Cleaned financial data
            
        Returns:
            Dictionary of financial features
        """
        logger.info("Extracting financial features")
        
        if not financial_data:
            return {}
        
        features = {
            'ticker': financial_data.get('ticker', ''),
            'latest_filing_date': None,
            'cash_and_equivalents': None,
            'total_assets': None,
            'total_liabilities': None,
            'r_and_d_expenses': None,
            'operating_expenses': None,
            'net_loss': None,
            'cash_burn_rate_monthly': None,
            'cash_runway_months': None,
            'debt_to_asset_ratio': None,
            'r_and_d_intensity': None,
            'financial_health_score': None
        }
        
        # Get latest filing data
        latest_filing = financial_data.get('latest_filing', {})
        
        if latest_filing:
            features['latest_filing_date'] = latest_filing.get('filing_date')
            features['cash_and_equivalents'] = latest_filing.get('cash_and_equivalents')
            features['liquid_assets'] = latest_filing.get('liquid_assets')
            features['total_assets'] = latest_filing.get('total_assets')
            features['total_liabilities'] = latest_filing.get('total_liabilities')
            features['r_and_d_expenses'] = latest_filing.get('r_and_d_expenses')
            features['operating_expenses'] = latest_filing.get('operating_expenses')
            net_income = latest_filing.get('net_income', latest_filing.get('net_loss'))
            features['net_income'] = net_income
            features['net_loss'] = -net_income if net_income is not None and net_income < 0 else None
            features['cash_burn_rate_monthly'] = latest_filing.get('cash_burn_rate')
            features['cash_runway_months'] = latest_filing.get('cash_runway_months')
            features['is_cash_flow_positive'] = latest_filing.get('is_cash_flow_positive')
            
            # Calculate debt to asset ratio (0 liabilities is a valid, good value)
            if features['total_assets'] and features['total_liabilities'] is not None:
                if features['total_assets'] > 0:
                    features['debt_to_asset_ratio'] = features['total_liabilities'] / features['total_assets']

            # Calculate R&D intensity (R&D as percentage of operating expenses)
            if features['r_and_d_expenses'] is not None and features['operating_expenses']:
                if features['operating_expenses'] > 0:
                    features['r_and_d_intensity'] = features['r_and_d_expenses'] / features['operating_expenses']
        
        # Calculate financial health score (0-100)
        features['financial_health_score'] = self._calculate_financial_health_score(features)
        
        # Track filing history trends if multiple filings exist
        if len(financial_data.get('filings', [])) > 1:
            # Sort filings by date (oldest first)
            filings = sorted(financial_data.get('filings', []), key=lambda x: x.get('filing_date', ''))
            
            # Calculate trends for key metrics
            features['cash_trend'] = self._calculate_trend([f.get('cash_and_equivalents') for f in filings])
            features['r_and_d_trend'] = self._calculate_trend([f.get('r_and_d_expenses') for f in filings])
            features['burn_rate_trend'] = self._calculate_trend([f.get('cash_burn_rate') for f in filings], higher_is_better=False)
        
        return features
    
    def _calculate_financial_health_score(self, features):
        """
        Calculate a financial health score (0-100) based on key financial metrics.
        
        Args:
            features: Financial features dictionary
            
        Returns:
            Financial health score (0-100)
        """
        score = 50  # Start with neutral score
        
        # Cash runway scoring
        runway_months = features.get('cash_runway_months')
        if features.get('is_cash_flow_positive'):
            score += 30  # Self-funding: not burning cash at all
        elif runway_months is not None:
            if runway_months >= 24:
                score += 30  # Strong cash position
            elif runway_months >= 18:
                score += 20  # Good cash position
            elif runway_months >= 12:
                score += 10  # Adequate cash position
            elif runway_months >= 6:
                score -= 10  # Concerning cash position
            else:
                score -= 30  # Critical cash position
        else:
            score -= 10  # Unknown cash runway is concerning
        
        # Debt to asset ratio scoring
        debt_ratio = features.get('debt_to_asset_ratio')
        if debt_ratio is not None:
            if debt_ratio < 0.3:
                score += 10  # Low debt
            elif debt_ratio < 0.5:
                score += 0  # Moderate debt
            elif debt_ratio < 0.7:
                score -= 10  # High debt
            else:
                score -= 20  # Very high debt
        
        # R&D intensity scoring
        rd_intensity = features.get('r_and_d_intensity')
        if rd_intensity is not None:
            if rd_intensity > 0.7:
                score += 10  # High R&D focus is good for biotech
            elif rd_intensity > 0.5:
                score += 5  # Good R&D focus
        
        # Ensure score is in 0-100 range
        return max(0, min(100, score))
    
    def _calculate_trend(self, values, higher_is_better=True):
        """
        Calculate trend from a series of values.
        
        Args:
            values: List of values
            
        Returns:
            Trend information dictionary
        """
        # Filter out None values
        values = [v for v in values if v is not None]
        
        if len(values) < 2:
            return {'direction': 'stable', 'rate': 0, 'is_improving': False}
        
        # Calculate percentage changes
        changes = []
        for i in range(1, len(values)):
            if values[i-1] != 0:
                pct_change = (values[i] - values[i-1]) / abs(values[i-1])
                changes.append(pct_change)
        
        if not changes:
            return {'direction': 'stable', 'rate': 0, 'is_improving': False}
        
        # Calculate average change
        avg_change = sum(changes) / len(changes)
        
        # Determine direction
        if abs(avg_change) < 0.05:  # Less than 5% change
            direction = 'stable'
        elif avg_change > 0:
            direction = 'increasing'
        else:
            direction = 'decreasing'
        
        # Whether "up" is good depends on the metric (cash up = good, burn up = bad)
        if direction == 'stable':
            is_improving = False
        elif higher_is_better:
            is_improving = direction == 'increasing'
        else:
            is_improving = direction == 'decreasing'

        return {
            'direction': direction,
            'rate': avg_change,
            'is_improving': is_improving
        }

    # ------------------------------------------------------------------
    # Pipeline features
    # ------------------------------------------------------------------

    # Numeric rank and 0-100 maturity value for each normalized phase
    PHASE_RANK = {
        'Preclinical': 0, 'Phase 0': 0.5, 'Phase 1': 1, 'Phase 1/2': 1.5,
        'Phase 2': 2, 'Phase 2/3': 2.5, 'Phase 3': 3, 'NDA/BLA': 3.75,
        'Phase 3/4': 4, 'Phase 4': 4, 'Approved': 4,
    }
    PHASE_MATURITY = {
        'Preclinical': 5, 'Phase 0': 10, 'Phase 1': 25, 'Phase 1/2': 35,
        'Phase 2': 50, 'Phase 2/3': 65, 'Phase 3': 80, 'NDA/BLA': 95,
        'Phase 3/4': 100, 'Phase 4': 100, 'Approved': 100,
    }
    PHASE_KEY = {
        'Phase 0': 'phase_0', 'Phase 1': 'phase_1', 'Phase 1/2': 'phase_1_2',
        'Phase 2': 'phase_2', 'Phase 2/3': 'phase_2_3', 'Phase 3': 'phase_3',
        'Phase 3/4': 'phase_4', 'Phase 4': 'phase_4', 'NDA/BLA': 'nda_bla',
        'Preclinical': 'preclinical',
    }
    MARKETED_PHASES = {'Phase 4', 'Phase 3/4', 'Approved'}
    # Likelihood of approval from each phase (BIO/Informa/QLS 2011-2020
    # industry averages). Summed over a pipeline it gives the expected number
    # of future approvals, which keeps growing with pipeline depth instead of
    # topping out like a count of late-stage assets.
    PHASE_LOA = {
        'Preclinical': 0.03, 'Phase 0': 0.05, 'Phase 1': 0.08, 'Phase 1/2': 0.11,
        'Phase 2': 0.15, 'Phase 2/3': 0.35, 'Phase 3': 0.58, 'NDA/BLA': 0.91,
    }
    ACTIVE_STATUSES = {
        'recruiting', 'active, not recruiting', 'enrolling by invitation', 'not yet recruiting',
    }

    def extract_pipeline_features(self, pipeline_data, as_of=None):
        """
        Extract pipeline features from cleaned clinical-trial data.

        Produces the keys the scoring model reads: pipeline_maturity_score,
        pipeline_diversity_score, trials_by_phase, candidates_by_phase,
        drug_candidates, lead_candidates, average_trial_progress and
        days_to_next_milestone.

        Args:
            pipeline_data: Output of DataCleaner.clean_pipeline_data
            as_of: Reference date (defaults to now) - used for milestone timing

        Returns:
            Dictionary of pipeline features ({} if no data)
        """
        logger.info("Extracting pipeline features")

        if not pipeline_data:
            return {}

        as_of = as_of or datetime.now()
        trials = pipeline_data.get('trials', []) or []
        all_candidates = pipeline_data.get('drug_candidates', []) or []
        # Programs with no ongoing or recently completed trial don't count
        # toward pipeline strength or value (e.g. a drug whose Phase 3 failed).
        # Marketed products (Phase 4 / post-marketing studies) are reported
        # separately: they're the commercial business, not the pipeline, and
        # valuing them as new launches inflated rNPV.
        active = [c for c in all_candidates if c.get('is_active', True)]
        inactive = [c for c in all_candidates if not c.get('is_active', True)]
        marketed = [c for c in active if c.get('highest_phase_str') in self.MARKETED_PHASES]
        candidates = [c for c in active if c.get('highest_phase_str') not in self.MARKETED_PHASES]

        # Rank candidates: furthest phase first, then most trials
        def rank(drug):
            return (self.PHASE_RANK.get(drug.get('highest_phase_str'), 0), len(drug.get('trials', [])))
        ranked = sorted(candidates, key=rank, reverse=True)

        # Counts by phase (trials and candidates)
        trials_by_phase = {}
        for trial in trials:
            key = self.PHASE_KEY.get(trial.get('phase'), 'other')
            trials_by_phase[key] = trials_by_phase.get(key, 0) + 1

        candidates_by_phase = {}
        for drug in candidates:
            key = self.PHASE_KEY.get(drug.get('highest_phase_str'), 'other')
            candidates_by_phase[key] = candidates_by_phase.get(key, 0) + 1

        active_trials = [t for t in trials if (t.get('status') or '').lower() in self.ACTIVE_STATUSES]

        # Average progress across active trials (fall back to all trials)
        progress_pool = active_trials or trials
        progress_values = [t.get('progress') for t in progress_pool if isinstance(t.get('progress'), (int, float))]
        avg_progress = sum(progress_values) / len(progress_values) if progress_values else None

        features = {
            'company_name': pipeline_data.get('company_name', ''),
            'total_trials': len(trials),
            'active_trials': len(active_trials),
            'total_candidates': len(candidates),
            'marketed_products': [{'name': c.get('name'), 'conditions': c.get('conditions', [])[:3]} for c in marketed],
            'inactive_candidates': [
                {'name': c.get('name'), 'highest_phase_str': c.get('highest_phase_str'),
                 'last_activity': c.get('last_activity')} for c in inactive
            ],
            'lead_sponsor_trials': pipeline_data.get('lead_sponsor_trials'),
            'drug_candidates': ranked,
            'lead_candidates': ranked[:3],
            'trials_by_phase': trials_by_phase,
            'candidates_by_phase': candidates_by_phase,
            'late_stage_candidate_count': sum(
                candidates_by_phase.get(k, 0) for k in ('phase_2', 'phase_2_3', 'phase_3', 'nda_bla')
            ),
            'expected_approvals': round(sum(self.PHASE_LOA.get(c.get('highest_phase_str'), 0) for c in ranked), 2),
            'average_trial_progress': avg_progress,
            'therapeutic_areas': pipeline_data.get('therapeutic_areas', {}),
            'trials': trials,  # kept for charts / reports
            'phase_distribution': pipeline_data.get('phase_distribution', {}),
            'status_distribution': pipeline_data.get('status_distribution', {}),
            'pipeline_maturity_score': self._pipeline_maturity_score(ranked),
            'pipeline_diversity_score': self._pipeline_diversity_score(ranked, trials),
            'days_to_next_milestone': self._next_milestone(active_trials, as_of),
        }
        return features

    def _pipeline_maturity_score(self, ranked_candidates):
        """0-100: blends the most advanced asset (60%) with the top-5 average (40%)."""
        if not ranked_candidates:
            return None
        values = [self.PHASE_MATURITY.get(d.get('highest_phase_str'), 0) for d in ranked_candidates]
        top = values[:5]
        return round(0.6 * values[0] + 0.4 * (sum(top) / len(top)), 1)

    def _pipeline_diversity_score(self, candidates, trials):
        """
        0-100 based on how many distinct conditions the pipeline covers and how
        concentrated trials are in the single biggest condition.
        """
        if not candidates:
            return None
        conditions = {c.lower() for d in candidates for c in d.get('conditions', []) if c}
        breadth = min(60, 6 * len(conditions))
        size = min(25, 5 * len(candidates))

        counts = {}
        for t in trials:
            for c in t.get('conditions', []) or []:
                counts[c.lower()] = counts.get(c.lower(), 0) + 1
        concentration = (max(counts.values()) / sum(counts.values())) if counts else 1.0
        spread = 15 * (1 - concentration)

        return round(min(100, breadth + size + spread), 1)

    def _next_milestone(self, active_trials, as_of):
        """Nearest future primary completion among active trials."""
        best = None
        for t in active_trials:
            date_str = t.get('primary_completion_date') or t.get('completion_date')
            when = _parse_date(date_str)
            if when is None or when < as_of:
                continue
            days = (when - as_of).days
            if best is None or days < best['days']:
                best = {
                    'days': days,
                    'date': when.strftime('%Y-%m-%d'),
                    'trial': t.get('nct_id'),
                    'title': t.get('title'),
                    'phase': t.get('phase'),
                }
        return best

    # ------------------------------------------------------------------
    # Regulatory features
    # ------------------------------------------------------------------

    def extract_regulatory_features(self, regulatory_data, as_of=None,
                                    approval_window_years=5, warning_window_years=3):
        """
        Extract regulatory features from cleaned FDA data.

        Args:
            regulatory_data: Output of DataCleaner.clean_regulatory_data
            as_of: Reference date (defaults to now)
            approval_window_years: Look-back window for "recent" approvals
            warning_window_years: Look-back window for "recent" warning letters

        Returns:
            Dictionary of regulatory features ({} if no data)
        """
        logger.info("Extracting regulatory features")

        if not regulatory_data:
            return {}

        as_of = as_of or datetime.now()
        approval_cutoff = as_of - timedelta(days=365 * approval_window_years)
        warning_cutoff = as_of - timedelta(days=365 * warning_window_years)

        approvals = regulatory_data.get('drug_approvals', []) or []
        warnings = regulatory_data.get('warning_letters', []) or []
        recalls = regulatory_data.get('recalls', []) or []

        recent_approvals = [a for a in approvals if (_parse_date(a.get('approval_date')) or datetime.min) >= approval_cutoff]
        # Count distinct products, not every supplement for the same brand
        recent_products = {(a.get('brand_name') or a.get('application_number') or '').upper() for a in recent_approvals}
        recent_products.discard('')

        recent_warnings = [w for w in warnings if (_parse_date(w.get('date')) or datetime.min) >= warning_cutoff]
        open_recent_warnings = [w for w in recent_warnings if not w.get('is_closed')]

        holds = regulatory_data.get('clinical_holds', []) or []
        hold_cutoff = as_of - timedelta(days=365 * 3)

        def _status(h):
            return h.get('status') or ('lifted' if h.get('is_resolved') else 'open')

        active_holds = [h for h in holds if _status(h) == 'open']
        recent_lifted = [h for h in holds if _status(h) in ('lifted', 'past')
                         and (_parse_date(h.get('date_lifted') or h.get('last_mentioned') or h.get('date_placed'))
                              or datetime.min) >= hold_cutoff]
        stale_holds = [h for h in holds if _status(h) == 'stale']

        upcoming, past_pdufa = [], []
        for item in regulatory_data.get('upcoming_fda_dates', []) or []:
            when = _parse_date(item.get('date'))
            if when is None:
                continue
            # An approximate (month-only) date stays "upcoming" through that month
            horizon = as_of - timedelta(days=31) if item.get('date_approximate') else as_of
            if when >= horizon:
                upcoming.append(dict(item, days_until=max(0, (when - as_of).days)))
            else:
                past_pdufa.append(item)
        upcoming.sort(key=lambda x: x['days_until'])
        past_pdufa.sort(key=lambda x: x.get('date') or '', reverse=True)

        crls = regulatory_data.get('complete_response_letters', []) or []
        crl_cutoff = as_of - timedelta(days=365 * approval_window_years)
        recent_crls = [c for c in crls if (_parse_date(c.get('date')) or datetime.min) >= crl_cutoff]
        unresolved_recent_crls = [c for c in recent_crls if c.get('is_resolved') is False]

        serious_recalls = sum(1 for r in recalls if 'class i' == (r.get('classification') or '').strip().lower())

        # The FDA fetcher's own composite score already counts approvals,
        # warning letters, holds and CRLs, which the scoring model counts again.
        # So the profile score here only carries what the scorer does not:
        # product recalls, weighted by severity. The composite is kept for reference.
        reg_score = regulatory_data.get('regulatory_score') or {}
        fetcher_score = reg_score.get('score') if isinstance(reg_score, dict) else parse_number(reg_score)
        other_recalls = len(recalls) - serious_recalls
        recall_penalty = min(40, 15 * serious_recalls + 4 * other_recalls)
        profile_score = 70 - recall_penalty

        return {
            'company_name': regulatory_data.get('company_name', ''),
            'approval_count': len(approvals),
            'recent_approval_count': len(recent_products),
            'warning_letter_count': len(warnings),
            'recent_warning_count': len(recent_warnings),
            'open_recent_warning_count': len(open_recent_warnings),
            'recent_warnings': recent_warnings[:5],
            'clinical_hold_count': len(holds),
            'active_clinical_hold_count': len(active_holds),
            'recently_lifted_hold_count': len(recent_lifted),
            'stale_clinical_hold_count': len(stale_holds),
            'clinical_holds': holds[:10],
            'failed_sources': regulatory_data.get('failed_sources', []),
            'crl_count': len(crls),
            'recent_crl_count': len(recent_crls),
            'unresolved_recent_crl_count': len(unresolved_recent_crls),
            'latest_crl_date': max((c.get('date') or '' for c in crls), default=None) or None,
            'recall_count': len(recalls),
            'serious_recall_count': serious_recalls,
            'upcoming_fda_dates': upcoming,
            'past_pdufa_dates': past_pdufa[:10],
            'regulatory_profile_score': profile_score,
            'fda_composite_score': fetcher_score,
        }

    # ------------------------------------------------------------------
    # Market features
    # ------------------------------------------------------------------

    def extract_market_features(self, stock_data):
        """
        Extract market features (momentum, volatility, size) from cleaned stock data.

        Args:
            stock_data: Output of DataCleaner.clean_stock_data

        Returns:
            Dictionary of market features ({} if no data)
        """
        logger.info("Extracting market features")

        if not stock_data or stock_data.get('error'):
            return {}

        mm = stock_data.get('market_metrics', {}) or {}
        fm = stock_data.get('financial_metrics', {}) or {}

        history = sorted(
            (p for p in stock_data.get('price_history', []) or [] if p.get('close') is not None),
            key=lambda p: str(p.get('date', '')),
        )
        closes = pd.Series([p['close'] for p in history], dtype=float)

        # Prefer the fetcher's own change figures; fill gaps from the cleaner's
        # history-derived ones.
        price_changes = {p: mm[f'{p}_change'] for p in ('1d', '1w', '1m', '3m', '1y')
                         if mm.get(f'{p}_change') is not None}
        for period, value in (mm.get('price_changes') or {}).items():
            price_changes.setdefault(period, value)

        current_price = mm.get('current_price') or (float(closes.iloc[-1]) if len(closes) else None)
        if current_price is None:
            return {}  # no price at all (e.g. delisted / fetch failed) - treat as missing
        # The company overview has true 52-week / 200-day figures; the price
        # history from the free API tier only covers ~100 trading days.
        high_52w = fm.get('52w_high') or mm.get('52w_high')
        low_52w = fm.get('52w_low') or mm.get('52w_low')
        mm = dict(mm)
        for key in ('50d_ma', '200d_ma'):
            if mm.get(key) is None and fm.get(key) is not None:
                mm[key] = fm[key]

        features = {
            'ticker': stock_data.get('ticker', ''),
            'current_price': current_price,
            'market_cap': fm.get('market_cap', mm.get('market_cap')),
            'beta': mm.get('beta', fm.get('beta')),
            'volatility_30d': mm.get('volatility_30d'),
            'price_changes': price_changes,
            '52w_high': high_52w,
            '52w_low': low_52w,
            'pct_from_52w_high': ((current_price / high_52w - 1) * 100) if current_price and high_52w else None,
            'price_momentum': self._price_momentum(closes, mm),
            'sector': stock_data.get('sector'),
            'industry': stock_data.get('industry'),
            'price_history': history,  # kept for charts
        }

        if features['volatility_30d'] is None and len(closes) > 30:
            vol = closes.pct_change().iloc[-30:].std() * np.sqrt(252) * 100
            features['volatility_30d'] = None if pd.isna(vol) else float(vol)

        features['market_performance_score'] = self._market_performance_score(features)
        return features

    def _price_momentum(self, closes, market_metrics):
        """Moving-average based momentum flags. Missing data -> flags left as None."""
        momentum = {
            'is_uptrend': None, 'is_above_50d_ma': None, 'is_above_200d_ma': None,
            'golden_cross': False, 'death_cross': False, 'crossed_50d_ma': False,
        }
        n = len(closes)
        ma50_now = market_metrics.get('50d_ma')
        ma200_now = market_metrics.get('200d_ma')

        ma50 = closes.rolling(50).mean() if n >= 50 else None
        ma200 = closes.rolling(200).mean() if n >= 200 else None
        if ma50 is not None and ma50_now is None:
            ma50_now = float(ma50.iloc[-1])
        if ma200 is not None and ma200_now is None:
            ma200_now = float(ma200.iloc[-1])

        price = float(closes.iloc[-1]) if n else market_metrics.get('current_price')
        if price is not None and ma50_now is not None:
            momentum['is_above_50d_ma'] = price > ma50_now
        if price is not None and ma200_now is not None:
            momentum['is_above_200d_ma'] = price > ma200_now

        if n >= 20:
            ma20 = closes.rolling(20).mean()
            momentum['is_uptrend'] = bool(closes.iloc[-1] > ma20.iloc[-1] and ma20.iloc[-1] > ma20.iloc[-10])

        # Golden / death cross within the last 20 sessions
        if ma50 is not None and ma200 is not None:
            diff = (ma50 - ma200).dropna().iloc[-21:]
            if len(diff) >= 2:
                signs = np.sign(diff.values)
                for prev, cur in zip(signs[:-1], signs[1:]):
                    if prev <= 0 < cur:
                        momentum['golden_cross'], momentum['death_cross'] = True, False
                    elif prev >= 0 > cur:
                        momentum['death_cross'], momentum['golden_cross'] = True, False

        # Price crossed up through the 50d MA in the last 5 sessions
        if ma50 is not None:
            rel = (closes - ma50).dropna().iloc[-6:]
            if len(rel) >= 2:
                momentum['crossed_50d_ma'] = bool(rel.iloc[0] <= 0 < rel.iloc[-1])

        return momentum

    def _market_performance_score(self, features):
        """0-100 composite of 3m / 1y returns and distance from the 52-week high."""
        changes = features.get('price_changes', {})
        parts = []
        if changes.get('3m') is not None:
            parts.append(50 + max(-50, min(50, changes['3m'])))          # +/-50% maps to 0..100
        if changes.get('1y') is not None:
            parts.append(50 + max(-50, min(50, changes['1y'] / 2)))      # +/-100% maps to 0..100
        if features.get('pct_from_52w_high') is not None:
            parts.append(max(0, 100 + 2 * features['pct_from_52w_high']))  # 50% off highs -> 0
        if not parts:
            return None
        return round(sum(parts) / len(parts), 1)


def _parse_date(value):
    """Parse YYYY-MM-DD, YYYYMMDD, YYYY-MM or MM/DD/YYYY strings into datetime (None if not parseable)."""
    if isinstance(value, datetime):
        return value
    if not value or not isinstance(value, str):
        return None
    value = value.strip()
    # Trim ISO timestamps like "2024-05-01T00:00:00" down to the date part
    if len(value) > 10 and value[4] == '-' and value[10] in 'T ':
        value = value[:10]
    for fmt in ('%Y-%m-%d', '%Y%m%d', '%Y-%m', '%m/%d/%Y', '%B %d, %Y', '%b %d, %Y', '%Y'):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None