"""
Survivorship-free biotech universe from SEC EDGAR.

A backtest that only uses companies that still trade today overstates how
well any score works: the failures are missing. This module rebuilds the
universe as it was on a past date:

1. Every company that filed a 10-K in a window (e.g. Jan-Mar 2022) under
   SIC 2834 (pharmaceutical preparations) or 2836 (biological products),
   found through EDGAR full-text search.
2. Its ticker, exchange and public float *at that time*, read from the
   10-K cover page (XBRL R1.htm), so delisted companies keep their old ticker.
3. What happened to it afterwards, read from its later filings:
   - acquired: merger/tender filings (DEFM14A, SC 14D9, SC TO-T, 8-K item
     2.01/5.01) before it deregistered
   - bankrupt: 8-K item 1.03
   - delisted: deregistered (Form 15 / 25) with no merger or bankruptcy
   - reverse_merger: renamed after a merger 8-K while staying registered
     (the original biotech is usually gone)
   - active: still filing

CLI:
    python -m analysis.universe --start 2022-01-01 --end 2022-03-31 \
        --min-float 25 --sample 150 --out test_sets/biotech_universe_2022.csv
"""

import html
import json
import logging
import os
import random
import re
import time
from datetime import datetime

import requests

from data_pipeline.utils import cache_path

logger = logging.getLogger(__name__)

EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
BIOTECH_SICS = ('2834', '2836')
LISTED_EXCHANGES = {'NASDAQ', 'NYSE', 'NYSEAMERICAN', 'NYSE AMERICAN', 'NYSEMKT', 'NYSE MKT'}

MERGER_FORMS = {'DEFM14A', 'PREM14A', 'DEFM14C', 'PREM14C', 'SC 14D9', 'SC TO-T', 'SC 14D9/A', 'SC TO-T/A'}
DEREGISTER_FORMS = {'15-12G', '15-12B', '15-15D', '25-NSE', '25', '15-12G/A', '15-12B/A'}
PERIODIC_FORMS = {'10-Q', '10-K', '10-K/A', '10-Q/A', '20-F', '40-F'}
SCALE = {'thousands': 1e3, 'millions': 1e6, 'billions': 1e9}


class EdgarUniverse:
    def __init__(self, user_agent=None, pause=0.12):
        self.headers = {'User-Agent': user_agent or os.environ.get('SEC_USER_AGENT')
                        or 'biotech-eval-research admin@example.com'}
        self.pause = pause
        self.cache_dir = cache_path('universe')
        os.makedirs(self.cache_dir, exist_ok=True)

    # ------------------------------------------------------------------
    def _get(self, url, params=None, as_json=True, cache_key=None):
        path = os.path.join(self.cache_dir, cache_key) if cache_key else None
        if path and os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                return json.load(f) if as_json else f.read()
        for attempt in range(4):
            time.sleep(self.pause)
            try:
                r = requests.get(url, params=params, headers=self.headers, timeout=30)
            except requests.RequestException as e:
                logger.warning(f"{url}: {e}")
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404:
                return None
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            data = r.json() if as_json else r.text
            if path:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(data, f) if as_json else f.write(data)
            return data
        raise RuntimeError(f"EDGAR request kept failing: {url}")

    # ------------------------------------------------------------------
    def discover_filers(self, start, end, sics=BIOTECH_SICS, phrase='"clinical trial"'):
        """One entry per company that filed a 10-K in [start, end] under the given SIC codes."""
        filers = {}
        for sic in sics:
            offset = 0
            while True:
                params = {'q': phrase, 'forms': '10-K', 'dateRange': 'custom', 'startdt': start,
                          'enddt': end, 'sics': sic, 'from': offset}
                data = self._get(EFTS_URL, params, cache_key=f"efts_{sic}_{start}_{end}_{offset}.json")
                hits = (data or {}).get('hits', {}).get('hits', [])
                for h in hits:
                    src = h.get('_source', {})
                    if '10-K' not in (src.get('root_forms') or []) or src.get('form') != '10-K':
                        continue      # amendments, exhibits of other forms
                    accession = h['_id'].split(':')[0]
                    for cik in src.get('ciks') or []:
                        cik = cik.lstrip('0')
                        name = (src.get('display_names') or [''])[0].split('  (')[0].strip()
                        filers.setdefault(cik, {'cik': cik, 'sic': sic, 'registrant': name,
                                                'accession': accession, 'filed': src.get('file_date')})
                offset += len(hits)
                if not hits or offset >= data['hits']['total']['value']:
                    break
        return list(filers.values())

    def cover_page(self, cik, accession):
        """Ticker, exchange, public float and registrant name from the 10-K cover page (R1.htm)."""
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/R1.htm"
        text = self._get(url, as_json=False, cache_key=f"r1_{accession}.htm")
        return parse_cover_page(text) if text else {}

    def submissions(self, cik):
        return self._get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json",
                         cache_key=f"sub_{int(cik)}.json") or {}


