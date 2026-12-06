"""Constants for the mydlink integration."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "mydlink"
PLATFORMS = [Platform.SWITCH]
SCAN_INTERVAL = timedelta(seconds=60)
AVAILABILITY_TIMEOUT = timedelta(minutes=5)

# The unofficial mydlink API used by the community integration.
OAUTH_BASE_URL = "https://api.auto.mydlink.com"
DEVICE_API_BASE_URL = "https://mp-eu-openapi.auto.mydlink.com"
WEBSOCKET_URL = "wss://mp-eu-dcdca.auto.mydlink.com/SwitchCamera"

CLIENT_ID = "mydlinkuapandroid"
ANDROID_ID = "bd36a6c011f1287e"
OAUTH_SECRET = "5259311fa8cab90f09f2dc1e09d2d8ee"
OAUTH_CLIENT_NAME = "HomeAssistant"
WEBSOCKET_CLIENT_NAME = "Dlink2HomeAssistant"
SWITCH_TYPE = 16
FALLBACK_TOKEN_SUFFIX = "-14e97fa5-3ce5-22b0-100d-5a971f4c226b"
