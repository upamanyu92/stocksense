"""
Portfolio facts, calculated without AI: totals, concentration, diversification, losers and over-weighted positions.

``facts()`` turns the stored holdings into a small dict of numbers and labels. The template text below is built
only from those facts. Claude's commentary (``app/ai/portfolio_commentary.py``) explains the same facts and may
not add numbers of its own.
"""
from __future__ import annotations

from typing import Any, Dict, List

HIGH_TOP_WEIGHT = 30.0       # % of the portfolio in one stock
MODERATE_TOP_WEIGHT = 15.0
FEW_EFFECTIVE = 5            # "effective number of holdings" below this = concentrated
SOME_EFFECTIVE = 10
DEEP_LOSS = -30.0            # % below the buy price
OVERWEIGHT_MULTIPLE = 2.0    # a holding above 2x an equal share counts as over-weighted

KINDS = ('summary', 'risk', 'allocation', 'recommendation')


def facts(holdings: List[Dict[str, Any]], summary: Dict[str, Any], allocation: List[Dict[str, Any]]) -> Dict[str, Any]:
    """All numbers the portfolio write-up may use, rounded the way they are shown."""
    weights = [float(a.get('allocation_percent') or 0) for a in allocation]
    n = len(weights)
    hhi = sum((w / 100) ** 2 for w in weights)
    effective = round(1 / hhi, 1) if hhi > 0 else 0.0
    top = round(max(weights), 1) if weights else 0.0
    equal = 100 / n if n else 0
    over = [{'symbol': a['stock_symbol'], 'weight_percent': round(float(a['allocation_percent']), 1)}
            for a in allocation if n > 1 and float(a.get('allocation_percent') or 0) > OVERWEIGHT_MULTIPLE * equal]
    losers = [h for h in holdings if float(h.get('pnl_percent') or 0) < 0]
    deep = [{'symbol': h['stock_symbol'], 'pnl_percent': round(float(h['pnl_percent']), 1)}
            for h in holdings if float(h.get('pnl_percent') or 0) <= DEEP_LOSS]

    if top > HIGH_TOP_WEIGHT or (n and effective < FEW_EFFECTIVE):
        concentration = 'High'
    elif top > MODERATE_TOP_WEIGHT or (n and effective < SOME_EFFECTIVE):
        concentration = 'Moderate'
    else:
        concentration = 'Low'

    flags: List[str] = []
    if top > HIGH_TOP_WEIGHT:
        flags.append(f'One stock is {top}% of the portfolio, so a fall in that one company hurts a lot.')
    if n and effective < FEW_EFFECTIVE:
        flags.append(f'The money is spread like {effective} equal holdings, which is concentrated.')
    if deep:
        flags.append(f'{len(deep)} holding(s) are 30% or more below the buy price.')
    if n and n < 5:
        flags.append(f'Only {n} holding(s); most guides suggest at least 10 stocks across different sectors.')

    return {
        'holdings_count': int(summary.get('holdings_count') or len(holdings)),
        'total_invested_inr': round(float(summary.get('total_invested') or 0)),
        'current_value_inr': round(float(summary.get('total_current_value') or 0)),
        'profit_or_loss_inr': round(float(summary.get('total_pnl') or 0)),
        'profit_or_loss_percent': round(float(summary.get('pnl_percent') or 0), 1),
        'top_holdings': [{'symbol': a['stock_symbol'], 'weight_percent': round(float(a['allocation_percent']), 1),
                          'invested_inr': round(float(a.get('invested_value') or 0))} for a in allocation[:10]],
        'largest_weight_percent': top,
        'effective_holdings': effective,
        'concentration': concentration,
        'over_weighted': over,
        'losing_holdings': len(losers),
        'deep_losses': deep,
        'risk_flags': flags,
    }


def template_text(f: Dict[str, Any], kind: str) -> str:
    """Markdown write-up built only from ``facts()``. Used when Claude is unavailable or not grounded."""
    if kind == 'risk':
        lines = [f"⚠️ **Risk check**\n", f"Concentration: **{f['concentration']}**",
                 f"Holdings: {f['holdings_count']} (spread like {f['effective_holdings']} equal holdings)",
                 f"Largest holding: {f['largest_weight_percent']}% of the portfolio"]
        lines += [f'- {x}' for x in f['risk_flags']] or ['- No major concentration or loss warnings.']
        return '\n'.join(lines)
    if kind == 'allocation':
        rows = [f"- **{h['symbol']}**: {h['weight_percent']}% (₹{h['invested_inr']:,})" for h in f['top_holdings']]
        over = ', '.join(f"{o['symbol']} ({o['weight_percent']}%)" for o in f['over_weighted'])
        return ('📈 **Allocation**\n\n' + ('\n'.join(rows) or 'No allocation data available.') +
                (f"\n\nAbove twice an equal share: {over}." if over else ''))
    if kind == 'recommendation':
        tips = [f'- {x}' for x in f['risk_flags']] or ['- Nothing stands out; keep reviewing it every few months.']
        return ('🧭 **Things to look at**\n\n' + '\n'.join(tips) +
                '\n\nThis is not advice to buy or sell. For personal decisions, talk to a SEBI-registered adviser.')
    top = '\n'.join(f"- {h['symbol']}: {h['weight_percent']}%" for h in f['top_holdings'][:5])
    return (f"📊 **Portfolio summary**\n\nYou have **{f['holdings_count']}** holdings, ₹{f['total_invested_inr']:,} "
            f"invested, now worth ₹{f['current_value_inr']:,}.\nOverall: ₹{f['profit_or_loss_inr']:,} "
            f"({f['profit_or_loss_percent']:+}%), with {f['losing_holdings']} holding(s) below the buy price."
            + (f"\n\n**Largest holdings:**\n{top}" if top else ''))
