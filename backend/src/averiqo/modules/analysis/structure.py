"""Market structure from closed candles: swings, BOS/CHoCH, order blocks, fair value gaps, equal
highs/lows, liquidity sweeps, MSNR levels and the premium/discount dealing range.

The SMC/ICT/MSNR vocabulary is used loosely by educators, so each concept is pinned to one precise,
testable definition here and in docs/ANALYSIS_ENGINE.md. Indices refer to the analysed series.

No-repaint contract: an event becomes known at ``confirmed_at``, the close of the candle that
completed it. Later candles may only *add* lifecycle facts (touched, filled, swept, broken), each
with its own timestamp. ``StructureEvents.as_of(t)`` therefore reproduces exactly what an analysis
run at ``t`` reported, which the tests check against runs on truncated data.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from pydantic import BaseModel, ConfigDict

from averiqo.modules.analysis.params import StructureParams
from averiqo.modules.analysis.series import FloatArray, Series

Direction = Literal["bullish", "bearish"]
Trend = Literal["bullish", "bearish", "undefined"]


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)


class Swing(_Event):
    """A fractal pivot. A swing high at ``i`` has ``high[i]`` strictly above the ``left`` highs before
    it and at or above the ``right`` highs after it (so the first of equal highs is the pivot). It is
    only known once the ``right`` candles have closed: ``confirmed_index = index + right``.

    ``swept_*`` is the first later candle whose wick traded through the level. ``sweep`` says how:
    ``"sweep"`` when that candle closed back on the original side (a liquidity grab), ``"run"`` when
    it closed beyond (liquidity taken with acceptance).
    """

    kind: Literal["high", "low"]
    index: int
    time: datetime
    price: float
    confirmed_index: int
    confirmed_at: datetime
    swept_index: int | None = None
    swept_at: datetime | None = None
    sweep: Literal["sweep", "run"] | None = None


class StructureBreak(_Event):
    """A candle *close* beyond the most recent unbroken confirmed swing.

    ``BOS`` continues the prevailing trend; ``CHoCH`` (change of character) breaks against it. The
    first break of a series, when no trend exists yet, is a ``BOS`` that establishes the trend. Each
    swing can be broken once.
    """

    kind: Literal["BOS", "CHoCH"]
    direction: Direction
    level: float
    swing_index: int
    swing_time: datetime
    index: int
    time: datetime
    confirmed_at: datetime


class OrderBlock(_Event):
    """For a bullish break of swing ``s`` at candle ``j``: the last down-close candle at or before the
    lowest low of ``[s, j]`` (that low's candle itself if none closed down). Bearish mirrors it with
    the last up-close candle before the highest high. The zone is the candle's full high-low range.

    ``mitigated_*``: first candle after the break to trade back into the zone. ``invalidated_*``:
    first candle after the break to close beyond the far side of the zone.
    """

    direction: Direction
    index: int
    time: datetime
    top: float
    bottom: float
    break_index: int
    confirmed_at: datetime
    mitigated_index: int | None = None
    mitigated_at: datetime | None = None
    invalidated_index: int | None = None
    invalidated_at: datetime | None = None


class FairValueGap(_Event):
    """Three-candle imbalance ending at candle ``index``: bullish when ``low[i] > high[i-2]`` (zone
    ``high[i-2]..low[i]``), bearish when ``high[i] < low[i-2]`` (zone ``high[i]..low[i-2]``). Gaps
    smaller than ``fvg_min_atr * ATR`` are ignored. ``ce`` is the consequent encroachment (50%).

    ``touched_*``: first later candle to enter the gap. ``filled_*``: first later candle to trade
    through all of it.
    """

    direction: Direction
    index: int
    start_time: datetime
    top: float
    bottom: float
    ce: float
    confirmed_at: datetime
    touched_index: int | None = None
    touched_at: datetime | None = None
    filled_index: int | None = None
    filled_at: datetime | None = None


class EqualLevel(_Event):
    """Two swing highs (or lows) within ``equal_tolerance_atr * ATR`` of each other, with no candle
    between them trading beyond the higher (lower) of the two: resting liquidity. ``level`` is the
    outer of the two prices; ``swept_*`` is the first later candle to trade beyond it."""

    kind: Literal["equal_highs", "equal_lows"]
    first_index: int
    first_time: datetime
    first_price: float
    second_index: int
    second_time: datetime
    second_price: float
    level: float
    tolerance: float
    confirmed_at: datetime
    swept_index: int | None = None
    swept_at: datetime | None = None


class MsnrLevel(_Event):
    """Malaysian SNR level on the line chart of closes. ``A`` (resistance) is a local maximum of the
    closes, ``V`` (support) a local minimum, with the same left/right fractal rule as swings.

    A level is *fresh* until a later wick reaches it (``touched_*``) and *broken* once a later
    candle closes beyond it (``broken_*``). Candles inside the confirmation window are not counted.
    """

    kind: Literal["A", "V"]
    index: int
    time: datetime
    price: float
    confirmed_index: int
    confirmed_at: datetime
    touched_index: int | None = None
    touched_at: datetime | None = None
    broken_index: int | None = None
    broken_at: datetime | None = None


def _clip(event: _Event, t: datetime, groups: tuple[tuple[str, ...], ...]) -> _Event:
    """Forget lifecycle facts that happened after ``t``. Each group is (at_field, *companions)."""
    update: dict[str, None] = {}
    for at_field, *companions in groups:
        at = getattr(event, at_field)
        if at is not None and at > t:
            update[at_field] = None
            update.update(dict.fromkeys(companions))
    return event.model_copy(update=update) if update else event


class StructureEvents(BaseModel):
    model_config = ConfigDict(frozen=True)

    swings: list[Swing]
    breaks: list[StructureBreak]
    order_blocks: list[OrderBlock]
    fair_value_gaps: list[FairValueGap]
    equal_levels: list[EqualLevel]
    msnr_levels: list[MsnrLevel]

    def as_of(self, t: datetime) -> StructureEvents:
        """The events exactly as an analysis that saw only candles closed by ``t`` reported them."""

        def keep(events: list[_Event], groups: tuple[tuple[str, ...], ...]) -> list[_Event]:
            return [_clip(e, t, groups) for e in events if e.confirmed_at <= t]  # type: ignore[attr-defined]

        return StructureEvents(
            swings=keep(self.swings, (("swept_at", "swept_index", "sweep"),)),  # type: ignore[arg-type]
            breaks=[b for b in self.breaks if b.confirmed_at <= t],
            order_blocks=keep(
                self.order_blocks,  # type: ignore[arg-type]
                (("mitigated_at", "mitigated_index"), ("invalidated_at", "invalidated_index")),
            ),
            fair_value_gaps=keep(
                self.fair_value_gaps,  # type: ignore[arg-type]
                (("touched_at", "touched_index"), ("filled_at", "filled_index")),
            ),
            equal_levels=keep(self.equal_levels, (("swept_at", "swept_index"),)),  # type: ignore[arg-type]
            msnr_levels=keep(
                self.msnr_levels,  # type: ignore[arg-type]
                (("touched_at", "touched_index"), ("broken_at", "broken_index")),
            ),
        )


class DealingRange(BaseModel):
    """Range from the latest confirmed swing low to the latest confirmed swing high, stretched to any
    extreme traded since. ``position`` is the last close within it (0 = low, 1 = high)."""

    model_config = ConfigDict(frozen=True)

    high: float
    low: float
    equilibrium: float
    position: float
    zone: Literal["premium", "discount", "equilibrium"]


class StructureState(BaseModel):
    model_config = ConfigDict(frozen=True)

    trend: Trend
    last_break: StructureBreak | None
    last_swing_high: Swing | None
    last_swing_low: Swing | None
    dealing_range: DealingRange | None


class StructureResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    events: StructureEvents
    state: StructureState


def _first(mask: np.ndarray, offset: int) -> int | None:
    hits = np.flatnonzero(mask)
    return int(hits[0]) + offset if hits.size else None


def _pivots(values_hi: FloatArray, values_lo: FloatArray, left: int, right: int) -> list[tuple[str, int]]:
    """Fractal pivots, ordered by index (high before low on the same candle)."""
    n = len(values_hi)
    if n < left + right + 1:
        return []
    centre = np.arange(left, n - right)
    left_hi = sliding_window_view(values_hi, left).max(axis=1)[centre - left]
    right_hi = sliding_window_view(values_hi, right).max(axis=1)[centre + 1]
    left_lo = sliding_window_view(values_lo, left).min(axis=1)[centre - left]
    right_lo = sliding_window_view(values_lo, right).min(axis=1)[centre + 1]
    is_hi = (values_hi[centre] > left_hi) & (values_hi[centre] >= right_hi)
    is_lo = (values_lo[centre] < left_lo) & (values_lo[centre] <= right_lo)
    out: list[tuple[str, int]] = []
    for k, i in enumerate(centre.tolist()):
        if is_hi[k]:
            out.append(("high", i))
        if is_lo[k]:
            out.append(("low", i))
    return out


def detect_swings(s: Series, p: StructureParams) -> list[Swing]:
    swings: list[Swing] = []
    for kind, i in _pivots(s.high, s.low, p.swing_left, p.swing_right):
        price = float(s.high[i] if kind == "high" else s.low[i])
        c = i + p.swing_right
        after = slice(c + 1, None)
        if kind == "high":
            j = _first(s.high[after] > price, c + 1)
            how = None if j is None else ("run" if s.close[j] > price else "sweep")
        else:
            j = _first(s.low[after] < price, c + 1)
            how = None if j is None else ("run" if s.close[j] < price else "sweep")
        swings.append(
            Swing(
                kind=kind,
                index=i,
                time=s.open_times[i],
                price=price,
                confirmed_index=c,
                confirmed_at=s.close_times[c],
                swept_index=j,
                swept_at=None if j is None else s.close_times[j],
                sweep=how,
            )
        )
    return swings


def detect_breaks(s: Series, swings: list[Swing]) -> tuple[list[StructureBreak], Trend]:
    """Walk the candles in order, keeping the latest confirmed swing high and low as references."""
    by_confirm: dict[int, list[Swing]] = {}
    for sw in swings:
        by_confirm.setdefault(sw.confirmed_index, []).append(sw)
    trend: Trend = "undefined"
    ref_high: Swing | None = None
    ref_low: Swing | None = None
    breaks: list[StructureBreak] = []
    closes = s.close.tolist()
    for j, close in enumerate(closes):
        for sw in by_confirm.get(j, ()):
            if sw.kind == "high":
                ref_high = sw
            else:
                ref_low = sw
        if ref_high is not None and close > ref_high.price:
            breaks.append(_break(s, ref_high, j, "bullish", "CHoCH" if trend == "bearish" else "BOS"))
            trend, ref_high = "bullish", None
        if ref_low is not None and close < ref_low.price:
            breaks.append(_break(s, ref_low, j, "bearish", "CHoCH" if trend == "bullish" else "BOS"))
            trend, ref_low = "bearish", None
    return breaks, trend


def _break(s: Series, sw: Swing, j: int, direction: Direction, kind: str) -> StructureBreak:
    return StructureBreak(
        kind=kind,
        direction=direction,
        level=sw.price,
        swing_index=sw.index,
        swing_time=sw.time,
        index=j,
        time=s.open_times[j],
        confirmed_at=s.close_times[j],
    )


def detect_order_blocks(s: Series, breaks: list[StructureBreak]) -> list[OrderBlock]:
    out: list[OrderBlock] = []
    seen: set[tuple[str, int]] = set()
    for b in breaks:
        lo, hi = b.swing_index, b.index
        if b.direction == "bullish":
            m = lo + int(np.argmin(s.low[lo : hi + 1]))
            candidates = np.flatnonzero(s.close[lo : m + 1] < s.open[lo : m + 1])
        else:
            m = lo + int(np.argmax(s.high[lo : hi + 1]))
            candidates = np.flatnonzero(s.close[lo : m + 1] > s.open[lo : m + 1])
        k = lo + int(candidates[-1]) if candidates.size else m
        if (b.direction, k) in seen:
            continue
        seen.add((b.direction, k))
        top, bottom = float(s.high[k]), float(s.low[k])
        after = slice(hi + 1, None)
        if b.direction == "bullish":
            mit = _first(s.low[after] <= top, hi + 1)
            inv = _first(s.close[after] < bottom, hi + 1)
        else:
            mit = _first(s.high[after] >= bottom, hi + 1)
            inv = _first(s.close[after] > top, hi + 1)
        out.append(
            OrderBlock(
                direction=b.direction,
                index=k,
                time=s.open_times[k],
                top=top,
                bottom=bottom,
                break_index=hi,
                confirmed_at=b.confirmed_at,
                mitigated_index=mit,
                mitigated_at=None if mit is None else s.close_times[mit],
                invalidated_index=inv,
                invalidated_at=None if inv is None else s.close_times[inv],
            )
        )
    return out


def detect_fvgs(s: Series, p: StructureParams, atr_values: FloatArray) -> list[FairValueGap]:
    n = len(s)
    out: list[FairValueGap] = []
    if n < 3:
        return out
    bull = np.flatnonzero(s.low[2:] > s.high[:-2]) + 2
    bear = np.flatnonzero(s.high[2:] < s.low[:-2]) + 2
    for direction, idxs in (("bullish", bull), ("bearish", bear)):
        for i in idxs.tolist():
            if direction == "bullish":
                bottom, top = float(s.high[i - 2]), float(s.low[i])
            else:
                bottom, top = float(s.high[i]), float(s.low[i - 2])
            if p.fvg_min_atr > 0:
                a = atr_values[i]
                if math.isnan(a) or top - bottom < p.fvg_min_atr * a:
                    continue
            after = slice(i + 1, None)
            if direction == "bullish":
                touched = _first(s.low[after] < top, i + 1)
                filled = _first(s.low[after] <= bottom, i + 1)
            else:
                touched = _first(s.high[after] > bottom, i + 1)
                filled = _first(s.high[after] >= top, i + 1)
            out.append(
                FairValueGap(
                    direction=direction,
                    index=i,
                    start_time=s.open_times[i - 1],
                    top=top,
                    bottom=bottom,
                    ce=(top + bottom) / 2,
                    confirmed_at=s.close_times[i],
                    touched_index=touched,
                    touched_at=None if touched is None else s.close_times[touched],
                    filled_index=filled,
                    filled_at=None if filled is None else s.close_times[filled],
                )
            )
    out.sort(key=lambda g: (g.index, g.direction))
    return out


def detect_equal_levels(
    s: Series, swings: list[Swing], p: StructureParams, atr_values: FloatArray
) -> list[EqualLevel]:
    out: list[EqualLevel] = []
    for kind in ("high", "low"):
        seq = [sw for sw in swings if sw.kind == kind]
        for bi, b in enumerate(seq):
            tol = p.equal_tolerance_atr * float(atr_values[b.confirmed_index])
            if math.isnan(tol):
                continue
            for a in reversed(seq[max(0, bi - p.equal_lookback_swings) : bi]):
                if abs(a.price - b.price) > tol:
                    continue
                between = slice(a.index + 1, b.index)
                if kind == "high":
                    level = max(a.price, b.price)
                    if b.index - a.index > 1 and float(s.high[between].max()) > level:
                        continue
                    j = _first(s.high[b.confirmed_index + 1 :] > level, b.confirmed_index + 1)
                else:
                    level = min(a.price, b.price)
                    if b.index - a.index > 1 and float(s.low[between].min()) < level:
                        continue
                    j = _first(s.low[b.confirmed_index + 1 :] < level, b.confirmed_index + 1)
                out.append(
                    EqualLevel(
                        kind="equal_highs" if kind == "high" else "equal_lows",
                        first_index=a.index,
                        first_time=a.time,
                        first_price=a.price,
                        second_index=b.index,
                        second_time=b.time,
                        second_price=b.price,
                        level=level,
                        tolerance=tol,
                        confirmed_at=b.confirmed_at,
                        swept_index=j,
                        swept_at=None if j is None else s.close_times[j],
                    )
                )
                break
    out.sort(key=lambda e: (e.second_index, e.kind))
    return out


def detect_msnr(s: Series, p: StructureParams) -> list[MsnrLevel]:
    out: list[MsnrLevel] = []
    for kind, i in _pivots(s.close, s.close, p.msnr_left, p.msnr_right):
        price = float(s.close[i])
        c = i + p.msnr_right
        after = slice(c + 1, None)
        if kind == "high":
            touched = _first(s.high[after] >= price, c + 1)
            broken = _first(s.close[after] > price, c + 1)
        else:
            touched = _first(s.low[after] <= price, c + 1)
            broken = _first(s.close[after] < price, c + 1)
        out.append(
            MsnrLevel(
                kind="A" if kind == "high" else "V",
                index=i,
                time=s.open_times[i],
                price=price,
                confirmed_index=c,
                confirmed_at=s.close_times[c],
                touched_index=touched,
                touched_at=None if touched is None else s.close_times[touched],
                broken_index=broken,
                broken_at=None if broken is None else s.close_times[broken],
            )
        )
    return out


def dealing_range(s: Series, high: Swing | None, low: Swing | None, band: float) -> DealingRange | None:
    if high is None or low is None or len(s) == 0:
        return None
    top = max(high.price, float(s.high[high.index :].max()))
    bottom = min(low.price, float(s.low[low.index :].min()))
    if top <= bottom:
        return None
    position = (float(s.close[-1]) - bottom) / (top - bottom)
    zone: Literal["premium", "discount", "equilibrium"]
    if position > 0.5 + band:
        zone = "premium"
    elif position < 0.5 - band:
        zone = "discount"
    else:
        zone = "equilibrium"
    return DealingRange(high=top, low=bottom, equilibrium=(top + bottom) / 2, position=position, zone=zone)


def analyze_structure(s: Series, p: StructureParams, atr_values: FloatArray) -> StructureResult:
    swings = detect_swings(s, p)
    breaks, trend = detect_breaks(s, swings)
    events = StructureEvents(
        swings=swings,
        breaks=breaks,
        order_blocks=detect_order_blocks(s, breaks),
        fair_value_gaps=detect_fvgs(s, p, atr_values),
        equal_levels=detect_equal_levels(s, swings, p, atr_values),
        msnr_levels=detect_msnr(s, p),
    )
    last_high = next((sw for sw in reversed(swings) if sw.kind == "high"), None)
    last_low = next((sw for sw in reversed(swings) if sw.kind == "low"), None)
    state = StructureState(
        trend=trend,
        last_break=breaks[-1] if breaks else None,
        last_swing_high=last_high,
        last_swing_low=last_low,
        dealing_range=dealing_range(s, last_high, last_low, p.equilibrium_band),
    )
    return StructureResult(events=events, state=state)


class ActiveLevels(BaseModel):
    """What is still "live" at the last close: untraded liquidity, order blocks not invalidated,
    gaps not filled and MSNR levels not broken. Nearest to price first, capped at ``limit`` each."""

    model_config = ConfigDict(frozen=True)

    liquidity_above: list[Swing]
    liquidity_below: list[Swing]
    equal_levels: list[EqualLevel]
    order_blocks: list[OrderBlock]
    fair_value_gaps: list[FairValueGap]
    msnr_levels: list[MsnrLevel]


def active_levels(events: StructureEvents, close: float, limit: int = 3) -> ActiveLevels:
    def dist(price: float) -> float:
        return abs(price - close)

    above = sorted(
        (sw for sw in events.swings if sw.kind == "high" and sw.swept_index is None and sw.price > close),
        key=lambda sw: sw.price,
    )
    below = sorted(
        (sw for sw in events.swings if sw.kind == "low" and sw.swept_index is None and sw.price < close),
        key=lambda sw: -sw.price,
    )
    eq = sorted((e for e in events.equal_levels if e.swept_index is None), key=lambda e: dist(e.level))
    obs = sorted(
        (ob for ob in events.order_blocks if ob.invalidated_index is None),
        key=lambda ob: dist((ob.top + ob.bottom) / 2),
    )
    gaps = sorted((g for g in events.fair_value_gaps if g.filled_index is None), key=lambda g: dist(g.ce))
    msnr = sorted((lv for lv in events.msnr_levels if lv.broken_index is None), key=lambda lv: dist(lv.price))
    return ActiveLevels(
        liquidity_above=above[:limit],
        liquidity_below=below[:limit],
        equal_levels=eq[:limit],
        order_blocks=obs[:limit],
        fair_value_gaps=gaps[:limit],
        msnr_levels=msnr[: limit * 2],
    )
