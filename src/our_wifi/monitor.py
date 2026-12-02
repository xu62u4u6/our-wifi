"""Background polling: scan, merge with configured hotspots, publish a snapshot."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from our_wifi.backend import VisibleNetwork, WifiBackend
from our_wifi.config import Config, Hotspot

log = logging.getLogger(__name__)

CONNECT_TIMEOUT_SEC = 20


class State(Enum):
    CONNECTED = "connected"
    VISIBLE = "visible"
    MISSING = "missing"


@dataclass(frozen=True)
class HotspotStatus:
    hotspot: Hotspot
    state: State
    signal: int | None


@dataclass(frozen=True)
class Snapshot:
    statuses: list[HotspotStatus]
    current_ssid: str | None
    error: str | None = None


def build_statuses(
    hotspots: list[Hotspot], visible: list[VisibleNetwork], current_ssid: str | None
) -> list[HotspotStatus]:
    """Merge scan results into configured order (config order = menu order)."""
    signal_by_ssid = {n.ssid: n.signal for n in visible}
    out = []
    for h in hotspots:
        signal = signal_by_ssid.get(h.ssid)
        if h.ssid == current_ssid:
            state = State.CONNECTED
        elif signal is not None:
            state = State.VISIBLE
        else:
            state = State.MISSING
        out.append(HotspotStatus(h, state, signal))
    return out


class Monitor:
    def __init__(self, backend: WifiBackend, config: Config, on_update: Callable[[Snapshot], None]) -> None:
        self._backend = backend
        self._config = config
        self._on_update = on_update
        self._lock = threading.Lock()  # wlanapi handle is shared by scan and connect
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.snapshot = Snapshot(build_statuses(config.hotspots, [], None), None)

    def set_config(self, config: Config) -> None:
        self._config = config
        self.scan_now()

    def scan_now(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def run(self) -> None:
        while not self._stop.is_set():
            self._poll_once()
            self._wake.wait(self._config.poll_interval_sec)
            self._wake.clear()

    def _poll_once(self) -> None:
        cfg = self._config
        try:
            with self._lock:
                visible = self._backend.scan([h.ssid for h in cfg.hotspots])
                current = self._backend.current_ssid()
            snap = Snapshot(build_statuses(cfg.hotspots, visible, current), current)
        except OSError as e:
            log.exception("Scan failed")
            snap = Snapshot(self.snapshot.statuses, self.snapshot.current_ssid, error=str(e))
        self.snapshot = snap
        self._on_update(snap)

    def connect(self, hotspot: Hotspot) -> tuple[bool, str]:
        """Connect and wait until the connection is confirmed or times out."""
        try:
            with self._lock:
                if hotspot.password:
                    self._backend.ensure_profile(hotspot.ssid, hotspot.password)
                self._backend.connect(hotspot.ssid)
            deadline = time.monotonic() + CONNECT_TIMEOUT_SEC
            while time.monotonic() < deadline:
                time.sleep(1)
                with self._lock:
                    if self._backend.current_ssid() == hotspot.ssid:
                        return True, f"已連上 {hotspot.name}"
            return False, f"{CONNECT_TIMEOUT_SEC} 秒內沒有連上 {hotspot.name}，熱點可能沒開或密碼錯誤"
        except (OSError, ValueError) as e:
            log.exception("Connect to %r failed", hotspot.ssid)
            return False, f"連線 {hotspot.name} 失敗：{e}"
        finally:
            self.scan_now()
