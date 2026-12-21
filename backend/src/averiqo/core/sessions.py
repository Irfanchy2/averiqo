"""Trading sessions, ICT kill zones and reference market hours.

Sessions are defined in their *local* exchange-city time and converted with the IANA tz
database, so daylight-saving changes in Sydney, London and New York (which happen on different
dates) are handled automatically. All results are UTC.

These are conventional definitions; educators and brokers differ, so every window is data
that can be overridden in configuration rather than a hard-coded truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from averiqo.core.time import ensure_utc


@dataclass(frozen=True)
class SessionWindow:
    name: str
    zone: str
    start: time
    end: time  # end <= start means the window crosses local midnight
    kind: str = "session"  # "session" | "kill_zone"

    def bounds_for(self, local_day: date) -> tuple[datetime, datetime]:
        """UTC bounds of the window that *starts* on ``local_day`` in the window's zone."""
        tz = ZoneInfo(self.zone)
        start = datetime.combine(local_day, self.start, tzinfo=tz)
        end_day = local_day + timedelta(days=1) if self.end <= self.start else local_day
        end = datetime.combine(end_day, self.end, tzinfo=tz)
        return start.astimezone(UTC), end.astimezone(UTC)

    def window_containing(self, ts: datetime) -> tuple[datetime, datetime] | None:
        ts = ensure_utc(ts)
        local_day = ts.astimezone(ZoneInfo(self.zone)).date()
        for day in (local_day - timedelta(days=1), local_day):
            start, end = self.bounds_for(day)
            if start <= ts < end:
                return start, end
        return None

    def contains(self, ts: datetime) -> bool:
        return self.window_containing(ts) is not None


NY = "America/New_York"

DEFAULT_SESSIONS: dict[str, SessionWindow] = {
    "sydney": SessionWindow("sydney", "Australia/Sydney", time(7), time(16)),
    "tokyo": SessionWindow("tokyo", "Asia/Tokyo", time(9), time(18)),
    "london": SessionWindow("london", "Europe/London", time(8), time(17)),
    "new_york": SessionWindow("new_york", NY, time(8), time(17)),
    # ICT-style Asian range, measured in New York time.
    "asian": SessionWindow("asian", NY, time(20), time(0)),
}

DEFAULT_KILL_ZONES: dict[str, SessionWindow] = {
    "asian_kz": SessionWindow("asian_kz", NY, time(20), time(0), "kill_zone"),
    "london_kz": SessionWindow("london_kz", NY, time(2), time(5), "kill_zone"),
    "new_york_kz": SessionWindow("new_york_kz", NY, time(7), time(10), "kill_zone"),
    "london_close_kz": SessionWindow("london_close_kz", NY, time(10), time(12), "kill_zone"),
}


def active_sessions(ts: datetime, sessions: dict[str, SessionWindow] | None = None) -> list[str]:
    sessions = sessions or DEFAULT_SESSIONS
    names = [name for name, window in sessions.items() if window.contains(ts)]
    if "london" in names and "new_york" in names:
        names.append("london_new_york_overlap")
    return names


def active_kill_zones(ts: datetime, zones: dict[str, SessionWindow] | None = None) -> list[str]:
    zones = zones or DEFAULT_KILL_ZONES
    return [name for name, window in zones.items() if window.contains(ts)]


def london_new_york_overlap(local_day: date) -> tuple[datetime, datetime] | None:
    l_start, l_end = DEFAULT_SESSIONS["london"].bounds_for(local_day)
    n_start, n_end = DEFAULT_SESSIONS["new_york"].bounds_for(local_day)
    start, end = max(l_start, n_start), min(l_end, n_end)
    return (start, end) if start < end else None


class MarketHoursTemplate(StrEnum):
    """Reference market-hours templates (broker-specific hours and holidays override these)."""

    FX_24X5 = "fx_24x5"
    CFD_DAILY_BREAK = "cfd_daily_break"  # metals, index and energy CFDs
    CRYPTO_24X7 = "crypto_24x7"


def is_market_open(template: MarketHoursTemplate | str, ts: datetime) -> bool:
    """Approximate open/closed state from a reference template.

    Exchange holidays and broker-specific schedules are NOT modelled here (see
    docs/EXTERNAL_INTEGRATIONS.md); the broker's own trade-mode flags take precedence once a broker
    is connected.
    """
    template = MarketHoursTemplate(template)
    if template == MarketHoursTemplate.CRYPTO_24X7:
        return True
    local = ensure_utc(ts).astimezone(ZoneInfo(NY))
    weekday, t = local.weekday(), local.time()  # Monday=0 ... Sunday=6
    if weekday == 5:  # Saturday
        return False
    if template == MarketHoursTemplate.FX_24X5:
        if weekday == 6:
            return t >= time(17)
        if weekday == 4:
            return t < time(17)
        return True
    # CFD with a daily 17:00-18:00 New York maintenance break.
    if weekday == 6:
        return t >= time(18)
    if weekday == 4:
        return t < time(17)
    return not (time(17) <= t < time(18))
