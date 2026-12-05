"""Kalendere for SkolePlan: ugeskemaet og skoleårets årsplan hver for sig."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import SkolePlanCoordinator
from .api import Lesson, _norm
from .const import (
    AARSPLAN_CATEGORIES, CAL_AARSPLAN, CAL_SKEMA, CATEGORY_LABELS, CONF_CATEGORIES, CONF_HIDE_GROUPS,
    DEFAULT_CATEGORIES, DEFAULT_NAME, DOMAIN, enabled_calendars,
)

# Skemaet beholder det oprindelige unique_id, så entity_id ikke ændrer sig ved opdatering.
UNIQUE = {CAL_SKEMA: "calendar", CAL_AARSPLAN: "aarsplan"}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    wanted = enabled_calendars(entry)
    # Fjern kalendere, der er fravalgt, så de ikke hænger som "utilgængelige".
    reg = er.async_get(hass)
    for kind, suffix in UNIQUE.items():
        if kind not in wanted:
            eid = reg.async_get_entity_id("calendar", DOMAIN, f"{entry.entry_id}_{suffix}")
            if eid:
                reg.async_remove(eid)
    async_add_entities([SkolePlanCalendar(coordinator, entry, kind) for kind in UNIQUE if kind in wanted])


def _aware(x: datetime | date) -> datetime:
    if isinstance(x, datetime):
        return x
    return dt_util.start_of_local_day(x)


class SkolePlanCalendar(CoordinatorEntity[SkolePlanCoordinator], CalendarEntity):
    """Skema eller årsplan som kalender."""

    def __init__(self, coordinator: SkolePlanCoordinator, entry: ConfigEntry, kind: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._kind = kind
        base = entry.data.get(CONF_NAME, DEFAULT_NAME)
        self._attr_name = base if kind == CAL_SKEMA else f"{base} årsplan"
        self._attr_icon = "mdi:school" if kind == CAL_SKEMA else "mdi:calendar-star"
        self._attr_unique_id = f"{entry.entry_id}_{UNIQUE[kind]}"

    def _cats(self) -> set[str]:
        return set(self._entry.options.get(CONF_CATEGORIES, DEFAULT_CATEGORIES))

    def _events(self) -> list[CalendarEvent]:
        cats = self._cats()
        data = self.coordinator.data or []
        if self._kind == CAL_AARSPLAN:
            return [self._ev(x) for x in data if x.enhed == "Årsplan" and x.kategori in cats]

        hide = set(self._entry.options.get(CONF_HIDE_GROUPS, []))
        # Heldagsposter i skemaet står også i årsplanen. Er årsplan-kalenderen slået til, vises de kun dér.
        plan_days: set[tuple[date, str]] = set()
        if CAL_AARSPLAN in enabled_calendars(self._entry):
            for x in data:
                if x.enhed == "Årsplan" and x.all_day and x.kategori in cats & set(AARSPLAN_CATEGORIES):
                    d = x.start
                    while d < x.end:
                        plan_days.add((d, _norm(x.summary)))
                        d += timedelta(days=1)
        out = []
        for x in data:
            if x.enhed == "Årsplan" or x.kategori not in cats:
                continue
            if x.kategori == "lektion" and x.gruppe in hide:
                continue
            if x.enhed == "Datooplysninger" and (x.start, _norm(x.summary)) in plan_days:
                continue
            out.append(self._ev(x))
        return out

    @staticmethod
    def _ev(x: Lesson) -> CalendarEvent:
        label = CATEGORY_LABELS.get(x.kategori, x.enhed).split(" (")[0]
        desc = f"{label}\n{x.detail}" if x.detail else label
        return CalendarEvent(start=x.start, end=x.end, summary=x.summary, uid=x.uid, description=desc)

    @property
    def extra_state_attributes(self) -> dict:
        ev = self.event
        if not ev:
            return {}
        x = next((i for i in (self.coordinator.data or []) if i.uid == ev.uid), None)
        return {"kategori": x.kategori} if x else {}

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        upcoming = [e for e in self._events() if _aware(e.end) > now]
        upcoming.sort(key=lambda e: _aware(e.start))
        return upcoming[0] if upcoming else None

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime, end_date: datetime) -> list[CalendarEvent]:
        return [e for e in self._events() if _aware(e.start) < end_date and _aware(e.end) > start_date]
