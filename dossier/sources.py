"""
Collectors for a dossier: the trial record, the sponsor's earlier trials of
the same drug, SEC filing excerpts and financials, PubMed abstracts, prices.
All public, no API keys. Each collector caches under cache/dossier/.
"""

import html
import json
import logging
import os
import re
import time

import requests

from data_pipeline.utils import cache_path

logger = logging.getLogger(__name__)

CT_API = "https://clinicaltrials.gov/api/v2/studies"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
SEC_HEADERS = lambda: {'User-Agent': os.environ.get('SEC_USER_AGENT') or 'biotech-eval-research admin@example.com'}
KEYWORDS = ['interim', 'enroll', 'clinical hold', 'sufficient to fund', 'going concern', 'post hoc', 'post-hoc',
            'subgroup', 'topline', 'top-line', 'primary endpoint', 'sample size', 'futility', 'hypotension',
            'partner', 'at-the-market']


def _cached_json(name, fetch):
    path = cache_path('dossier', name)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    data = fetch()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    return data


# ----------------------------------------------------------------------
# ClinicalTrials.gov
# ----------------------------------------------------------------------

def fetch_trial(nct):
    def get():
        r = requests.get(f"{CT_API}/{nct}", timeout=60)
        r.raise_for_status()
        return r.json()
    return _cached_json(f"trial_{nct}.json", get)


def intervention_names(study):
    """Drug names and codes of the experimental arms (not placebo / comparators)."""
    arms = study.get('protocolSection', {}).get('armsInterventionsModule', {})
    names = set()
    for i in arms.get('interventions', []) or []:
        n = i.get('name', '')
        if re.search(r'placebo|vehicle|sham|standard of care|saline', n, re.I):
            continue
        names.add(n)
        names.update(i.get('otherNames') or [])
    return sorted(names)


def related_trials(study):
    """The sponsor's other trials of the same intervention (by name or code), excluding this one."""
    ps = study['protocolSection']
    nct = ps['identificationModule']['nctId']
    sponsor = ps.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', '')
    names = intervention_names(study)
    out = {}
    for name in names[:4]:
        def get(name=name):
            params = {'query.intr': name, 'query.spons': sponsor, 'pageSize': 50}
            r = requests.get(CT_API, params=params, timeout=60)
            r.raise_for_status()
            return r.json().get('studies', [])
        safe = re.sub(r'[^A-Za-z0-9]+', '_', f"{sponsor}_{name}")[:80]
        for s in _cached_json(f"related_{safe}.json", get):
            n = s['protocolSection']['identificationModule']['nctId']
            if n != nct:
                out[n] = s
        time.sleep(0.3)
    return list(out.values())


# ----------------------------------------------------------------------
# SEC EDGAR
# ----------------------------------------------------------------------

def _text(url):
    r = requests.get(url, headers=SEC_HEADERS(), timeout=90)
    r.raise_for_status()
    t = re.sub(r'(?is)<(script|style).*?</\1>', ' ', r.text)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', t)))


def sec_filings(cik, forms=('10-Q', '10-K'), limit=2):
    """Plain text of the latest periodic reports: [{'form', 'date', 'url', 'text'}]."""
    cik = int(cik)

    def subs():
        r = requests.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=SEC_HEADERS(), timeout=60)
        r.raise_for_status()
        return r.json()
    rec = _cached_json(f"sec_sub_{cik}.json", subs)['filings']['recent']
    out = []
    for form, date, acc, doc in zip(rec['form'], rec['filingDate'], rec['accessionNumber'], rec['primaryDocument']):
        if form not in forms:
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"
        text = _cached_json(f"sec_doc_{acc}.json", lambda url=url: {'text': _text(url)})['text']
        out.append({'form': form, 'date': date, 'url': url, 'text': text})
        time.sleep(0.15)
        if len(out) >= limit:
            break
    return out


BOILERPLATE_RE = re.compile(r'forward-looking|our ability to|risks and uncertainties|could cause|we may not|'
                            r'there is no assurance', re.I)


def is_boilerplate(snippet):
    """Risk-factor bullets and forward-looking-statement lists say little about what is happening now."""
    return snippet.count('●') >= 2 or snippet.count('•') >= 2 or bool(BOILERPLATE_RE.search(snippet))


def excerpts(text, terms, width=450, max_per_term=3):
    """Sentences around each term, de-duplicated: [{'term', 'text'}]."""
    seen, out = set(), []
    for term in terms:
        if not term:
            continue
        for m in list(re.finditer(re.escape(term), text, re.I))[:max_per_term * 3]:
            start = text.rfind('. ', 0, m.start()) + 2
            end = text.find('. ', m.end() + width // 2)
            snippet = text[max(0, start, m.start() - width): (end + 1 if end > 0 else m.end() + width)].strip()
            key = snippet[:120]
            if key in seen or is_boilerplate(snippet):
                continue
            seen.add(key)
            out.append({'term': term, 'text': snippet})
            if sum(1 for o in out if o['term'] == term) >= max_per_term:
                break
    return out


# ----------------------------------------------------------------------
# PubMed
# ----------------------------------------------------------------------

def parse_pubmed_text(text):
    """efetch rettype=abstract text -> [{'pmid', 'citation', 'title', 'abstract', 'retracted', 'coi'}]."""
    out = []
    for rec in re.split(r'\n\n(?=\d+\. )', text.strip()):
        parts = [p.strip() for p in rec.split('\n\n') if p.strip()]
        pmid = re.search(r'PMID: (\d+)', rec)
        if not parts or not pmid:
            continue
        retracted = parts[0].startswith(tuple(f"{i}. RETRACTED" for i in range(1, 500))) or 'Retraction in' in rec \
            or 'RETRACTED ARTICLE' in rec
        body = [p for p in parts if not p.startswith(('Author information', 'DOI:', 'PMID:', 'Copyright', '©'))]
        coi = next((p for p in parts if p.startswith('Conflict of interest')), '')
        title_i = 2 if 'RETRACTED ARTICLE' in parts[0] or (len(parts) > 1 and parts[1].startswith('RETRACTED')) else 1
        out.append({'pmid': pmid.group(1), 'citation': ' '.join(parts[0].split())[:200],
                    'title': ' '.join(parts[min(title_i, len(parts) - 1)].split())[:300],
                    'abstract': ' '.join(max(body[1:] or [''], key=len).split())[:3000],
                    'retracted': bool(retracted), 'coi': ' '.join(coi.split())[:600]})
    return out


def pubmed(terms, condition=None, retmax=12):
    """Abstracts for each drug term (optionally AND condition), de-duplicated by PMID."""
    params = {'tool': 'biotech-eval-research', 'email': 'admin@example.com'}
    ids = []
    for t in terms:
        if not t or len(t) < 3:
            continue
        q = f'"{t}"' + (f' AND ({condition})' if condition else '')

        def search(q=q):
            r = requests.get(EUTILS + 'esearch.fcgi', params={**params, 'db': 'pubmed', 'term': q, 'retmax': retmax,
                                                               'sort': 'relevance', 'retmode': 'json'}, timeout=30)
            r.raise_for_status()
            return r.json()['esearchresult']['idlist']
        safe = re.sub(r'[^A-Za-z0-9]+', '_', q)[:90]
        ids += [i for i in _cached_json(f"pubmed_q_{safe}.json", search) if i not in ids]
        time.sleep(0.4)
    if not ids:
        return []

    def fetch():
        r = requests.get(EUTILS + 'efetch.fcgi', params={**params, 'db': 'pubmed', 'id': ','.join(ids[:40]),
                                                         'rettype': 'abstract', 'retmode': 'text'}, timeout=60)
        r.raise_for_status()
        return {'text': r.text}
    key = re.sub(r'[^0-9]+', '_', '_'.join(sorted(ids[:40])))[:120]
    return parse_pubmed_text(_cached_json(f"pubmed_f_{key}.json", fetch)['text'])
