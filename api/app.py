"""
Read-only HTTP API over stored evaluations.

    python -m api                  # serves on http://127.0.0.1:8000 (docs at /docs)

Endpoints (all GET):
    /health
    /v1/companies                         ranked list with overall score and rating
    /v1/companies/{ticker}                summary: scores by category, key metrics, sources
    /v1/companies/{ticker}/scores         full scoring detail (factors, SWOT)
    /v1/companies/{ticker}/catalysts      upcoming PDUFA / advisory committee / readouts
    /v1/catalysts                         watchlist calendar (?days=, ?event_type=, ?ticker=)
    /v1/catalysts.ics                     same, as an iCalendar feed

Auth: set BIOTECH_API_KEYS="key1,key2" (or api.keys in config.yaml) and send
`X-API-Key: <key>`. With no keys configured the API is open, for local use.

Commercial mode: with market_data.require_licensed true, market data that came
from a personal-use-only source is removed from responses.
"""

import os
import logging
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from output.attribution import DISCLAIMER, MODEL_VERSION, personal_use_only
from output.catalyst_calendar import collect_catalysts, to_ics
from storage.data_store import DataStore

logger = logging.getLogger(__name__)

CATEGORY_NAMES = ('financial', 'pipeline', 'regulatory', 'market', 'management')


def _meta():
    return {'model_version': MODEL_VERSION, 'generated': datetime.utcnow().isoformat(timespec='seconds') + 'Z',
            'disclaimer': DISCLAIMER}


def _category_scores(scores):
    out = {}
    for name, info in (scores.get('category_scores') or {}).items():
        has_data = info.get('has_data', True)
        out[name] = {'score': round(info['score'], 1) if has_data and 'score' in info else None,
                     'explanation': info.get('explanation')}
    return out


