"""Config, reauth, reconfigure and options flow tests."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientError
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType

from custom_components.glinet_router.api import (
    GLiNetApiClient,
    GLiNetAuthenticationError,
    GLiNetError,
)
from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.util import router_unique_id

from .common import USER_INPUT, mock_entry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

INFO = {"serial": "TEST-SERIAL", "model": "x3000"}
UNIQUE_ID = router_unique_id(INFO, "router.test")
CREDENTIALS = {CONF_USERNAME: "root", CONF_PASSWORD: "new-password"}
ERRORS = [
    (GLiNetAuthenticationError("no"), "invalid_auth"),
    (GLiNetError("no"), "cannot_connect"),
    (ClientError(), "cannot_connect"),
    (TimeoutError(), "cannot_connect"),
    (ValueError(), "cannot_connect"),
    (RuntimeError(), "unknown"),
]


@pytest.fixture
def system_info(monkeypatch) -> AsyncMock:
    mock = AsyncMock(return_value=INFO)
    monkeypatch.setattr(GLiNetApiClient, "async_get_system_info", mock)
    monkeypatch.setattr(
        "custom_components.glinet_router.async_setup_entry",
        AsyncMock(return_value=True),
    )
    return mock


async def _user_form(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


@pytest.mark.parametrize(("error", "key"), ERRORS)
async def test_user_errors_then_recovery(hass, system_info, error, key) -> None:
    flow = await _user_form(hass)
    system_info.side_effect = error
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": key}

    system_info.side_effect = None
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GL.iNet X3000"
    assert result["result"].unique_id == UNIQUE_ID


async def test_user_duplicate_aborts(hass, system_info) -> None:
    mock_entry(unique_id=UNIQUE_ID).add_to_hass(hass)
    flow = await _user_form(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER_INPUT)
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(("error", "key"), ERRORS)
async def test_reauth(hass, system_info, error, key) -> None:
    entry = mock_entry(unique_id=UNIQUE_ID)
    entry.add_to_hass(hass)
    flow = await entry.start_reauth_flow(hass)
    assert flow["step_id"] == "reauth_confirm"

    system_info.side_effect = error
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], CREDENTIALS
    )
    assert result["errors"] == {"base": key}

    system_info.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], CREDENTIALS
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**USER_INPUT, CONF_PASSWORD: "new-password"}
    assert entry.unique_id == UNIQUE_ID


async def test_reauth_rejects_a_different_router(hass, system_info) -> None:
    entry = mock_entry()
    entry.add_to_hass(hass)
    flow = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], CREDENTIALS
    )
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data == USER_INPUT


@pytest.mark.parametrize(("error", "key"), ERRORS)
async def test_reconfigure(hass, system_info, error, key) -> None:
    entry = mock_entry(unique_id=UNIQUE_ID)
    entry.add_to_hass(hass)
    flow = await entry.start_reconfigure_flow(hass)
    assert flow["step_id"] == "reconfigure"
    changed = {**USER_INPUT, CONF_HOST: "moved.test"}

    system_info.side_effect = error
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], changed)
    assert result["errors"] == {"base": key}

    system_info.side_effect = None
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], changed)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == changed
    assert entry.unique_id == UNIQUE_ID


async def test_reconfigure_rejects_a_different_router(hass, system_info) -> None:
    entry = mock_entry()
    entry.add_to_hass(hass)
    flow = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER_INPUT)
    assert result["reason"] == "unique_id_mismatch"


async def test_reconfigure_host_identified_router(hass, system_info) -> None:
    """A router without serial or MAC can still move, keeping its unique ID."""
    system_info.return_value = {"model": "x3000", "hostname": "gl-x3000"}
    entry = mock_entry()
    entry.add_to_hass(hass)
    flow = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {**USER_INPUT, CONF_HOST: "moved.test"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == "hashed-router-id"


async def test_options_flow_saves_existing_keys(hass, system_info) -> None:
    entry = mock_entry()
    entry.add_to_hass(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["step_id"] == "init"
    options = {
        "scan_interval": 60,
        "track_clients": False,
        "track_wired_clients": False,
        "detection_time": 120,
        "ignore_local_mac": True,
    }
    result = await hass.config_entries.options.async_configure(flow["flow_id"], options)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == options
