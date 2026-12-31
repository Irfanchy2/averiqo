"""Market analysis engine (Phase 2).

Pure, deterministic functions over closed candles: indicators, market structure, regime and
multi-timeframe alignment. Nothing here reads the clock, the network or global state; the service
layer loads point-in-time candles and passes them in. Analysis never places or modifies orders.
"""

ENGINE_VERSION = "0.2.0"