def create_app(config=None, db_path=None, api_keys=None):
    """
    Build the FastAPI app.

    Args:
        config: Loaded config dict (main.load_config()); read for the DB path,
            API keys and licensing mode
        db_path: Override the SQLite path (tests)
        api_keys: Override accepted API keys (tests)
    """
    config = config or {}
    path = db_path or (config.get('database') or {}).get('path') or 'biotech_data.db'
    store = DataStore({'type': 'sqlite', 'path': path})
    keys = set(api_keys if api_keys is not None else
               [k.strip() for k in (os.environ.get('BIOTECH_API_KEYS') or ','.join((config.get('api') or {}).get('keys') or [])).split(',') if k.strip()])
    require_licensed = bool((config.get('market_data') or {}).get('require_licensed'))
    if not keys:
        logger.warning("API keys not configured: the API is open. Set BIOTECH_API_KEYS before exposing it.")

    app = FastAPI(title="Biotech Evaluation API", version=MODEL_VERSION,
                  description="Read-only access to company scores and catalysts. " + DISCLAIMER)

    def check_key(request: Request):
        if keys and request.headers.get('x-api-key') not in keys:
            raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key")

    def load(ticker):
        data = store.get_company_data(ticker.upper()) or store.get_company_data(ticker)
        if not data:
            raise HTTPException(status_code=404, detail=f"No evaluation stored for {ticker}")
        return licensed_view(data)

    def licensed_view(data):
        if require_licensed and personal_use_only(data.get('provenance')):
            data = dict(data)
            data['market'] = {}
            data['licensing_note'] = ("Market data for this company came from a personal-use-only source and "
                                      "is withheld. Configure a licensed provider (TIINGO_API_KEY) and re-run.")
        return data

    def all_companies():
        out = []
        for row in store.list_companies():
            data = store.get_company_data(row['ticker'] or row['name'])
            if data:
                out.append(licensed_view(data))
        return out

    @app.get('/health')
    def health():
        return {'status': 'ok', 'model_version': MODEL_VERSION, 'companies': len(store.list_companies())}

    @app.get('/v1/companies', dependencies=[Depends(check_key)])
    def list_companies():
        rows = []
        for data in all_companies():
            scores = data.get('scores') or {}
            rows.append({
                'ticker': data.get('ticker'), 'name': data.get('name'),
                'overall_score': round(scores.get('overall_score', 0), 1) if scores else None,
                'rating': scores.get('rating'), 'data_coverage': scores.get('data_coverage'),
                'as_of': data.get('as_of'), 'last_update': data.get('last_update'),
            })
        rows.sort(key=lambda r: (r['overall_score'] is None, -(r['overall_score'] or 0)))
        return {'companies': rows, 'meta': _meta()}

    @app.get('/v1/companies/{ticker}', dependencies=[Depends(check_key)])
    def company(ticker: str):
        data = load(ticker)
        scores = data.get('scores') or {}
        fin, pipe, reg, mkt = (data.get(k) or {} for k in ('financial', 'pipeline', 'regulatory', 'market'))
        npv = data.get('pipeline_npv') or {}
        return {
            'ticker': data.get('ticker'), 'name': data.get('name'), 'as_of': data.get('as_of'),
            'overall_score': round(scores.get('overall_score', 0), 1) if scores else None,
            'rating': scores.get('rating'), 'data_coverage': scores.get('data_coverage'),
            'missing_categories': scores.get('missing_categories', []),
            'categories': _category_scores(scores),
            'metrics': {
                'cash_runway_months': fin.get('cash_runway_months'),
                'cash_flow_positive': fin.get('is_cash_flow_positive'),
                'active_candidates': len(pipe.get('drug_candidates') or []),
                'late_stage_candidates': pipe.get('late_stage_candidate_count'),
                'expected_approvals': pipe.get('expected_approvals'),
                'risk_adjusted_npv': npv.get('total_rnpv'),
                'market_cap': mkt.get('market_cap'),
                'active_clinical_holds': reg.get('active_clinical_hold_count'),
                'recent_warning_letters': reg.get('recent_warning_count'),
                'unresolved_recent_crls': reg.get('unresolved_recent_crl_count'),
            },
            'sources': data.get('provenance', []),
            'licensing_note': data.get('licensing_note'),
            'meta': _meta(),
        }

    @app.get('/v1/companies/{ticker}/scores', dependencies=[Depends(check_key)])
    def company_scores(ticker: str):
        data = load(ticker)
        scores = data.get('scores') or {}
        return {
            'ticker': data.get('ticker'), 'as_of': data.get('as_of'),
            'overall_score': scores.get('overall_score'), 'rating': scores.get('rating'),
            'rating_signal': scores.get('rating_signal'),
            'categories': {name: {'score': info.get('score') if info.get('has_data', True) else None,
                                  'factors': info.get('factors', []), 'explanation': info.get('explanation')}
                           for name, info in (scores.get('category_scores') or {}).items()},
            'swot': {k: scores.get(k, []) for k in ('strengths', 'weaknesses', 'opportunities', 'threats')},
            'meta': _meta(),
        }

    def _filter(events, event_type=None, ticker=None):
        if event_type:
            events = [e for e in events if e['event_type'].lower() == event_type.lower()]
        if ticker:
            events = [e for e in events if (e['ticker'] or '').upper() == ticker.upper()]
        return events

    @app.get('/v1/companies/{ticker}/catalysts', dependencies=[Depends(check_key)])
    def company_catalysts(ticker: str, days: int = Query(365, ge=1, le=1095)):
        data = load(ticker)
        return {'ticker': data.get('ticker'), 'catalysts': collect_catalysts([data], horizon_days=days),
                'meta': _meta()}

    @app.get('/v1/catalysts', dependencies=[Depends(check_key)])
    def catalysts(days: int = Query(365, ge=1, le=1095), event_type: str = None, ticker: str = None):
        events = _filter(collect_catalysts(all_companies(), horizon_days=days), event_type, ticker)
        return {'catalysts': events, 'count': len(events), 'meta': _meta()}

    @app.get('/v1/catalysts.ics', dependencies=[Depends(check_key)], response_class=PlainTextResponse)
    def catalysts_ics(days: int = Query(365, ge=1, le=1095), event_type: str = None, ticker: str = None):
        events = _filter(collect_catalysts(all_companies(), horizon_days=days), event_type, ticker)
        return PlainTextResponse(to_ics(events), media_type='text/calendar')

    return app
