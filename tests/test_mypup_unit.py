"""Unit tests for the MyPup integration."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock


def _install_ha_stubs() -> None:
    """Install lightweight stubs when homeassistant/aiohttp are not installed."""
    if "aiohttp" not in sys.modules:
        aiohttp_mod = types.ModuleType("aiohttp")

        class ClientError(Exception):
            pass

        class ClientSession:
            pass

        aiohttp_mod.ClientError = ClientError
        aiohttp_mod.ClientSession = ClientSession
        sys.modules["aiohttp"] = aiohttp_mod

    if "homeassistant" not in sys.modules:
        ha = types.ModuleType("homeassistant")
        ha_components = types.ModuleType("homeassistant.components")
        ha_event = types.ModuleType("homeassistant.components.event")
        ha_ce = types.ModuleType("homeassistant.config_entries")
        ha_core = types.ModuleType("homeassistant.core")
        ha_exc = types.ModuleType("homeassistant.exceptions")
        ha_helpers = types.ModuleType("homeassistant.helpers")
        ha_dr = types.ModuleType("homeassistant.helpers.device_registry")
        ha_ep = types.ModuleType("homeassistant.helpers.entity_platform")
        ha_uc = types.ModuleType("homeassistant.helpers.update_coordinator")

        class _Subscriptable:
            def __class_getitem__(cls, item):
                return cls

        class ConfigEntry(_Subscriptable):
            pass

        class HomeAssistant:
            pass

        def callback(func):
            return func

        class ConfigEntryAuthFailed(Exception):
            pass

        class DeviceEntryType:
            SERVICE = "service"

        class DeviceInfo(dict):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)

        class AddEntitiesCallback:
            pass

        class DataUpdateCoordinator(_Subscriptable):
            def __init__(self, hass, logger, *, name, update_interval):
                self.hass = hass
                self.logger = logger
                self.name = name
                self.update_interval = update_interval
                self.data = {}

        class CoordinatorEntity(_Subscriptable):
            def __init__(self, coordinator):
                self.coordinator = coordinator

            async def async_will_remove_from_hass(self) -> None:
                pass

        class EventEntity:
            _attr_event_types: list[str] = []

            def _trigger_event(self, event_type: str, event_attributes: dict | None = None) -> None:
                if event_type not in self._attr_event_types:
                    raise ValueError(f"Invalid event type {event_type!r}")
                timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                if not hasattr(self, "recorded_events"):
                    self.recorded_events = []
                self.recorded_events.append((timestamp, event_type, event_attributes))

            def async_write_ha_state(self) -> None:
                self.write_state_calls = getattr(self, "write_state_calls", 0) + 1

            async def async_will_remove_from_hass(self) -> None:
                pass

        class UpdateFailed(Exception):
            pass

        ha_event.EventEntity = EventEntity
        ha_ce.ConfigEntry = ConfigEntry
        ha_core.HomeAssistant = HomeAssistant
        ha_core.callback = callback
        ha_exc.ConfigEntryAuthFailed = ConfigEntryAuthFailed
        ha_dr.DeviceEntryType = DeviceEntryType
        ha_dr.DeviceInfo = DeviceInfo
        ha_ep.AddEntitiesCallback = AddEntitiesCallback
        ha_uc.DataUpdateCoordinator = DataUpdateCoordinator
        ha_uc.CoordinatorEntity = CoordinatorEntity
        ha_uc.UpdateFailed = UpdateFailed

        sys.modules["homeassistant"] = ha
        sys.modules["homeassistant.components"] = ha_components
        sys.modules["homeassistant.components.event"] = ha_event
        sys.modules["homeassistant.config_entries"] = ha_ce
        sys.modules["homeassistant.core"] = ha_core
        sys.modules["homeassistant.exceptions"] = ha_exc
        sys.modules["homeassistant.helpers"] = ha_helpers
        sys.modules["homeassistant.helpers.device_registry"] = ha_dr
        sys.modules["homeassistant.helpers.entity_platform"] = ha_ep
        sys.modules["homeassistant.helpers.update_coordinator"] = ha_uc


def _load_mypup_module(name: str):
    pkg_dir = Path(__file__).resolve().parents[1] / "custom_components" / "mypup"
    if "mypup_pkg" not in sys.modules:
        pkg = types.ModuleType("mypup_pkg")
        pkg.__path__ = [str(pkg_dir)]
        sys.modules["mypup_pkg"] = pkg
    full_name = f"mypup_pkg.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, pkg_dir / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


_install_ha_stubs()
const_mod = _load_mypup_module("const")
api_mod = _load_mypup_module("api")
coord_mod = _load_mypup_module("coordinator")
event_mod = _load_mypup_module("event")


def _make_jwt(claims: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


class TestMyPupApiHelpers(unittest.TestCase):
    """Test pure helper functions in api.py."""

    def test_parse_cookie_input_strips_prefix_and_newlines(self) -> None:
        raw = "Cookie: idsrv=abc;\nXSRF-TOKEN=xyz\r\n"
        parsed = api_mod.parse_cookie_input(raw)
        self.assertEqual(parsed, {"idsrv": "abc", "XSRF-TOKEN": "xyz"})

    def test_parse_cookie_input_json(self) -> None:
        parsed = api_mod.parse_cookie_input('{"idsrv": "abc"}')
        self.assertEqual(parsed, {"idsrv": "abc"})

    def test_extract_access_token_from_fragment_url(self) -> None:
        url = "https://mypup.app/Login/callback#id_token=id1&access_token=tok123&expires_in=3600"
        self.assertEqual(api_mod.extract_access_token_from_input(url), "tok123")

    def test_decode_jwt_claims(self) -> None:
        jwt = _make_jwt({"sub": "user-123", "exp": 9999999999})
        claims = api_mod.decode_jwt_claims(jwt)
        self.assertEqual(claims["sub"], "user-123")
        self.assertEqual(claims["exp"], 9999999999)


class TestMyPupCoordinator(unittest.TestCase):
    """Test coordinator shipment bucketing, concurrent code fetch, and events."""

    def _make_coordinator(self, items_sequence: list[list[dict]]):
        hass = MagicMock()
        hass.bus = MagicMock()
        hass.config_entries = MagicMock()

        entry = MagicMock()
        entry.entry_id = "entry-1"
        entry.title = "MyPup"
        entry.data = {
            const_mod.CONF_ACCESS_TOKEN: _make_jwt({"sub": "u1", "exp": 9999999999}),
            const_mod.CONF_EXPIRES_AT: 9999999999.0,
            const_mod.CONF_AUTH_COOKIES: {"idsrv": "cookie"},
        }
        entry.options = {
            const_mod.CONF_SCAN_INTERVAL: 5,
            const_mod.CONF_SHIPMENTS_LIMIT: 25,
            const_mod.CONF_FETCH_ACCESS_CODES: True,
        }

        client = MagicMock()
        client.session_data = api_mod.MyPupSessionData(
            access_token=entry.data[const_mod.CONF_ACCESS_TOKEN],
            expires_at=entry.data[const_mod.CONF_EXPIRES_AT],
            auth_cookies=dict(entry.data[const_mod.CONF_AUTH_COOKIES]),
        )
        side_effects = [{"items": items} for items in items_sequence]
        client.query_shipments = AsyncMock(side_effect=side_effects)
        client.query_main_pickup_point = AsyncMock(
            return_value={"pickUpPoint": {"name": "My Pick Up Point"}}
        )
        client.query_shipment_access_config = AsyncMock(
            return_value={
                "accessConfig": {
                    "codes": [
                        {"type": "Pin", "code": "1234"},
                        {"type": "Qr", "code": "QRDATA"},
                    ]
                }
            }
        )

        coord = coord_mod.MyPupDataUpdateCoordinator(hass, client, entry)
        return coord, hass, client

    def test_splits_incoming_ready_previous_and_collects_events_after_startup(self) -> None:
        poll1 = [
            {"shipmentUid": "s1", "stateCode": "Arrived", "referenceNo": "R1"},
            {"shipmentUid": "s4", "stateCode": "ReadyForDropoff", "referenceNo": "R4"},
            {"shipmentUid": "s2", "stateCode": "Received", "referenceNo": "R2"},
        ]
        poll2 = [
            {"shipmentUid": "s1", "stateCode": "ReadyForPickup", "referenceNo": "R1", "transferDetails": "15"},
            {"shipmentUid": "s3", "stateCode": "Registered", "referenceNo": "R3"},
            {"shipmentUid": "s4", "stateCode": "ReadyForDropoff", "referenceNo": "R4"},
            {"shipmentUid": "s2", "stateCode": "Received", "referenceNo": "R2"},
        ]
        coord, hass, client = self._make_coordinator([poll1, poll2])

        data1 = asyncio.run(coord._async_update_data())
        self.assertEqual(len(data1["incoming_shipments"]), 2)
        self.assertEqual(len(data1["ready_shipments"]), 0)
        self.assertEqual(len(data1["previous_shipments"]), 1)
        # Startup poll must not emit events
        self.assertEqual(coord.pop_pending_parcel_events(), [])
        hass.bus.async_fire.assert_not_called()

        data2 = asyncio.run(coord._async_update_data())
        self.assertEqual(len(data2["incoming_shipments"]), 2)
        self.assertEqual(len(data2["ready_shipments"]), 1)
        self.assertEqual(len(data2["previous_shipments"]), 1)
        self.assertEqual(data2["access_codes"]["s1"], {"pin": "1234", "qr_code": "QRDATA"})
        client.query_shipment_access_config.assert_awaited_once_with("s1")

        hass.bus.async_fire.assert_not_called()
        pending = coord.pop_pending_parcel_events()
        self.assertEqual(len(pending), 2)
        by_type = dict(pending)
        self.assertIn(const_mod.EVENT_TYPE_PARCEL_READY, by_type)
        self.assertEqual(by_type[const_mod.EVENT_TYPE_PARCEL_READY]["locker"], "15")
        self.assertEqual(by_type[const_mod.EVENT_TYPE_PARCEL_READY]["pin"], "1234")
        self.assertEqual(by_type[const_mod.EVENT_TYPE_PARCEL_READY]["qr_code"], "QRDATA")
        self.assertIn(const_mod.EVENT_TYPE_PARCEL_INCOMING, by_type)
        self.assertEqual(by_type[const_mod.EVENT_TYPE_PARCEL_INCOMING]["shipment_uid"], "s3")
        self.assertEqual(coord.pop_pending_parcel_events(), [])


class TestMyPupParcelEventEntity(unittest.TestCase):
    """Test EventEntity emission, spacing, and cleanup behavior."""

    def _make_entity(self):
        entry = MagicMock()
        entry.entry_id = "entry-1"
        entry.title = "MyPup"

        coordinator = MagicMock()
        coordinator.data = {"pickup_point": {"pickUpPoint": {"name": "My Pick Up Point"}}}
        coordinator.pop_pending_parcel_events = MagicMock(return_value=[])

        entity = event_mod.MyPupParcelEventEntity(coordinator, entry)
        hass = MagicMock()
        hass.async_create_task = lambda coro: asyncio.create_task(coro)
        entity.hass = hass
        return entity, coordinator, hass

    def test_no_pending_events_writes_state_only(self) -> None:
        entity, coordinator, _ = self._make_entity()
        coordinator.pop_pending_parcel_events.return_value = []

        entity._handle_coordinator_update()

        self.assertEqual(getattr(entity, "recorded_events", []), [])
        self.assertEqual(getattr(entity, "write_state_calls", 0), 1)
        self.assertIsNone(entity._emit_task)

    def test_single_event_emits_immediately_without_task(self) -> None:
        entity, coordinator, _ = self._make_entity()
        payload = {"shipment_uid": "s1", "locker": "15", "pin": "1234"}
        coordinator.pop_pending_parcel_events.return_value = [
            (const_mod.EVENT_TYPE_PARCEL_READY, payload)
        ]

        entity._handle_coordinator_update()

        self.assertEqual(len(entity.recorded_events), 1)
        _, event_type, attrs = entity.recorded_events[0]
        self.assertEqual(event_type, const_mod.EVENT_TYPE_PARCEL_READY)
        self.assertEqual(attrs, payload)
        self.assertEqual(entity.write_state_calls, 1)
        self.assertIsNone(entity._emit_task)

    def test_multiple_events_emit_in_order_with_distinct_timestamps(self) -> None:
        async def _run() -> None:
            entity, coordinator, _ = self._make_entity()
            events = [
                (const_mod.EVENT_TYPE_PARCEL_READY, {"shipment_uid": "s1", "locker": "1"}),
                (const_mod.EVENT_TYPE_PARCEL_READY, {"shipment_uid": "s2", "locker": "2"}),
                (const_mod.EVENT_TYPE_PARCEL_INCOMING, {"shipment_uid": "s3"}),
            ]
            coordinator.pop_pending_parcel_events.return_value = events

            entity._handle_coordinator_update()
            self.assertEqual(len(entity.recorded_events), 1)
            self.assertIsNotNone(entity._emit_task)
            await entity._emit_task

            self.assertEqual(len(entity.recorded_events), 3)
            self.assertEqual(entity.write_state_calls, 3)
            self.assertIsNone(entity._emit_task)
            timestamps = [ts for ts, _, _ in entity.recorded_events]
            self.assertEqual(len(set(timestamps)), 3)
            emitted = [(et, attrs) for _, et, attrs in entity.recorded_events]
            self.assertEqual(emitted, events)

        asyncio.run(_run())

    def test_will_remove_cancels_active_drain_task(self) -> None:
        async def _run() -> None:
            entity, coordinator, _ = self._make_entity()
            coordinator.pop_pending_parcel_events.return_value = [
                (const_mod.EVENT_TYPE_PARCEL_READY, {"shipment_uid": "s1"}),
                (const_mod.EVENT_TYPE_PARCEL_INCOMING, {"shipment_uid": "s2"}),
            ]

            entity._handle_coordinator_update()
            task = entity._emit_task
            self.assertIsNotNone(task)
            await entity.async_will_remove_from_hass()

            self.assertTrue(task.cancelled())
            self.assertIsNone(entity._emit_task)
            self.assertEqual(len(entity._event_queue), 0)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
