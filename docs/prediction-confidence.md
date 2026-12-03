# Making StockSense's price ranges more trustworthy

Written 3 Dec 2026. The goal: price predictions for any NSE stock that you can trust, meaning ranges that catch
the real price as often as they claim to and are no wider than they need to be.

## What the three reference repos taught us

| Repo | What it does for prediction | What we took | What we avoided |
|---|---|---|---|
| Stocksense-financeAI (Android) | A model trained on synthetic random walks; "confidence" is the top class probability; dashboard confidence `60 + abs(change) × 8` | Resolve every forecast against what really happened, and report confidence only from that record; the LLM explains and never forecasts | Every confidence number not fitted to real outcomes; two-point "95% intervals" |
| Portfolio-SenseAI | No forecasting. Grounding pattern: facts block, LLM writes words, figures checked | Grounded prompts and a fallback when the LLM fails | Confidence numbers written by the LLM |
| CredenceAI | Credit-scoring scaffold. Schema-bounded news/event-risk output, prompt-injection guard | News treated as untrusted data, a strict output schema, and citations limited to supplied items | Silent default scores |

None of the three has a validated price model. StockSense's calibrated ranges (`app/quant/`) are already
ahead of them, so the work is to improve those, not to replace them.

## What we tested (50 NSE stocks; fitted on 2017–2021, scored on 2022–2026)

| Idea | Result | Decision |
|---|---|---|
| Scale ranges by India VIX | Best fitted weight was 0, so no change | Dropped |
| Adaptive per-stock widening after misses (ACI) | Per-stock calibration 94%→99%, but overall interval score slightly worse | Not used for ranges |
| Market regime (NIFTY vs its 200-day average × VIX) for "chance of going up" | Brier skill −1% to −2%, worse than the plain base rate | Dropped. Direction stays the base rate |
| **Quarterly results inside the window** | Current 1-week ranges caught only 50% / 75% (target 68% / 90%) of results weeks | **Built** |

The results-day model:
- A window of `h` days that contains a results announcement has variance `(h + n·k)·σ²`.
- `k` is the extra movement a results day adds, measured from the stock's own earlier results (the 2-day move
  around each announcement). It is shrunk toward the market-wide value (k ≈ 4.9 normal days) when a stock has
  few past results.
- The base volatility already contains about 4 results days a year, so quiet windows are scaled by
  `1/√(1 + 4k/252)`.

Out-of-sample results:

| | 1 week, results weeks (68% / 90%) | 1 week, quiet weeks | 1 month, all | Stocks within ±15pp of 68% in results weeks |
|---|---|---|---|---|
| Before | 50% / 75% | 69% / 91% | 68% / 90% | 38% |
| After | 62% / 87% | 67% / 90% | 68% / 91% | 74% |

The interval score improves at 1 week and 1 month. Longer horizons are unchanged by construction: about one
results day per quarter is already in the base width.

## Build

1. **Results calendar** (`market_data`): past and upcoming results dates from Yahoo, cached; absent → old behaviour.
2. **`app/quant/events.py`**: the per-stock results-move model above, used by the outlook and the walk-forward
   track record. The track record then tests the same method the user sees.
3. **Report**:
   - Next results date and how much this stock usually moves on results.
   - A note on any range that is wider because results fall inside it.
4. **Claude CLI news briefing** (`/api/analyze/<symbol>/news`). Yahoo's headlines for NSE stocks are often about
   other companies, so Claude:
   - sorts each one as about this company, its industry, or unrelated;
   - says in one plain sentence why it matters;
   - gives a short overall note.

   Safeguards:
   - Headlines are untrusted data.
   - Output is checked against a schema, and every item must cite a supplied headline id.
   - Any number Claude writes must appear in the headlines.
   - The briefing never changes the ranges.
   - Without the CLI, headlines are listed with a simple name-match filter.
5. **Clean-up**: delete modules, templates, scripts and requirements with no references. Fix stale docs and
   compose entries.

## Still not claimed

Nobody, including this app, can reliably tell whether a single stock will be higher next month. "Confidence"
in StockSense means **ranges that hold up when tested** and **honest risk**, not a direction call.
