"""Sensors for AMS Watch."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([InboundCount(c, entry), NextArrival(c, entry)])


class _Base(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="AMS Watch",
            manufacturer="Schiphol Public Flight API",
            entry_type=DeviceEntryType.SERVICE,
        )


class InboundCount(_Base):
    _attr_icon = "mdi:airplane-landing"
    _attr_native_unit_of_measurement = "flights"

    def __init__(self, c, e):
        super().__init__(c, e, "inbound")

    @property
    def native_value(self):
        return len(self.coordinator.data["flights"])

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        return {
            "flights": d["flights"],
            "watchlist_size": d["watchlist_size"],
            "arrivals_scanned": d["scanned"],
            "last_update": d["updated"].isoformat(),
        }


class NextArrival(_Base):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-star-four-points"

    def __init__(self, c, e):
        super().__init__(c, e, "next_arrival")

    @property
    def native_value(self):
        f = self.coordinator.data["flights"]
        return dt_util.parse_datetime(f[0]["eta"]) if f else None

    @property
    def extra_state_attributes(self):
        f = self.coordinator.data["flights"]
        return {k: v for k, v in f[0].items() if k != "key"} if f else {}
