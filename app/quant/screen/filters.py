"""
Step 1 of the small-cap screener: hard filters that remove traps before anything is ranked.

Every filter returns a ``Check``: ``fail`` removes the stock, ``pass`` keeps it, ``skipped`` means the rule does
not apply (banks skip debt tests), and ``unknown`` means the data was not available. Unknown never removes a
stock, but the report lists it, so "not checked" is never mistaken for "clean".

The thresholds are starting values fixed before looking at results (plan, section 8). Change them in
``Thresholds``, not inline.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

PASS, FAIL, SKIPPED, UNKNOWN = 'pass', 'fail', 'skipped', 'unknown'
TRADE_FOR_TRADE = {'BE', 'BZ'}


@dataclass(frozen=True)
class Thresholds:
    position_inr: float = 500_000          # your planned position size
    max_share_of_traded_value: float = 0.02  # position may be at most 2% of median daily traded value
    surveillance_bands: tuple = (2.0, 5.0)   # price band cut to these % = surveillance
    max_circuit_days: int = 5                # in the last 60 sessions
    pump_rise: float = 0.50                  # up this much in 20 sessions ...
    max_pledge_percent: float = 20.0
    max_promoter_drop_pp: float = 2.0        # over 4 quarters
    max_debt_to_equity: float = 1.0
    min_interest_cover: float = 3.0
    value_trap_pe_quantile: float = 0.2


@dataclass
class Check:
    rule: str
    status: str
    detail: str

    def to_dict(self) -> Dict[str, str]:
        return {'rule': self.rule, 'status': self.status, 'detail': self.detail}


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def crore(v: float) -> str:
    return f'₹{v / 1e7:,.1f} cr'


def median_traded_value(stock: Dict[str, Any], sessions: int = 20) -> Optional[float]:
    """Median daily traded value (₹) over the last ``sessions`` days: NSE bhavcopy if present, else close x volume."""
    bhav = stock.get('bhav')
    if bhav is not None and len(bhav) >= min(10, sessions):
        return _num(bhav['traded_value'].tail(sessions).median())
    hist = stock.get('history')
    if hist is None or len(hist) < 10:
        return None
    return _num((hist['Close'] * hist['Volume']).tail(sessions).median())


def liquidity(stock: Dict[str, Any], t: Thresholds) -> Check:
    tv = median_traded_value(stock)
    if tv is None:
        return Check('Liquidity', UNKNOWN, 'no traded-value data')
    floor = t.position_inr / t.max_share_of_traded_value
    if tv < floor:
        return Check('Liquidity', FAIL, f'median daily traded value {crore(tv)} is below {crore(floor)} '
                                        f'(your position would be over {t.max_share_of_traded_value:.0%} of a day)')
    return Check('Liquidity', PASS, f'median daily traded value {crore(tv)}')


def circuit_days(bhav: Optional[pd.DataFrame], band: Optional[float], sessions: int = 60) -> Optional[int]:
    """Days in the last ``sessions`` that closed at the upper or lower price-band limit."""
    if bhav is None or len(bhav) == 0 or not band:
        return None
    b = bhav.tail(sessions)
    move = (b['close'] / b['prev_close'] - 1).abs() * 100
    at_limit = (move >= band * 0.98) & ((b['close'] >= b['high'] * 0.999) | (b['close'] <= b['low'] * 1.001))
    return int(at_limit.sum())


def surveillance(stock: Dict[str, Any], t: Thresholds) -> Check:
    reasons: List[str] = []
    gov = stock.get('governance') or {}
    if gov.get('on_asm_gsm') is True:
        reasons.append('on an exchange ASM/GSM list (from your governance file)')
    series, band = stock.get('series'), stock.get('band')
    if series in TRADE_FOR_TRADE:
        reasons.append(f'trades in the {series} trade-for-trade series')
    if band in t.surveillance_bands:
        reasons.append(f'price band cut to {band:g}%')
    hits = circuit_days(stock.get('bhav'), band)
    if hits is not None and hits >= t.max_circuit_days:
        reasons.append(f'{hits} circuit-limit closes in the last 60 sessions')
    if reasons:
        return Check('Surveillance', FAIL, '; '.join(reasons))
    if series is None and band is None and 'on_asm_gsm' not in gov:
        return Check('Surveillance', UNKNOWN, 'no price-band or surveillance data')
    note = 'not on a tightened band or trade-for-trade'
    if 'on_asm_gsm' not in gov:
        note += '; ASM/GSM lists not checked (add them to the governance file)'
    return Check('Surveillance', PASS, note)


def pump_pattern(stock: Dict[str, Any], t: Thresholds) -> Check:
    hist = stock.get('history')
    if hist is None or len(hist) < 130:
        return Check('Pump pattern', UNKNOWN, 'under 6 months of prices')
    close = hist['Close']
    rise = close.iloc[-1] / close.iloc[-21] - 1
    tv = hist['Close'] * hist['Volume']
    recent, six_months = tv.tail(20).median(), tv.tail(126).median()
    if rise >= t.pump_rise and recent < six_months:
        return Check('Pump pattern', FAIL, f'up {rise:.0%} in 20 sessions on below-normal traded value')
    return Check('Pump pattern', PASS, f'{rise:+.0%} in 20 sessions')


def governance(stock: Dict[str, Any], t: Thresholds) -> Check:
    gov = stock.get('governance') or {}
    pledge, change, audit = _num(gov.get('pledge_percent')), _num(gov.get('promoter_change_pp')), gov.get('audit_issue')
    if pledge is None and change is None and not audit and 'audit_issue' not in gov:
        return Check('Governance', UNKNOWN, 'pledge, promoter holding and audit history not checked (no data source)')
    reasons = []
    if pledge is not None and pledge > t.max_pledge_percent:
        reasons.append(f'{pledge:g}% of promoter shares pledged')
    if change is not None and change < -t.max_promoter_drop_pp:
        reasons.append(f'promoter holding down {abs(change):g} percentage points in 4 quarters')
    if audit:
        reasons.append(str(audit)[:120])
    if reasons:
        return Check('Governance', FAIL, '; '.join(reasons))
    missing = [n for n, v in (('pledge', pledge), ('promoter change', change)) if v is None]
    return Check('Governance', PASS, 'no pledge, holding or audit warnings' + (f' ({", ".join(missing)} not checked)' if missing else ''))


def is_financial(stock: Dict[str, Any]) -> bool:
    sector = str((stock.get('info') or {}).get('sector') or '').lower()
    return 'financial' in sector or 'financial' in str(stock.get('industry') or '').lower()


def annual_ocf(stock: Dict[str, Any]) -> List[float]:
    years = (stock.get('financials') or {}).get('years') or []
    return [y['ocf'] for y in years if y.get('ocf') is not None]


def balance_sheet(stock: Dict[str, Any], t: Thresholds) -> Check:
    if is_financial(stock):
        return Check('Balance sheet', SKIPPED, 'bank or NBFC: debt tests do not apply (asset-quality data needed)')
    info = stock.get('info') or {}
    years = (stock.get('financials') or {}).get('years') or []
    reasons, checked = [], []
    de = _num(info.get('debtToEquity'))
    if de is not None:
        checked.append('debt/equity')
        if de / 100 > t.max_debt_to_equity:
            reasons.append(f'debt/equity {de / 100:.1f}')
    if years:
        ebit, interest = _num(years[0].get('ebit')), _num(years[0].get('interest'))
        if ebit is not None and interest is not None:
            checked.append('interest cover')
            if interest > 0 and ebit <= 0:
                reasons.append('operating loss, so interest is not covered')
            elif interest > 0 and ebit / interest < t.min_interest_cover:
                reasons.append(f'interest cover {ebit / interest:.1f}x')
    ocf = annual_ocf(stock)[:3]
    if len(ocf) >= 2:
        checked.append('cash flow')
        if sum(1 for v in ocf if v < 0) >= 2:
            reasons.append(f'operating cash flow negative in {sum(1 for v in ocf if v < 0)} of the last {len(ocf)} years')
    if reasons:
        return Check('Balance sheet', FAIL, '; '.join(reasons))
    if not checked:
        return Check('Balance sheet', UNKNOWN, 'no balance-sheet data')
    return Check('Balance sheet', PASS, 'checked ' + ', '.join(checked))


def value_trap(stock: Dict[str, Any], cheap_pe: Optional[float]) -> Check:
    if is_financial(stock):
        return Check('Value trap', SKIPPED, 'bank or NBFC: operating cash flow does not measure a lender')
    pe = _num((stock.get('info') or {}).get('trailingPE'))
    ocf = annual_ocf(stock)[:3]
    if pe is None or cheap_pe is None or len(ocf) < 3:
        return Check('Value trap', UNKNOWN, 'P/E or 3 years of cash flow missing')
    falling = ocf[0] < ocf[1] < ocf[2]
    if pe <= cheap_pe and falling:
        return Check('Value trap', FAIL, f'P/E {pe:.1f} is among the cheapest in its industry while cash flow fell 2 years running')
    return Check('Value trap', PASS, f'P/E {pe:.1f}' + ('; cash flow falling' if falling else ''))


def cheap_pe_by_industry(stocks: List[Dict[str, Any]], t: Thresholds) -> Dict[str, Optional[float]]:
    """P/E at the bottom-fifth cut-off per industry (whole list when an industry has under 5 P/Es)."""
    pes: Dict[str, List[float]] = {}
    for s in stocks:
        pe = _num((s.get('info') or {}).get('trailingPE'))
        if pe is not None and pe > 0:
            pes.setdefault(s.get('industry') or '', []).append(pe)
    every = [p for v in pes.values() for p in v]
    overall = float(np.quantile(every, t.value_trap_pe_quantile)) if len(every) >= 5 else None
    out = {k: float(np.quantile(v, t.value_trap_pe_quantile)) if len(v) >= 5 else overall for k, v in pes.items()}
    return {s.get('industry') or '': out.get(s.get('industry') or '', overall) for s in stocks}


PRICE_RULES = (liquidity, surveillance, pump_pattern)
FUNDAMENTAL_RULES = (governance, balance_sheet)
