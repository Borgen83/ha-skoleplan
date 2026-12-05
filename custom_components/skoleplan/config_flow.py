"""Opsætning af SkolePlan i Home Assistants brugerflade."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util import dt as dt_util

from .api import SkolePlanAuthError, SkolePlanClient, SkolePlanError
from .const import (
    CAL_SKEMA, CALENDAR_LABELS, CATEGORY_LABELS, CONF_CALENDARS, CONF_CATEGORIES, CONF_HIDE_GROUPS, CONF_URL,
    CONF_WEEKS, DEFAULT_CATEGORIES, DEFAULT_CALENDARS, DEFAULT_NAME, DEFAULT_WEEKS, DOMAIN, enabled_calendars,
)


async def _validate(hass, url: str, user: str, pw: str) -> str | None:
    session = async_create_clientsession(hass, auto_cleanup=False, cookie_jar=aiohttp.CookieJar())
    try:
        await SkolePlanClient(session, url, user, pw).fetch(1, dt_util.now().date())
    except SkolePlanAuthError:
        return "invalid_auth"
    except (SkolePlanError, aiohttp.ClientError, TimeoutError):
        return "cannot_connect"
    finally:
        await session.close()
    return None


def _calendar_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[selector.SelectOptionDict(value=k, label=v) for k, v in CALENDAR_LABELS.items()],
            multiple=True, mode=selector.SelectSelectorMode.LIST,
        )
    )


class SkolePlanConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and not user_input.get(CONF_CALENDARS):
            errors[CONF_CALENDARS] = "no_calendar"
        elif user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            if not url.startswith("http"):
                url = "https://" + url
            await self.async_set_unique_id(f"{url}|{user_input[CONF_USERNAME].lower()}")
            self._abort_if_unique_id_configured()
            err = await _validate(self.hass, url, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            if err:
                errors["base"] = err
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data={**user_input, CONF_URL: url})
        schema = vol.Schema({
            vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
            vol.Required(CONF_URL): str,
            vol.Required(CONF_USERNAME): str,
            vol.Required(CONF_PASSWORD): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
            vol.Required(CONF_CALENDARS, default=DEFAULT_CALENDARS): _calendar_selector(),
        })
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, {k: v for k, v in user_input.items() if k != CONF_PASSWORD})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            err = await _validate(self.hass, entry.data[CONF_URL], entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            if err:
                errors["base"] = err
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]})
        schema = vol.Schema({
            vol.Required(CONF_PASSWORD): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SkolePlanOptionsFlow()


CONF_SHOW_GROUPS = "show_groups"


class SkolePlanOptionsFlow(OptionsFlow):
    """Trin 1: kategorier og antal uger. Trin 2: hvilke fag der vises."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        o = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None and not user_input.get(CONF_CALENDARS):
            errors[CONF_CALENDARS] = "no_calendar"
        elif user_input is not None:
            cals = user_input[CONF_CALENDARS]
            self._data = {
                CONF_CALENDARS: cals,
                CONF_CATEGORIES: list(user_input.get(CONF_CATEGORIES, [])),
                CONF_WEEKS: int(user_input[CONF_WEEKS]),
                CONF_HIDE_GROUPS: o.get(CONF_HIDE_GROUPS, []),
            }
            if CAL_SKEMA in cals and "lektion" in self._data[CONF_CATEGORIES] and self._groups():
                return await self.async_step_fag()
            return self.async_create_entry(data=self._data)
        schema = vol.Schema({
            vol.Required(CONF_CALENDARS, default=enabled_calendars(self.config_entry)): _calendar_selector(),
            vol.Optional(CONF_CATEGORIES, default=o.get(CONF_CATEGORIES, DEFAULT_CATEGORIES)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[selector.SelectOptionDict(value=k, label=v) for k, v in CATEGORY_LABELS.items()],
                    multiple=True, mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Required(CONF_WEEKS, default=o.get(CONF_WEEKS, DEFAULT_WEEKS)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=8, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
        })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

    def _groups(self) -> dict[str, str]:
        coord = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        return coord.lesson_groups() if coord else {}

    async def async_step_fag(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        groups = self._groups()
        if user_input is not None:
            shown = set(user_input[CONF_SHOW_GROUPS])
            # Gem de fravalgte, så nye fag automatisk vises.
            old_hidden = [g for g in self._data.get(CONF_HIDE_GROUPS, []) if g not in groups]
            self._data[CONF_HIDE_GROUPS] = old_hidden + [g for g in groups if g not in shown]
            return self.async_create_entry(data=self._data)
        hidden = set(self._data.get(CONF_HIDE_GROUPS, []))
        opts = sorted(groups.items(), key=lambda kv: kv[1].lower())
        schema = vol.Schema({
            vol.Optional(CONF_SHOW_GROUPS, default=[g for g, _ in opts if g not in hidden]): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[selector.SelectOptionDict(value=g, label=n) for g, n in opts],
                    multiple=True, mode=selector.SelectSelectorMode.LIST,
                )
            ),
        })
        return self.async_show_form(step_id="fag", data_schema=schema)
