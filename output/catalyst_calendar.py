"""
Catalyst calendar across a watchlist: PDUFA goal dates, FDA advisory
committee meetings and expected trial readouts, as CSV, iCalendar (.ics)
and a timeline chart.
"""

import csv
import hashlib
import logging
import os
from datetime import datetime, timedelta

from processing.feature_engineering import _parse_date

logger = logging.getLogger(__name__)

from data_pipeline.fetch_clinical_trials import ClinicalTrialsFetcher, normalize_drug_name
_TRIALS = ClinicalTrialsFetcher.__new__(ClinicalTrialsFetcher)   # only its filters are used

READOUT_STATUSES = {'recruiting', 'active, not recruiting', 'enrolling by invitation', 'not yet recruiting'}
# Readouts of early trials are rarely catalysts; keep Phase 2 and later
READOUT_PHASES = {'Phase 2', 'Phase 2/3', 'Phase 3', 'NDA/BLA', 'Phase 1/2'}
IMPORTANCE = {'PDUFA': 3, 'Advisory Committee': 3, 'Trial readout': 1}

CSV_COLUMNS = ['date', 'days_until', 'ticker', 'company', 'event_type', 'product', 'detail',
               'date_approximate', 'source', 'url']


def collect_catalysts(company_data_list, as_of=None, horizon_days=365, max_readouts_per_company=5):
    """
    Upcoming catalysts for each evaluated company.

    Args:
        company_data_list: company_data dicts from main.evaluate_company
        as_of: Reference date (defaults to now)
        horizon_days: How far ahead to look

    Returns:
        List of catalyst dicts sorted by date (see CSV_COLUMNS)
    """
    as_of = as_of or datetime.now()
    end = as_of + timedelta(days=horizon_days)
    events = []
    for cd in company_data_list:
        ticker, company = cd.get('ticker') or '', cd.get('name') or ''
        reg = cd.get('regulatory') or {}
        for e in reg.get('upcoming_fda_dates', []) or []:
            when = _parse_date(e.get('date'))
            if when is None or when > end:
                continue
            if when < as_of and not (e.get('date_approximate') and when >= as_of - timedelta(days=31)):
                continue
            kind = e.get('event_type') or 'FDA date'
            events.append({
                'date': when.strftime('%Y-%m-%d'), 'ticker': ticker, 'company': company, 'event_type': kind,
                'product': e.get('drug_name') or '',
                'detail': e.get('committee') or ('FDA action (PDUFA) goal date' if kind == 'PDUFA' else ''),
                'date_approximate': bool(e.get('date_approximate')), 'source': e.get('source') or '',
                'url': e.get('url') or '',
            })

        readouts = []
        for t in (cd.get('pipeline') or {}).get('trials', []) or []:
            if t.get('is_lead_sponsor') is False:
                continue
            if (t.get('status') or '').lower() not in READOUT_STATUSES or t.get('phase') not in READOUT_PHASES:
                continue
            when = _parse_date(t.get('primary_completion_date'))
            if when is None or not (as_of <= when <= end):
                continue
            names = [n for n in (t.get('intervention_names') or []) if n
                     and not _TRIALS._is_non_pipeline_intervention(n, company)]
            if not names:
                continue
            unique, seen = [], set()
            for n in names:              # "SRP-1003 IV Infusion" / "SRP-1003 SC Injection" -> one
                key = normalize_drug_name(n) or n.lower()
                if key not in seen:
                    seen.add(key)
                    unique.append(n)
            drugs = ', '.join(unique[:2])
            readouts.append({
                'date': when.strftime('%Y-%m-%d'), 'ticker': ticker, 'company': company,
                'event_type': 'Trial readout', 'product': drugs,
                'detail': f"{t.get('phase')} primary completion: {(t.get('title') or '')[:90]}",
                # ClinicalTrials.gov completion dates are sponsor estimates
                'date_approximate': True, 'source': 'ClinicalTrials.gov',
                'url': f"https://clinicaltrials.gov/study/{t.get('nct_id')}", 'phase': t.get('phase'),
            })
        phase_rank = {'NDA/BLA': 0, 'Phase 3': 1, 'Phase 2/3': 2, 'Phase 2': 3, 'Phase 1/2': 4}
        readouts.sort(key=lambda r: (phase_rank.get(r.pop('phase', None), 9), r['date']))
        events.extend(readouts[:max_readouts_per_company])

    for e in events:
        e['days_until'] = (datetime.strptime(e['date'], '%Y-%m-%d') - as_of.replace(hour=0, minute=0, second=0,
                                                                                    microsecond=0)).days
    events.sort(key=lambda e: (e['date'], -IMPORTANCE.get(e['event_type'], 0), e['ticker']))
    return events


