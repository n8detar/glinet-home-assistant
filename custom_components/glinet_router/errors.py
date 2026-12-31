"""Translate client failures into Home Assistant exceptions."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .api import GLiNetAuthenticationError, GLiNetError
from .const import DOMAIN


def validation_error(key: str) -> ServiceValidationError:
    """Build a translated user-input error."""
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


def action_error(key: str) -> HomeAssistantError:
    """Build a translated action failure."""
    return HomeAssistantError(translation_domain=DOMAIN, translation_key=key)


@contextmanager
def router_action(hass: HomeAssistant, entry: ConfigEntry) -> Iterator[None]:
    """Wrap a router write so failures reach the user translated."""
    try:
        yield
    except GLiNetAuthenticationError as err:
        entry.async_start_reauth(hass)
        raise action_error("auth_failed") from err
    except (GLiNetError, ClientError, TimeoutError) as err:
        raise action_error("communication_error") from err
    except ValueError as err:
        raise validation_error("invalid_value") from err