# ----------------------------------------------------------------------
# Parsing (pure functions, tested offline)
# ----------------------------------------------------------------------

def _cells(text):
    plain = html.unescape(re.sub(r'<[^>]+>', '|', text))
    return [c.strip() for c in plain.split('|') if c.strip()]


def parse_cover_page(text):
    cells = _cells(text)
    out = {}
    scale = 1.0
    head = ' '.join(cells[:6]).lower()
    for word, factor in SCALE.items():
        if f'in {word}' in head:
            scale = factor

    def after(label):
        for i, c in enumerate(cells):
            if c.lower().startswith(label.lower()) and i + 1 < len(cells):
                return cells[i + 1]
        return None

    out['ticker'] = common_ticker([cells[i + 1] for i, c in enumerate(cells[:-1])
                                   if c.lower().startswith('trading symbol')])
    out['exchange'] = (after('Security Exchange Name') or '').upper() or None
    out['registrant'] = after('Entity Registrant Name')
    pf = after('Entity Public Float')
    if pf:
        m = re.search(r'[\d,.]+', pf)
        if m:
            try:
                out['public_float'] = float(m.group(0).replace(',', '')) * scale
            except ValueError:
                pass
    return out


def common_ticker(symbols):
    """
    The common-stock symbol among a cover page's trading symbols. Warrants,
    units and rights (GOVXW, ABCDU, ABCDR) are listed too; pick the base symbol.
    """
    syms = [s.strip().upper() for s in symbols if s and re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,6}', s.strip().upper())]
    if not syms:
        return None
    for s in syms:
        base = s.rstrip('WUR') if len(s) == 5 else s
        if base != s and base in syms:
            continue
        if len(s) <= 4 or not (s.endswith('W') or s.endswith('U') or s.endswith('R')):
            return s
    first = syms[0]
    return first[:-1] if len(first) == 5 and first[-1] in 'WUR' else first


def _norm_name(name):
    words = re.sub(r'[^a-z0-9 ]', ' ', (name or '').lower()).split()
    return ' '.join(w for w in words if w not in {'inc', 'corp', 'corporation', 'co', 'ltd', 'plc', 'llc', 'holdings',
                                                    'the', 'n', 'v', 'sa', 'ag', 'de', 'bc', 'ma'})


def classify_fate(submissions, after, name_then=None):
    """
    What happened to a company after `after` (YYYY-MM-DD), from its filing list.

    Returns {'fate', 'fate_date', 'current_ticker', 'current_name'}.
    """
    rec = (submissions.get('filings') or {}).get('recent') or {}
    rows = sorted(zip(rec.get('form', []), rec.get('filingDate', []), rec.get('items', []) or [''] * len(rec.get('form', []))),
                  key=lambda r: r[1])
    all_rows, rows = rows, [r for r in rows if r[1] > after]
    tickers = submissions.get('tickers') or []
    out = {'fate': 'active', 'fate_date': None, 'current_ticker': tickers[0] if tickers else None,
           'current_name': submissions.get('name')}

    bankrupt = next((d for f, d, items in rows if f.startswith('8-K') and '1.03' in (items or '')), None)
    periodic = [d for f, d, _ in rows if f in PERIODIC_FORMS]

    def still_reporting(day):
        # Form 25/15 can cover one class (notes, warrants); a 10-Q filed well after means the company lives on
        return any((_date(d) - _date(day)).days > 60 for d in periodic)

    # A company that still has a listed ticker is alive: Form 25/15 then covered another security class,
    # and merger filings were its own acquisitions (bidders file SC TO-T / 8-K 2.01 too)
    dereg = None if tickers else next((d for f, d, _ in rows if f in DEREGISTER_FORMS and not still_reporting(d)), None)
    merger_dates = [d for f, d, items in rows
                    if f in MERGER_FORMS or (f.startswith('8-K') and ('2.01' in (items or '') or '5.01' in (items or '')))]

    if bankrupt and (not dereg or bankrupt <= dereg):
        out.update(fate='bankrupt', fate_date=bankrupt)
        return out
    if dereg:
        # the merger proxy / tender offer can predate the universe date (deal announced, closing later)
        acquired = any(d <= dereg and (_date(dereg) - _date(d)).days < 540 for f, d, items in all_rows
                       if f in MERGER_FORMS or (f.startswith('8-K') and ('2.01' in (items or '') or '5.01' in (items or ''))))
        out.update(fate='acquired' if acquired else 'delisted', fate_date=dereg)
        return out
    # Still registered: a rename after a merger 8-K is usually a reverse merger
    renames = [n for n in submissions.get('formerNames') or [] if (n.get('to') or '')[:10] > after]
    renamed = name_then and _norm_name(submissions.get('name')) != _norm_name(name_then)
    if renames and merger_dates and renamed:
        rename_date = min(n['to'][:10] for n in renames)
        if any(d <= rename_date or abs((_date(d) - _date(rename_date)).days) < 120 for d in merger_dates):
            out.update(fate='reverse_merger', fate_date=rename_date)
            return out
    last = rows[-1][1] if rows else None
    if not tickers and (not last or (datetime.now() - _date(last)).days > 400):
        out.update(fate='delisted', fate_date=last)     # went dark without a deregistration form
    return out


