"""Config + options flow: asks for Schiphol credentials in the UI."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector, NumberSelectorConfig, NumberSelectorMode,
    TextSelector, TextSelectorConfig, TextSelectorType,
)
from homeassistant.util import dt as dt_util

import logging

from .api import ApiError, AuthError, ForbiddenError, SchipholClient

_LOGGER = logging.getLogger(__name__)
DEFAULT_TOKEN_URL = "https://api.auth.schiphol.nl/oauth/token"
DEFAULT_AUDIENCE = "https://api.schiphol.nl/public"
from .const import (
    CONF_AUDIENCE, CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_SCAN_INTERVAL, CONF_THRESHOLD,
    CONF_TOKEN_URL, CONF_WATCHLIST, DEFAULT_SCAN_INTERVAL, DEFAULT_THRESHOLD, DOMAIN,
)

SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
URL = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
MULTI = TextSelector(TextSelectorConfig(multiline=True))


def _cred_schema(d: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, "")): str,
        vol.Required(CONF_CLIENT_SECRET): SECRET,
        vol.Required(CONF_TOKEN_URL, default=d.get(CONF_TOKEN_URL) or DEFAULT_TOKEN_URL): URL,
        vol.Required(CONF_AUDIENCE, default=d.get(CONF_AUDIENCE) or DEFAULT_AUDIENCE): str,
    })


def _opt_schema(d: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_WATCHLIST, default=d.get(CONF_WATCHLIST, "")): MULTI,
        vol.Required(CONF_THRESHOLD, default=d.get(CONF_THRESHOLD, DEFAULT_THRESHOLD)):
            NumberSelector(NumberSelectorConfig(min=15, max=720, step=5,
                           unit_of_measurement="min", mode=NumberSelectorMode.BOX)),
        vol.Required(CONF_SCAN_INTERVAL, default=d.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
            NumberSelector(NumberSelectorConfig(min=2, max=60, step=1,
                           unit_of_measurement="min", mode=NumberSelectorMode.BOX)),
    })


async def _validate(hass, data: Mapping[str, Any]) -> str | None:
    client = SchipholClient(async_get_clientsession(hass), data[CONF_CLIENT_ID].strip(),
                            data[CONF_CLIENT_SECRET].strip(), data[CONF_TOKEN_URL].strip(),
                            (data.get(CONF_AUDIENCE) or "").strip())
    now = dt_util.now(dt_util.get_time_zone("Europe/Amsterdam"))
    try:
        await client.arrivals(now, now + timedelta(hours=1), max_pages=1)
    except ForbiddenError as err:
        _LOGGER.warning("AMS Watch setup: token OK but API refused it: %s", err)
        return "api_forbidden"
    except AuthError as err:
        _LOGGER.warning("AMS Watch setup: token request rejected: %s", err)
        return "token_rejected"
    except ApiError as err:
        _LOGGER.warning("AMS Watch setup: %s", err)
        return "cannot_connect"
    return None


def _clean_opts(user: dict) -> dict:
    return {
        CONF_WATCHLIST: user.get(CONF_WATCHLIST, ""),
        CONF_THRESHOLD: int(user[CONF_THRESHOLD]),
        CONF_SCAN_INTERVAL: int(user[CONF_SCAN_INTERVAL]),
    }


class AmsWatchConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._creds: dict[str, Any] = {}

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_CLIENT_ID])
            self._abort_if_unique_id_configured()
            user_input = {k: v.strip() if isinstance(v, str) else v for k, v in user_input.items()}
            if (err := await _validate(self.hass, user_input)) is None:
                self._creds = user_input
                return await self.async_step_watchlist()
            errors["base"] = err
        return self.async_show_form(step_id="user",
                                    data_schema=_cred_schema(user_input or {}), errors=errors)

    async def async_step_watchlist(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="AMS Watch", data=self._creds,
                                           options=_clean_opts(user_input))
        return self.async_show_form(step_id="watchlist", data_schema=_opt_schema({}))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            if (err := await _validate(self.hass, user_input)) is None:
                return self.async_update_reload_and_abort(entry, data=user_input)
            errors["base"] = err
        return self.async_show_form(step_id="reauth_confirm",
                                    data_schema=_cred_schema(entry.data), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AmsWatchOptionsFlow()


class AmsWatchOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_clean_opts(user_input))
        return self.async_show_form(step_id="init", data_schema=_opt_schema(self.config_entry.options))
