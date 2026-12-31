# Analysis engine

Code: `backend/src/averiqo/modules/analysis/`. Engine version **0.2.0** (`ENGINE_VERSION`). Every result records the engine version and a hash of the parameters it used.

The engine describes the market. It does not decide or trade. Phase 3 turns these outputs into a scored setup and a recorded decision, and Phase 5's risk engine still has the last word.

## Guarantees

1. **Closed candles only.** The service loads candles with `as_of` and `only_complete=true`. A candle is used only if its period had ended by `as_of` and every UTC day it spans has been fully imported. `Series.from_bars` refuses incomplete, unordered or inconsistent (high < low, etc.) candles.
2. **Causal.** Every indicator output at candle `i` depends only on candles `0..i`.
3. **Knowable time.** Every structure event carries `confirmed_at`, the close time of the candle that completed it. Lifecycle facts (touched, filled, mitigated, swept, broken) carry their own timestamps. Later candles can only add facts. They never rewrite an earlier one.
4. **Deterministic.** The same candles and the same parameters always give byte-identical JSON. The engine reads no clock, network, random source or global state.
5. **Reproducible.** A snapshot stores the parameters, a SHA-256 fingerprint of every candle value used, and a SHA-256 of the canonical result. Verifying a snapshot reruns it and says whether anything moved, and why.

These are enforced by tests:

- **No-repaint:** `analyze(first n candles)` equals `analyze(all candles).as_of(close of candle n)`. This is tested for indicators, structure events and the full engine. Through the API, the result at a fixed `as_of` is identical before and after later data is imported.
- **Look-ahead:** rewriting every candle after `t`, in memory or in the database, leaves the analysis at `t` unchanged.
- **Determinism:** repeated runs compare equal.
- **References:** indicators are checked against hand-worked values, independent loop implementations of the textbook formulas, and pandas where its conventions coincide.

## Indicators (`indicators.py`)

| Indicator | Definition | First value |
| --- | --- | --- |
| SMA(n) | Mean of the last `n` values | `n − 1` |
| EMA(n) | `α = 2/(n+1)`, seeded with the SMA of the first `n` values | `n − 1` |
| RMA(n) (Wilder) | `α = 1/n`, seeded with an SMA | `n − 1` |
| RSI(n) | `100 − 100/(1 + RMA(gains)/RMA(losses))`; 100 with no losses, 0 with no gains | `n` |
| True range | `max(H − L, |H − Cprev|, |L − Cprev|)`; first candle `H − L` | 0 |
| ATR(n) | RMA of the true range | `n − 1` |
| DMI / ADX(n) | +DM is the up-move if it exceeds the down-move and is positive, else 0 (−DM mirrors it). `DI = 100·RMA(DM)/RMA(TR)` with the first candle's TR undefined. `DX = 100·|+DI − −DI|/(+DI + −DI)`. `ADX = RMA(DX)`. DIs are 0 when there was no range at all | DI `n`, ADX `2n − 1` |
| MACD(12, 26, 9) | `EMA(12) − EMA(26)`; signal is the EMA(9) of that line; histogram is the difference | line 25, signal 33 |
| Bollinger(20, 2) | SMA(20) ± 2 population standard deviations | 19 |
| VWAP | Typical price `(H+L+C)/3` weighted by volume, restarting each trading day (intraday timeframes) or each week (D1). None on W1 | first candle with volume |
| Pivots | Classic, Fibonacci and Camarilla, from the last *completed* D1 and W1 candle | — |

Seeding follows the conventions TA-Lib and TradingView document for these built-ins. They have not been compared with TradingView output in this environment.

Volume is whatever the source reports. Dukascopy and MT5 report **tick volume**, so VWAP and the volume ratios are tick-volume based, not exchange volume.

## Market structure (`structure.py`)

Educators use SMC, ICT and MSNR terms loosely. Each one is pinned to a single definition here. Defaults: swing strength 3 left / 3 right.

