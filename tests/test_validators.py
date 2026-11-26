import socket

import pytest

from app.exceptions import BlockedURL, InvalidURL
from app.utils.validators import normalize_url, validate_hostname


def test_normalizes_bare_domain_and_rejects_credentials() -> None:
    assert normalize_url("example.com") == "https://example.com/"
    with pytest.raises(InvalidURL):
        normalize_url("https://user:pass@example.com")


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "localhost", "service.internal"])
def test_blocks_private_and_internal_targets(host: str) -> None:
    with pytest.raises(BlockedURL):
        validate_hostname(host)


def test_blocks_any_private_dns_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(socket.AF_INET, 0, 0, "", ("192.168.1.1", 0))])
    with pytest.raises(BlockedURL):
        validate_hostname("rebind.example")
