"""Polling + matching logic."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError, AuthError, SchipholClient
from .const import (
    CONF_SCAN_INTERVAL, CONF_THRESHOLD, CONF_WATCHLIST, DEFAULT_SCAN_INTERVAL,
    DEFAULT_THRESHOLD, DOMAIN, DONE_STATES, EVENT_INBOUND,
)

_LOGGER = logging.getLogger(__name__)
AMS_TZ = dt_util.get_time_zone("Europe/Amsterdam")


def norm_reg(reg: str | None) -> str:
    return "".join(c for c in (reg or "").upper() if c.isalnum())


def parse_watchlist(text: str) -> dict[str, str]:
    """'PH-BHA' or 'PH-BHA, Nickname' per line; '#' starts a comment."""
    out: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        reg, _, label = line.partition(",")
        key = norm_reg(reg)
        if key:
            out[key] = label.strip() or reg.strip().upper()
    return out


class AmsWatchCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SchipholClient) -> None:
        opts = entry.options
        super().__init__(
            hass, _LOGGER, name=DOMAIN, config_entry=entry,
            update_interval=timedelta(minutes=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.client = client
        self.watch = parse_watchlist(opts.get(CONF_WATCHLIST, ""))
        self.threshold = int(opts.get(CONF_THRESHOLD, DEFAULT_THRESHOLD))
        self._notified: dict[str, datetime] = {}

    async def _async_update_data(self) -> dict:
        now = dt_util.now(AMS_TZ)
        if not self.watch:
            return {"flights": [], "scanned": 0, "watchlist_size": 0, "updated": now}
        try:
            flights = await self.client.arrivals(
                now - timedelta(hours=4), now + timedelta(minutes=self.threshold + 180)
            )
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err

        inbound: dict[str, dict] = {}
        for f in flights:
            reg = norm_reg(f.get("aircraftRegistration"))
            if reg not in self.watch:
                continue
            states = set((f.get("publicFlightState") or {}).get("flightStates") or [])
            if f.get("actualLandingTime") or states & DONE_STATES:
                continue
            eta_raw, src = f.get("estimatedLandingTime"), "estimated"
            if not eta_raw:
                eta_raw, src = f.get("scheduleDateTime"), "scheduled"
            eta = dt_util.parse_datetime(eta_raw) if eta_raw else None
            if eta is None:
                continue
            if eta.tzinfo is None:
                eta = eta.replace(tzinfo=AMS_TZ)
            minutes = round((eta - now).total_seconds() / 60)
            if minutes < -15 or minutes > self.threshold:
                continue
            flight = f.get("mainFlight") or f.get("flightName")
            key = f"{reg}|{flight}|{f.get('scheduleDate')}"
            route = (f.get("route") or {}).get("destinations") or []
            inbound[key] = {
                "registration": reg,
                "label": self.watch[reg],
                "flight": flight,
                "origin": route[0] if route else None,
                "aircraft": (f.get("aircraftType") or {}).get("iataSub"),
                "eta": eta.isoformat(),
                "eta_source": src,
                "minutes": minutes,
                "states": sorted(states),
                "key": key,
            }

        for key, info in inbound.items():
            if key not in self._notified:
                self._notified[key] = now
                self.hass.bus.async_fire(EVENT_INBOUND, info)
        cutoff = now - timedelta(hours=24)
        self._notified = {k: t for k, t in self._notified.items() if t > cutoff}

        return {
            "flights": sorted(inbound.values(), key=lambda x: x["minutes"]),
            "scanned": len(flights),
            "watchlist_size": len(self.watch),
            "updated": now,
        }
