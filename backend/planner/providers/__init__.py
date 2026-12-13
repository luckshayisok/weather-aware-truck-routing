"""Clients for the third-party services. Swappable behind small interfaces."""


class ProviderError(Exception):
    """A third-party service failed or returned something unusable."""

    def __init__(self, service: str, message: str):
        super().__init__(f"{service}: {message}")
        self.service = service
        self.message = message