| Concept | Definition | Known at |
| --- | --- | --- |
| **Swing high / low** | `high[i]` strictly above the `left` previous highs and at or above the `right` following highs (the first of equal highs is the pivot); lows mirrored | Close of candle `i + right` |
| **Swing sweep** | First later candle whose wick trades through the swing. `sweep` if it closes back on the original side (liquidity grab), `run` if it closes beyond | That candle's close |
| **BOS / CHoCH** | A candle **close** beyond the most recent unbroken confirmed swing. A break in the trend's direction is a `BOS`; against it, a `CHoCH`. The first break of a series establishes the trend and is a `BOS`. Each swing breaks once | Breaking candle's close |
| **Order block** | For a bullish break of swing `s` at candle `j`: the last down-close candle at or before the lowest low of `[s, j]`, or that low's candle if none closed down. The zone is its full high–low range. Bearish mirrors this. *Mitigated*: first later candle to trade back into the zone. *Invalidated*: first later candle to close beyond the far side | The break |
| **Fair value gap** | Candles `i−2, i−1, i`: bullish if `low[i] > high[i−2]`, bearish if `high[i] < low[i−2]`. Optional minimum size `fvg_min_atr × ATR` (default 0, so off). `ce` is the 50% level. *Touched*: first later candle to enter. *Filled*: first to trade through it all | Close of candle `i` |
| **Equal highs / lows** | Two swing highs within `equal_tolerance_atr × ATR` (default 0.1), no candle between them trading above the higher one, looking back up to 5 swings. The level is the outer price | Second swing's confirmation |
| **Liquidity pools** | Untraded swing highs above the last close (buy-side) and untraded swing lows below it (sell-side), plus untraded equal highs/lows | — |
| **MSNR A / V levels** | Local maximum (A, resistance) or minimum (V, support) of the **closing prices**, using the same fractal rule. *Fresh* until a later wick reaches the level. *Broken* when a later candle closes beyond it. Candles inside the confirmation window are not counted | Close of candle `i + right` |
| **Dealing range** | From the latest confirmed swing low to the latest swing high, stretched to any extreme traded since. Premium above 55%, discount below 45%, equilibrium between | — |

"Live levels" in the API are the nearest untraded liquidity, order blocks not invalidated, gaps not filled and MSNR levels not broken.

Not implemented: MSNR gap levels and QM patterns, ICT OTE zones, breaker and mitigation blocks, and internal versus swing structure as separate layers. They can be added as separate, versioned definitions.

## Regime (`regime.py`)

Evaluated at the last closed candle. Rules run in order; the first that holds is the label, and every condition that holds is listed in `flags` with a reason.

1. `insufficient_data`: fewer than 60 candles, or ADX, ATR or the EMAs still warming up.
2. `illiquid`: ATR is 0, or the median volume of the last 20 candles is below 0.25× the median of the last 200, or the median spread over the last 20 candles exceeds 0.5 ATR. A missing volume or spread is not counted as illiquid.
3. `high_volatility`: ATR(14) at least 1.8× ATR(100).
4. `trending_up` / `trending_down`: ADX ≥ 25, with +DI/−DI, EMA 20 vs 50 and the close vs EMA 50 all pointing the same way.
5. `ranging`: ADX < 20.
6. `transitional`: everything else, for example ADX between 20 and 25, or a high ADX with signals that disagree.

## Bias and multi-timeframe alignment (`engine.py`, `mtf.py`)

**Bias per timeframe** combines two independent reads:

- structure trend: the latest BOS/CHoCH direction;
- EMA read: bullish when the close is above EMA 50 and EMA 20 is above EMA 50 (bearish mirrored), otherwise neutral.

Agreement gives a `strong` bias (score ±1). One neutral read gives `weak` (±0.5). Disagreement gives `neutral` (0).

**Alignment** over W1, D1, H4, H1, M15, M5 and M1, with weights 4, 3, 3, 2, 2, 1, 1:

`score = 100 × Σ(weight × bias score) / Σ(weight)` over timeframes whose status is `ok`. Timeframes with insufficient data are listed as missing and excluded. They are never estimated.

Direction is bullish at +25 or more and bearish at −25 or less. `aligned` means every usable timeframe has the same non-neutral bias. This is an input to the Phase 3 setup score, not a trade signal.

**Staleness:** a live analysis warns when the newest closed candle on M1 to H1 is more than three periods old while the market is open (reference hours). Phase 3 decision rules will refuse new trades on such warnings.

## Snapshots

`analysis_snapshots` stores immutable MTF results; a trigger rejects UPDATE. The verify verdicts are:

| Verdict | Meaning |
| --- | --- |
| `reproduced` | Recomputed result is byte-identical |
| `input_changed` | Candles visible at `as_of` were revised or backfilled since the snapshot (fingerprint differs). Not a repaint |
| `engine_changed` | Engine version differs, so outputs are not comparable |
| `repainted` | Same candles and engine, different result. This would be a defect |

The analysis window is the last `lookback` closed candles before `as_of`. Recursive indicators therefore depend on where the window starts. That is why `lookback` is part of the parameter hash and a snapshot is always compared at the same `as_of` and parameters.

## Parameters

`GET /analysis/engine` returns the defaults and their hash. Snapshots accept a full `AnalysisParams` body (indicators, structure, regime, lookback). Each is validated: for example, the fast EMA must be shorter than the slow one, and the ADX range threshold cannot exceed the trend threshold. The GET endpoints use the defaults with an adjustable `lookback`.

## Known limitations

- Pivots and VWAP use the instrument's configured day boundary (`UTC` by default, or New York 17:00). Brokers may use other boundaries.
- A W1 candle is used only once every day it spans, weekends included, has been imported. Import continuous date ranges.
- Holidays are not modelled in the reference market hours, so staleness warnings may appear on exchange holidays.
- Precision and divisors for Dukascopy symbols other than XAUUSD are unverified (see [EXTERNAL_INTEGRATIONS.md](EXTERNAL_INTEGRATIONS.md)). The analysis is only as good as the candles it is given.
