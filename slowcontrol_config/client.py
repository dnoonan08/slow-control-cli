"""Requests to the slow-control REST server: hardware setup/teardown and register read/write."""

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


def _call(method: str, endpoint: str, timeout: float, **kwargs: Any) -> None:
    """Send a request and raise RequestError if it fails or returns an error status."""
    import requests

    try:
        re = getattr(requests, method)(endpoint, timeout=timeout, **kwargs)
        re.raise_for_status()
    except requests.HTTPError as e:
        raise RequestError(f"{endpoint} returned HTTP {e.response.status_code}: "
                           f"{e.response.text.strip()}") from None
    except requests.RequestException as e:
        raise RequestError(f"request to {endpoint} failed: {e}") from None


def start_cassettes(url: str, hwcfg: str, timeout: float = 30.0) -> None:
    """POST {url}/cassettes with the hardware config to start the server."""
    _call("post", f"{url.rstrip('/')}/cassettes", timeout, json={"hardware_cfg": hwcfg})


def attach_trains(url: str, trains: list[str], timeout: float = 30.0) -> None:
    """POST {url}/cassettes/attach with the list of trains."""
    _call("post", f"{url.rstrip('/')}/cassettes/attach", timeout, json={"trains": trains})


def deactivate(url: str, timeout: float = 30.0) -> None:
    """POST {url}/cassettes/deactivate_all, then DELETE {url}/cassettes."""
    base = url.rstrip("/")
    _call("post", f"{base}/cassettes/deactivate_all", timeout, json={"trains": []})
    _call("delete", f"{base}/cassettes", timeout)
