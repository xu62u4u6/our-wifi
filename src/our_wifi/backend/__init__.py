"""Platform-independent WiFi backend interface.

Each platform implements ``WifiBackend``; ``get_backend`` picks one by
``sys.platform``. Add a macOS backend as ``backend/macos.py`` and register it
in ``get_backend``.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VisibleNetwork:
    """A network seen in the latest scan."""

    ssid: str
    signal: int  # 0-100


class WifiBackend(Protocol):
    def scan(self, directed_ssids: list[str]) -> list[VisibleNetwork]:
        """Scan and return visible networks.

        ``directed_ssids`` are probed by name so that hotspots not
        broadcasting beacons can still answer.
        """
        ...

    def current_ssid(self) -> str | None:
        """SSID of the current connection, or None if disconnected."""
        ...

    def ensure_profile(self, ssid: str, password: str) -> None:
        """Create or overwrite the saved profile for ``ssid``."""
        ...

    def connect(self, ssid: str) -> None:
        """Request a connection using the saved profile named ``ssid``.

        Returns once the request is accepted; callers verify the result
        with ``current_ssid``.
        """
        ...

    def get_saved_password(self, ssid: str) -> str | None:
        """Read the saved personal-network password when Windows permits it."""
        ...

    def close(self) -> None:
        """Release the backend's operating-system resources."""
        ...


def get_backend() -> WifiBackend:
    if sys.platform == "win32":
        from our_wifi.backend.windows import WindowsWifiBackend

        return WindowsWifiBackend()
    raise NotImplementedError(f"No WiFi backend for platform {sys.platform!r} yet")
