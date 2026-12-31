"""Parser and client edge cases, all offline."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api import (
    GLiNetApiClient,
    GLiNetAuthenticationError,
    GLiNetError,
    GLiNetRpcError,
    build_login_hash,
)
from custom_components.glinet_router.models import (
    build_failover_payload,
    build_snapshot,
)
from custom_components.glinet_router.util import build_endpoint


class Response:
    def __init__(self, payload: Any) -> None:
        self.payload = payload

    async def __aenter__(self) -> Response:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def json(self, **kwargs: Any) -> Any:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class Session:
    def __init__(self, *payloads: Any) -> None:
        self.payloads = iter(payloads)

    def post(self, url: str, **kwargs: Any) -> Response:
        return Response(next(self.payloads))


def client(*payloads: Any) -> GLiNetApiClient:
    return GLiNetApiClient(
        endpoint="http://router.test/rpc",
        username="root",
        password="secret",
        session=Session(*payloads),
    )


CHALLENGE = {"result": {"salt": "abcdefgh", "nonce": "n", "alg": 1}}
RPC_ERROR = {"error": {"code": -1, "message": "boom"}}
DENIED = {"error": {"code": -32000, "message": "Access denied"}}


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (ValueError("not json"), GLiNetError),
        ([], GLiNetError),
        ({"result": "text"}, GLiNetRpcError),
        ({"result": []}, GLiNetAuthenticationError),
        ({"result": {}}, GLiNetAuthenticationError),
    ],
)
async def test_bad_challenge(payload, error) -> None:
    with pytest.raises(error):
        await client(payload).async_authenticate()


@pytest.mark.parametrize("login", [RPC_ERROR, {"result": {}}])
async def test_bad_login(login) -> None:
    with pytest.raises(GLiNetAuthenticationError):
        await client(CHALLENGE, login).async_authenticate()


async def test_refresh_reuses_a_newer_session() -> None:
    api = client()
    api._sid = "newer"
    await api._async_refresh_authentication("expired")
    assert api._sid == "newer"


async def test_repeated_denial_is_an_auth_error() -> None:
    api = client(DENIED, CHALLENGE, {"result": {"sid": "new"}}, DENIED)
    api._sid = "old"
    with pytest.raises(GLiNetAuthenticationError):
        await api.async_call("system", "get_info")


async def test_optional_call_only_ignores_missing_methods(monkeypatch) -> None:
    api = client()
    call = AsyncMock(side_effect=GLiNetRpcError(-1, "Method not found"))
    monkeypatch.setattr(api, "async_call", call)
    assert await api._async_optional_call("fan", "get_status") == {}
    call.side_effect = GLiNetRpcError(-1, "Access denied")
    with pytest.raises(GLiNetRpcError):
        await api._async_optional_call("fan", "get_status")


async def test_system_info_must_be_an_object(monkeypatch) -> None:
    api = client()
    monkeypatch.setattr(api, "async_call", AsyncMock(return_value=[]))
    with pytest.raises(GLiNetRpcError):
        await api.async_get_system_info()
    monkeypatch.setattr(api, "async_call", AsyncMock(return_value={"model": "x"}))
    assert await api.async_get_system_info() == {"model": "x"}


FAILOVER = build_failover_payload("Ethernet before cellular")


def radio(**kwargs: Any) -> dict[str, Any]:
    return {
        "res": [
            {
                "band": "2G",
                "ifaces": [{"name": "wifi2g", "enabled": False}],
                **kwargs,
            }
        ]
    }


@pytest.mark.parametrize(
    ("method", "args", "responses", "error"),
    [
        (
            "async_set_internet_priority",
            ("Ethernet before cellular",),
            [{"mode": 0}, {}, []],
            "verify",
        ),
        (
            "async_set_internet_priority",
            ("Ethernet before cellular",),
            [{"mode": 0}, {}, {"mode": 1}],
            "did not apply",
        ),
        ("async_set_led", (True,), [{}], "Malformed LED"),
        ("async_set_wifi_enabled", ("2g", True), [[]], "Malformed Wi-Fi"),
        ("async_set_wifi_enabled", ("5g", True), [radio()], "Missing 5g"),
        ("async_set_wifi_tx_power", ("2g", "Max"), [radio()], "TX power"),
        (
            "async_set_wifi_tx_power",
            ("2g", "Max"),
            [
                radio(device="radio0", txpower="Low"),
                {},
                radio(device="radio0", txpower="Low"),
            ],
            "did not apply",
        ),
        ("async_set_tailscale", ("enabled", True), [[]], "Malformed Tailscale"),
        ("async_set_adguard", ("enabled", True), [[]], "Malformed AdGuard"),
    ],
)
async def test_write_verification(monkeypatch, method, args, responses, error):
    api = client()
    monkeypatch.setattr(api, "async_call", AsyncMock(side_effect=responses))
    with pytest.raises(GLiNetRpcError, match=error):
        await getattr(api, method)(*args)


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("async_set_wifi_enabled", ("6g", True)),
        ("async_set_wifi_tx_power", ("2g", "Turbo")),
        ("async_set_tailscale", ("other", True)),
        ("async_set_adguard", ("other", True)),
    ],
)
async def test_write_rejects_unknown_values(monkeypatch, method, args) -> None:
    api = client()
    monkeypatch.setattr(api, "async_call", AsyncMock(return_value={}))
    with pytest.raises(ValueError):
        await getattr(api, method)(*args)


@pytest.mark.parametrize(
    ("method", "args", "current", "payload"),
    [
        (
            "async_set_tailscale",
            ("lan_enabled", True),
            {"enabled": True, "wan_enabled": True, "exit_node_ip": ""},
            {
                "enabled": True,
                "lan_enabled": True,
                "wan_enabled": True,
                "exit_node_ip": "",
            },
        ),
        ("async_set_tailscale", ("enabled", False), {}, {"enabled": False}),
        ("async_set_adguard", ("enabled", False), {}, {"enabled": False}),
        (
            "async_set_adguard",
            ("dns_enabled", True),
            {},
            {"enabled": True, "dns_enabled": True},
        ),
    ],
)
async def test_write_payloads(monkeypatch, method, args, current, payload) -> None:
    api = client()
    call = AsyncMock(return_value=current)
    monkeypatch.setattr(api, "async_call", call)
    await getattr(api, method)(*args)
    assert call.await_args.args[2] == payload


@pytest.mark.parametrize("algorithm", [1, 6])
def test_other_crypt_algorithms(algorithm) -> None:
    assert build_login_hash(
        username="root",
        password="secret",
        salt="abcdefgh",
        nonce="n",
        algorithm=algorithm,
        hash_method="sha256",
    )


def test_invalid_input() -> None:
    with pytest.raises(ValueError):
        build_endpoint("ftp://router.test", use_ssl=False)
    with pytest.raises(ValueError):
        build_failover_payload("Other")


def test_parser_tolerates_partial_and_odd_responses() -> None:
    snapshot = build_snapshot(
        {
            "system_info": {"model": "x3000"},
            "system_status": {
                "system": {},
                "service": [{"name": "tor", "status": 1}],
                "network": [{"interface": "wan", "up": True}, "junk"],
                "wifi": [{"band": "2G", "up": True}],
            },
            "wifi_config": {
                "res": [
                    {"band": 2},
                    {"band": "6G"},
                    {"band": "2G", "ifaces": [{"name": "wifi2g"}]},
                ]
            },
            "kmwan_config": {
                "mode": 0,
                "interfaces": FAILOVER["interfaces"],
            },
            "modem_info": {
                "modems": [{"model": "OTHER", "bus": "b", "sms_support": True}]
            },
            "modem_status": {"modems": [{"simcard": {}, "network": {}}]},
            "cells_info": {"cells": [{"mode": "", "band": 1}]},
            "clients": {"clients": "junk"},
            "ddns_status": {"status": 1},
            "zerotier_status": {"status": 1},
        }
    )
    assert snapshot.device["modem"] == "OTHER"
    assert snapshot.values["internet_priority"] == "Ethernet before cellular"
    assert snapshot.binary["service_tor_running"] is True
    assert snapshot.binary["interface_wan_up"] is True
    assert snapshot.binary["wifi_2g_enabled"] is True
    assert {"sms", "ddns", "zerotier"} <= snapshot.capabilities

    empty = build_snapshot(
        {
            "modem_info": {"modems": [{}]},
            "kmwan_config": {"mode": 0, "interfaces": []},
            "modem_status": {
                "modems": [
                    {"simcard": {}, "network": {"traffic_total": "junk"}},
                ]
            },
        }
    )
    assert empty.values["internet_priority"] is None
