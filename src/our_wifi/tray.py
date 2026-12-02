"""System tray UI (pystray)."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pystray

from our_wifi import daily, dialog, system
from our_wifi.branding import APP_NAME, make_icon_image
from our_wifi.config import ConfigError, config_path, load_config
from our_wifi.monitor import HotspotStatus, Monitor, Snapshot, State
from our_wifi.state import MODE_LOCAL, MODE_REMOTE, load_state, save_state

log = logging.getLogger(__name__)

def status_label(s: HotspotStatus) -> str:
    if s.state is State.CONNECTED:
        return f"{s.hotspot.name}（已連線）"
    if s.state is State.VISIBLE:
        return f"{s.hotspot.name}（訊號 {s.signal}%）"
    return f"{s.hotspot.name}（未偵測到，點擊嘗試連線）"


def tooltip(snap: Snapshot) -> str:
    if snap.error:
        return f"{APP_NAME}：掃描失敗"
    n = sum(s.state is not State.MISSING for s in snap.statuses)
    current = snap.current_ssid or "未連線"
    return f"{APP_NAME}\n目前：{current}\n偵測到 {n}/{len(snap.statuses)} 個熱點"


class TrayApp:
    def __init__(
        self,
        monitor_factory: Callable[[Callable[[Snapshot], None]], Monitor],
        state_path: Path,
    ) -> None:
        self.icon = pystray.Icon(APP_NAME, make_icon_image(), APP_NAME, menu=pystray.Menu(self._menu_items))
        self.monitor = monitor_factory(self._on_snapshot)
        self._connecting = threading.Lock()
        self._state_lock = threading.Lock()
        self._settings_lock = threading.Lock()
        self._state_path = state_path
        self.state = load_state(state_path)

    def run(self) -> None:
        threading.Thread(target=self.monitor.run, daemon=True, name="monitor").start()
        self.icon.run()

    def _on_snapshot(self, snap: Snapshot) -> None:
        self.icon.title = tooltip(snap)[:127]  # Windows tooltip limit
        self.icon.update_menu()
        self._run_daily(snap)

    def _run_daily(self, snap: Snapshot) -> None:
        today = date.today().isoformat()
        with self._state_lock:
            needs_prompt = daily.should_prompt_mode(self.state.last_prompt_date, today)
        if needs_prompt:
            chosen = self._ask_mode()
            with self._state_lock:
                # A tray selection made while the dialog was open takes precedence.
                if daily.should_prompt_mode(self.state.last_prompt_date, today):
                    self.state.mode = chosen
                    self.state.last_prompt_date = today
                    save_state(self._state_path, self.state)
            self.icon.update_menu()
            # The dialog can stay open while Windows changes networks.
            self.monitor.scan_now()
            return
        with self._state_lock:
            if snap.error or self._connecting.locked():
                return
            if self.state.last_reminded_date != today:
                msg = daily.local_reminder(self.state.mode, snap.statuses, snap.current_ssid)
                if msg:
                    self.icon.notify(msg, APP_NAME)
                    self.state.last_reminded_date = today
                    save_state(self._state_path, self.state)

    _MODE_LOCAL_ID, _MODE_REMOTE_ID = 1, 2

    def _ask_mode(self) -> str:
        chosen = dialog.choose(
            APP_NAME,
            "今天上班型態？",
            "本地：未連上自己的熱點時提醒。遠端：今天不提醒。",
            [
                (self._MODE_LOCAL_ID, "本地\n未連上自己的熱點時提醒我"),
                (self._MODE_REMOTE_ID, "遠端\n今天不提醒"),
            ],
        )
        return MODE_REMOTE if chosen == self._MODE_REMOTE_ID else MODE_LOCAL

    def _set_mode(self, mode: str) -> None:
        with self._state_lock:
            self.state.mode = mode
            self.state.last_prompt_date = date.today().isoformat()
            save_state(self._state_path, self.state)
        self.icon.update_menu()
        self.monitor.scan_now()

    def _menu_items(self) -> Iterator[pystray.MenuItem]:
        snap = self.monitor.snapshot
        mine = next((s for s in snap.statuses if s.hotspot.mine), None)
        if mine is not None:
            yield pystray.MenuItem(
                f"切回我的熱點（{mine.hotspot.name}）",
                self._make_connect_action(mine),
                enabled=snap.current_ssid != mine.hotspot.ssid,
            )
            yield pystray.Menu.SEPARATOR
        if not snap.statuses:
            yield pystray.MenuItem("尚未設定熱點，請按「編輯設定」", None, enabled=False)
        for s in snap.statuses:
            yield pystray.MenuItem(
                status_label(s),
                self._make_connect_action(s),
                checked=lambda item, s=s: s.state is State.CONNECTED,
                enabled=s.state is not State.CONNECTED,
            )
        if snap.error:
            yield pystray.MenuItem(f"掃描失敗：{snap.error}"[:100], None, enabled=False)
        yield pystray.Menu.SEPARATOR
        yield pystray.MenuItem(
            "本地（未連自己的熱點時提醒）",
            lambda: self._set_mode(MODE_LOCAL),
            checked=lambda item: self.state.mode == MODE_LOCAL,
            radio=True,
        )
        yield pystray.MenuItem(
            "遠端模式（不提醒）",
            lambda: self._set_mode(MODE_REMOTE),
            checked=lambda item: self.state.mode == MODE_REMOTE,
            radio=True,
        )
        yield pystray.Menu.SEPARATOR
        yield pystray.MenuItem("立即掃描", lambda: self.monitor.scan_now())
        yield pystray.MenuItem("設定…", lambda: self._edit_config())
        yield pystray.MenuItem("編輯設定檔", lambda: system.open_file(config_path()))
        yield pystray.MenuItem("重新載入設定", lambda: self._reload_config())
        yield pystray.MenuItem(
            "開機自動啟動",
            lambda: self._toggle_autostart(),
            checked=lambda item: system.autostart_enabled(),
        )
        yield pystray.MenuItem("結束", lambda: self._quit())

    def _make_connect_action(self, s: HotspotStatus) -> Callable[[], None]:
        def action() -> None:
            threading.Thread(target=self._connect, args=(s,), daemon=True).start()

        return action

    def _connect(self, s: HotspotStatus) -> None:
        if not self._connecting.acquire(blocking=False):
            self.icon.notify("正在切換中，請稍候", APP_NAME)
            return
        try:
            self.icon.notify(f"正在連線 {s.hotspot.name}…", APP_NAME)
            ok, msg = self.monitor.connect(s.hotspot)
            self.icon.notify(msg, APP_NAME)
        finally:
            self._connecting.release()

    def _edit_config(self) -> None:
        if not self._settings_lock.acquire(blocking=False):
            self.icon.notify("設定視窗已開啟，請從工作列切換", APP_NAME)
            return
        threading.Thread(target=self._run_settings, daemon=True, name="settings").start()

    def _run_settings(self) -> None:
        try:
            if getattr(sys, "frozen", False):
                command = [sys.executable, "--settings"]
            else:
                command = [str(Path(sys.executable).with_name("pythonw.exe")), "-m", "our_wifi.settings"]
            process = subprocess.Popen(command)
            if process.wait() == 0:
                self._reload_config()
        except OSError as error:
            log.exception("Settings window failed")
            self.icon.notify(f"無法開啟設定：{error}", APP_NAME)
        finally:
            self._settings_lock.release()

    def _reload_config(self) -> None:
        try:
            cfg = load_config(config_path())
        except (ConfigError, OSError) as e:
            self.icon.notify(str(e), f"{APP_NAME}：設定未套用")
            return
        self.monitor.set_config(cfg)
        self.icon.notify(f"已載入 {len(cfg.hotspots)} 個熱點", APP_NAME)

    def _toggle_autostart(self) -> None:
        try:
            system.set_autostart(not system.autostart_enabled())
        except OSError as e:
            log.exception("Autostart toggle failed")
            self.icon.notify(f"設定開機啟動失敗：{e}", APP_NAME)

    def _quit(self) -> None:
        self.monitor.stop()
        self.icon.stop()
