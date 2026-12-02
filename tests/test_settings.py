"""Verify settings persistence and safe sharing without using real WiFi profiles."""

import json

import pytest

from our_wifi import config as config_module
from our_wifi.config import (
    Config, ConfigError, Hotspot, export_hotspots, import_hotspots,
    load_config, parse_config, save_config, serialize_config,
    resolve_export_passwords,
)


def test_configuration_round_trip_preserves_order_and_escaped_values(tmp_path):
    config = Config([
        Hotspot('我的「手機」', 'Phone "A"', 'a"bc\\def\n', True),
        Hotspot("同事", "Phone B"),
    ], 45)
    path = tmp_path / "config.toml"
    save_config(path, config)
    assert load_config(path) == config


def test_export_excludes_credentials_and_personal_ownership():
    shared = json.loads(export_hotspots(Config([Hotspot("同事", "Phone", "test-only-password", True)])))
    assert shared == {"version": 1, "hotspots": [{"name": "同事", "ssid": "Phone"}]}


def test_import_retains_only_matching_local_credentials_and_ownership():
    local = Config([Hotspot("我的", "Phone", "test-only-password", True), Hotspot("Old", "Old")], 60)
    shared = json.dumps({"version": 1, "hotspots": [
        {"name": "別人的", "ssid": "Other", "password": "ignored-secret", "mine": True},
        {"name": "新顯示名稱", "ssid": "Phone"},
    ]})
    result = import_hotspots(shared, local)
    assert result == Config([
        Hotspot("別人的", "Other"), Hotspot("新顯示名稱", "Phone", "test-only-password", True),
    ], 60)
    assert local.hotspots[0].name == "我的"


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"version": 2}', '{"version": 1, "hotspots": {}}',
    '{"version": 1, "hotspots": [3]}',
    '{"version": 1, "hotspots": [{"ssid": "A"}, {"ssid": "A"}]}',
])
def test_invalid_shared_list_is_rejected(text):
    with pytest.raises(ConfigError):
        import_hotspots(text, Config())


@pytest.mark.parametrize("text", [
    '[[hotspots]]\nssid = "A"\nmine = "false"',
    '[[hotspots]]\nssid = "A"\npassword = 12345678',
    '[[hotspots]]\nssid = "A"\nname = 1',
    '[[hotspots]]\nssid = "' + "中" * 11 + '"',
    'hotspots = [1]', 'poll_interval_sec = true',
])
def test_settings_validation_rejects_ambiguous_values(text):
    with pytest.raises(ConfigError):
        parse_config(text)


def test_failed_config_save_keeps_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    original = Config([Hotspot("Phone", "Phone")])
    save_config(path, original)

    def fail(*args):
        raise OSError("Write failed")

    monkeypatch.setattr(config_module.os, "replace", fail)
    with pytest.raises(OSError):
        save_config(path, Config())
    assert load_config(path) == original
    assert list(tmp_path.iterdir()) == [path]


def test_serialization_checks_duplicate_ownership():
    with pytest.raises(ConfigError):
        serialize_config(Config([Hotspot("A", "A", mine=True), Hotspot("B", "B", mine=True)]))


def test_password_export_round_trips_to_another_user_without_ownership():
    original = Config([Hotspot("Owner", "Phone", "test-only-password", True)])
    text = export_hotspots(original, include_passwords=True)
    shared = json.loads(text)
    assert shared["version"] == 2
    assert shared["hotspots"][0]["password"] == "test-only-password"
    assert "mine" not in shared["hotspots"][0]
    assert import_hotspots(text, Config()).hotspots == [Hotspot("Owner", "Phone", "test-only-password")]


def test_imported_password_updates_credentials_but_keeps_local_ownership():
    current = Config([Hotspot("Local", "Phone", "old-password", True)])
    text = export_hotspots(Config([Hotspot("Shared", "Phone", "new-password")]), include_passwords=True)
    assert import_hotspots(text, current).hotspots == [Hotspot("Shared", "Phone", "new-password", True)]


def test_saved_password_resolution_reads_only_registered_missing_entries():
    calls = []
    current = Config([Hotspot("Entered", "A", "test-only-password"), Hotspot("Saved", "B", mine=True)])

    def reader(ssid):
        calls.append(ssid)
        return "saved-password"

    result = resolve_export_passwords(current, reader)
    assert calls == ["B"]
    assert result.hotspots[1].password == "saved-password"
    assert result.hotspots[1].mine
    assert current.hotspots[1].password is None


def test_missing_password_prevents_incomplete_password_export():
    with pytest.raises(ConfigError, match="Unknown"):
        export_hotspots(Config([Hotspot("Unknown", "A")]), include_passwords=True)
    with pytest.raises(ConfigError, match="Unknown"):
        resolve_export_passwords(Config([Hotspot("Unknown", "A")]), lambda ssid: None)


def test_permission_errors_report_missing_network_without_exposing_error_detail():
    def reader(ssid):
        raise PermissionError("sensitive internal error")

    with pytest.raises(ConfigError, match="Unknown") as error:
        resolve_export_passwords(Config([Hotspot("Unknown", "A")]), reader)
    assert "sensitive internal error" not in str(error.value)


@pytest.mark.parametrize("password", [None, 12345678, "short", ""])
def test_import_rejects_invalid_passwords(password):
    text = json.dumps({"version": 2, "hotspots": [{"ssid": "A", "password": password}]})
    with pytest.raises(ConfigError):
        import_hotspots(text, Config())
