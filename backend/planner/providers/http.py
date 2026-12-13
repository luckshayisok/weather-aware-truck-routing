from __future__ import annotations

import httpx
from django.conf import settings

from . import ProviderError


def make_client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers={"User-Agent": settings.HTTP_USER_AGENT},
        follow_redirects=True,
    )


def get_json(client: httpx.Client, service: str, url: str, params: dict | None = None):
    try:
        response = client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise ProviderError(service, f"request failed ({exc.__class__.__name__})") from exc
    if response.status_code == 429:
        raise ProviderError(service, "rate limit reached, try again in a minute")
    if response.status_code >= 400:
        detail = response.text[:200]
        raise ProviderError(service, f"HTTP {response.status_code}: {detail}")
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError(service, "response was not JSON") from exc
