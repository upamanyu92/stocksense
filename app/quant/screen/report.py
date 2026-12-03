"""
Saves a screen result as ``results.json``, a Markdown report and PNG charts in ``data/screener/runs/<stamp>/``.

Charts (Matplotlib, static):
    family_scores.png   heatmap of family scores for the top picks (one blue ramp: darker = stronger)
    prices.png          small multiples: last year of prices with 50/200-day averages and the stop level
    delivery.png        small multiples: daily delivery % with the 60-session average
    industries.png      top picks per industry
    market_cap.png      market value of each top pick
    backtest.png        each period's return of the picks minus random baskets (when the check ran)
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional

from app.quant.screen.run import SCREEN_DIR

RUNS_DIR = os.path.join(SCREEN_DIR, 'runs')

# Reference palette (dataviz skill): categorical slots 1-3, text inks, blue sequential ramp.
BLUE, ORANGE, AQUA = '#257de0', '#f47230', '#00b894'
TEXT, MUTED, GRID = '#191919', '#666666', '#e6e6e6'
SEQ_BLUE = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']


# ---------------------------------------------------------------------- formatting
def pct(v: Optional[float], digits: int = 0) -> str:
    return '–' if v is None else f'{v * 100:+.{digits}f}%'


def rupees(v: Optional[float]) -> str:
    return '–' if v is None else f'₹{v:,.2f}'


def crore(v: Optional[float]) -> str:
    return '–' if v is None else f'₹{v / 1e7:,.0f} cr'


def _cell(v: Any) -> str:
    return '–' if v is None else str(v).replace('|', '/')


def markdown(result: Dict[str, Any], charts: List[str]) -> str:
    L: List[str] = []
    add = L.append
    add(f"# Small-cap screen: {result['index']} ({result['as_of']})\n")
    add(f"_{result['disclaimer']}_\n")
    top = result['top']
    add('## Summary\n')
    add(f"- {result['universe_count']} stocks in the list, {result['survivors_count']} passed the hard filters, "
        f"{len(top) + result['also_kept_count']} had enough families agreeing; the top {len(top)} are below.")
    unavailable = [f['name'] for f in result['families'] if not f['available']]
    if unavailable:
        add(f"- Not used (no data source yet): {', '.join(unavailable)}. Agreement is judged on the other families.")
    add(f"- Delivery % covers the last {result['delivery_sessions']} sessions of NSE bhavcopy.")
    add('- Governance data file: ' + ('used.' if result['governance_file_used'] else
        'not found, so pledge, promoter-holding, audit and ASM/GSM checks were not run (see "Not checked").'))
    bt = result.get('backtest')
    if bt:
        add(f"- Price-only check over {bt['period_count']} periods of {bt['hold_days']} sessions: {bt['verdict']}")
    add('')

    add('## Filter funnel\n')
    add('| Stage | Removed | Remaining |\n|---|---:|---:|')
    for f in result['funnel']:
        add(f"| {f['stage']} | {f.get('removed', '')} | {f['remaining']} |")
    add('')
    add('## Not checked\n')
    add('Rules whose data was missing for some stocks. "Not checked" is not the same as "clean".\n')
    add('| Rule | Passed | Failed | Not checked | Skipped |\n|---|---:|---:|---:|---:|')
    for c in result['coverage']:
        add(f"| {c['rule']} | {c.get('pass', 0)} | {c.get('fail', 0)} | {c.get('unknown', 0)} | {c.get('skipped', 0)} |")
    add('')

    fams = [f for f in result['families'] if f['available']]
    add(f'## Top {len(top)}\n')
    if not top:
        add('No stock had enough families agreeing this time. That is a valid result: the screen does not force picks.\n')
    else:
        head = ['#', 'Stock', 'Industry'] + [f['name'] for f in fams] + ['Composite', 'Price', 'Stop', 'Worst gap',
                                                                         'Traded/day', 'Health', 'Risk']
        add('| ' + ' | '.join(head) + ' |')
        add('|' + '|'.join(['---:', '---', '---'] + ['---:'] * (len(head) - 3)) + '|')
        for i, r in enumerate(top, 1):
            risk, eng = r['risk'], r.get('engine') or {}
            cells = [i, f"**{r['symbol']}** {r['name']}", r['industry']] + [_cell(r['families'].get(f['key'])) for f in fams]
            cells += [r['judgement']['composite'], rupees(risk['price']),
                      f"{rupees(risk['stop'])} ({pct(-risk['stop_distance'])})" if risk.get('stop') else '–',
                      pct(risk.get('worst_gap')), crore(r.get('traded_value')),
                      f"{eng.get('health_score')} {eng.get('health_label', '')}" if eng else '–', eng.get('risk_level') or '–']
            add('| ' + ' | '.join(_cell(c) for c in cells) + ' |')
        add('')
        add(f"Families score 0-100 as a percentile among the {result['survivors_count']} survivors; a family agrees at "
            f"{result['rules']['agree_at']:g}+. The stop is the lower triple barrier, {result['rules']['stop']}. "
            'Stops do not protect against gaps: the worst gap column is the biggest overnight fall in 3 years.\n')
        add('### Why each one is here\n')
        for r in top:
            eng = r.get('engine') or {}
            add(f"**{r['symbol']}** ({r['name']}): " + '; '.join(r['signals']) + '.')
            extra = []
            if eng.get('prob_up_3m') is not None:
                lo, hi = eng['range68_3m']
                extra.append(f"engine: 2-in-3 price range in 3 months {rupees(lo)}–{rupees(hi)} "
                             f"(chance of a higher price is the {eng['prob_up_3m']:.0%} market base rate; the engine does not predict direction)")
            if eng.get('red_flags'):
                extra.append('red flags: ' + ', '.join(eng['red_flags']))
            if r['not_checked']:
                extra.append('not checked: ' + ', '.join(r['not_checked']))
            if extra:
                add('  ' + '; '.join(extra) + '.')
            add('')

    if result['near_misses']:
        add('## Near misses\n')
        add('| Stock | Composite | Why it was left out |\n|---|---:|---|')
        for r in result['near_misses']:
            add(f"| {r['symbol']} | {_cell(r['composite'])} | {'; '.join(r['reasons'])} |")
        add('')

    if bt:
        add('## Does the screen beat random picks?\n')
        lo, hi = bt['excess_95ci']
        add(f"{bt['verdict']} Average return of the picks minus random baskets: {pct(bt['mean_excess_vs_random'], 1)} per "
            f"{bt['hold_days']}-session period (95% interval {pct(lo, 1)} to {pct(hi, 1)}); the picks beat the median "
            f"random basket in {bt['periods_beating_random_median']} of {bt['period_count']} periods.\n")
        add('Limits:\n')
        for line in bt['limits']:
            add(f'- {line}')
        add('')

    if charts:
        add('## Charts\n')
        for c in charts:
            add(f'![{c}](charts/{c})\n')

    add('## Removed stocks\n')
    add('| Stock | Rule | Detail |\n|---|---|---|')
    for r in result['removed']:
        add(f"| {r['symbol']} | {r['rule']} | {_cell(r['detail'])} |")
    add('')
    return '\n'.join(L)


# ---------------------------------------------------------------------- charts
def _style(ax):
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=7, length=0)
    ax.grid(axis='y', color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def charts(result: Dict[str, Any], out_dir: str) -> List[str]:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    import pandas as pd

    plt.rcParams.update({'font.size': 8, 'text.color': TEXT, 'axes.labelcolor': MUTED, 'axes.titlesize': 9,
                         'axes.titlecolor': TEXT, 'figure.facecolor': 'white', 'axes.facecolor': 'white'})
    os.makedirs(out_dir, exist_ok=True)
    made: List[str] = []
    top = result['top']
    fams = [f for f in result['families'] if f['available']]

    def save(fig, name):
        fig.savefig(os.path.join(out_dir, name), dpi=150, bbox_inches='tight')
        plt.close(fig)
        made.append(name)

    if top:
        # family heatmap
        cols = [f['name'] for f in fams] + ['Composite']
        data = [[r['families'].get(f['key']) for f in fams] + [r['judgement']['composite']] for r in top]
        frame = pd.DataFrame(data, index=[r['symbol'] for r in top], columns=cols).astype(float)
        cmap = LinearSegmentedColormap.from_list('seq_blue', SEQ_BLUE)
        fig, ax = plt.subplots(figsize=(1.3 * len(cols) + 1.6, 0.32 * len(top) + 1.2))
        ax.imshow(frame.to_numpy(), cmap=cmap, vmin=0, vmax=100, aspect='auto')
        ax.set_xticks(range(len(cols)), cols, rotation=0)
        ax.set_yticks(range(len(top)), frame.index)
        ax.tick_params(length=0, labelsize=7, colors=TEXT)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_xticks([x - 0.5 for x in range(1, len(cols))], minor=True)
        ax.set_yticks([y - 0.5 for y in range(1, len(top))], minor=True)
        ax.grid(which='minor', color='white', linewidth=2)
        ax.tick_params(which='minor', length=0)
        for (i, j), v in pd.DataFrame(frame.to_numpy()).stack().items():
            ax.text(j, i, f'{v:.0f}', ha='center', va='center', fontsize=6.5, color='white' if v >= 60 else TEXT)
        ax.set_title('Family scores for the top picks (0-100 percentile, darker = stronger)', loc='left')
        save(fig, 'family_scores.png')

        # price small multiples
        n = len(top)
        cols_n = 4
        rows_n = math.ceil(n / cols_n)
        fig, axes = plt.subplots(rows_n, cols_n, figsize=(11, 2.1 * rows_n), squeeze=False)
        for ax, r in zip(axes.flat, top):
            c = r['chart']
            x = pd.to_datetime(c['dates'])
            ax.plot(x, c['close'], color=BLUE, linewidth=1.4, label='Price')
            ax.plot(x, c['sma50'], color=ORANGE, linewidth=1.0, label='50-day average')
            ax.plot(x, c['sma200'], color=AQUA, linewidth=1.0, label='200-day average')
            if r['risk'].get('stop'):
                ax.axhline(r['risk']['stop'], color=MUTED, linewidth=0.9, linestyle=(0, (4, 3)), label='Stop')
            ax.set_title(r['symbol'], loc='left', fontsize=8)
            ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(interval=4))
            ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter('%b %y'))
            _style(ax)
        for ax in list(axes.flat)[n:]:
            ax.axis('off')
        handles, labels = axes.flat[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc='upper left', ncol=4, frameon=False, bbox_to_anchor=(0.0, 1.0 + 0.12 / rows_n))
        fig.suptitle('Last year of prices with 50/200-day averages and the stop level (₹)', x=0.0, ha='left',
                     y=1.0 + 0.25 / rows_n, fontsize=9)
        fig.tight_layout()
        save(fig, 'prices.png')

        # delivery small multiples
        with_del = [r for r in top if r['chart'].get('delivery_pct')]
        if with_del:
            rows_n = math.ceil(len(with_del) / cols_n)
            fig, axes = plt.subplots(rows_n, cols_n, figsize=(11, 1.8 * rows_n), squeeze=False, sharey=True)
            for ax, r in zip(axes.flat, with_del):
                x = pd.to_datetime(r['chart']['delivery_dates'])
                y = pd.Series(r['chart']['delivery_pct'], dtype=float)
                ax.plot(x, y, color=BLUE, linewidth=1.2)
                ax.axhline(y.tail(60).mean(), color=MUTED, linewidth=0.9, linestyle=(0, (4, 3)))
                ax.set_title(r['symbol'], loc='left', fontsize=8)
                ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter('%d %b'))
                ax.xaxis.set_major_locator(matplotlib.dates.WeekdayLocator(interval=4))
                _style(ax)
            for ax in list(axes.flat)[len(with_del):]:
                ax.axis('off')
            fig.suptitle('Delivery % each session (share of traded shares actually taken delivery of); dashed = average',
                         x=0.0, ha='left', fontsize=9)
            fig.tight_layout()
            save(fig, 'delivery.png')

        # industries
        counts = pd.Series([r['industry'] for r in top]).value_counts().sort_values()
        fig, ax = plt.subplots(figsize=(7, 0.32 * len(counts) + 0.9))
        ax.barh(counts.index, counts.values, color=BLUE, height=0.6)
        for i, v in enumerate(counts.values):
            ax.text(v + 0.05, i, str(v), va='center', fontsize=7, color=TEXT)
        _style(ax)
        ax.grid(axis='y', visible=False)
        ax.grid(axis='x', color=GRID, linewidth=0.6)
        ax.set_title('Top picks by industry', loc='left')
        save(fig, 'industries.png')

        # market cap
        caps = pd.Series({r['symbol']: (r.get('market_cap') or 0) / 1e7 for r in top}).sort_values()
        caps = caps[caps > 0]
        if len(caps):
            fig, ax = plt.subplots(figsize=(7, 0.3 * len(caps) + 0.9))
            ax.barh(caps.index, caps.values, color=BLUE, height=0.6)
            for i, v in enumerate(caps.values):
                ax.text(v * 1.01, i, f'{v:,.0f}', va='center', fontsize=7, color=TEXT)
            _style(ax)
            ax.grid(axis='y', visible=False)
            ax.grid(axis='x', color=GRID, linewidth=0.6)
            ax.set_title('Market value of each top pick (₹ crore)', loc='left')
            save(fig, 'market_cap.png')

    bt = result.get('backtest')
    if bt:
        p = pd.DataFrame(bt['periods'])
        excess = (p['top_return'] - p['random_mean']) * 100
        fig, ax = plt.subplots(figsize=(8, 3))
        ax.bar(pd.to_datetime(p['start']), excess, width=40, color=BLUE)
        ax.axhline(0, color=MUTED, linewidth=0.8)
        _style(ax)
        lo, hi = bt['excess_95ci']
        ax.set_title(f"Picks minus random baskets, each {bt['hold_days']}-session period (percentage points). "
                     f"Average {bt['mean_excess_vs_random'] * 100:+.1f}, 95% interval {lo * 100:+.1f} to {hi * 100:+.1f}",
                     loc='left', fontsize=8)
        save(fig, 'backtest.png')
    return made


# ---------------------------------------------------------------------- saving
def write(result: Dict[str, Any], runs_dir: Optional[str] = None, with_charts: bool = True) -> str:
    runs_dir = runs_dir or RUNS_DIR
    stamp = result['generated_at'].replace(':', '').replace('-', '')[:13]
    out = os.path.join(runs_dir, stamp)
    os.makedirs(out, exist_ok=True)
    made = charts(result, os.path.join(out, 'charts')) if with_charts else []
    result = {**result, 'charts': made, 'run_id': stamp}
    with open(os.path.join(out, 'results.json'), 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out, 'report.md'), 'w', encoding='utf-8') as fh:
        fh.write(markdown(result, made))
    return out


def latest(runs_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    runs_dir = runs_dir or RUNS_DIR
    if not os.path.isdir(runs_dir):
        return None
    for name in sorted(os.listdir(runs_dir), reverse=True):
        path = os.path.join(runs_dir, name, 'results.json')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                return json.load(fh)
    return None
