"""Which platform components exist in this build.

Operating-mode gates consult this list, so a mode can never be enabled before the components it
depends on have been implemented and verified. Add a component here only when its phase has
passed its acceptance tests (docs/ACCEPTANCE_TESTS.md).
"""

from __future__ import annotations

from enum import StrEnum


class Component(StrEnum):
    MARKET_DATA = "market_data"  # Phase 1
    AUTH_AUDIT = "auth_audit"  # Phase 1
    ANALYSIS_ENGINE = "analysis_engine"  # Phases 2-3
    NEWS_PROTECTION = "news_protection"  # Phase 4
    RISK_ENGINE = "risk_engine"  # Phase 5
    BACKTESTING = "backtesting"  # Phase 6
    PAPER_EXECUTION = "paper_execution"  # Phase 7
    BROKER_EXECUTION = "broker_execution"  # Phase 8
    TRADE_MANAGEMENT = "trade_management"  # Phase 7 (paper), Phase 8 (broker)
    LIVE_READINESS_REVIEW = "live_readiness_review"  # Phase 10


IMPLEMENTED_COMPONENTS: frozenset[Component] = frozenset({Component.MARKET_DATA, Component.AUTH_AUDIT})
