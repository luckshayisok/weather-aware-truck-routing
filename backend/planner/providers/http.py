from __future__ import annotations

import time

import httpx
from django.conf import settings

from . import ProviderError

# Network blips and gateway errors from the free public services are usually
# gone a moment later, so each request gets one quick retry.
ATTEMPTS = 2
RETRY_DELAY_S = 0.6
RETRY_STATUS = {502, 503, 504}


def make_client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers={"User-Agent": settings.HTTP_USER_AGENT},
        follow_redirects=True,
    )


def _transport_message(exc: httpx.TransportError) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "did not respond in time. Try again in a moment."
    return "could not be reached. Try again in a moment."


def get_json(client: httpx.Client, service: str, url: str, params: dict | None = None):
    for attempt in range(1, ATTEMPTS + 1):
        last = attempt == ATTEMPTS
        try:
            response = client.get(url, params=params)
        except httpx.TransportError as exc:
            if not last:
                time.sleep(RETRY_DELAY_S)
                continue
            raise ProviderError(service, _transport_message(exc)) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(service, f"request failed ({exc.__class__.__name__})") from exc
        if response.status_code in RETRY_STATUS and not last:
            time.sleep(RETRY_DELAY_S)
            continue
        break

    if response.status_code == 429:
        raise ProviderError(service, "rate limit reached, try again in a minute")
    if response.status_code >= 400:
        detail = response.text[:200]
        raise ProviderError(service, f"HTTP {response.status_code}: {detail}")
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError(service, "response was not JSON") from exc
