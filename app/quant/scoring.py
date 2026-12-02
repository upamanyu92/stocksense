"""
Six-pillar stock scoring for Indian equities.

Pillars and why they are here (evidence from NSE's own factor indices and
studies of Indian markets — momentum, quality and low volatility are the
factors with the most consistent long-run record):

  trend       Is the price above its 50/200-day averages and are they rising?
  momentum    6- and 12-month returns divided by volatility (the method used by
              the NIFTY200 Momentum 30 index) plus strength vs the NIFTY 50.
  stability   Low-volatility factor: yearly volatility, worst fall, beta.
  quality     ROE, debt/equity (skipped for banks/NBFCs, like NIFTY200
              Quality 30), profit margin and earnings growth.
  valuation   P/E, P/B and PEG — is the price reasonable for the profits?
  liquidity   Average daily traded value — can you buy and sell easily?

Each pillar returns a 0-100 score (or None when there is not enough data)
plus plain-language "signals" a 16-year-old can read.

Scores are absolute (one stock at a time), so the cut-offs below were set
for typical Indian large/mid-cap ranges. Two horizons mix the pillars
differently: traders care about trend, long-term investors about quality.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.quant import calibration
from app.quant.indicators import scale

FINANCIAL_SECTORS = {'financial services', 'financial', 'banks', 'financials'}

HORIZONS: Dict[str, Dict[str, Any]] = {
    'short': {
        'label': 'Short term (1-3 months)',
        'who': 'For people who check prices often and may sell within a few months.',
        'weights': {'trend': 0.30, 'momentum': 0.35, 'stability': 0.15, 'quality': 0.05, 'valuation': 0.05, 'liquidity': 0.10},
        'backtest_days': 21,
    },
    'medium': {
        'label': 'Medium term (6-12 months)',
        'who': 'A balanced view of price direction and business health.',
        'weights': {'trend': 0.20, 'momentum': 0.25, 'stability': 0.15, 'quality': 0.20, 'valuation': 0.10, 'liquidity': 0.10},
        'backtest_days': 63,
    },
    'long': {
        'label': 'Long term (3+ years)',
        'who': 'For investors who plan to hold for years. Business quality matters most.',
        'weights': {'trend': 0.05, 'momentum': 0.10, 'stability': 0.20, 'quality': 0.35, 'valuation': 0.20, 'liquidity': 0.10},
        'backtest_days': 126,
    },
}
DEFAULT_HORIZON = 'medium'

PILLAR_INFO = {
    'trend': ('Trend', 'Which way has the price been heading?'),
    'momentum': ('Momentum', 'Has it been beating the market, and smoothly?'),
    'stability': ('Stability', 'How bumpy is the ride?'),
    'quality': ('Business quality', 'Does the company earn well without too much debt?'),
    'valuation': ('Price tag', 'Is the share price reasonable for the profits?'),
    'liquidity': ('Ease of trading', 'Can you buy and sell it easily?'),
}


@dataclass
class Signal:
    tone: str   # 'good' | 'neutral' | 'bad'
    text: str

    def to_dict(self) -> Dict[str, str]:
        return {'tone': self.tone, 'text': self.text}


@dataclass
class PillarResult:
    key: str
    score: Optional[float]
    signals: List[Signal] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, weight: float) -> Dict[str, Any]:
        name, question = PILLAR_INFO[self.key]
        return {
            'key': self.key,
            'name': name,
            'question': question,
            'score': None if self.score is None else round(self.score),
            'grade': grade(self.score),
            'weight': round(weight, 2),
            'signals': [s.to_dict() for s in self.signals],
            'metrics': {k: _round(v) for k, v in self.metrics.items()},
        }


def _round(v: Any) -> Any:
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 4)
    return v


def num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def blend(parts: List[Tuple[Optional[float], float]]) -> Optional[float]:
    usable = [(s, w) for s, w in parts if s is not None]
    total = sum(w for _, w in usable)
    if not usable or total == 0:
        return None
    return sum(s * w for s, w in usable) / total


def grade(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    if score >= 75:
        return 'A'
    if score >= 60:
        return 'B'
    if score >= 45:
        return 'C'
    if score >= 30:
        return 'D'
    return 'E'


def pct(v: float, digits: int = 0) -> str:
    return f'{v * 100:+.{digits}f}%'


def vs_avg(gap: float, avg: str) -> str:
    """'12% above its 200-day average' / '5% below ...'."""
    return f"{abs(gap) * 100:.0f}% {'above' if gap >= 0 else 'below'} its {avg}"


def inr_crore(rupees: float) -> str:
    crore = rupees / 1e7
    if crore >= 100000:
        return f'₹{crore / 100000:.1f} lakh crore'
    if crore >= 1:
        return f'₹{crore:,.0f} crore'
    return f'₹{rupees / 1e5:,.0f} lakh'


def _finish(pillar: str, raw: Optional[float], calibrated: bool) -> Optional[float]:
    """Price-based pillars are re-centred so 50 = a typical NSE stock (see calibration.py)."""
    return calibration.percentile_score(pillar, raw) if calibrated else raw


# ---------------------------------------------------------------------- #
#  Technical pillars (work on one row of the feature frame — causal)
# ---------------------------------------------------------------------- #

def score_trend(row: Dict[str, Any], calibrated: bool = True) -> PillarResult:
    close, sma50, sma200 = num(row.get('close')), num(row.get('sma50')), num(row.get('sma200'))
    slope = num(row.get('sma200_slope20'))
    res = PillarResult('trend', None)
    if close is None or sma50 is None:
        res.signals.append(Signal('neutral', 'Not enough price history yet to judge the trend.'))
        return res

    gap50 = close / sma50 - 1
    res.metrics['vs_50dma'] = gap50
    parts = [(scale(gap50, -0.10, 0.10), 0.25)]
    if sma200 is not None:
        gap200 = close / sma200 - 1
        res.metrics['vs_200dma'] = gap200
        res.metrics['golden_cross'] = sma50 > sma200
        parts += [(scale(gap200, -0.15, 0.15), 0.35), (100.0 if sma50 > sma200 else 0.0, 0.20)]
        if slope is not None:
            res.metrics['200dma_slope_1m'] = slope
            parts.append((scale(slope, -0.03, 0.03), 0.20))

        if gap200 > 0 and sma50 > sma200:
            res.signals.append(Signal('good', f'Price is {vs_avg(gap200, "200-day average")} and the 50-day average is above the 200-day one — a healthy uptrend.'))
        elif gap200 < 0 and sma50 < sma200:
            res.signals.append(Signal('bad', f'Price is {vs_avg(gap200, "200-day average")} and the shorter average is below the longer one — a downtrend.'))
        else:
            res.signals.append(Signal('neutral', f'Price is {vs_avg(gap200, "200-day average")}, but the short and long trends disagree, so the direction is unclear.'))
    else:
        res.signals.append(Signal('neutral', 'Less than 200 days of history, so only the short-term trend is used.'))

    if gap50 > 0.10:
        res.signals.append(Signal('neutral', f'Price is {vs_avg(gap50, "50-day average")} — it has run up fast and may cool off.'))
    res.score = _finish('trend', blend(parts), calibrated)
    return res


def score_momentum(row: Dict[str, Any], calibrated: bool = True) -> PillarResult:
    m6, m12, rs = num(row.get('m6')), num(row.get('m12')), num(row.get('rs126'))
    r126, r252, rsi14 = num(row.get('r126')), num(row.get('r252')), num(row.get('rsi14'))
    res = PillarResult('momentum', None, metrics={
        'return_6m': r126, 'return_12m': r252, 'risk_adj_6m': m6, 'risk_adj_12m': m12, 'vs_nifty_6m': rs, 'rsi14': rsi14})
    res.score = _finish('momentum', blend([(scale(m6, -1.0, 1.5), 0.35), (scale(m12, -1.0, 1.5), 0.35),
                                           (scale(rs, -0.20, 0.20), 0.30)]), calibrated)
    if res.score is None:
        res.signals.append(Signal('neutral', 'Not enough history to measure 6-12 month momentum.'))
        return res

    if r252 is not None:
        tone = 'good' if r252 > 0.10 else ('bad' if r252 < 0 else 'neutral')
        res.signals.append(Signal(tone, f'Over the last 12 months the price moved {pct(r252)}.'))
    if rs is not None:
        if rs > 0.03:
            res.signals.append(Signal('good', f'In the last 6 months it beat the NIFTY 50 by {abs(rs) * 100:.0f} percentage points.'))
        elif rs < -0.03:
            res.signals.append(Signal('bad', f'In the last 6 months it lagged the NIFTY 50 by {abs(rs) * 100:.0f} percentage points.'))
        else:
            res.signals.append(Signal('neutral', 'In the last 6 months it moved roughly in line with the NIFTY 50.'))
    if rsi14 is not None and rsi14 >= 75:
        res.signals.append(Signal('neutral', f'RSI is {rsi14:.0f} (above 70 = "overheated"). After sharp runs prices often pause.'))
    elif rsi14 is not None and rsi14 <= 30:
        res.signals.append(Signal('neutral', f'RSI is {rsi14:.0f} (below 30 = "oversold"). It has fallen hard recently.'))
    return res


def score_stability(row: Dict[str, Any], calibrated: bool = True) -> PillarResult:
    vol, mdd, beta = num(row.get('vol252')), num(row.get('mdd252')), num(row.get('beta252'))
    res = PillarResult('stability', None, metrics={'volatility_1y': vol, 'worst_fall_1y': mdd, 'beta': beta})
    res.score = _finish('stability', blend([(scale(vol, 0.60, 0.18), 0.45), (scale(mdd, -0.50, -0.10), 0.35),
                                            (scale(beta, 1.6, 0.6), 0.20)]), calibrated)
    if res.score is None:
        res.signals.append(Signal('neutral', 'Not enough history to measure how bumpy the price is.'))
        return res
    if vol is not None:
        typical_day = vol / math.sqrt(252)
        tone = 'good' if vol < 0.25 else ('bad' if vol > 0.45 else 'neutral')
        res.signals.append(Signal(tone, f'On a typical day the price moves about {typical_day * 100:.1f}% (yearly volatility {vol * 100:.0f}%).'))
    if mdd is not None:
        tone = 'good' if mdd > -0.15 else ('bad' if mdd < -0.35 else 'neutral')
        res.signals.append(Signal(tone, f'Its worst fall from a peak in the last year was {mdd * 100:.0f}%.'))
    if beta is not None:
        if beta > 1.2:
            res.signals.append(Signal('neutral', f'Beta is {beta:.1f}: it tends to swing more than the overall market.'))
        elif beta < 0.8:
            res.signals.append(Signal('good', f'Beta is {beta:.1f}: it tends to swing less than the overall market.'))
    return res


def score_liquidity(row: Dict[str, Any], info: Dict[str, Any]) -> PillarResult:
    tv = num(row.get('traded_value60'))
    mcap = num(info.get('marketCap'))
    res = PillarResult('liquidity', None, metrics={
        'avg_daily_traded_value_inr': tv, 'market_cap_inr': mcap, 'size_bucket': size_bucket(mcap)})
    if tv is None or tv <= 0:
        res.signals.append(Signal('neutral', 'Trading volume data is missing.'))
        return res
    res.score = scale(math.log10(tv / 1e7), 0.0, 2.0)  # ₹1 crore/day -> 0, ₹100 crore/day -> 100
    tone = 'good' if tv >= 50e7 else ('bad' if tv < 2e7 else 'neutral')
    res.signals.append(Signal(tone, f'About {inr_crore(tv)} worth of shares trade each day.'))
    if mcap:
        res.signals.append(Signal('neutral', f'Company value (market cap) is {inr_crore(mcap)} — a {size_bucket(mcap)} company.'))
    return res


def size_bucket(mcap: Optional[float]) -> Optional[str]:
    """Approximate SEBI buckets (top-100 / 101-250 / rest) using rupee cut-offs."""
    if not mcap:
        return None
    crore = mcap / 1e7
    if crore >= 100000:
        return 'large-cap'
    if crore >= 30000:
        return 'mid-cap'
    if crore >= 5000:
        return 'small-cap'
    return 'micro-cap'


# ---------------------------------------------------------------------- #
#  Fundamental pillars (latest snapshot only — not point-in-time)
# ---------------------------------------------------------------------- #

def is_financial(info: Dict[str, Any]) -> bool:
    return str(info.get('sector') or '').strip().lower() in FINANCIAL_SECTORS


def score_quality(info: Dict[str, Any]) -> PillarResult:
    roe, margin, growth = num(info.get('returnOnEquity')), num(info.get('profitMargins')), num(info.get('earningsGrowth'))
    de_raw = num(info.get('debtToEquity'))
    de = de_raw / 100 if de_raw is not None else None   # Yahoo reports D/E in percent
    fin = is_financial(info)
    res = PillarResult('quality', None, metrics={
        'roe': roe, 'debt_to_equity': None if fin else de, 'profit_margin': margin,
        'earnings_growth': growth, 'financial_company': fin})
    parts = [(scale(roe, 0.0, 0.25), 0.40), (scale(margin, 0.0, 0.20), 0.20), (scale(growth, -0.20, 0.25), 0.15)]
    if not fin:
        parts.append((scale(de, 2.0, 0.1), 0.25))
    available = sum(1 for s, _ in parts if s is not None)
    if available < 2:
        res.signals.append(Signal('neutral', 'Company financial data is not available, so business quality was not scored.'))
        return res
    res.score = blend(parts)

    if roe is not None:
        tone = 'good' if roe >= 0.15 else ('bad' if roe < 0.08 else 'neutral')
        res.signals.append(Signal(tone, f'Return on equity is {roe * 100:.0f}%: for every ₹100 owners put in, the company earns about ₹{max(roe, 0) * 100:.0f} a year.'))
    if fin:
        res.signals.append(Signal('neutral', 'Banks and finance companies borrow as part of their business, so debt is not counted against them.'))
    elif de is not None:
        tone = 'good' if de < 0.5 else ('bad' if de > 1.5 else 'neutral')
        res.signals.append(Signal(tone, f'Debt is {de:.2f}× the owners\' money (debt-to-equity). Below 1 is comfortable.'))
    if growth is not None:
        tone = 'good' if growth > 0.10 else ('bad' if growth < 0 else 'neutral')
        res.signals.append(Signal(tone, f'Profit growth in the latest reported period: {pct(growth)} compared with a year earlier.'))
    return res


def score_valuation(info: Dict[str, Any]) -> PillarResult:
    pe, pb = num(info.get('trailingPE')), num(info.get('priceToBook'))
    eps, growth = num(info.get('trailingEps')), num(info.get('earningsGrowth'))
    res = PillarResult('valuation', None, metrics={'pe': pe, 'pb': pb, 'eps': eps})
    if eps is not None and eps <= 0:
        res.score = 15.0
        res.signals.append(Signal('bad', 'The company made a loss over the last year, so the price is a bet on future profits.'))
        return res
    peg = pe / (growth * 100) if pe and growth and growth > 0 else None
    res.metrics['peg'] = peg
    res.score = blend([(scale(pe, 60.0, 12.0), 0.50), (scale(pb, 10.0, 1.0), 0.25), (scale(peg, 3.0, 0.8), 0.25)])
    if res.score is None:
        res.signals.append(Signal('neutral', 'Valuation data (P/E, P/B) is not available.'))
        return res
    if pe is not None:
        tone = 'good' if pe < 20 else ('bad' if pe > 45 else 'neutral')
        res.signals.append(Signal(tone, f'P/E is {pe:.0f}: buyers pay ₹{pe:.0f} for every ₹1 of yearly profit. The NIFTY 50 average is usually around 20-24.'))
    if peg is not None:
        tone = 'good' if peg < 1.2 else ('bad' if peg > 2.5 else 'neutral')
        res.signals.append(Signal(tone, f'PEG is {peg:.1f} (P/E divided by profit growth). Near or below 1 means the price looks fair for the growth.'))
    res.signals.append(Signal('neutral', 'Fair P/E differs by industry: fast-growing sectors usually trade higher.'))
    return res


# ---------------------------------------------------------------------- #
#  Composite
# ---------------------------------------------------------------------- #

def technical_score(row: Dict[str, Any], horizon: str = DEFAULT_HORIZON) -> Optional[float]:
    """Point-in-time score from price-only pillars (used by the backtest)."""
    w = HORIZONS[horizon]['weights']
    return blend([
        (score_trend(row).score, w['trend']),
        (score_momentum(row).score, w['momentum']),
        (score_stability(row).score, w['stability']),
    ])


def composite(pillars: Dict[str, PillarResult], horizon: str) -> Tuple[Optional[float], float]:
    """Weighted score and data coverage (share of the weight that had data)."""
    weights = HORIZONS[horizon]['weights']
    parts = [(pillars[k].score, weights[k]) for k in weights]
    coverage = sum(w for s, w in parts if s is not None)
    return blend(parts), coverage


VERDICTS = [
    (70, 'Looks strong', 'green', 'Most signals are positive.'),
    (58, 'Looks good', 'lightgreen', 'More positives than negatives.'),
    (45, 'Mixed signals', 'yellow', 'Positives and negatives roughly balance out.'),
    (35, 'Looks weak', 'orange', 'More negatives than positives.'),
    (-1, 'High risk', 'red', 'Most signals are negative.'),
]


def verdict(score: Optional[float], has_serious_flag: bool) -> Dict[str, Any]:
    if score is None:
        return {'value': None, 'label': 'Not enough data', 'color': 'grey',
                'meaning': 'There is not enough data to score this stock.', 'capped_by_red_flags': False}
    capped = False
    effective = score
    if has_serious_flag and score >= 58:
        effective, capped = 57.9, True   # a serious red flag caps the verdict at "Mixed"
    for cutoff, label, color, meaning in VERDICTS:
        if effective >= cutoff:
            if capped:
                meaning += ' The score is good, but a serious warning below holds the verdict back.'
            return {'value': round(score), 'label': label, 'color': color, 'meaning': meaning, 'capped_by_red_flags': capped}
    raise AssertionError('unreachable')
