"""Support for D-Link mydlink cloud plugs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.event import async_track_time_interval

from .api import MyDlinkApi, MyDlinkAuthError, MyDlinkConnectionError
from .const import DOMAIN, PLATFORMS, SCAN_INTERVAL

def _get_plugs(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return supported DSP plug devices from an account device list."""
    return [
        device
        for device in devices
        if str(device.get("device_model", "")).upper().startswith("DSP-")
        and device.get("mac")
    ]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up mydlink from a config entry."""
    api = MyDlinkApi(
        hass,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        await api.async_login()
    except MyDlinkAuthError as err:
        await api.async_close()
        raise ConfigEntryAuthFailed("Invalid mydlink credentials") from err
    except MyDlinkConnectionError as err:
        await api.async_close()
        raise ConfigEntryNotReady("Unable to reach the mydlink service") from err

    plugs = _get_plugs(api.devices)
    if not plugs:
        await api.async_close()
        raise ConfigEntryNotReady(
            "No DSP smart plugs were found in this mydlink account"
        )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "api": api,
        "plugs": plugs,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def request_states(_now: datetime) -> None:
        """Refresh all plug states through the cloud WebSocket."""
        await api.async_request_all_states(plugs)

    cancel_refresh = async_track_time_interval(hass, request_states, SCAN_INTERVAL)
    hass.data[DOMAIN][entry.entry_id]["cancel_refresh"] = cancel_refresh
    await api.async_request_all_states(plugs)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a mydlink config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False

    entry_data = hass.data[DOMAIN].pop(entry.entry_id)
    entry_data["cancel_refresh"]()
    await entry_data["api"].async_close()
    if not hass.data[DOMAIN]:
        hass.data.pop(DOMAIN)
    return True
