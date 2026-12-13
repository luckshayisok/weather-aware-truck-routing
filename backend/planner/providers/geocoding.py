"""Place search via Photon (OpenStreetMap data, no API key)."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings

from . import ProviderError
from .http import get_json, make_client


@dataclass(frozen=True)
class Place:
    label: str
    lon: float
    lat: float


def _label(props: dict) -> str:
    parts = []
    for key in ("name", "city", "state", "country"):
        value = props.get(key)
        if value and value not in parts:
            parts.append(value)
    return ", ".join(parts)


class PhotonGeocoder:
    service = "Place search (Photon)"

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.PHOTON_BASE_URL).rstrip("/")

    def search(self, query: str, limit: int = 6) -> list[Place]:
        with make_client(timeout=10.0) as client:
            data = get_json(
                client,
                self.service,
                f"{self.base_url}/api/",
                {"q": query, "limit": limit, "lang": "en"},
            )
        places = []
        seen = set()
        for feature in data.get("features", []):
            lon, lat = feature["geometry"]["coordinates"]
            label = _label(feature.get("properties", {}))
            if not label or label in seen:
                continue
            seen.add(label)
            places.append(Place(label=label, lon=lon, lat=lat))
        return places

    def first(self, query: str) -> Place:
        results = self.search(query, limit=1)
        if not results:
            raise ProviderError(self.service, f"could not find '{query}'")
        return results[0]
