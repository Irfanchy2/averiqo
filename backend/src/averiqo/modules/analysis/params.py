"""Analysis parameters. Every result records the parameters it was computed with."""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, model_validator


class IndicatorParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ema_fast: int = Field(default=20, ge=2, le=500)
    ema_slow: int = Field(default=50, ge=2, le=500)
    ema_trend: int = Field(default=200, ge=2, le=1000)
    rsi: int = Field(default=14, ge=2, le=200)
    atr: int = Field(default=14, ge=2, le=200)
    adx: int = Field(default=14, ge=2, le=200)
    macd_fast: int = Field(default=12, ge=2, le=200)
    macd_slow: int = Field(default=26, ge=3, le=400)
    macd_signal: int = Field(default=9, ge=2, le=200)
    bb_period: int = Field(default=20, ge=2, le=500)
    bb_k: float = Field(default=2.0, gt=0, le=10)

    @model_validator(mode="after")
    def _ordered(self) -> IndicatorParams:
        if not self.ema_fast < self.ema_slow:
            raise ValueError("ema_fast must be shorter than ema_slow")
        if not self.macd_fast < self.macd_slow:
            raise ValueError("macd_fast must be shorter than macd_slow")
        return self


class StructureParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    swing_left: int = Field(default=3, ge=1, le=50)
    swing_right: int = Field(default=3, ge=1, le=50)
    equal_tolerance_atr: float = Field(default=0.1, ge=0, le=5)
    equal_lookback_swings: int = Field(default=5, ge=1, le=50)
    fvg_min_atr: float = Field(default=0.0, ge=0, le=10)
    msnr_left: int = Field(default=3, ge=1, le=50)
    msnr_right: int = Field(default=3, ge=1, le=50)
    equilibrium_band: float = Field(default=0.05, ge=0, lt=0.5)


class RegimeParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    min_bars: int = Field(default=60, ge=20)
    adx_trend: float = Field(default=25.0, gt=0, le=100)
    adx_range: float = Field(default=20.0, gt=0, le=100)
    atr_long: int = Field(default=100, ge=10, le=1000)
    high_vol_ratio: float = Field(default=1.8, gt=1, le=20)
    volume_short: int = Field(default=20, ge=2, le=500)
    volume_long: int = Field(default=200, ge=10, le=5000)
    illiquid_volume_ratio: float = Field(default=0.25, gt=0, lt=1)
    illiquid_spread_atr: float = Field(default=0.5, gt=0, le=10)

    @model_validator(mode="after")
    def _ordered(self) -> RegimeParams:
        if not self.adx_range <= self.adx_trend:
            raise ValueError("adx_range must not exceed adx_trend")
        if not self.volume_short < self.volume_long:
            raise ValueError("volume_short must be shorter than volume_long")
        return self


class AnalysisParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    lookback: int = Field(default=600, ge=100, le=5000, description="closed candles analysed per timeframe")
    indicators: IndicatorParams = IndicatorParams()
    structure: StructureParams = StructureParams()
    regime: RegimeParams = RegimeParams()

    def fingerprint(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()
