"""Tests for the platform-independent logic and the profile XML."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from our_wifi import daily, monitor as monitor_mod
from our_wifi.backend import VisibleNetwork
from our_wifi.backend.windows import build_profile_xml
from our_wifi.config import TEMPLATE, ConfigError, Hotspot, parse_config
from our_wifi.monitor import HotspotStatus, Monitor, State, build_statuses
from our_wifi.state import MODE_LOCAL, MODE_REMOTE, State as AppState, load_state, save_state
from our_wifi.tray import status_label

NS = {"w": "http://www.microsoft.com/networking/WLAN/profile/v1"}


# --- config -----------------------------------------------------------------


def test_template_parses_to_empty_config():
    # First run writes the template; it must load cleanly, not crash the app.
    cfg = parse_config(TEMPLATE)
    assert cfg.hotspots == []
    assert cfg.poll_interval_sec == 30


def test_config_order_is_preserved_and_name_defaults_to_ssid():
    # Config order is the menu order the user chose.
    cfg = parse_config(
        """
        [[hotspots]]
        ssid = "B"
        password = "12345678"
        [[hotspots]]
        name = "小明"
        ssid = "A"
        """
    )
    assert [h.ssid for h in cfg.hotspots] == ["B", "A"]
    assert cfg.hotspots[0].name == "B"
    assert cfg.hotspots[1].password is None  # rely on an existing Windows profile


@pytest.mark.parametrize(
    "text",
    [
        '[[hotspots]]\nname = "x"',  # missing ssid
        '[[hotspots]]\nssid = "A"\n[[hotspots]]\nssid = "A"',  # duplicate: ambiguous connect target
        '[[hotspots]]\nssid = "A"\npassword = "short"',  # WPA2 rejects <8 chars; fail at load, not at connect
        "poll_interval_sec = 1",  # would queue scans back-to-back
        # two "mine" hotspots: the reminder would not know which one is the user's own
        '[[hotspots]]\nssid = "A"\nmine = true\n[[hotspots]]\nssid = "B"\nmine = true',
    ],
)
def test_invalid_config_is_rejected(text):
    with pytest.raises(ConfigError):
        parse_config(text)


def test_mine_flag_parsed():
    cfg = parse_config('[[hotspots]]\nname = "Owner"\nssid = "MyHotspot"\nmine = true\n[[hotspots]]\nssid = "B"')
    assert cfg.hotspots[0].mine is True
    assert cfg.hotspots[1].mine is False


# --- status merging ---------------------------------------------------------


def test_build_statuses_distinguishes_connected_visible_missing():
    hs = [Hotspot("a", "A"), Hotspot("b", "B"), Hotspot("c", "C")]
    visible = [VisibleNetwork("A", 90), VisibleNetwork("B", 40), VisibleNetwork("Other", 99)]
    st = build_statuses(hs, visible, current_ssid="A")
    assert [s.state for s in st] == [State.CONNECTED, State.VISIBLE, State.MISSING]
    assert st[1].signal == 40
    # Unconfigured networks never show up in the menu.
    assert len(st) == 3


def test_connected_but_not_in_scan_is_still_connected():
    # Scan lists can momentarily omit the current network; don't show it as missing.
    st = build_statuses([Hotspot("a", "A")], [], current_ssid="A")
    assert st[0].state is State.CONNECTED


# --- tray presentation ------------------------------------------------------


def test_missing_label_invites_manual_attempt():
    # Missing hotspots stay clickable: iPhones may answer a directed probe while hidden.
    s = monitor_mod.HotspotStatus(Hotspot("小明", "A"), State.MISSING, None)
    assert "嘗試連線" in status_label(s)


# --- profile XML ------------------------------------------------------------


def test_profile_xml_escapes_password_and_keeps_utf8_ssid():
    ssid, pw = "小明的 iPhone", 'a&b<c>"d\'e'
    root = ET.fromstring(build_profile_xml(ssid, pw))
    assert root.findtext(".//w:keyMaterial", namespaces=NS) == pw
    # hex is what Windows matches on; must be the UTF-8 bytes phones broadcast.
    assert bytes.fromhex(root.findtext(".//w:SSID/w:hex", namespaces=NS)).decode() == ssid


def test_profile_is_manual_and_reaches_hidden_hotspots():
    root = ET.fromstring(build_profile_xml("A", "12345678"))
    # manual: Windows must not auto-switch behind the user's back.
    assert root.findtext("w:connectionMode", namespaces=NS) == "manual"
    # nonBroadcast: Windows probes by name, reaching iPhones that stopped beaconing.
    assert root.findtext(".//w:nonBroadcast", namespaces=NS) == "true"


# --- connect flow -----------------------------------------------------------


class FakeBackend:
    def __init__(self, joins: bool):
        self.joins = joins
        self.current: str | None = "Office"
        self.profiles: dict[str, str] = {}

    def scan(self, directed_ssids):
        return []

    def current_ssid(self):
        return self.current

    def ensure_profile(self, ssid, password):
        self.profiles[ssid] = password

    def connect(self, ssid):
        if self.joins:
            self.current = ssid


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(monitor_mod, "CONNECT_TIMEOUT_SEC", 2)
    monkeypatch.setattr(monitor_mod.time, "sleep", lambda _s: None)


def test_connect_writes_profile_and_confirms(fast):
    b = FakeBackend(joins=True)
    m = Monitor(b, parse_config(""), on_update=lambda s: None)
    ok, _ = m.connect(Hotspot("小明", "A", "12345678"))
    assert ok
    assert b.profiles == {"A": "12345678"}


def test_connect_reports_failure_when_never_joined(fast, monkeypatch):
    # WlanConnect returning success only means "request accepted"; we must verify.
    clock = iter(range(100))
    monkeypatch.setattr(monitor_mod.time, "monotonic", lambda: next(clock))
    b = FakeBackend(joins=False)
    m = Monitor(b, parse_config(""), on_update=lambda s: None)
    ok, msg = m.connect(Hotspot("小明", "A"))
    assert not ok
    assert "小明" in msg


# --- daily reminder ---------------------------------------------------------


def _status(name, ssid, state, mine=False):
    return HotspotStatus(Hotspot(name, ssid, mine=mine), state, None)


def test_reminder_silent_when_already_on_my_own():
    # A local user already on their own hotspot needs no reminder.
    statuses = [
        _status("Owner", "MyHotspot", State.CONNECTED, mine=True),
        _status("Colleague", "SharedHotspot", State.VISIBLE),
    ]
    assert daily.local_reminder(MODE_LOCAL, statuses, current_ssid="MyHotspot") is None


def test_reminder_nudges_switch_when_on_someone_else_but_mine_is_available():
    # Visibility does not replace checking which hotspot is connected.
    statuses = [
        _status("Owner", "MyHotspot", State.VISIBLE, mine=True),
        _status("Colleague", "SharedHotspot", State.CONNECTED),
    ]
    msg = daily.local_reminder(MODE_LOCAL, statuses, current_ssid="SharedHotspot")
    assert msg is not None
    assert "Owner" in msg and "Colleague" in msg


def test_reminder_says_turn_on_when_on_someone_else_and_mine_undetected():
    statuses = [
        _status("Owner", "MyHotspot", State.MISSING, mine=True),
        _status("Colleague", "SharedHotspot", State.CONNECTED),
    ]
    msg = daily.local_reminder(MODE_LOCAL, statuses, current_ssid="SharedHotspot")
    assert msg is not None
    assert "Owner" in msg and "Colleague" in msg


def test_reminder_silent_in_remote_mode_even_if_not_on_my_own():
    # Remote mode suppresses connection reminders.
    statuses = [_status("Owner", "MyHotspot", State.VISIBLE, mine=True)]
    assert daily.local_reminder(MODE_REMOTE, statuses, current_ssid="SharedHotspot") is None


def test_reminder_silent_when_no_hotspot_marked_mine():
    statuses = [_status("Colleague", "SharedHotspot", State.MISSING)]
    assert daily.local_reminder(MODE_LOCAL, statuses, current_ssid=None) is None


def test_mode_prompt_is_once_per_day():
    assert daily.should_prompt_mode("", "2026-12-02") is True
    assert daily.should_prompt_mode("2026-12-01", "2026-12-02") is True
    assert daily.should_prompt_mode("2026-12-02", "2026-12-02") is False


def test_state_roundtrip_and_bad_mode_defaults_local(tmp_path):
    p = tmp_path / "state.json"
    save_state(p, AppState(mode=MODE_REMOTE, last_prompt_date="2026-12-02"))
    assert load_state(p) == AppState(mode=MODE_REMOTE, last_prompt_date="2026-12-02")
    p.write_text('{"mode": "garbage"}', encoding="utf-8")
    assert load_state(p).mode == MODE_LOCAL  # invalid modes fall back to local
    assert load_state(tmp_path / "missing.json") == AppState()  # first run
