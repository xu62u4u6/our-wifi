"""Verify daily reminders through the tray controller without desktop popups."""

from datetime import date, timedelta
from types import SimpleNamespace
import threading

import pytest

from our_wifi import state as state_module, tray
from our_wifi.config import Hotspot
from our_wifi.monitor import Snapshot, build_statuses
from our_wifi.state import MODE_LOCAL, MODE_REMOTE, State, load_state, save_state


def snapshot(current: str | None, error: str | None = None) -> Snapshot:
    hotspots = [Hotspot("My phone", "MyHotspot", mine=True), Hotspot("Colleague", "SharedHotspot")]
    return Snapshot(build_statuses(hotspots, [], current), current, error)


@pytest.fixture
def app(tmp_path, monkeypatch):
    notifications = []
    icon = SimpleNamespace(
        notify=lambda *args: notifications.append(args),
        update_menu=lambda: None,
    )
    monkeypatch.setattr(tray.pystray, "Icon", lambda *args, **kwargs: icon)
    monitor = SimpleNamespace(scan_now=lambda: None, snapshot=snapshot("MyHotspot"))
    instance = tray.TrayApp(lambda callback: monitor, tmp_path / "state.json")
    instance.state.last_prompt_date = date.today().isoformat()
    instance.notifications = notifications
    return instance


def test_own_connection_does_not_consume_later_reminder(app):
    app._run_daily(snapshot("MyHotspot"))
    assert app.state.last_reminded_date == ""
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1
    assert "Colleague" in app.notifications[0][0]
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1


def test_reminder_survives_restart(app):
    app._run_daily(snapshot("SharedHotspot"))
    app.state = load_state(app._state_path)
    app._run_daily(snapshot(None))
    assert len(app.notifications) == 1


def test_remote_does_not_consume_local_reminder(app):
    app._set_mode(MODE_REMOTE)
    app._run_daily(snapshot("SharedHotspot"))
    assert not app.notifications
    app._set_mode(MODE_LOCAL)
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1
    app._set_mode(MODE_REMOTE)
    app._set_mode(MODE_LOCAL)
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1


def test_scan_error_and_connection_in_progress_do_not_consume_reminder(app):
    app._run_daily(snapshot("SharedHotspot", error="Access denied"))
    with app._connecting:
        app._run_daily(snapshot("SharedHotspot"))
    assert app.state.last_reminded_date == ""
    assert not app.notifications
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1


def test_new_day_prompts_then_waits_for_fresh_snapshot(app, monkeypatch):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    app.state = State(MODE_REMOTE, yesterday, yesterday)
    prompts = []
    monkeypatch.setattr(app, "_ask_mode", lambda: prompts.append(True) or MODE_LOCAL)
    app._run_daily(snapshot("SharedHotspot"))
    assert prompts == [True]
    assert not app.notifications
    # The user switched to their own network while the mode dialog was open.
    app._run_daily(snapshot("MyHotspot"))
    assert not app.notifications
    app._run_daily(snapshot("SharedHotspot"))
    assert len(app.notifications) == 1
    assert prompts == [True]


def test_manual_mode_choice_counts_as_todays_choice(app, monkeypatch):
    app.state.last_prompt_date = ""
    monkeypatch.setattr(app, "_ask_mode", lambda: pytest.fail("Already chosen today"))
    app._set_mode(MODE_REMOTE)
    app._run_daily(snapshot("SharedHotspot"))
    assert load_state(app._state_path).mode == MODE_REMOTE
    assert not app.notifications


def test_own_hotspot_button_requires_click_even_when_not_visible(app, monkeypatch):
    app.monitor.snapshot = snapshot("SharedHotspot")
    requested = []
    monkeypatch.setattr(
        app, "_make_connect_action", lambda status: lambda: requested.append(status.hotspot.ssid)
    )
    items = list(app._menu_items())
    button = items[0]
    assert "切回我的熱點" in button.text
    assert button.enabled
    assert requested == []
    button(app.icon)
    assert requested == ["MyHotspot"]
    app.monitor.snapshot = snapshot("MyHotspot")
    assert not list(app._menu_items())[0].enabled


@pytest.mark.parametrize("text", ['[]', 'null', '{"mode": "local"}'])
def test_old_or_invalid_state_is_compatible(tmp_path, text):
    path = tmp_path / "state.json"
    path.write_text(text, encoding="utf-8")
    assert load_state(path) == State()
    save_state(path, load_state(path))
    assert load_state(path).last_reminded_date == ""


def test_failed_atomic_save_preserves_previous_state(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    previous = State(MODE_REMOTE, "2026-12-02", "2026-12-02")
    save_state(path, previous)

    def fail_replace(*args):
        raise OSError("Disk unavailable")

    monkeypatch.setattr(state_module.os, "replace", fail_replace)
    with pytest.raises(OSError):
        save_state(path, State())
    assert load_state(path) == previous
    assert list(tmp_path.iterdir()) == [path]


def test_concurrent_mode_change_preserves_reminder_date(app, monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    changing = threading.Event()
    errors = []
    original_save = tray.save_state

    def blocked_save(path, value):
        if threading.current_thread().name == "reminder-test":
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Mode change did not release save")
        original_save(path, value)

    def capture(action):
        try:
            action()
        except BaseException as error:
            errors.append(error)

    def change_mode():
        changing.set()
        app._set_mode(MODE_REMOTE)

    monkeypatch.setattr(tray, "save_state", blocked_save)
    reminder = threading.Thread(
        target=lambda: capture(lambda: app._run_daily(snapshot("SharedHotspot"))),
        name="reminder-test",
    )
    changer = threading.Thread(target=lambda: capture(change_mode))
    reminder.start()
    try:
        assert entered.wait(5)
        changer.start()
        assert changing.wait(5)
    finally:
        release.set()
        reminder.join(5)
        if changer.ident is not None:
            changer.join(5)
    assert not reminder.is_alive() and not changer.is_alive()
    assert not errors
    saved = load_state(app._state_path)
    assert saved.mode == MODE_REMOTE
    assert saved.last_reminded_date == date.today().isoformat()
