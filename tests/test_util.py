import pytest

from custom_components.glinet_router.util import (
    build_endpoint,
    router_unique_id,
    split_sms,
)


def test_build_endpoint_accepts_host_or_url() -> None:
    assert build_endpoint("192.168.8.1", use_ssl=False) == "http://192.168.8.1/rpc"
    assert build_endpoint("router.local/", use_ssl=True) == "https://router.local/rpc"
    assert (
        build_endpoint("http://router.local/rpc", use_ssl=True)
        == "http://router.local/rpc"
    )


def test_router_unique_id_hashes_private_identifiers() -> None:
    info = {"mac": "AA:BB:CC:DD:EE:FF", "serial": "private-serial"}
    unique_id = router_unique_id(info, "router.local")

    assert len(unique_id) == 20
    assert "AA" not in unique_id
    assert "private" not in unique_id
    assert unique_id == router_unique_id(info, "different-host")


@pytest.mark.parametrize("message", ["x", "x" * 160, "a b\n" * 40])
def test_short_sms_is_unchanged(message) -> None:
    assert split_sms(message, 160) == [message]


def test_long_sms_splits_at_whitespace_without_losing_words() -> None:
    message = " ".join(f"word{number}" for number in range(140))
    parts = split_sms(message, 160)
    assert all(len(part) <= 160 for part in parts)
    assert " ".join(part.split(") ", 1)[1] for part in parts) == message


def test_long_sms_without_whitespace_is_cut_hard() -> None:
    parts = split_sms("x" * 1000, 160)
    assert all(len(part) <= 160 for part in parts)
    assert "".join(part.split(") ", 1)[1] for part in parts) == "x" * 1000


def test_padding_alone_does_not_create_a_second_sms() -> None:
    assert split_sms("x" + " " * 200, 160) == ["x"]


def test_whitespace_only_sms_is_not_numbered() -> None:
    assert split_sms(" " * 200, 160) == [" " * 160]
