"""Daily reminder logic (pure; the tray does the actual popups).

In local mode, remind users when they are not connected to their own hotspot.
Visibility only changes the guidance, not whether a reminder is needed.
"""

from __future__ import annotations

from our_wifi.config import Hotspot
from our_wifi.monitor import HotspotStatus, State as NetState
from our_wifi.state import MODE_LOCAL


def should_prompt_mode(last_prompt_date: str, today: str) -> bool:
    return last_prompt_date != today


def owner_of(ssid: str | None, hotspots: list[Hotspot]) -> str:
    if not ssid:
        return "未連線"
    for h in hotspots:
        if h.ssid == ssid:
            return h.name
    return ssid  # a network not in our list


def local_reminder(mode: str, statuses: list[HotspotStatus], current_ssid: str | None) -> str | None:
    """Return reminder text when at the office but not on my own hotspot, else None.

    The goal is to be on my own hotspot when local. So the trigger is the
    current connection, not whether my hotspot is detected:
    - already on my own  -> silent
    - on someone else's, mine detected   -> nudge to switch back
    - on someone else's, mine undetected -> nudge to turn it on (an idle iPhone
      hotspot with no clients also goes undetected, so don't assert it's off)
    """
    if mode != MODE_LOCAL:
        return None
    mine = next((s for s in statuses if s.hotspot.mine), None)
    if mine is None or current_ssid == mine.hotspot.ssid:
        return None
    name = mine.hotspot.name
    current = owner_of(current_ssid, [s.hotspot for s in statuses]) if current_ssid else None
    status = f"目前連著 {current}" if current else "目前沒連任何網路"
    if mine.state is NetState.MISSING:
        return f"{status}。尚未偵測到你的熱點「{name}」，請確認手機的個人熱點設定，再從選單按「切回我的熱點」。"
    return f"{status}。請從選單按「切回我的熱點」，連上「{name}」。"
