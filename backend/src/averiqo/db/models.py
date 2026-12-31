"""Import every model so Alembic and metadata.create_all see the full schema."""

from averiqo.modules.analysis.models import AnalysisSnapshot
from averiqo.modules.audit.models import AuditLog
from averiqo.modules.auth.models import RefreshToken, User
from averiqo.modules.brokers.models import AccountSnapshot, BrokerConnection, BrokerSymbol
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.marketdata.models import Candle, DataCoverage, IngestJob, Tick
from averiqo.modules.system.models import SystemState
from averiqo.modules.webhooks.models import TradingViewAlert

__all__ = [
    "AccountSnapshot",
    "AnalysisSnapshot",
    "AuditLog",
    "BrokerConnection",
    "BrokerSymbol",
    "Candle",
    "DataCoverage",
    "IngestJob",
    "Instrument",
    "RefreshToken",
    "SystemState",
    "Tick",
    "TradingViewAlert",
    "User",
]
