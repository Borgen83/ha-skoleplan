"""SkolePlan (SkoleIT): elevskema som kalender i Home Assistant."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Lesson, SkolePlanAuthError, SkolePlanClient, SkolePlanError, classify, group_labels
from .const import AARSPLAN_HOURS, CAL_AARSPLAN, CAL_SKEMA, CONF_URL, CONF_WEEKS, DEFAULT_WEEKS, DOMAIN, UPDATE_HOURS, enabled_calendars

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.CALENDAR]
KEEP_DAYS = 60


def _enc(x: datetime | date) -> str:
    return x.isoformat()


def _dec(s: str, all_day: bool) -> datetime | date:
    return date.fromisoformat(s) if all_day else datetime.fromisoformat(s)


class SkolePlanCoordinator(DataUpdateCoordinator[list[Lesson]]):
    """Henter skemaet hver anden time og årsplanen to gange i døgnet. Husker tidligere uger."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(hours=UPDATE_HOURS), config_entry=entry)
        self.entry = entry
        session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
        self.client = SkolePlanClient(session, entry.data[CONF_URL], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._cache: dict[str, dict] = {}
        self._aarsplan: dict[str, dict] = {}
        self._aarsplan_at: datetime | None = None

    async def async_load_cache(self) -> None:
        data = await self._store.async_load() or {}
        self._cache = data.get("items", {})
        self._aarsplan = data.get("aarsplan", {})
        ts = data.get("aarsplan_at")
        self._aarsplan_at = datetime.fromisoformat(ts) if ts else None

    @staticmethod
    def _dump(x: Lesson) -> dict:
        return {
            "summary": x.summary, "enhed": x.enhed, "all_day": x.all_day, "kategori": x.kategori,
            "gruppe": x.gruppe, "detail": x.detail, "start": _enc(x.start), "end": _enc(x.end),
        }

    @staticmethod
    def _load(items: dict[str, dict]) -> list[Lesson]:
        tz = dt_util.get_default_time_zone()
        out = []
        for uid, d in items.items():
            ad = d["all_day"]
            s, e = _dec(d["start"], ad), _dec(d["end"], ad)
            if not ad:
                s, e = s.replace(tzinfo=tz), e.replace(tzinfo=tz)
            kat = d.get("kategori") or classify(d["enhed"], d["summary"])
            out.append(Lesson(uid, d["summary"], d["enhed"], s, e, ad, kat,
                              d.get("gruppe") or f"{d['enhed']}:{d['summary']}", d.get("detail", "")))
        return out

    def _all(self) -> list[Lesson]:
        out = self._load(self._cache) + self._load(self._aarsplan)
        out.sort(key=lambda x: (x.start if x.all_day else x.start.date(), not x.all_day, str(x.start)))
        return out

    async def _save(self) -> None:
        await self._store.async_save({
            "items": self._cache, "aarsplan": self._aarsplan,
            "aarsplan_at": self._aarsplan_at.isoformat() if self._aarsplan_at else None,
        })

    async def _async_update_data(self) -> list[Lesson]:
        now = dt_util.now()
        today = now.date()
        weeks = int(self.entry.options.get(CONF_WEEKS, DEFAULT_WEEKS))
        cals = enabled_calendars(self.entry)
        if CAL_SKEMA in cals:
            try:
                items, first, last = await self.client.fetch(weeks, today)
            except SkolePlanAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except (SkolePlanError, aiohttp.ClientError, TimeoutError) as err:
                if self._cache or self._aarsplan:
                    _LOGGER.warning("SkolePlan kunne ikke opdateres, viser gemt skema: %s", err)
                    return self._all()
                raise UpdateFailed(str(err)) from err

            def day(v: str) -> date:
                return date.fromisoformat(v[:10])

            # Erstat de hentede uger helt (aflyste timer forsvinder), behold ældre uger et stykke tid.
            cutoff = today - timedelta(days=KEEP_DAYS)
            self._cache = {
                k: v for k, v in self._cache.items()
                if not (first <= day(v["start"]) <= last) and day(v["start"]) >= cutoff
            }
            for x in items:
                self._cache[x.uid] = self._dump(x)

        # Årsplanen ændrer sig sjældent: hent den højst hver 12. time.
        due = not self._aarsplan_at or now - self._aarsplan_at > timedelta(hours=AARSPLAN_HOURS)
        if CAL_AARSPLAN in cals and (due or not self._aarsplan):
            try:
                plan = await self.client.fetch_aarsplan(today)
                self._aarsplan = {x.uid: self._dump(x) for x in plan}
                self._aarsplan_at = now
            except SkolePlanAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except (SkolePlanError, aiohttp.ClientError, TimeoutError) as err:
                if CAL_SKEMA not in cals and not self._aarsplan:
                    raise UpdateFailed(str(err)) from err
                _LOGGER.warning("Årsplanen kunne ikke hentes, bruger den gemte: %s", err)
        await self._save()
        return self._all()

    def lesson_groups(self) -> dict[str, str]:
        """Hold/fag set i skemaet: gruppe-id -> navn."""
        return group_labels(self._load(self._cache))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = SkolePlanCoordinator(hass, entry)
    await coordinator.async_load_cache()
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return ok
