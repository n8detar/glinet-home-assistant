"""Crypt implementation against published and passlib 1.7.4 generated vectors."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.glinet_router import crypt
from custom_components.glinet_router.api import (
    GLiNetApiClient,
    GLiNetAuthenticationError,
)

FUNCTIONS = {
    "md5": crypt.md5_crypt,
    "sha256": crypt.sha256_crypt,
    "sha512": crypt.sha512_crypt,
}
# Generated once with passlib 1.7.4; all passwords are made up.
GENERATED = json.loads((Path(__file__).parent / "crypt_vectors.json").read_text())
# https://www.akkadia.org/drepper/SHA-crypt.txt, the 5000 round cases. The
# published "rounds=5000" case is listed without that tag, as the client never
# sends one.
PUBLISHED = [
    (
        "sha256",
        "Hello world!",
        "saltstring",
        "$5$saltstring$5B8vYYiY.CVt1RlTTf8KbXBH3hsxY/GNooZaBBGWEc5",
    ),
    (
        "sha256",
        "This is just a test",
        "toolongsaltstrin",
        "$5$toolongsaltstrin$Un/5jzAHMgOGZ5.mWJpuVolil07guHPvOW8mGRcvxa5",
    ),
    (
        "sha512",
        "Hello world!",
        "saltstring",
        "$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJu"
        "esI68u4OTLiBFdcbYEdFCoEOfaS35inz1",
    ),
    (
        "sha512",
        "This is just a test",
        "toolongsaltstrin",
        "$6$toolongsaltstrin$lQ8jolhgVRVhY4b5pZKaysCLi0QBxGoNeKQzQ3glMhwllF7oGDZ"
        "xUhx1yxdYcz/e1JSbq3y6JMxxl8audkUEm0",
    ),
]


@pytest.mark.parametrize(
    ("algorithm", "password", "salt", "expected"), PUBLISHED + GENERATED
)
def test_vectors(algorithm, password, salt, expected) -> None:
    assert FUNCTIONS[algorithm](password, salt) == expected


@pytest.mark.parametrize("algorithm", FUNCTIONS)
@pytest.mark.parametrize(
    ("password", "salt"),
    [
        ("made-up", "a" * 17),
        ("made-up", "ab$c"),
        ("made-up", "ab c"),
        ("made-up", "ab\u00e9"),
        ("made\0up", "abcd"),
        ("x" * 4097, "abcd"),
        ("\ud800", "abcd"),
    ],
)
def test_rejected_input(algorithm, password, salt) -> None:
    with pytest.raises(ValueError):
        FUNCTIONS[algorithm](password, salt)


async def test_bad_salt_is_an_authentication_error(monkeypatch) -> None:
    async def challenge(*args: object) -> dict[str, object]:
        return {"salt": "bad$salt", "nonce": "n", "alg": 1}

    client = GLiNetApiClient(
        endpoint="http://router.test/rpc",
        username="root",
        password="made-up",
        session=None,
    )
    monkeypatch.setattr(client, "_async_request", challenge)
    with pytest.raises(GLiNetAuthenticationError):
        await client.async_authenticate()
