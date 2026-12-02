"""
Recent headlines for a stock, filtered without AI: newest first, and a simple "does it name the company?" check.

Claude's sorting and explanation of the same headlines lives in ``app/ai/news_briefing.py``, which falls back to
``basic_briefing`` here. Headlines never change any calculated number.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MAX_HEADLINES = 12
NOTE = ('Headlines come from Yahoo Finance. News explains what people are talking about; it does not tell you '
        'where the price will go, and it does not change the likely ranges above.')

_STOP = {'ltd', 'limited', 'the', 'of', 'and', 'india', 'indian', 'industries', 'corporation', 'corp', 'company',
         'co', 'bank', 'services', 'motors', 'enterprises', 'inc'}


def _name_tokens(name: str, ticker: str) -> List[str]:
    words = [w for w in re.findall(r'[a-z0-9&]+', (name or '').lower()) if w not in _STOP and len(w) > 2]
    return list(dict.fromkeys([ticker.lower()] + words[:2]))


def mentions_company(item: Dict[str, Any], name: str, ticker: str) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return any(re.search(rf'(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])', text) for t in _name_tokens(name, ticker))


def public_fields(item: Dict[str, Any]) -> Dict[str, Any]:
    return {k: item.get(k) for k in ('id', 'title', 'publisher', 'published', 'url')}


def recent(headlines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Newest first, at most ``MAX_HEADLINES``."""
    return sorted(headlines or [], key=lambda h: h.get('published') or '', reverse=True)[:MAX_HEADLINES]


def basic_briefing(headlines: List[Dict[str, Any]], name: str, ticker: str) -> Dict[str, Any]:
    items = [{**public_fields(h), 'about': 'company', 'tone': None, 'why_it_matters': None}
             for h in headlines if mentions_company(h, name, ticker)]
    overview = (f'{len(items)} recent headline{"s" if len(items) != 1 else ""} mention {name}.' if items
                else f'No recent headlines in the feed mention {name} by name.')
    return {'source': 'basic', 'overview': overview, 'items': items, 'note': NOTE}
