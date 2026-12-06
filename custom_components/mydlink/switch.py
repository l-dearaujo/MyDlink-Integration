"""Switch platform for mydlink smart plugs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import _get_plugs
from .api import MyDlinkApi, MyDlinkError
from .const import AVAILABILITY_TIMEOUT, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up plug switches for the configured mydlink account."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    api: MyDlinkApi = entry_data["api"]
    plugs = _get_plugs(entry_data["plugs"])
    async_add_entities(
        [MyDlinkPlug(api, device) for device in plugs],
        update_before_add=False,
    )


class MyDlinkPlug(SwitchEntity):
    """A D-Link smart plug controlled through the mydlink cloud."""

    _attr_has_entity_name = True
    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(self, api: MyDlinkApi, device: dict[str, Any]) -> None:
        self._api = api
        self._device = device
        self._mac: str = device["mac"]
        self._state: bool | None = None
        self._last_seen: datetime | None = None
        self._attr_unique_id = f"{DOMAIN}_{self._mac.casefold()}"
        self._attr_name = "Plug"
        self._attr_translation_key = "plug"

    @property
    def is_on(self) -> bool | None:
        """Return the last known relay state."""
        return self._state

    @property
    def available(self) -> bool:
        """Return whether a recent cloud state was received."""
        return (
            self._state is not None
            and self._last_seen is not None
            and datetime.now(timezone.utc) - self._last_seen < AVAILABILITY_TIMEOUT
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Describe the physical plug represented by this entity."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._mac.casefold())},
            name=self._device.get("device_name") or "D-Link smart plug",
            manufacturer="D-Link",
            model=self._device.get("device_model") or "DSP smart plug",
            connections={("mac", self._mac.casefold())},
        )

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Expose non-secret device metadata."""
        attributes = {}
        if model := self._device.get("device_model"):
            attributes["model"] = str(model)
        if mydlink_id := self._device.get("mydlink_id"):
            attributes["mydlink_id"] = str(mydlink_id)
        return attributes

    async def async_added_to_hass(self) -> None:
        """Register for cloud state updates and request initial state."""
        await super().async_added_to_hass()
        self._api.register_callback(self._mac, self._handle_state_update)
        try:
            await self._api.async_request_state(self._mac)
        except MyDlinkError:
            self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        """Remove this entity's callback when unloading."""
        await super().async_will_remove_from_hass()
        self._api.unregister_callback(self._mac)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the plug on."""
        await self._async_set_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the plug off."""
        await self._async_set_state(False)

    async def _async_set_state(self, is_on: bool) -> None:
        try:
            await self._api.async_set_state(self._mac, is_on)
        except MyDlinkError as err:
            raise HomeAssistantError(
                "Could not send command to the mydlink plug"
            ) from err
        self._state = is_on
        self._last_seen = datetime.now(timezone.utc)
        self.async_write_ha_state()

    @callback
    def _handle_state_update(self, state: bool) -> None:
        """Store a relay update received from mydlink."""
        self._state = state
        self._last_seen = datetime.now(timezone.utc)
        self.async_write_ha_state()
