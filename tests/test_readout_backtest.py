"""Readout checklist backtest: outcome labels, design flags, sponsor record, returns, report."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from analysis import readout_backtest as rb


def _study(primary='HAM-D total score change at week 6', conditions=('Major Depressive Disorder',), n=80,
           status='COMPLETED', why='', results=None, arms=('EXPERIMENTAL', 'PLACEBO_COMPARATOR'), n_primary=1):
    s = {'protocolSection': {
        'identificationModule': {'nctId': 'NCT1', 'briefTitle': 'A study'},
        'statusModule': {'overallStatus': status, 'whyStopped': why},
        'conditionsModule': {'conditions': list(conditions)},
        'designModule': {'phases': ['PHASE3'], 'enrollmentInfo': {'count': n},
                         'designInfo': {'allocation': 'RANDOMIZED', 'maskingInfo': {'masking': 'QUADRUPLE'}}},
        'outcomesModule': {'primaryOutcomes': [{'measure': primary}] * n_primary},
        'armsInterventionsModule': {'armGroups': [{'type': a} for a in arms],
                                    'interventions': [{'name': 'Drug X'}, {'name': 'Placebo'}]},
    }}
    if results is not None:
        s['resultsSection'] = {'outcomeMeasuresModule': {'outcomeMeasures': results}}
    return s


def test_parse_p():
    assert rb.parse_p('<0.0001') == pytest.approx(0.0001)
    assert rb.parse_p('0.049') == pytest.approx(0.049)
    assert rb.parse_p('>0.05') == pytest.approx(0.05)
    assert rb.parse_p('NA') is None and rb.parse_p(None) is None and rb.parse_p('12') is None


def test_readout_label():
    met = _study(results=[{'type': 'PRIMARY', 'analyses': [{'pValue': '0.21'}, {'pValue': '0.012'}]},
                          {'type': 'SECONDARY', 'analyses': [{'pValue': '0.9'}]}])
    assert rb.readout_label(met) == (1, 'posted_results', pytest.approx(0.012))
    missed = _study(results=[{'type': 'PRIMARY', 'analyses': [{'pValue': '0.31'}]}])
    assert rb.readout_label(missed)[0] == 0
    futile = _study(status='TERMINATED', why='Stopped for futility at the interim analysis')
    assert rb.readout_label(futile) == (0, 'stopped_futility', None)
    business = _study(status='TERMINATED', why='Sponsor business decision')
    assert rb.readout_label(business) == (None, None, None)
    safety = _study(status='TERMINATED', why='Safety concerns raised by DSMB about efficacy and tolerability')
    assert rb.readout_label(safety) == (None, None, None)
    assert rb.readout_label(_study()) == (None, None, None)


def test_design_features():
    f = rb.design_features(_study())
    assert f['placebo_prone'] and f['subjective_endpoint'] and f['small_trial'] and not f['multiple_primary']
    assert f['double_blind'] and f['placebo_controlled'] and f['phase'] == 'Phase 3'
    hard = rb.design_features(_study(primary='Overall survival', conditions=('Non-small Cell Lung Cancer',), n=600,
                                     n_primary=2))
    assert not hard['placebo_prone'] and not hard['subjective_endpoint'] and not hard['small_trial']
    assert hard['multiple_primary'] and hard['oncology']


def test_sponsor_record_is_point_in_time():
    df = pd.DataFrame({'ticker': ['A', 'A', 'A', 'B'],
                       'primary_completion': pd.to_datetime(['2018-01-01', '2018-03-01', '2020-01-01', '2020-01-01']),
                       'met': [1, 0, 0, 1]})
    out = rb.add_sponsor_record(df).set_index(['ticker', 'primary_completion'])['unproven_sponsor']
    assert out[('A', pd.Timestamp('2018-01-01'))]          # no earlier win
    assert out[('A', pd.Timestamp('2018-03-01'))]          # the Jan win is < 180 days earlier: not yet counted
    assert not out[('A', pd.Timestamp('2020-01-01'))]
    assert out[('B', pd.Timestamp('2020-01-01'))]


def test_window_excess_return():
    idx = pd.date_range('2020-01-01', periods=300, freq='D')
    stock = pd.DataFrame({'close': np.linspace(10, 20, 300)}, index=idx)
    bench = pd.DataFrame({'close': np.full(300, 50.0)}, index=idx)
    r = rb.window_excess_return(stock, bench, datetime(2020, 2, 1), datetime(2020, 6, 1))
    assert r == pytest.approx(stock.loc['2020-06-01', 'close'] / stock.loc['2020-02-01', 'close'] - 1, rel=1e-6)
    assert rb.window_excess_return(stock, bench, datetime(2020, 9, 1), datetime(2021, 3, 1)) is None   # incomplete
    assert rb.window_excess_return(None, bench, datetime(2020, 2, 1), datetime(2020, 6, 1)) is None


def test_report_and_markdown(tmp_path):
    rows = []
    for i in range(40):
        flags = {f: bool((i >> k) & 1) for k, f in enumerate(rb.RED_FLAGS)}
        k = sum(flags.values())
        rows.append({'ticker': f'T{i % 8}', 'met': int(k <= 1), **flags, 'red_flags': k,
                     'excess_return': 0.1 - 0.1 * k, 'phase': 'Phase 3', 'oncology': False, 'double_blind': True,
                     'placebo_controlled': True})
    df = pd.DataFrame(rows)
    rep = rb.report(df, {'candidates': 50, 'randomized': 45, 'labelled': 40})
    assert rep['trials'] == 40 and rep['flag_count_auc'] == pytest.approx(1.0)
    assert [b['red_flags'] for b in rep['by_count']] == ['0', '1', '2', '3+']
    rep['exploratory'] = rb.exploratory(df)
    md = tmp_path / 'r.md'
    rb.write_markdown(rep, md)
    text = md.read_text(encoding='utf-8')
    assert 'Placebo-prone indication' in text and 'AUC **1.00**' in text and 'Exploratory' in text
