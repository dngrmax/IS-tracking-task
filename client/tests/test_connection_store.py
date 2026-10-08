import pytest

from app.core.config import Settings
from app.core.connection_store import (
    derive_ws_url,
    load_server_url,
    normalize_api_url,
    save_server_url,
    with_server_url,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("  http://127.0.0.1:8000/  ", "http://127.0.0.1:8000"),
        ("127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("HTTPS://tasks.example.com", "https://tasks.example.com"),
        ("http://[::1]:8000", "http://[::1]:8000"),
    ],
)
def test_normalize_api_url_accepts_server_address(text: str, expected: str) -> None:
    assert normalize_api_url(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "ftp://127.0.0.1",
        "ws://127.0.0.1:8000",
        "http://",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:8000/api",
        "http://127.0.0.1:8000?x=1",
    ],
)
def test_normalize_api_url_rejects_invalid_address(text: str) -> None:
    with pytest.raises(ValueError):
        normalize_api_url(text)


def test_derive_ws_url_maps_scheme() -> None:
    assert derive_ws_url("http://127.0.0.1:8000") == "ws://127.0.0.1:8000"
    assert derive_ws_url("https://tasks.example.com") == "wss://tasks.example.com"


def test_with_server_url_replaces_api_and_ws() -> None:
    base = Settings(api_base_url="http://old", ws_base_url="ws://old", http_timeout_seconds=5)

    result = with_server_url(base, "https://new:8443")

    assert result.api_base_url == "https://new:8443"
    assert result.ws_base_url == "wss://new:8443"
    assert result.http_timeout_seconds == 5


def test_save_and_load_server_url(tmp_path) -> None:
    path = tmp_path / "profile" / "connection.json"

    save_server_url(path, "http://10.0.0.5:8000")

    assert load_server_url(path) == "http://10.0.0.5:8000"


def test_load_server_url_missing_or_corrupted_file(tmp_path) -> None:
    path = tmp_path / "connection.json"
    assert load_server_url(path) is None
    assert load_server_url(None) is None

    path.write_text("not json", encoding="utf-8")
    assert load_server_url(path) is None

    path.write_text('{"api_base_url": "ftp://x"}', encoding="utf-8")
    assert load_server_url(path) is None
