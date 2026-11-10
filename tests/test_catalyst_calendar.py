"""Catalyst calendar: collection, CSV/ICS output and the dashboard panel."""

import csv
from datetime import datetime

from output import catalyst_calendar as cc

AS_OF = datetime(2026, 11, 10)


def _company(ticker='VRTX', name='Vertex Pharmaceuticals'):
    return {
        'ticker': ticker, 'name': name,
        'regulatory': {'upcoming_fda_dates': [
            {'date': '2026-11-30', 'drug_name': 'povetacicept', 'event_type': 'PDUFA', 'source': 'SEC 8-K',
             'url': 'https://sec.gov/x'},
            {'date': '2026-11-01', 'drug_name': 'cemdisiran', 'event_type': 'PDUFA', 'date_approximate': True},
            {'date': '2026-01-01', 'drug_name': 'old', 'event_type': 'PDUFA'},                 # past
            {'date': '2028-01-01', 'drug_name': 'far', 'event_type': 'PDUFA'},                 # beyond horizon
            {'date': '2027-03-01', 'drug_name': 'exa-cel', 'event_type': 'Advisory Committee',
             'committee': 'CTGTAC'},
        ]},
        'pipeline': {'trials': [
            {'nct_id': 'NCT1', 'title': 'Pivotal study', 'phase': 'Phase 3', 'status': 'Recruiting',
             'primary_completion_date': '2027-01-25', 'intervention_names': ['VX-993 IV', 'VX-993 oral', 'Placebo'],
             'is_lead_sponsor': True},
            {'nct_id': 'NCT2', 'title': 'Phase 1', 'phase': 'Phase 1', 'status': 'Recruiting',
             'primary_completion_date': '2027-02-01', 'intervention_names': ['VX-1'], 'is_lead_sponsor': True},
            {'nct_id': 'NCT3', 'title': 'Partner study', 'phase': 'Phase 3', 'status': 'Recruiting',
             'primary_completion_date': '2027-02-01', 'intervention_names': ['Other'], 'is_lead_sponsor': False},
            {'nct_id': 'NCT4', 'title': 'Done', 'phase': 'Phase 3', 'status': 'Completed',
             'primary_completion_date': '2027-02-01', 'intervention_names': ['VX-2'], 'is_lead_sponsor': True},
        ]},
    }


def test_collect_catalysts_filters_and_orders():
    events = cc.collect_catalysts([_company()], as_of=AS_OF)
    assert [(e['event_type'], e['product']) for e in events] == [
        ('PDUFA', 'cemdisiran'),           # approximate month: still upcoming during that month
        ('PDUFA', 'povetacicept'),
        ('Trial readout', 'VX-993 IV'),     # formulation variant and placebo dropped
        ('Advisory Committee', 'exa-cel'),
    ]
    assert events[1]['days_until'] == 20
    readout = events[2]
    assert readout['date_approximate'] is True and readout['url'].endswith('NCT1')


def test_csv_and_ics(tmp_path):
    events = cc.collect_catalysts([_company(), _company('ALNY', 'Alnylam; RNAi, Inc.')], as_of=AS_OF)
    path = cc.write_csv(events, tmp_path / 'c.csv')
    rows = list(csv.DictReader(open(path, encoding='utf-8')))
    assert len(rows) == len(events) and rows[0]['ticker'] in ('VRTX', 'ALNY')

    ics = cc.to_ics(events, stamp=datetime(2026, 11, 10, 12))
    assert ics.startswith('BEGIN:VCALENDAR\r\n') and ics.endswith('END:VCALENDAR\r\n')
    assert ics.count('BEGIN:VEVENT') == len(events)
    assert 'DTSTART;VALUE=DATE:20261130' in ics and 'DTEND;VALUE=DATE:20261201' in ics
    assert 'Alnylam\\; RNAi\\, Inc.' in ics.replace('\r\n ', '')       # escaped, unfolded
    assert all(len(line.encode('utf-8')) <= 75 for line in ics.split('\r\n'))
    # stable UIDs: same events -> same UIDs
    uids = [l for l in ics.split('\r\n') if l.startswith('UID:')]
    assert uids == [l for l in cc.to_ics(events).split('\r\n') if l.startswith('UID:')]
    assert len(set(uids)) == len(uids)


def test_write_calendar_and_chart(tmp_path):
    out = cc.write_calendar([_company()], str(tmp_path), as_of=AS_OF, stamp='t')
    assert (tmp_path / 'catalysts_t.csv').exists() and (tmp_path / 'catalysts_t.ics').exists()
    assert out['chart'] and (tmp_path / 'catalysts_t.png').exists()
    assert cc.timeline_chart([], str(tmp_path / 'none.png')) is None


def test_dashboard_catalyst_panel():
    from output.dashboard import create_catalyst_panel
    panel = create_catalyst_panel([{'company': 'Vertex', 'data': _company(), 'scores': {}}])
    assert panel.page_size == 15 and len(panel.data) >= 3
    empty = create_catalyst_panel([{'company': 'X', 'data': {'ticker': 'X'}, 'scores': {}}])
    assert 'No upcoming catalysts' in empty.children
