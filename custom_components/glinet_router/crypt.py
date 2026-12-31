"""Unix crypt password hashing for the GL.iNet login challenge.

Implements md5-crypt ($1$) and SHA-crypt ($5$, $6$) with :mod:`hashlib` only.

Specifications:
- SHA-crypt, Ulrich Drepper: https://www.akkadia.org/drepper/SHA-crypt.txt
- MD5-crypt: https://passlib.readthedocs.io/en/stable/lib/passlib.hash.md5_crypt.html

The work is CPU bound, so callers must run it outside the event loop.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from itertools import cycle, islice
from typing import Final

_ALPHABET: Final = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_MAX_PASSWORD_BYTES: Final = 4096
_SHA_ROUNDS: Final = 5000
_MD5_ROUNDS: Final = 1000

# Digest byte positions for each output group, most significant first.
_MD5_GROUPS: Final = (
    (0, 6, 12),
    (1, 7, 13),
    (2, 8, 14),
    (3, 9, 15),
    (4, 10, 5),
    (11,),
)
_SHA256_GROUPS: Final = (
    (0, 10, 20),
    (21, 1, 11),
    (12, 22, 2),
    (3, 13, 23),
    (24, 4, 14),
    (15, 25, 5),
    (6, 16, 26),
    (27, 7, 17),
    (18, 28, 8),
    (9, 19, 29),
    (31, 30),
)
_SHA512_GROUPS: Final = (
    (0, 21, 42),
    (22, 43, 1),
    (44, 2, 23),
    (3, 24, 45),
    (25, 46, 4),
    (47, 5, 26),
    (6, 27, 48),
    (28, 49, 7),
    (50, 8, 29),
    (9, 30, 51),
    (31, 52, 10),
    (53, 11, 32),
    (12, 33, 54),
    (34, 55, 13),
    (56, 14, 35),
    (15, 36, 57),
    (37, 58, 16),
    (59, 17, 38),
    (18, 39, 60),
    (40, 61, 19),
    (62, 20, 41),
    (63,),
)


def _repeat(data: bytes, length: int) -> bytes:
    """Repeat data up to exactly length bytes."""
    return bytes(islice(cycle(data), length))


def _encode(digest: bytes, groups: tuple[tuple[int, ...], ...]) -> str:
    """Encode a digest in the crypt base64 variant, low bits first."""
    out: list[str] = []
    for group in groups:
        value = int.from_bytes(bytes(digest[index] for index in group), "big")
        for _ in range((len(group) * 8 + 5) // 6):
            out.append(_ALPHABET[value & 0x3F])
            value >>= 6
    return "".join(out)


def _rounds(
    digest: Callable[[bytes], bytes],
    start: bytes,
    password: bytes,
    salt: bytes,
    count: int,
) -> bytes:
    """Run the stretching loop shared by both algorithms."""
    result = start
    for index in range(count):
        material = password if index & 1 else result
        if index % 3:
            material += salt
        if index % 7:
            material += password
        material += result if index & 1 else password
        result = digest(material)
    return result


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data, usedforsecurity=False).digest()


def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _md5_crypt(password: bytes, salt: bytes) -> str:
    alternate = _md5(password + salt + password)
    material = password + b"$1$" + salt + _repeat(alternate, len(password))
    length = len(password)
    while length:
        material += b"\0" if length & 1 else password[:1]
        length >>= 1
    result = _rounds(_md5, _md5(material), password, salt, _MD5_ROUNDS)
    return _encode(result, _MD5_GROUPS)


def _sha_crypt(
    digest: Callable[[bytes], bytes],
    groups: tuple[tuple[int, ...], ...],
    password: bytes,
    salt: bytes,
) -> str:
    alternate = digest(password + salt + password)
    material = password + salt + _repeat(alternate, len(password))
    length = len(password)
    while length:
        material += alternate if length & 1 else password
        length >>= 1
    start = digest(material)
    p_bytes = _repeat(digest(password * len(password)), len(password))
    s_bytes = _repeat(digest(salt * (16 + start[0])), len(salt))
    return _encode(_rounds(digest, start, p_bytes, s_bytes, _SHA_ROUNDS), groups)


def _prepare(password: str, salt: str, max_salt: int) -> tuple[bytes, bytes]:
    """Validate and encode input, rejecting what cannot be a crypt password."""
    if len(salt) > max_salt or not set(salt) <= set(_ALPHABET):
        raise ValueError("Invalid crypt salt")
    encoded = password.encode()
    if len(encoded) > _MAX_PASSWORD_BYTES or b"\0" in encoded:
        raise ValueError("Invalid password")
    return encoded, salt.encode()


def md5_crypt(password: str, salt: str) -> str:
    """Return the $1$ crypt string."""
    return f"$1${salt}${_md5_crypt(*_prepare(password, salt, 8))}"


def sha256_crypt(password: str, salt: str) -> str:
    """Return the $5$ crypt string at the implicit 5000 rounds."""
    encoded = _prepare(password, salt, 16)
    return f"$5${salt}${_sha_crypt(_sha256, _SHA256_GROUPS, *encoded)}"


def sha512_crypt(password: str, salt: str) -> str:
    """Return the $6$ crypt string at the implicit 5000 rounds."""
    encoded = _prepare(password, salt, 16)
    return f"$6${salt}${_sha_crypt(_sha512, _SHA512_GROUPS, *encoded)}"
