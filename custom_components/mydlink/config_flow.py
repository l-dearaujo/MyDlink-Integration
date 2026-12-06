"""Config flow for mydlink cloud plugs."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResult

from . import _get_plugs
from .api import MyDlinkApi, MyDlinkAuthError, MyDlinkConnectionError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class MyDlinkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup of a mydlink account."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> FlowResult:
        """Validate mydlink credentials and create an entry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(username.casefold())
            self._abort_if_unique_id_configured()

            api = MyDlinkApi(self.hass, username, user_input[CONF_PASSWORD])
            try:
                await api.async_login()
                if not _get_plugs(api.devices):
                    errors["base"] = "no_devices_found"
                else:
                    return self.async_create_entry(
                        title="D-Link mydlink",
                        data={
                            CONF_USERNAME: username,
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                        },
                    )
            except MyDlinkAuthError:
                errors["base"] = "invalid_auth"
            except MyDlinkConnectionError:
                errors["base"] = "cannot_connect"
            except Exception as err:  # noqa: BLE001
                _LOGGER.error(
                    "Unexpected mydlink validation error (%s)", type(err).__name__
                )
                errors["base"] = "unknown"
            finally:
                await api.async_close()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )
