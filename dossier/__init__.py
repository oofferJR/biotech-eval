"""
Catalyst dossiers: everything public about one upcoming trial readout, the
red-flag checklist (backtested in analysis.readout_backtest), and an optional
Claude review of the evidence.

    python -m dossier scan  --universe test_sets/biotech_universe_2022_full.csv
    python -m dossier build --nct NCT05065216 --ticker DMAC [--llm]
    python -m dossier log   --nct NCT05065216 --probability 0.15 --note "manual review"
"""
