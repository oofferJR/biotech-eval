"""
Regulatory events disclosed in SEC filings.

FDA doesn't publish clinical holds, but a material hold has to be disclosed,
usually in an 8-K press release. This module finds them with SEC EDGAR
full-text search (efts.sec.gov, free, no key) and reads the sentences that
mention a hold to tell placements from lifts.
"""

import os
import re
import html
import json
import time
import logging
from datetime import datetime, timedelta

import requests

from data_pipeline.utils import create_directory, rate_limit, cache_age_days, mark_cache_fetched, cache_path

logger = logging.getLogger(__name__)

EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{filename}"

_HOLD = r"(?:partial\s+|full\s+|complete\s+)?clinical\s+holds?"
PLACED_RE = re.compile(
    r"\b(?:plac(?:ed|es|ing)|impos(?:ed|es|ing)|issu(?:ed|es|ing)|put|received|receipt\s+of)\b[^.;]{0,150}?\b" + _HOLD
    + r"|\b" + _HOLD + r"\b[^.;]{0,60}\b(?:was|were|has\s+been|have\s+been|had\s+been)\s+(?:placed|imposed|issued)",
    re.I)
LIFTED_RE = re.compile(
    r"\b(?:lift(?:ed|s|ing)?|remov(?:ed|es|al|ing)|releas(?:ed|es)|resolv(?:ed|es)|clear(?:ed|s))\b[^.;]{0,100}?\b" + _HOLD
    + r"|\b" + _HOLD + r"\b[^.;]{0,100}\b(?:was|were|has\s+been|have\s+been|had\s+been)\s+(?:lifted|removed|released|resolved)",
    re.I)
STILL_RE = re.compile(
    r"\b(?:remains?|remained|continues?\s+to\s+be|is\s+currently|are\s+currently|still)\b[^.;]{0,40}\bon\s+" + _HOLD, re.I)
# A modal or plan word before the hold phrase makes it hypothetical
# ("the FDA could place ...", "we intend to seek removal of the clinical hold").
SPECULATIVE_RE = re.compile(
    r"\b(?:may|might|could|would|should|can|if|whether|any|potential(?:ly)?|possible|possibly|risk|risks|"
    r"seek(?:s|ing)?|expect(?:s|ed)?|anticipat(?:e|es|ed)|plan(?:s|ned)?|intend(?:s|ed)?|goal|toward(?:s)?|"
    r"once|when|until|upon|future)\b", re.I)
CODE_RE = re.compile(r"\b[A-Z]{2,6}-?\d{2,6}[A-Za-z]?\b")
NOT_CODES = {'COVID-19', 'H5N1', 'H7N9', 'GAAP', 'Q1', 'Q2', 'Q3', 'Q4'}
FIRST_PERSON_RE = re.compile(r"\b(?:we|our|us|the\s+company)\b", re.I)
_MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
           'september', 'october', 'november', 'december']
DATE_IN_TEXT_RE = re.compile(r"\b(" + "|".join(_MONTHS) + r")\s+(?:(\d{1,2}),\s+)?(20\d\d)\b", re.I)
PROGRAM_RE = re.compile(r"clinical\s+holds?\s+(?:on|for|of)\s+([^.;(]{3,140})", re.I)


def _text_from_html(raw):
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = t.replace('’', "'").replace('“', '"').replace('”', '"').replace('\xa0', ' ')
    return re.sub(r"\s+", " ", t)


def _sentences(text):
    # Press releases use bullets (•, ◦, ▪) instead of full stops between items
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\"])|\s*[•◦▪●]\s*", text)
    return [p for p in parts if p and p.strip()]


def _classify(sentence):
    for kind, rx in (('lifted', LIFTED_RE), ('placed', PLACED_RE), ('ongoing', STILL_RE)):
        m = rx.search(sentence)
        if m and not SPECULATIVE_RE.search(sentence[:m.start()] + ' ' + m.group(0)):
            return kind, m.end()
    return None, None


