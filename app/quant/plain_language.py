"""
Plain-language text built only from the computed numbers: the template explanation, glossary and disclaimer.

Deterministic and always available. Claude's friendlier rewrite lives in ``app/ai/report_explainer.py`` and
falls back to this text. Nothing here tells anyone to buy or sell: the app explains, it does not advise.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Set

logger = logging.getLogger(__name__)

DISCLAIMER = (
    'This is an educational tool, not investment advice. StockSense is not a SEBI-registered adviser. '
    'Scores come from past prices and published company data, and the future can differ a lot. '
    'Never invest money you cannot afford to lose, and talk to a SEBI-registered adviser before investing.'
)

GLOSSARY: Dict[str, Dict[str, str]] = {
    'share': {'term': 'Share (stock)', 'simple': 'A tiny piece of ownership in a company. Own a share of TCS and you own a very small part of TCS.'},
    'nse': {'term': 'NSE / BSE', 'simple': 'India\'s two big stock exchanges — the marketplaces where shares are bought and sold.'},
    'nifty': {'term': 'NIFTY 50', 'simple': 'An index of 50 large Indian companies. It works like a "class average" for the market.'},
    'moving_average': {'term': 'Moving average (50-day / 200-day)', 'simple': 'The average price over the last 50 or 200 trading days. It smooths out daily noise so you can see the direction.'},
    'trend': {'term': 'Uptrend / downtrend', 'simple': 'An uptrend is a series of higher prices over time; a downtrend is the opposite.'},
    'momentum': {'term': 'Momentum', 'simple': 'How strongly a price has been moving over 6-12 months. Across many stocks, recent winners have tended to keep winning for a while, but for any single stock it is unreliable and can reverse suddenly.'},
    'volatility': {'term': 'Volatility', 'simple': 'How much the price jumps around. High volatility means a bumpier ride — bigger gains and bigger losses.'},
    'drawdown': {'term': 'Worst fall (drawdown)', 'simple': 'The biggest drop from a high point to a later low. Shows how painful a bad patch has been.'},
    'beta': {'term': 'Beta', 'simple': 'How much a stock tends to move when the whole market moves. Beta 1.5 means it usually moves 1.5× as much.'},
    'rsi': {'term': 'RSI', 'simple': 'A 0-100 gauge of recent buying vs selling. Above 70 often means "overheated", below 30 "oversold".'},
    'roe': {'term': 'Return on equity (ROE)', 'simple': 'Profit for each ₹100 of the owners\' money. Like a school report for how well management uses money. 15%+ is good.'},
    'debt_equity': {'term': 'Debt-to-equity', 'simple': 'How much the company has borrowed compared with what its owners put in. Lower is safer.'},
    'pe': {'term': 'P/E ratio', 'simple': 'Share price ÷ yearly profit per share. A P/E of 25 means you pay ₹25 for each ₹1 the company earns in a year.'},
    'pb': {'term': 'P/B ratio', 'simple': 'Share price compared with the company\'s book value (what it owns minus what it owes).'},
    'peg': {'term': 'PEG ratio', 'simple': 'P/E divided by profit growth. It checks if a high P/E is justified by fast growth. Around 1 is fair.'},
    'market_cap': {'term': 'Market cap', 'simple': 'The total value of all the company\'s shares — the price tag for the whole company.'},
    'liquidity': {'term': 'Liquidity', 'simple': 'How easily you can buy or sell without moving the price. Low liquidity means you might get stuck.'},
    'range': {'term': 'Likely range', 'simple': 'Instead of one "target price", a range the price should land in most of the time. Honest about uncertainty.'},
    'diversification': {'term': 'Diversification', 'simple': 'Not putting all your eggs in one basket — owning many different investments so one bad one hurts less.'},
    'index_fund': {'term': 'Index fund', 'simple': 'A fund that simply buys every stock in an index like the NIFTY 50. A low-cost way to own the whole market.'},
}

PILLAR_TERMS = {
    'trend': ['moving_average', 'trend'],
    'momentum': ['momentum', 'nifty', 'rsi'],
    'stability': ['volatility', 'drawdown', 'beta'],
    'quality': ['roe', 'debt_equity'],
    'valuation': ['pe', 'pb', 'peg'],
    'liquidity': ['liquidity', 'market_cap'],
}

LEARNING_TIPS = {
    'trend': 'Look at a 1-year chart and draw a line along the 200-day average. Is the price mostly above it or below it?',
    'momentum': 'Compare this stock\'s 1-year return with the NIFTY 50\'s. Beating the market consistently is harder than it looks.',
    'stability': 'Ask yourself: if this fell 30% next month, would I panic-sell? If yes, look for steadier stocks.',
    'quality': 'Read the "key financials" of the annual report: is profit growing year after year, and is debt shrinking?',
    'valuation': 'Compare the P/E with 2-3 rival companies in the same industry, not with companies from other industries.',
    'liquidity': 'Stocks that trade very little can be hard to sell in a hurry. Big, well-known companies are easier.',
}


# ---------------------------------------------------------------------- #
#  Template explanation
# ---------------------------------------------------------------------- #

def template_explanation(report: Dict[str, Any]) -> Dict[str, Any]:
    name = report.get('name') or report['symbol']
    verdict = report['score']
    pillars = [p for p in report['pillars'] if p['score'] is not None]
    best = sorted(pillars, key=lambda p: p['score'], reverse=True)
    worst = sorted(pillars, key=lambda p: p['score'])
    # "Ease of trading" is rarely the interesting headline, so skip it when picking strongest/weakest.
    core = [p for p in pillars if p['key'] != 'liquidity'] or pillars
    core_best = max(core, key=lambda p: p['score']) if core else None
    core_worst = min(core, key=lambda p: p['score']) if core else None

    good: List[str] = []
    for p in best:
        if p['score'] >= 60:
            text = next((s['text'] for s in p['signals'] if s['tone'] == 'good'), None)
            good.append(f"{p['name']} ({p['grade']}): {text}" if text else f"{p['name']} scores well ({p['grade']}).")
    watch: List[str] = [f["title"] + ': ' + f['text'] for f in report.get('red_flags', [])]
    for p in worst:
        if p['score'] < 45:
            text = next((s['text'] for s in p['signals'] if s['tone'] == 'bad'), None)
            watch.append(f"{p['name']} ({p['grade']}): {text}" if text else f"{p['name']} scores poorly ({p['grade']}).")

    month = next((o for o in report.get('outlook', []) if o['days'] == 21), None)
    summary = [f"{name} gets {verdict['value']}/100 for a {report['horizon']['label'].lower()} view: {verdict['label'].lower()}. {verdict['meaning']}"]
    if core_best and core_worst and core_best is not core_worst:
        summary.append(f"Its strongest area is {core_best['name'].lower()} and its weakest is {core_worst['name'].lower()}.")
    if report.get('risk'):
        summary.append(report['risk']['plain'])
    if month:
        summary.append(month['plain'])
    summary.append('Remember: the score is a health check, not a prediction of where the price goes next.')

    weakest_key = core_worst['key'] if core_worst else 'trend'
    return {
        'source': 'template',
        'headline': f"{name}: {verdict['label']} ({verdict['value']}/100)" if verdict['value'] is not None else f'{name}: not enough data',
        'simple_summary': ' '.join(summary),
        'good_points': good[:4] or ['No area stands out as clearly strong right now.'],
        'watch_outs': watch[:4] or ['No major warning signs in the data we checked.'],
        'learning_tip': LEARNING_TIPS.get(weakest_key, LEARNING_TIPS['trend']),
    }


def glossary_for(report: Dict[str, Any]) -> List[Dict[str, str]]:
    keys: List[str] = ['share', 'nifty', 'range']
    for p in report['pillars']:
        keys += PILLAR_TERMS.get(p['key'], [])
    keys.append('diversification')
    seen: Set[str] = set()
    out = []
    for k in keys:
        if k not in seen and k in GLOSSARY:
            seen.add(k)
            out.append({'key': k, **GLOSSARY[k]})
    return out
