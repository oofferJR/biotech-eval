"""CLI: python -m dossier {scan,build,log} ..."""

import argparse
import logging
import os
import sys
from datetime import datetime


def main(argv=None):
    p = argparse.ArgumentParser(prog='python -m dossier', description='Catalyst dossiers for upcoming trial readouts')
    sub = p.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('scan', help='List upcoming randomized Phase 2/3 readouts in a universe')
    s.add_argument('--universe', default='test_sets/biotech_universe_2022_full.csv')
    s.add_argument('--max-float', type=float, default=None,
                   help='only companies whose public float (USD millions, in the universe file) is at most this')
    s.add_argument('--from', dest='start', default=datetime.now().strftime('%Y-%m'))
    s.add_argument('--to', dest='end', default=None, help='YYYY-MM (default: 9 months ahead)')

    b = sub.add_parser('build', help='Collect sources and write a dossier for one trial')
    b.add_argument('--nct', required=True)
    b.add_argument('--ticker')
    b.add_argument('--llm', action='store_true', help='Add a Claude review (needs Anthropic credentials)')
    b.add_argument('--expected-readout', help='YYYY-MM-DD, if the registry date is stale')
    b.add_argument('--out', default='dossiers')

    lg = sub.add_parser('log', help='Record your own probability for a readout (timestamped)')
    lg.add_argument('--nct', required=True)
    lg.add_argument('--ticker')
    lg.add_argument('--probability', type=float, required=True)
    lg.add_argument('--low', type=float)
    lg.add_argument('--high', type=float)
    lg.add_argument('--note', default='')
    lg.add_argument('--out', default='dossiers')

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(message)s')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    from dossier import build as B

    if args.cmd == 'scan':
        import pandas as pd
        end = args.end
        if not end:
            y, m = map(int, args.start.split('-'))
            m += 9
            end = f"{y + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}"
        universe = pd.read_csv(args.universe, dtype=str).fillna('')
        if args.max_float is not None and 'public_float_musd' in universe:
            fl = pd.to_numeric(universe['public_float_musd'], errors='coerce')
            universe = universe[fl.isna() | (fl <= args.max_float)]
        df = B.scan(universe, args.start, end)
        if df.empty:
            print('No upcoming readouts found. Widen --from/--to, or check that the universe has a name column.')
            return 0
        print(df.to_string(index=False))
        return 0

    if args.cmd == 'log':
        B.log_prediction(os.path.join(args.out, 'predictions.csv'), args.nct, args.ticker, 'analyst',
                         args.probability, args.low, args.high, note=args.note)
        print(f"Logged {args.probability:.0%} for {args.nct}")
        return 0

    import main as app
    config = app.load_config()
    fetchers = app.build_fetchers(config, skip=['trials', 'fda'])
    industry_df = None
    try:
        from analysis.readout_backtest import build_industry_dataset
        industry_df, _ = build_industry_dataset()
    except Exception as e:
        logging.warning(f"industry readout dataset unavailable ({e}); sponsor track record from related trials only")
    exp = datetime.strptime(args.expected_readout, '%Y-%m-%d') if args.expected_readout else None
    md, d, review = B.build(args.nct, args.ticker, args.out, use_llm=args.llm, fetchers=fetchers,
                            expected_readout=exp, industry_df=industry_df)
    print(f"Dossier: {md}")
    if args.llm and review is None:
        print("Claude review was not added (see warnings above).")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