def classify_hold_sentence(sentence):
    """
    'placed', 'lifted', 'ongoing' or None for one sentence.

    Hypothetical mentions ("the FDA may place a clinical hold") return None.
    """
    return _classify(sentence)[0]


def event_date(sentence, match_end, filing_date):
    """
    Date the sentence gives for the event ("in December 2022, ... lifted"), else the filing date.

    Uses the last date mentioned before the end of the matched phrase, and
    ignores dates after the filing (those are plans, not events).
    """
    best = None
    for m in DATE_IN_TEXT_RE.finditer(sentence):
        if m.start() > match_end and best is not None:
            break
        month = _MONTHS.index(m.group(1).lower()) + 1
        day = int(m.group(2) or 1)
        try:
            d = datetime(int(m.group(3)), month, day).strftime('%Y-%m-%d')
        except ValueError:
            continue
        if filing_date and d > filing_date:
            continue
        best = d
        if m.start() > match_end:
            break
    return best or filing_date


def _program(sentence):
    codes = sorted({c.upper() for c in CODE_RE.findall(sentence)} - NOT_CODES)
    m = PROGRAM_RE.search(sentence)
    desc = m.group(1).strip() if m else ''
    return codes, desc[:120]


def group_hold_events(events, same_hold_days=400):
    """
    Turn dated sentence-level events into distinct holds.

    Later press releases keep repeating "the FDA placed a clinical hold on X in
    July", so a mention is the same hold when it names the same program code,
    or, with no code, when it comes within `same_hold_days` of an open hold.
    A lift resolves the hold with the same code, else the latest open one.

    Args:
        events: [{'date': 'YYYY-MM-DD', 'kind': 'placed'|'lifted'|'ongoing', 'codes': [...], ...}]

    Returns:
        List of hold dicts, newest first
    """
    order = {'placed': 0, 'ongoing': 1, 'lifted': 2}
    holds = []

    def days(a, b):
        return abs((datetime.strptime(a, '%Y-%m-%d') - datetime.strptime(b, '%Y-%m-%d')).days)

    def find(ev, open_only=False):
        codes = set(ev['codes'])
        candidates = [h for h in holds if not (open_only and h['is_resolved'])]
        if codes:
            for h in reversed(candidates):
                if codes & set(h['codes']):
                    return h
        for h in reversed(candidates):
            ref = h['date_placed'] or h['date_lifted']
            if (not codes or not h['codes']) and ref and days(ev['date'], ref) <= same_hold_days:
                return h
        return None

    for ev in sorted(events, key=lambda e: (e['date'], order[e['kind']])):
        if ev['kind'] in ('placed', 'ongoing'):
            h = find(ev)
            if h is None:
                holds.append({
                    'date_placed': ev['date'], 'date_lifted': None, 'is_resolved': False,
                    'codes': list(ev['codes']), 'program': ev.get('program') or ', '.join(ev['codes']),
                    'partial': ev.get('partial', False), 'text': ev.get('text'), 'url': ev.get('url'),
                    'last_mentioned': ev['date'], 'date_approximate': ev['kind'] == 'ongoing',
                    'source': 'SEC 8-K',
                })
                continue
            h['last_mentioned'] = ev['date']
            h['codes'] = sorted(set(h['codes']) | set(ev['codes']))
            if ev['kind'] == 'ongoing' and h['is_resolved'] and h['date_lifted'] and ev['date'] > h['date_lifted']:
                h['is_resolved'], h['date_lifted'] = False, None   # newer filing says it's still on hold
        else:  # lifted
            h = find(ev, open_only=True) or find(ev)
            if h is None:
                # Placed before the search window; record the lift anyway
                holds.append({
                    'date_placed': None, 'date_lifted': ev['date'], 'is_resolved': True,
                    'codes': list(ev['codes']), 'program': ev.get('program') or ', '.join(ev['codes']),
                    'partial': ev.get('partial', False), 'text': ev.get('text'), 'url': ev.get('url'),
                    'last_mentioned': ev['date'], 'date_approximate': False, 'source': 'SEC 8-K',
                })
                continue
            if not h['is_resolved']:
                h['is_resolved'], h['date_lifted'] = True, ev['date']
            h['last_mentioned'] = ev['date']
            h['codes'] = sorted(set(h['codes']) | set(ev['codes']))

    return sorted(holds, key=lambda h: h['date_placed'] or h['date_lifted'] or '', reverse=True)


def hold_status(hold, as_of=None, stale_months=18):
    """
    'lifted', 'open', or 'stale' (open, but not mentioned in any filing for
    `stale_months` - companies keep repeating an active hold in every
    quarterly release, so silence usually means it was quietly resolved).
    """
    if hold.get('is_resolved'):
        return 'lifted'
    as_of = as_of or datetime.now()
    last = hold.get('last_mentioned') or hold.get('date_placed')
    try:
        age_days = (as_of - datetime.strptime(last, '%Y-%m-%d')).days
    except (TypeError, ValueError):
        return 'open'
    return 'stale' if age_days > stale_months * 30.44 else 'open'


class EdgarTextSearch:
    """EDGAR full-text search plus document download, within SEC fair-access limits."""

    def __init__(self, user_agent=None, years=5):
        self.headers = {
            'User-Agent': user_agent or os.environ.get('SEC_USER_AGENT', 'BiotechEvaluator research@yourdomain.com'),
            'Accept-Encoding': 'gzip, deflate',
        }
        self.years = years
        self.cache_dir = cache_path('sec_events')
        create_directory(self.cache_dir)

    @rate_limit(300)  # SEC allows 10 requests/second
    def _get(self, url, params=None, attempts=3):
        for attempt in range(attempts):
            response = requests.get(url, params=params, headers=self.headers, timeout=60)
            # full-text search returns sporadic 500s; a retry usually works
            if response.status_code < 500 or attempt == attempts - 1:
                break
            time.sleep(2 * (attempt + 1))
        response.raise_for_status()
        return response

    def search_filings(self, cik, phrase='"clinical hold"', forms='8-K', as_of=None):
        """EDGAR full-text search hits for a phrase in one company's filings, newest first."""
        as_of = as_of or datetime.now()
        params = {
            'q': phrase,
            'forms': forms,
            'ciks': str(cik).zfill(10),
            'dateRange': 'custom',
            'startdt': (as_of - timedelta(days=365 * self.years)).strftime('%Y-%m-%d'),
            'enddt': as_of.strftime('%Y-%m-%d'),
        }
        hits = self._get(EFTS_URL, params=params).json().get('hits', {}).get('hits', [])
        docs = []
        for h in hits:
            src = h.get('_source', {})
            adsh, _, filename = (h.get('_id') or '').partition(':')
            if not adsh or not filename:
                continue
            # Only the filing itself and press-release exhibits (EX-99.x):
            # contracts (EX-10.x) define "clinical hold" in boilerplate terms.
            file_type = (src.get('file_type') or '').upper()
            if file_type and not (file_type.startswith(('8-K', '10-Q', '10-K', 'EX-99'))):
                continue
            docs.append({
                'date': src.get('file_date'),
                'form': src.get('form'),
                'url': ARCHIVE_URL.format(cik=int(str((src.get('ciks') or [cik])[0])),
                                          adsh=adsh.replace('-', ''), filename=filename),
            })
        docs.sort(key=lambda d: d['date'] or '', reverse=True)
        return docs

    def doc_text(self, url):
        return _text_from_html(self._get(url).text)


