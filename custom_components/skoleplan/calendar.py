"""Kalender-entity for SkolePlan."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import SkolePlanCoordinator
from .api import Lesson, _norm
from .const import CATEGORY_LABELS, CONF_CATEGORIES, CONF_HIDE_GROUPS, DEFAULT_CATEGORIES, DEFAULT_NAME, DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SkolePlanCalendar(hass.data[DOMAIN][entry.entry_id], entry)])


def _aware(x: datetime | date, end: bool = False) -> datetime:
    if isinstance(x, datetime):
        return x
    return dt_util.start_of_local_day(x)


class SkolePlanCalendar(CoordinatorEntity[SkolePlanCoordinator], CalendarEntity):
    """Elevens skema som kalender."""

    _attr_icon = "mdi:school"

    def __init__(self, coordinator: SkolePlanCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_name = entry.data.get(CONF_NAME, DEFAULT_NAME)
        self._attr_unique_id = f"{entry.entry_id}_calendar"

    def _events(self) -> list[CalendarEvent]:
        o = self._entry.options
        cats = set(o.get(CONF_CATEGORIES, DEFAULT_CATEGORIES))
        hide = set(o.get(CONF_HIDE_GROUPS, []))
        data = self.coordinator.data or []
        # Heldagsposter i skemaet står også i årsplanen. Vises årsplanen, springes skemaets kopi over.
        plan_days: set[tuple[date, str]] = set()
        for x in data:
            if x.enhed == "Årsplan" and x.kategori in cats and x.all_day:
                d = x.start
                while d < x.end:
                    plan_days.add((d, _norm(x.summary)))
                    d += timedelta(days=1)
        out = []
        for x in data:
            if x.kategori not in cats:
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