def write_csv(events, path):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction='ignore')
        w.writeheader()
        w.writerows(events)
    return path


def _ics_escape(text):
    return (str(text or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
            .replace('\r\n', '\\n').replace('\n', '\\n'))


def _fold(line):
    """RFC 5545: lines longer than 75 octets are folded with CRLF + space."""
    raw = line.encode('utf-8')
    if len(raw) <= 75:
        return line
    parts, chunk = [], b''
    for ch in line:
        b = ch.encode('utf-8')
        if len(chunk) + len(b) > (75 if not parts else 74):
            parts.append(chunk.decode('utf-8'))
            chunk = b''
        chunk += b
    parts.append(chunk.decode('utf-8'))
    return '\r\n '.join(parts)


def to_ics(events, calendar_name='Biotech catalysts', stamp=None):
    """All-day iCalendar events; UIDs are stable so re-imports update instead of duplicating."""
    stamp = (stamp or datetime.utcnow()).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//biotech-eval//catalyst calendar//EN',
             'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', f'X-WR-CALNAME:{_ics_escape(calendar_name)}']
    for e in events:
        start = datetime.strptime(e['date'], '%Y-%m-%d')
        key = f"{e['ticker']}|{e['event_type']}|{e['product']}|{e.get('url', '')}"
        uid = hashlib.sha1(key.encode('utf-8')).hexdigest()[:20] + '@biotech-eval'
        approx = ' (approx. date)' if e.get('date_approximate') else ''
        summary = f"{e['ticker']}: {e['event_type']} - {e['product'] or 'n/a'}{approx}"
        desc = f"{e['company']}. {e.get('detail', '')} Source: {e.get('source', '')}."
        lines += ['BEGIN:VEVENT', f'UID:{uid}', f'DTSTAMP:{stamp}',
                  f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{start + timedelta(days=1):%Y%m%d}",
                  f'SUMMARY:{_ics_escape(summary)}', f'DESCRIPTION:{_ics_escape(desc)}']
        if e.get('url'):
            lines.append(f"URL:{e['url']}")
        lines += [f"CATEGORIES:{_ics_escape(e['event_type'])}", 'TRANSP:TRANSPARENT', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return '\r\n'.join(_fold(l) for l in lines) + '\r\n'


def write_ics(events, path, **kwargs):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(to_ics(events, **kwargs))
    return path


def timeline_chart(events, path, max_events=40):
    """One row per company, markers by event type, over the calendar window."""
    if not events:
        return None
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    shown = sorted(events, key=lambda e: (-IMPORTANCE.get(e['event_type'], 0), e['date']))[:max_events]
    tickers = sorted({e['ticker'] for e in shown})
    style = {'PDUFA': ('D', '#c0392b'), 'Advisory Committee': ('s', '#8e44ad'), 'Trial readout': ('o', '#2980b9')}
    fig, ax = plt.subplots(figsize=(11, 0.5 * len(tickers) + 2))
    for kind, (marker, color) in style.items():
        pts = [e for e in shown if e['event_type'] == kind]
        if pts:
            ax.scatter([datetime.strptime(e['date'], '%Y-%m-%d') for e in pts],
                       [tickers.index(e['ticker']) for e in pts], marker=marker, color=color, s=70, label=kind,
                       alpha=0.85, zorder=3)
    for e in shown:
        if e['event_type'] != 'Trial readout':
            ax.annotate(e['product'][:22], (datetime.strptime(e['date'], '%Y-%m-%d'), tickers.index(e['ticker'])),
                        xytext=(5, 6), textcoords='offset points', fontsize=7)
    ax.set_yticks(range(len(tickers)))
    ax.set_yticklabels(tickers)
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax.grid(axis='x', alpha=0.3)
    ax.set_title('Upcoming catalysts')
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def write_calendar(company_data_list, out_dir, as_of=None, horizon_days=365, stamp=None):
    """Write catalysts_<ts>.csv / .ics / .png; returns {'csv', 'ics', 'chart', 'events'}."""
    os.makedirs(out_dir, exist_ok=True)
    events = collect_catalysts(company_data_list, as_of=as_of, horizon_days=horizon_days)
    stamp = stamp or datetime.now().strftime('%Y%m%d_%H%M%S')
    paths = {
        'csv': write_csv(events, os.path.join(out_dir, f'catalysts_{stamp}.csv')),
        'ics': write_ics(events, os.path.join(out_dir, f'catalysts_{stamp}.ics')),
        'chart': timeline_chart(events, os.path.join(out_dir, f'catalysts_{stamp}.png')),
        'events': events,
    }
    logger.info(f"Catalyst calendar: {len(events)} events -> {paths['csv']}")
    return paths