class ClinicalHoldFetcher(EdgarTextSearch):
    """Find clinical holds a company disclosed in 8-K filings."""

    def __init__(self, user_agent=None, years=5, max_docs=25, max_periodic_docs=6):
        super().__init__(user_agent, years)
        self.max_docs = max_docs
        self.max_periodic_docs = max_periodic_docs

    def _events_from_doc(self, doc, kinds=('placed', 'lifted', 'ongoing'), first_person=False):
        """
        Hold events in one filing.

        Args:
            kinds: Event kinds to keep
            first_person: Only keep sentences about the company itself ("we",
                "our", "the Company"). 10-K/10-Q risk factors cite other
                companies' holds as examples.
        """
        text = _text_from_html(self._get(doc['url']).text)
        events = []
        for sentence in _sentences(text):
            if 'clinical hold' not in sentence.lower() or len(sentence) > 1500:
                continue
            kind, end = _classify(sentence)
            if kind not in kinds:
                continue
            if first_person and not FIRST_PERSON_RE.search(sentence):
                continue
            codes, program = _program(sentence)
            events.append({
                'date': event_date(sentence, end, doc['date']), 'kind': kind, 'codes': codes, 'program': program,
                'partial': 'partial clinical hold' in sentence.lower(),
                'text': sentence.strip()[:400], 'url': doc['url'],
            })
        return events

    def fetch_holds(self, cik, max_age_days=7):
        """
        Distinct clinical holds (placed and/or lifted) in the last `years` years.

        Returns:
            List of {'date_placed', 'date_lifted', 'is_resolved', 'program', 'codes',
                     'partial', 'text', 'url', 'source'} (newest first)
        """
        cache_file = os.path.join(self.cache_dir, f"{str(cik).zfill(10)}_holds_v3.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)

        docs = self.search_filings(cik)[:self.max_docs]
        events = []
        for doc in docs:
            try:
                events.extend(self._events_from_doc(doc))
            except Exception as e:
                logger.warning(f"Could not read {doc['url']}: {e}")
        holds = group_hold_events(events)

        # A lift is often reported only in the next 10-Q/10-K, so for holds
        # still open, read the periodic reports filed after the hold.
        open_dates = [h['date_placed'] for h in holds if not h['is_resolved'] and h['date_placed']]
        if open_dates:
            periodic = [d for d in self.search_filings(cik, forms='10-Q,10-K') if (d['date'] or '') > min(open_dates)]
            periodic.sort(key=lambda d: d['date'])
            for doc in periodic[:self.max_periodic_docs]:
                try:
                    events.extend(self._events_from_doc(doc, kinds=('lifted', 'ongoing'), first_person=True))
                except Exception as e:
                    logger.warning(f"Could not read {doc['url']}: {e}")
            holds = group_hold_events(events)
        for h in holds:
            h['status'] = hold_status(h)
        logger.info(f"Clinical holds for CIK {cik}: {len(holds)} from {len(docs)} 8-K documents")

        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(holds, f)
        mark_cache_fetched(cache_file)
        return holds


# ----------------------------------------------------------------------
# PDUFA goal dates
# ----------------------------------------------------------------------
# FDA doesn't publish PDUFA goal dates; sponsors disclose them in press
# releases ("The PDUFA target action date for fitusiran ... is March 28, 2025").

PDUFA_RE = re.compile(r"\bPDUFA\b|target\s+action\s+date|action\s+goal\s+date|goal\s+date", re.I)
_MONTH_ALT = "|".join(m.capitalize() for m in _MONTHS) + "|" + "|".join(_MONTHS)
FULL_DATE_RE = re.compile(r"\b(" + _MONTH_ALT + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,\s*(20\d\d))?\b")
MONTH_YEAR_RE = re.compile(r"\b(" + _MONTH_ALT + r")\s+(?:of\s+)?(20\d\d)\b")
INN_RE = re.compile(r"\b[a-z]{3,}(?:mab|siran|sen|rsen|nib|cel|gene|vec|tide|stat|parvovec|ase|cept|kin|zumab|ximab|umab|ran|lisib|ciclib|parib|vir|platin)\b")
BRAND_RE = re.compile(r"\b[A-Z][A-Z0-9\u00ae\u2122-]{3,}\b")
NOT_BRANDS = {'PDUFA', 'FDA', 'NDA', 'SNDA', 'BLA', 'SBLA', 'MAA', 'GAAP', 'EPS', 'USA', 'U.S', 'EMA', 'CHMP',
              'NASDAQ', 'NYSE', 'COVID-19', 'RNAI', 'SIRNA', 'MRNA', 'ATTR', 'EX-99', 'IND', 'CRL', 'PRESS',
              'RELEASE', 'TOTAL', 'FULL', 'YEAR', 'NON-GAAP', 'Q1', 'Q2', 'Q3', 'Q4', 'DOCUMENT'}


PDUFA_CODE_RE = re.compile(r"\b[A-Za-z]{2,6}-\d{2,6}[A-Za-z]?\b|\b[A-Z]{2,6}\d{2,6}[A-Za-z]?\b")


def _drug_near(sentence, phrase_start, date_end, before=150):
    """
    Best guess at the product a PDUFA sentence is about.

    Looks from `before` characters ahead of the PDUFA phrase up to the date.
    A development code beats an INN, which beats a brand; brands only count
    when marked as one (LEQEMBI\u00ae, "LEQEMBI (lecanemab)"), since all-caps
    words in press releases are mostly headings. Ties go to the mention
    closest to the PDUFA phrase.
    """
    lo = max(0, phrase_start - before)
    candidates = []
    for rank, rx in ((3, PDUFA_CODE_RE), (2, INN_RE), (1, BRAND_RE)):
        for m in rx.finditer(sentence, lo, date_end):
            token = m.group(0).strip('\u00ae\u2122-')
            if token.upper() in NOT_CODES or token.upper() in NOT_BRANDS or token.isdigit():
                continue
            if re.match(r'^[A-Za-z]+-(19|20)\d\d$', token):     # "mid-2025", "late-2026"
                continue
            if rx is BRAND_RE:
                follow = sentence[m.end():m.end() + 3]
                if not (follow[:1] in ('\u00ae', '\u2122') or follow.lstrip().startswith('(')):
                    continue
            candidates.append((rank, -abs(m.start() - phrase_start), token))
    return max(candidates)[2] if candidates else None


def pdufa_mentions(sentence, filing_date):
    """
    PDUFA dates stated in one sentence.

    Returns:
        [{'date', 'date_approximate', 'drug_name', 'text'}]
    """
    m = PDUFA_RE.search(sentence)
    if not m or len(sentence) > 700:     # longer "sentences" are page headers / tables run together
        return []
    filed = datetime.strptime(filing_date, '%Y-%m-%d') if filing_date else datetime.now()
    found = []

    def find_date(rx):
        # Close to the PDUFA phrase, any date; further out (a long drug
        # description in between) only one introduced as the value:
        # "... date for cemdisiran, an investigational ..., is in November 2026"
        near = rx.search(sentence, m.start(), min(len(sentence), m.start() + 160))
        if near:
            return near
        for far in rx.finditer(sentence, m.start(), min(len(sentence), m.start() + 320)):
            if re.search(r"\b(?:is|of|on|by)\s+(?:in\s+)?$", sentence[max(0, far.start() - 8):far.start()]):
                return far
        return None

    d = find_date(FULL_DATE_RE)
    if d:
        month = _MONTHS.index(d.group(1).lower()) + 1
        year = int(d.group(3)) if d.group(3) else filed.year
        try:
            when = datetime(year, month, int(d.group(2)))
        except ValueError:
            return []
        if not d.group(3) and when < filed - timedelta(days=30):
            when = when.replace(year=year + 1)      # "PDUFA April 18" in a January release
        found.append((when, False, d.end()))
    else:
        d = find_date(MONTH_YEAR_RE)
        if d:
            found.append((datetime(int(d.group(2)), _MONTHS.index(d.group(1).lower()) + 1, 1), True, d.end()))
    out = []
    for when, approx, date_end in found:
        drug = _drug_near(sentence, m.start(), date_end)
        out.append({
            'date': when.strftime('%Y-%m-%d'),
            'date_approximate': approx,
            'drug_name': drug or 'Undisclosed product',
            'drug_identified': drug is not None,
            'text': sentence.strip()[:300],
        })
    return out


def latest_pdufa_dates(mentions):
    """
    One goal date per product: the one from the most recent filing
    (goal dates move - "updated PDUFA date of April 3, 2026").
    """
    by_drug = {}
    for m in sorted(mentions, key=lambda x: (x['filing_date'], not x['date_approximate'])):
        # Unnamed products can't be matched across filings; keep each date
        key = m['drug_name'].lower() if m.get('drug_identified', True) else ('?', m['date'])
        by_drug[key] = m
    dates = list(by_drug.values())
    # Drop an unnamed mention when a named product has the same date
    named = {m['date'] for m in dates if m.get('drug_identified', True)}
    dates = [m for m in dates if m.get('drug_identified', True) or m['date'] not in named]
    return sorted(dates, key=lambda x: x['date'])


class PDUFAFetcher(EdgarTextSearch):
    """PDUFA goal dates disclosed in a company's 8-K press releases."""

    def __init__(self, user_agent=None, years=2, max_docs=12):
        super().__init__(user_agent, years)
        self.max_docs = max_docs

    def fetch_pdufa_dates(self, cik, max_age_days=3):
        """
        Returns:
            [{'date', 'date_approximate', 'drug_name', 'event_type': 'PDUFA', 'text', 'url',
              'filing_date', 'source'}] - one per product, sorted by date
        """
        cache_file = os.path.join(self.cache_dir, f"{str(cik).zfill(10)}_pdufa_v4.json")
        if cache_age_days(cache_file) < max_age_days:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)

        mentions = []
        docs = self.search_filings(cik, phrase='"PDUFA"')[:self.max_docs]
        for doc in docs:
            try:
                text = self.doc_text(doc['url'])
            except Exception as e:
                logger.warning(f"Could not read {doc['url']}: {e}")
                continue
            for sentence in _sentences(text):
                if len(sentence) > 1500:
                    continue
                for mention in pdufa_mentions(sentence, doc['date']):
                    mention.update(event_type='PDUFA', url=doc['url'], filing_date=doc['date'],
                                   source='SEC 8-K')
                    mentions.append(mention)
        dates = latest_pdufa_dates(mentions)
        logger.info(f"PDUFA dates for CIK {cik}: {len(dates)} products from {len(docs)} filings")

        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(dates, f)
        mark_cache_fetched(cache_file)
        return dates


def relabel_unnamed(dates, known_names):
    """
    Name 'Undisclosed product' PDUFA entries using products the company is
    known to have (approved brands, pipeline candidates and their aliases):
    the known name mentioned closest to the word PDUFA wins.
    """
    names = sorted({n for n in known_names if n and len(n) >= 4}, key=len, reverse=True)
    out = []
    for d in dates:
        if d.get('drug_identified', True) or not names:
            out.append(d)
            continue
        text = d.get('text') or ''
        anchor = PDUFA_RE.search(text)
        pos = anchor.start() if anchor else 0
        best = None
        for n in names:
            for m in re.finditer(r'(?<![A-Za-z0-9])' + re.escape(n) + r'(?![A-Za-z0-9])', text, re.I):
                dist = abs(m.start() - pos)
                if best is None or dist < best[0]:
                    best = (dist, n)
        out.append(dict(d, drug_name=best[1], drug_identified=True) if best else d)
    return out
