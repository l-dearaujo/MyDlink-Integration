"""Client for the unofficial mydlink cloud API used by the mobile app."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
import httpx
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    ANDROID_ID,
    CLIENT_ID,
    DEVICE_API_BASE_URL,
    FALLBACK_TOKEN_SUFFIX,
    OAUTH_BASE_URL,
    OAUTH_SECRET,
    SWITCH_TYPE,
    WEBSOCKET_CLIENT_NAME,
    OAUTH_CLIENT_NAME,
    WEBSOCKET_URL,
)

_LOGGER = logging.getLogger(__name__)

_ACCESS_TOKEN_LIFETIME = timedelta(days=2)
_DEVICE_TOKEN_LIFETIME = timedelta(days=2)
_FALLBACK_TOKEN_LIFETIME = timedelta(minutes=15)


class MyDlinkError(Exception):
    """Base exception for mydlink API errors."""


class MyDlinkAuthError(MyDlinkError):
    """The mydlink account rejected authentication."""


class MyDlinkConnectionError(MyDlinkError):
    """The mydlink service could not be reached or returned invalid data."""


class MyDlinkApi:
    """Minimal asynchronous client for mydlink cloud plugs."""

    def __init__(self, hass: HomeAssistant, username: str, password: str) -> None:
        self._hass = hass
        self._username = username
        self._password = password
        self._http = httpx.AsyncClient(http2=True, timeout=20)
        self._web_session = async_get_clientsession(hass)
        self._access_token: str | None = None
        self._access_token_expires: datetime | None = None
        self._devices: list[dict[str, Any]] = []
        self._callbacks: dict[str, Callable[[bool], None]] = {}
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ws_task: asyncio.Task[None] | None = None
        self._ws_client_id: str | None = None
        self._ws_ready = asyncio.Event()
        self._ws_lock = asyncio.Lock()

    @property
    def devices(self) -> list[dict[str, Any]]:
        """Return the discovered account devices."""
        return self._devices

    @staticmethod
    def _md5(value: str) -> str:
        """Return the MD5 digest required by the legacy mobile API."""
        return hashlib.md5(value.encode(), usedforsecurity=False).hexdigest()

    def _login_url(self) -> str:
        """Build the signed mobile-app OAuth authorization URL."""
        query = urlencode(
            {
                "client_id": CLIENT_ID,
                "redirect_uri": "https://mydlink.com",
                "user_name": self._username,
                "password": self._md5(self._password),
                "response_type": "token",
                "timestamp": str(int(time.time())),
                "uc_id": ANDROID_ID,
                "uc_name": OAUTH_CLIENT_NAME,
            }
        )
        path = f"/oauth/authorize2?{query}"
        signature = self._md5(path + OAUTH_SECRET)
        return f"{OAUTH_BASE_URL}{path}&sig={signature}"

    async def async_login(self) -> None:
        """Authenticate and retrieve account devices and device tokens."""
        headers = {
            "x-md-os-type": "android",
            "x-md-os-ver": "7.0",
            "x-md-app-ver": "02.12.02.496",
            "x-md-lang": "en",
            "Accept-Encoding": "gzip",
            "User-Agent": "okhttp/4.8.0",
        }
        try:
            response = await self._http.get(
                self._login_url(), headers=headers, follow_redirects=False
            )
        except httpx.HTTPError:
            # The request URL contains an obfuscated password and must not enter logs.
            raise MyDlinkConnectionError("Could not connect to mydlink") from None

        location = response.headers.get("location")
        if not location:
            if response.status_code in (401, 403) or response.status_code < 500:
                raise MyDlinkAuthError("mydlink did not accept the credentials")
            raise MyDlinkConnectionError("mydlink returned an unexpected response")

        parsed = urlparse(location)
        token_params = parse_qs(parsed.fragment or parsed.query)
        access_token = token_params.get("access_token", [None])[0]
        if not access_token:
            if token_params.get("error"):
                raise MyDlinkAuthError("mydlink did not accept the credentials")
            raise MyDlinkAuthError("mydlink authorization did not return a token")

        self._access_token = access_token
        self._access_token_expires = datetime.now(timezone.utc) + _ACCESS_TOKEN_LIFETIME
        self._devices = await self._async_fetch_devices()

    async def _async_fetch_devices(self) -> list[dict[str, Any]]:
        """Fetch account device details and associated control tokens."""
        if not self._access_token:
            raise MyDlinkAuthError("Missing mydlink access token")

        headers = self._api_headers()
        params = {"access_token": self._access_token}
        try:
            response = await self._http.get(
                f"{DEVICE_API_BASE_URL}/me/device/list", headers=headers, params=params
            )
        except httpx.HTTPError:
            raise MyDlinkConnectionError("Could not retrieve mydlink devices") from None
        if response.status_code == 401:
            raise MyDlinkAuthError("mydlink access token was rejected")
        if response.status_code != 200:
            raise MyDlinkConnectionError(
                f"mydlink device list returned HTTP {response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError as err:
            raise MyDlinkConnectionError(
                "Invalid mydlink device-list response"
            ) from err

        devices = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(devices, list):
            raise MyDlinkConnectionError("Invalid mydlink device-list response")

        ids = [
            device.get("mydlink_id")
            for device in devices
            if isinstance(device, dict) and device.get("mydlink_id")
        ]
        token_data = await self._async_fetch_device_tokens(ids) if ids else {}
        normalized: list[dict[str, Any]] = []
        for device in devices:
            if not isinstance(device, dict):
                continue
            mac = device.get("mac")
            if not mac:
                continue
            item = dict(device)
            item["device_token"] = token_data.get(item.get("mydlink_id"), {}).get(
                "device_token"
            ) or f"{mac}{FALLBACK_TOKEN_SUFFIX}"
            expires = token_data.get(item.get("mydlink_id"), {}).get("expires")
            token_lifetime = (
                _DEVICE_TOKEN_LIFETIME
                if token_data.get(item.get("mydlink_id"))
                else _FALLBACK_TOKEN_LIFETIME
            )
            item["device_token_expires"] = expires or (
                datetime.now(timezone.utc) + token_lifetime
            )
            normalized.append(item)
        return normalized

    async def _async_fetch_device_tokens(
        self, device_ids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Retrieve per-device control tokens."""
        if not device_ids or not self._access_token:
            return {}
        try:
            response = await self._http.post(
                f"{DEVICE_API_BASE_URL}/me/device/info",
                headers=self._api_headers(json_body=True),
                params={"access_token": self._access_token},
                json={"data": [{"mydlink_id": device_id} for device_id in device_ids]},
            )
        except httpx.HTTPError:
            _LOGGER.debug("Could not fetch mydlink device tokens")
            return {}
        if response.status_code != 200:
            _LOGGER.debug(
                "mydlink device-token endpoint returned HTTP %s",
                response.status_code,
            )
            return {}
        try:
            payload = response.json()
        except ValueError:
            return {}

        records = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(records, list):
            return {}

        result: dict[str, dict[str, Any]] = {}
        for device in records:
            if not isinstance(device, dict):
                continue
            device_id = device.get("mydlink_id")
            token = device.get("device_token")
            if device_id and token:
                result[device_id] = {
                    "device_token": token,
                    "expires": datetime.now(timezone.utc) + _DEVICE_TOKEN_LIFETIME,
                }
        return result

    @staticmethod
    def _api_headers(*, json_body: bool = False) -> dict[str, str]:
        headers = {
            "x-md-os-type": "android",
            "x-md-os-ver": "7.0",
            "x-md-app-ver": "02.12.02.496",
            "x-md-lang": "en",
            "Accept-Encoding": "gzip",
            "User-Agent": "okhttp/4.8.0",
        }
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    async def _async_ensure_access_token(self) -> None:
        """Refresh the account session when its estimated lifetime expires."""
        if (
            not self._access_token
            or not self._access_token_expires
            or datetime.now(timezone.utc) >= self._access_token_expires
        ):
            if self._access_token:
                await self._async_close_websocket()
            await self.async_login()

    async def _async_refresh_device_token(self, device: dict[str, Any]) -> None:
        """Refresh a missing or expired device token."""
        await self._async_ensure_access_token()
        device_id = device.get("mydlink_id")
        if not device_id:
            return
        tokens = await self._async_fetch_device_tokens([device_id])
        token_info = tokens.get(device_id)
        if token_info:
            device["device_token"] = token_info["device_token"]
            device["device_token_expires"] = token_info["expires"]

    def register_callback(self, mac: str, callback: Callable[[bool], None]) -> None:
        """Register a state callback for a plug."""
        self._callbacks[mac] = callback

    def unregister_callback(self, mac: str) -> None:
        """Remove a plug state callback."""
        self._callbacks.pop(mac, None)

    async def async_request_all_states(self, devices: list[dict[str, Any]]) -> None:
        """Request current state for all configured plugs."""
        for device in devices:
            mac = device.get("mac")
            if mac:
                try:
                    await self.async_request_state(mac)
                except MyDlinkError as err:
                    _LOGGER.debug("State refresh failed for a mydlink plug: %s", err)

    async def async_request_state(self, mac: str) -> None:
        """Request a plug's current relay state over the cloud WebSocket."""
        await self._async_ensure_access_token()
        device = self._device_by_mac(mac)
        await self._async_ensure_device_token(device)
        await self._async_ensure_websocket()
        await self._send_ws(
            {
                "device_id": mac,
                "client_id": self._ws_client_id,
                "command": "get_setting",
                "setting": [
                    {"name": "device", "type": SWITCH_TYPE, "uid": 0, "idx": 0}
                ],
                "sequence_id": int(time.time() * 1000) % 10000,
                "timestamp": int(time.time()),
                "device_token": device["device_token"],
            }
        )

    async def async_set_state(self, mac: str, is_on: bool) -> None:
        """Set a plug's relay state over the cloud WebSocket."""
        await self._async_ensure_access_token()
        device = self._device_by_mac(mac)
        await self._async_ensure_device_token(device)
        await self._async_ensure_websocket()
        await self._send_ws(
            {
                "device_id": mac,
                "client_id": self._ws_client_id,
                "command": "set_setting",
                "setting": [
                    {
                        "metadata": {"value": 1 if is_on else 0},
                        "type": SWITCH_TYPE,
                        "uid": 0,
                        "idx": 0,
                    }
                ],
                "sequence_id": int(time.time() * 1000) % 10000,
                "timestamp": int(time.time()),
                "device_token": device["device_token"],
            }
        )

    async def _async_ensure_device_token(self, device: dict[str, Any]) -> None:
        expires = device.get("device_token_expires")
        if (
            not device.get("device_token")
            or not isinstance(expires, datetime)
            or datetime.now(timezone.utc) >= expires
        ):
            await self._async_refresh_device_token(device)

    def _device_by_mac(self, mac: str) -> dict[str, Any]:
        for device in self._devices:
            if device.get("mac") == mac:
                return device
        raise MyDlinkConnectionError(
            "mydlink plug is no longer in the account device list"
        )

    async def _async_ensure_websocket(self) -> None:
        """Connect and authenticate a WebSocket session if necessary."""
        async with self._ws_lock:
            if (
                self._ws is not None
                and not self._ws.closed
                and self._ws_client_id is not None
            ):
                return

            await self._async_close_websocket()
            try:
                self._ws = await self._web_session.ws_connect(
                    WEBSOCKET_URL, heartbeat=30, timeout=15
                )
            except (aiohttp.ClientError, asyncio.TimeoutError):
                raise MyDlinkConnectionError(
                    "Could not connect to mydlink control service"
                ) from None

            self._ws_client_id = None
            self._ws_ready.clear()
            self._ws_task = self._hass.async_create_task(self._async_listen())
            sign_in = {
                "scope": [
                    "user", "device:status", "device:control", "viewing",
                    "photo", "policy", "client", "event",
                ],
                "client_name": WEBSOCKET_CLIENT_NAME,
                "command": "sign_in",
                "role": "client_agent",
                "owner_token": self._access_token,
                "sequence_id": int(time.time() * 1000) % 10000,
                "timestamp": int(time.time()),
                "owner_id": self._username,
            }
            await self._send_ws(sign_in)
            try:
                await asyncio.wait_for(self._ws_ready.wait(), timeout=10)
            except asyncio.TimeoutError as err:
                await self._async_close_websocket()
                raise MyDlinkConnectionError("mydlink control login timed out") from err

    async def _send_ws(self, payload: dict[str, Any]) -> None:
        if self._ws is None or self._ws.closed:
            raise MyDlinkConnectionError("mydlink control connection is closed")
        try:
            await self._ws.send_json(payload)
        except (aiohttp.ClientError, RuntimeError) as err:
            raise MyDlinkConnectionError("Could not send command to mydlink") from err

    async def _async_listen(self) -> None:
        """Process mydlink state updates and command responses."""
        assert self._ws is not None
        try:
            async for message in self._ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    if message.type in (
                        aiohttp.WSMsgType.CLOSED,
                        aiohttp.WSMsgType.ERROR,
                    ):
                        break
                    continue
                try:
                    payload = json.loads(message.data)
                except (json.JSONDecodeError, TypeError):
                    _LOGGER.debug("Ignored malformed mydlink WebSocket message")
                    continue
                await self._handle_ws_message(payload)
        except asyncio.CancelledError:
            raise
        except (aiohttp.ClientError, RuntimeError):
            _LOGGER.debug("mydlink WebSocket disconnected")
        finally:
            self._ws_client_id = None
            self._ws_ready.clear()

    async def _handle_ws_message(self, payload: dict[str, Any]) -> None:
        """Handle sign-in, state, and token error messages."""
        if payload.get("command") == "sign_in":
            if payload.get("code") == 0 and payload.get("client_id"):
                self._ws_client_id = str(payload["client_id"])
                self._ws_ready.set()
            elif payload.get("code") == 82:
                _LOGGER.warning(
                    "mydlink rejected the cloud session; re-authentication may be "
                    "required"
                )
            return

        command = payload.get("command")
        if command in {"get_setting", "set_setting"} and payload.get("code", 0) != 0:
            _LOGGER.debug(
                "mydlink rejected a plug request (code %s)", payload.get("code")
            )
            mac = payload.get("device_id")
            device = next(
                (item for item in self._devices if item.get("mac") == mac), None
            )
            if device is not None:
                device["device_token_expires"] = datetime.now(
                    timezone.utc
                ) - timedelta(seconds=1)
                self._hass.async_create_task(self._async_refresh_device_token(device))
            return

        setting = payload.get("setting")
        value: Any = None
        if isinstance(setting, list):
            switch_setting = next(
                (item for item in setting if item.get("type") == SWITCH_TYPE), None
            )
            if switch_setting:
                value = switch_setting.get("metadata", {}).get("value")
        event = payload.get("event")
        if value is None and isinstance(event, dict):
            metadata = event.get("metadata", {})
            if metadata.get("type") == SWITCH_TYPE:
                value = metadata.get("value")
        mac = payload.get("device_id")
        callback = self._callbacks.get(mac)
        if callback is not None and value is not None:
            callback(value in (1, "1", True))

    async def _async_close_websocket(self) -> None:
        """Close the active cloud WebSocket and listener task."""
        task = self._ws_task
        self._ws_task = None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
        self._ws_client_id = None
        self._ws_ready.clear()

    async def async_close(self) -> None:
        """Release network resources owned by this client."""
        self._closed = True
        await self._async_close_websocket()
        await self._http.aclose()
