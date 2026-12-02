"""
Grounding check shared by every Claude feature: Claude may only repeat numbers it was given.

The app computes every number (``app/quant``). Claude's job is to explain and write. If its text contains a
number that is not in the facts it was handed, allowing for rounding, the output is rejected and the
deterministic text is used instead.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List

_NUM_RE = re.compile(r'(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?')


def numbers_in(value: Any) -> Iterable[float]:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    for m in _NUM_RE.findall(text):
        try:
            yield float(m.replace(',', ''))
        except ValueError:
            continue


def ungrounded_numbers(output: Dict[str, Any], facts: Dict[str, Any]) -> List[float]:
    """Numbers in ``output`` that do not match (within rounding) any number in ``facts``."""
    known = set(abs(n) for n in numbers_in(facts))
    bad = []
    for n in numbers_in(output):
        a = abs(n)
        if a <= 12:          # small counts like "2 out of 3", "1 in 10", "6 months"
            continue
        if any(abs(a - k) <= max(1.0, 0.015 * k) for k in known):
            continue
        bad.append(n)
    return bad