def _date(s):
    return datetime.strptime(s[:10], '%Y-%m-%d')


FAILED_FATES = {'bankrupt', 'delisted', 'reverse_merger'}


def build_universe(start, end, min_float=25e6, sample=None, seed=7, client=None, progress=True):
    from main import short_company_name
    client = client or EdgarUniverse()
    filers = client.discover_filers(start, end)
    logger.info(f"{len(filers)} biotech 10-K filers between {start} and {end}")
    rows = []
    for i, f in enumerate(filers):
        try:
            cover = client.cover_page(f['cik'], f['accession'])
        except Exception as e:
            logger.warning(f"cover page {f['cik']}: {e}")
            continue
        if not cover.get('ticker') or (cover.get('exchange') or '').replace('_', ' ') not in LISTED_EXCHANGES:
            continue
        if min_float and (cover.get('public_float') or 0) < min_float:
            continue
        rows.append({**f, **cover})
        if progress and i % 50 == 0:
            print(f"  cover pages: {i}/{len(filers)}, kept {len(rows)}", flush=True)
    if sample and len(rows) > sample:
        rows = random.Random(seed).sample(rows, sample)
    out = []
    for f in rows:
        fate = classify_fate(client.submissions(f['cik']), end, name_then=f.get('registrant'))
        name = short_company_name(f.get('registrant') or f['registrant'])
        out.append({'ticker': f['ticker'], 'name': name, 'cik': f['cik'], 'sic': f['sic'],
                    'exchange': f.get('exchange'), 'public_float_musd': round((f.get('public_float') or 0) / 1e6, 1),
                    'universe_date': end, 'fate': fate['fate'], 'fate_date': fate['fate_date'] or '',
                    'price_ticker': fate['current_ticker'] or (f['ticker'] if fate['fate'] == 'active' else ''),
                    'current_name': fate['current_name']})
    return sorted(out, key=lambda r: r['ticker'])


def cli(argv=None):
    import argparse
    import pandas as pd
    p = argparse.ArgumentParser(description="Survivorship-free biotech universe from SEC EDGAR")
    p.add_argument('--start', required=True, help='10-K filing window start (YYYY-MM-DD)')
    p.add_argument('--end', required=True, help='10-K filing window end; fates are judged after this date')
    p.add_argument('--min-float', type=float, default=25, help='Minimum public float, $ millions')
    p.add_argument('--sample', type=int, default=None, help='Random sample size (seeded)')
    p.add_argument('--seed', type=int, default=7)
    p.add_argument('--out', required=True)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    rows = build_universe(args.start, args.end, args.min_float * 1e6, args.sample, args.seed)
    df = pd.DataFrame(rows)
    df.to_csv(args.out, index=False)
    print(df['fate'].value_counts().to_string())
    print(f"{len(df)} companies -> {args.out}")
    return 0


if __name__ == '__main__':
    raise SystemExit(cli())
