"""Send a ``file_conf`` to the slow-control REST server."""

from __future__ import annotations

from typing import Any

DEFAULT_URL = "http://localhost:8082/micromanager"

# CLI action -> server function name
FUNCTIONS = {"read": "read", "write": "configure"}


class RequestError(RuntimeError):
    """The server request failed or returned a non-200 status."""


def send(url: str, train: str, ctype: str, action: str,
         file_conf: dict[str, tuple[str, bytes]], timeout: float = 30.0) -> Any:
    """POST ``file_conf`` and return ``response.json()['data']``."""
    import requests  # imported here so --list and YAML output don't need it

    endpoint = f"{url.rstrip('/')}/chips/train/{train}/type/{ctype}/function/{FUNCTIONS[action]}"
    try:
        re = requests.post(endpoint, files=file_conf, timeout=timeout)
    except requests.RequestException as e:
        raise RequestError(f"request to {endpoint} failed: {e}") from None
    if re.status_code != 200:
        raise RequestError(f"{endpoint} returned HTTP {re.status_code}: {re.text.strip()}")
    try:
        return re.json()["data"]
    except (ValueError, KeyError, TypeError):
        raise RequestError(f"{endpoint} returned an unexpected response: {re.text.strip()}") from None
