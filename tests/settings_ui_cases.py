"""Native UI cases, each invoked in a separate process by test_settings_ui.py."""

import tkinter as tk
import json
from types import SimpleNamespace

import pytest

from our_wifi import settings
from our_wifi.config import Config, Hotspot, load_config, save_config


@pytest.fixture
def window(tmp_path):
    path = tmp_path / "config.toml"
    save_config(path, Config([Hotspot("My phone", "Phone", mine=True), Hotspot("Coworker", "Other")]))
    app = settings.SettingsWindow(path)
    app.withdraw()
    app.update_idletasks()
    yield app
    try:
        app.destroy()
    except tk.TclError:
        pass


def test_ownership_and_reorder_apply_only_after_save(window):
    window.tree.selection_set("1")
    window._mark_mine()
    window._move(-1)
    assert load_config(window.path).hotspots[0].ssid == "Phone"
    window.interval.set("45")
    window._save()
    assert window.saved
    assert load_config(window.path) == Config([
        Hotspot("Coworker", "Other", mine=True), Hotspot("My phone", "Phone"),
    ], 45)


def test_cancel_discards_changes(window, monkeypatch):
    monkeypatch.setattr(settings.messagebox, "askyesno", lambda *args, **kwargs: True)
    window._update_hotspot(Hotspot("New", "New"))
    window._close()
    assert not window.saved
    assert len(load_config(window.path).hotspots) == 2


def test_duplicate_does_not_remove_existing_ownership(window):
    with pytest.raises(ValueError):
        window._update_hotspot(Hotspot("Duplicate", "Other", mine=True))
    assert window.hotspots[0].mine


def test_hotspot_editor_validates_before_accepting(window, monkeypatch):
    errors = []
    monkeypatch.setattr(settings.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    editor = settings.HotspotEditor(window)
    editor.withdraw()
    editor.ssid.set("New")
    editor.password.set("short")
    editor._accept()
    assert editor.result is None and errors
    editor.password.set("12345678")
    editor.name.set("New phone")
    editor.mine.set(True)
    editor._accept()
    assert editor.result == Hotspot("New phone", "New", "12345678", True)


def test_invalid_interval_does_not_save(window, monkeypatch):
    errors = []
    monkeypatch.setattr(settings.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    window.interval.set("1")
    window._save()
    assert not window.saved and errors
    assert load_config(window.path).poll_interval_sec == 30


def test_external_changes_are_preserved(window, monkeypatch):
    errors = []
    monkeypatch.setattr(settings.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    changed = Config([Hotspot("External", "External")])
    save_config(window.path, changed)
    window._save()
    assert not window.saved and errors
    assert load_config(window.path) == changed


def test_import_export_through_settings_widgets(window, tmp_path, monkeypatch):
    window.include_passwords.set(False)
    filename = tmp_path / "shared.json"
    monkeypatch.setattr(settings.filedialog, "asksaveasfilename", lambda **kwargs: str(filename))
    window._export()
    window.hotspots = []
    monkeypatch.setattr(settings.filedialog, "askopenfilename", lambda **kwargs: str(filename))
    monkeypatch.setattr(settings.messagebox, "askyesno", lambda *args, **kwargs: True)
    window._import()
    assert [h.ssid for h in window.hotspots] == ["Phone", "Other"]
    assert not any(h.mine for h in window.hotspots)
    window.tree.selection_set("0")
    window._mark_mine()
    window._save()
    assert load_config(window.path).hotspots[0].mine


def test_password_export_reads_saved_keys_and_keeps_sender_state(window, tmp_path, monkeypatch):
    filename = tmp_path / "shared.json"
    calls = []
    closed = []
    backend = SimpleNamespace(
        get_saved_password=lambda ssid: calls.append(ssid) or "test-only-password",
        close=lambda: closed.append(True),
    )
    monkeypatch.setattr(settings, "get_backend", lambda: backend)
    monkeypatch.setattr(settings.filedialog, "asksaveasfilename", lambda **kwargs: str(filename))
    window._export()
    data = json.loads(filename.read_text(encoding="utf-8"))
    assert data["version"] == 2
    assert [row["password"] for row in data["hotspots"]] == ["test-only-password"] * 2
    assert calls == ["Phone", "Other"] and closed == [True]
    assert all(h.password is None for h in window.hotspots)
    assert all(h.password is None for h in load_config(window.path).hotspots)


def test_cancel_export_never_reads_saved_credentials(window, monkeypatch):
    monkeypatch.setattr(settings.filedialog, "asksaveasfilename", lambda **kwargs: "")
    monkeypatch.setattr(settings, "get_backend", lambda: pytest.fail("Cancelled export must not read credentials"))
    window._export()


def test_missing_password_does_not_write_partial_export(window, tmp_path, monkeypatch):
    filename = tmp_path / "shared.json"
    errors = []
    backend = SimpleNamespace(get_saved_password=lambda ssid: None, close=lambda: None)
    monkeypatch.setattr(settings, "get_backend", lambda: backend)
    monkeypatch.setattr(settings.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    monkeypatch.setattr(settings.filedialog, "asksaveasfilename", lambda **kwargs: str(filename))
    window._export()
    assert errors and not filename.exists()
