"""Event platform for MyPup."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    EVENT_EMIT_DELAY_SECONDS,
    EVENT_TYPE_PARCEL_INCOMING,
    EVENT_TYPE_PARCEL_READY,
)
from .coordinator import (
    MyPupConfigEntry,
    MyPupDataUpdateCoordinator,
    build_mypup_device_info,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MyPupConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MyPup event entities."""
    coordinator = entry.runtime_data
    async_add_entities([MyPupParcelEventEntity(coordinator, entry)])


class MyPupParcelEventEntity(CoordinatorEntity[MyPupDataUpdateCoordinator], EventEntity):
    """Event entity emitting typed parcel lifecycle transitions."""

    _attr_has_entity_name = True
    _attr_translation_key = "parcel"
    _attr_icon = "mdi:package-variant"
    _attr_event_types = [EVENT_TYPE_PARCEL_INCOMING, EVENT_TYPE_PARCEL_READY]

    def __init__(
        self, coordinator: MyPupDataUpdateCoordinator, entry: MyPupConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_parcel"
        self._attr_device_info = build_mypup_device_info(coordinator, entry)
        self._event_queue: deque[tuple[str, dict[str, Any]]] = deque()
        self._emit_task: asyncio.Task[None] | None = None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Emit pending parcel transition events, spacing simultaneous events slightly."""
        events = self.coordinator.pop_pending_parcel_events()
        if not events:
            self.async_write_ha_state()
            return

        if self._emit_task is not None and not self._emit_task.done():
            self._event_queue.extend(events)
            return

        first_type, first_payload = events[0]
        self._trigger_event(first_type, first_payload)
        self.async_write_ha_state()

        if len(events) > 1:
            self._event_queue.extend(events[1:])
            self._emit_task = self.hass.async_create_task(self._async_drain_event_queue())

    async def _async_drain_event_queue(self) -> None:
        """Emit queued parcel events with a brief delay to avoid timestamp collisions."""
        try:
            while self._event_queue:
                await asyncio.sleep(EVENT_EMIT_DELAY_SECONDS)
                event_type, payload = self._event_queue.popleft()
                self._trigger_event(event_type, payload)
                self.async_write_ha_state()
        finally:
            self._emit_task = None

    async def async_will_remove_from_hass(self) -> None:
        """Cancel any active drain task before removing the entity."""
        if self._emit_task is not None:
            self._emit_task.cancel()
            try:
                await self._emit_task
            except asyncio.CancelledError:
                pass
            self._emit_task = None
        self._event_queue.clear()
        await super().async_will_remove_from_hass()
