"""
Data provenance and required attributions for reports.

Several sources set conditions on reuse:
- ClinicalTrials.gov asks users to credit it, give the date the data were
  retrieved, and say when records were modified.
- openFDA asks for attribution and forbids implying FDA endorsement.
- Market data terms vary by vendor; personal-use-only sources are flagged
  so a report built on them isn't distributed commercially by mistake.
"""

from datetime import datetime

MODEL_VERSION = "2026.11"

SOURCES = {
    'sec': {
        'name': 'SEC EDGAR (XBRL company facts, full-text search of 8-K/10-Q/10-K filings)',
        'url': 'https://www.sec.gov/edgar',
        'terms': 'Public data. Accessed within SEC fair-access limits with a declared User-Agent.',
    },
    'trials': {
        'name': 'ClinicalTrials.gov (U.S. National Library of Medicine), API v2',
        'url': 'https://clinicaltrials.gov',
        'terms': ('Data retrieved from ClinicalTrials.gov on the date shown. Records were modified: interventions '
                  'were normalized and merged into drug programs, and phases/statuses were summarized.'),
    },
    'fda': {
        'name': ('U.S. FDA: openFDA (drugsfda, recalls, Complete Response Letters), Purple Book, '
                 'warning letters'),
        'url': 'https://open.fda.gov',
        'terms': ('Public-domain FDA data. This report is not endorsed by FDA. openFDA data are not validated '
                  'for clinical or production use.'),
    },
}

DISCLAIMER = (
    "This report is generated automatically by a quantitative model for general information. It is the same for "
    "every recipient, is not tailored to anyone's financial situation or objectives, and is not investment advice "
    "or a recommendation to buy, sell or hold any security. Scores and ratings reflect the model's methodology and "
    "the public data available on the retrieval dates shown; they can be wrong, incomplete or out of date. "
    "Clinical trial, regulatory and financing outcomes are highly uncertain, and past results do not predict future "
    "returns. Do your own research and consult a licensed adviser before making investment decisions. "
    "Dates such as PDUFA goal dates are taken from company disclosures and may change without notice."
)


def build_provenance(data_sources, stock_license=None, retrieved=None):
    """
    One row per data source used: name, retrieval date, terms.

    Args:
        data_sources: {'sec': bool, 'trials': bool, 'fda': bool, 'stock': bool} (which sources returned data)
        stock_license: DATA_LICENSES entry for the market-data source used
        retrieved: datetime of retrieval (defaults to now)
    """
    when = (retrieved or datetime.now()).strftime('%Y-%m-%d')
    rows = []
    for key in ('sec', 'trials', 'fda'):
        if data_sources.get(key):
            rows.append(dict(SOURCES[key], key=key, retrieved=when))
    if data_sources.get('stock'):
        lic = stock_license or {}
        rows.append({
            'key': 'stock',
            'name': f"Market data: {lic.get('label', 'unknown source')}",
            'url': '',
            'terms': lic.get('note', 'License terms unknown'),
            'commercial': lic.get('commercial'),
            'retrieved': when,
        })
    return rows


def personal_use_only(provenance):
    """True if any source in the report forbids commercial redistribution."""
    return any(row.get('commercial') is False for row in provenance or [])
