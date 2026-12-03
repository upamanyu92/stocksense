"""
Run the small-cap screen and save the Markdown report, charts and JSON.

    python -m scripts.smallcap_screen                      # Nifty Smallcap 250, top 20
    python -m scripts.smallcap_screen --position 200000    # your position size sets the liquidity floor
    python -m scripts.smallcap_screen --no-backtest        # skip the random-basket check (faster)

Optional hand-collected governance data (pledge, promoter holding change, audit issues, ASM/GSM) goes in
data/screener/governance.csv; see data/screener/governance.example.csv.
"""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.quant.screen import report  # noqa: E402
from app.quant.screen.filters import Thresholds  # noqa: E402
from app.quant.screen.run import run_screen  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--index', default='smallcap250', choices=['smallcap250', 'midcap150', 'nifty500'])
    p.add_argument('--top', type=int, default=20)
    p.add_argument('--position', type=float, default=Thresholds.position_inr, help='planned position size in rupees')
    p.add_argument('--no-backtest', action='store_true')
    p.add_argument('--no-engine', action='store_true', help='skip the per-stock engine view for the top picks')
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(message)s')
    result = run_screen(index=args.index, top_n=args.top, thresholds=Thresholds(position_inr=args.position),
                        with_backtest=not args.no_backtest, with_engine=not args.no_engine,
                        progress=lambda m: print('…', m, flush=True))
    folder = report.write(result)
    print(f"\n{result['survivors_count']} of {result['universe_count']} passed the filters; "
          f"top {len(result['top'])}: {', '.join(r['symbol'] for r in result['top']) or 'none'}")
    if result.get('backtest'):
        print('Random-basket check:', result['backtest']['verdict'])
    print('Report:', os.path.join(folder, 'report.md'))


if __name__ == '__main__':
    main()
