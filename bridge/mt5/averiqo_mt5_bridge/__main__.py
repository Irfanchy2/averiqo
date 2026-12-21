"""Run the bridge: ``python -m averiqo_mt5_bridge`` (on the Windows host with MetaTrader 5)."""

from __future__ import annotations

import uvicorn

from averiqo_mt5_bridge.app import create_app
from averiqo_mt5_bridge.config import BridgeSettings
from averiqo_mt5_bridge.gateway import Mt5Gateway


def main() -> None:
    settings = BridgeSettings()  # type: ignore[call-arg]
    app = create_app(settings, Mt5Gateway(settings))
    # Single worker: the MetaTrader5 package talks to one terminal and is not multi-process safe.
    uvicorn.run(app, host=settings.bind_host, port=settings.port, workers=1, proxy_headers=False)


if __name__ == "__main__":
    main()
