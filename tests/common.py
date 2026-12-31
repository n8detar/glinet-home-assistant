"""Shared fixtures for offline tests. No test talks to a real router."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import CONF_USE_SSL, DOMAIN

ROUTER_ID = "hashed-router-id"
USER_INPUT: dict[str, Any] = {
    CONF_HOST: "router.test",
    CONF_USERNAME: "root",
    CONF_PASSWORD: "private-password",
    CONF_USE_SSL: False,
    CONF_VERIFY_SSL: False,
}


def mock_entry(**kwargs: Any) -> MockConfigEntry:
    """Return a config entry shaped like an existing installation."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="GL-X3000",
        unique_id=kwargs.pop("unique_id", ROUTER_ID),
        data=dict(USER_INPUT),
        **kwargs,
    )
