# Strategy and risk rules

These rules are binding requirements for the decision engine (Phase 3), the risk engine (Phase 5) and execution (Phases 7–8). Rules marked **(enforced now)** are already implemented in Phase 1. The rest is the specification later phases must meet and test against. Default values are conservative starting points and are configurable only *downward* without admin + MFA.

## Never implemented (hard prohibitions)

The strategy validator will reject, and the risk engine will refuse, any of the following:

- Martingale, or any position-size increase after a loss
- Unlimited grid trading. Any ladder of orders needs a fixed maximum total risk computed before the first order
- Revenge trading: a re-entry on the same instrument and direction right after a stop-out without a new qualifying setup and a cool-down
- Averaging down without a predefined, risk-capped plan
- Removing a stop-loss, or moving it further from the entry, to avoid realising a loss
- Opening a position without a stop-loss

## Decision outputs

The decision engine returns exactly one of `BUY`, `SELL`, `WAIT`, `NO TRADE`, `CLOSE`, `MODIFY` or `EMERGENCY HALT`. It always includes reasons, the setup score with its breakdown, and the data snapshot reference. `WAIT` and `NO TRADE` are first-class outcomes and are journalled like trades.

## Entry requirements

- Reward-to-risk **≥ 1 : 2** to the first target, after estimated spread and commission
- Setup score ≥ the configured threshold (default **70 / 100**)
- Multi-timeframe context not opposed: no entries against a clear higher-timeframe structure unless the strategy explicitly defines a counter-trend setup with reduced risk
- Signals computed only on **closed** candles. A forming candle is never a confirmation
- Spread ≤ the instrument's configured maximum (for example a multiple of the median spread for that session)
- Not inside a news-protection window for the instrument's currencies or asset (default 15 minutes before to 15 minutes after a high-impact event)
- Market open, and not within the configured minutes of a daily break or weekend close

## Risk limits (defaults)

| Rule | Default |
| --- | --- |
| Risk per trade | 0.5 % of equity (hard cap 1 %) |
| Max total open risk | 2 % of equity |
| Max open positions | 3 |
| Max positions per correlation group (e.g. USD-metals, US indices) | 1 |
| Daily loss limit | 2 % of start-of-day equity, then trading halts until the next day |
| Weekly loss limit | 4 % |
| Monthly loss limit / max drawdown from peak | 8 %, then halt; resume needs admin review |
| Consecutive losses | 3, then a 24 h cool-down for that strategy |
| Minimum free-margin level after the trade | 300 % |
| Max slippage accepted on entry | instrument-specific, in points |

Position size = `risk_amount / (stop_distance_in_ticks × tick_value_per_lot)`. It is rounded **down** to the broker's volume step, and if the result is below the broker's minimum volume the trade is rejected. Sizes are never rounded up.

## Fail-closed conditions

New entries are refused when any of these is true. Each condition is evaluated before every order.

| Condition | Status |
| --- | --- |
| Trading is halted | **enforced now**: halt state is checked by mode gates and will be checked by execution |
| Operating mode is `analysis` | **enforced now**: no execution path exists |
| Live quote older than 15 s while the market is open | freshness **detected now**; blocking enforced by the risk engine (Phase 5) |
| Broker connection not `connected`, or the environment is mismatched | **detected and blocked now** for broker data access |
| Risk engine unavailable or erroring | Phase 5 |
| News or calendar data stale or unavailable | Phase 4 |
| Account snapshot older than the heartbeat tolerance | Phase 5 |

## Trade management

- A stop may only be moved **toward** profit (break-even, trailing stop). Moving it away is rejected.
- Partial closes and time-based exits are defined in the strategy version, not decided ad hoc.
- Every modification goes through the risk engine and is audited.

## Mode permissions

| Mode | Orders | Who can enable |
| --- | --- | --- |
| `analysis` | none | default |
| `paper` | simulated, labelled paper | admin + MFA, once its gates pass |
| `demo_autonomous` | broker demo account only | admin + MFA, once its gates pass |
| `live_autonomous` | real money | admin + MFA + `ALLOW_LIVE_TRADING=true` + typed confirmation, once every gate passes |

**(enforced now)** Mode escalation, de-escalation, halt and resume, with audit records.

## Untrusted inputs

TradingView alerts, news, social media and any AI-generated text are inputs to be weighed, never instructions. Nothing in them can change risk settings, permissions, modes or limits. Only authenticated users can, through audited, MFA-protected actions.
