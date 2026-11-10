"""Dashboard tables keep their text inside their cells and below their titles."""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.table import Table

from analysis.visualization import DataVisualizer, fit_text

LONG_CONDITIONS = ['Advanced Malignancies', 'Advanced Non-Small Cell Lung Cancer With Very Long Qualifiers',
                   'Autoimmune Encephalitis', 'B-cell Lymphoma', 'Heterozygous Familial Hypercholesterolemia']


def _company():
    candidates = [{'name': f'Extremely-Long-Investigational-Product-Name-{i} Lipid Nanoparticle Formulation',
                   'highest_phase': 3 - i % 3, 'highest_phase_str': ['Phase 3', 'Phase 2', 'Phase 1'][i % 3],
                   'conditions': LONG_CONDITIONS, 'status': 'Active, not recruiting', 'trials': ['x'] * i}
                  for i in range(6)]
    scores = {'overall_score': 61.0, 'rating': 'Moderate Buy',
              'category_scores': {c: {'score': 60} for c in ('financial', 'pipeline', 'regulatory', 'market', 'management')},
              'strengths': ['A very long strength statement that goes on and on about cash runway and more ' * 2] * 3,
              'weaknesses': ['Short'], 'opportunities': ['Opportunity ' * 20] * 3, 'threats': ['T'] * 3}
    return {'name': 'Acme', 'ticker': 'ACME', 'financial': {}, 'pipeline': {'drug_candidates': candidates},
            'market': {}}, scores


def _check_tables_fit(fig):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    checked = 0
    for ax in fig.axes:
        title = ax.title.get_window_extent(renderer) if ax.get_title() else None
        for table in [c for c in ax.get_children() if isinstance(c, Table)]:
            tbox = table.get_window_extent(renderer)
            if title is not None:
                assert tbox.y1 <= title.y0 + 1, f"table overlaps title '{ax.get_title()}'"
            for (row, col), cell in table.get_celld().items():
                cbox, text = cell.get_window_extent(renderer), cell.get_text()
                if not text.get_text():
                    continue
                t = text.get_window_extent(renderer)
                assert t.x0 >= cbox.x0 - 1 and t.x1 <= cbox.x1 + 1, f"text spills sideways in {ax.get_title()} {row},{col}"
                assert t.y0 >= cbox.y0 - 1 and t.y1 <= cbox.y1 + 1, f"text spills vertically in {ax.get_title()} {row},{col}"
                checked += 1
    return checked


def test_dashboard_tables_do_not_overflow(tmp_path, monkeypatch):
    captured = {}
    real_savefig = plt.savefig

    def keep_open(path, **kwargs):
        captured['fig'] = plt.gcf()
        real_savefig(path, **kwargs)

    monkeypatch.setattr(plt, 'savefig', keep_open)
    monkeypatch.setattr(plt, 'close', lambda *a, **k: None)
    company, scores = _company()
    path = DataVisualizer(str(tmp_path))._generate_dashboard(company, scores, 'ACME')
    assert path and (tmp_path / 'ACME_dashboard.png').exists()
    assert _check_tables_fit(captured['fig']) >= 20      # candidates (25 cells) + SWOT (8)
    plt.close('all')


def test_fit_text():
    assert fit_text('short', 20) == 'short'
    wrapped = fit_text('one two three four five six seven eight', 10, max_lines=2)
    lines = wrapped.split('\n')
    assert len(lines) == 2 and all(len(l) <= 10 for l in lines) and lines[-1].endswith('…')
    assert fit_text('', 10) == ''
