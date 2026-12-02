"""Read saved profiles without disclosing encrypted material or unrelated keys."""

import pytest

from our_wifi.backend.windows import WindowsWifiBackend, build_profile_xml, profile_password


def test_profile_password_decodes_xml_special_characters():
    password = 'test&only<>"pass'
    assert profile_password(build_profile_xml("Synthetic", password)) == password


def test_encrypted_key_is_not_exported_as_a_password():
    xml = build_profile_xml("Synthetic", "test-only-password").replace(
        "<protected>false</protected>", "<protected>true</protected>"
    )
    with pytest.raises(PermissionError):
        profile_password(xml)


def test_no_shared_key_returns_no_password():
    assert profile_password("<WLANProfile />") is None


def test_malformed_profile_error_does_not_include_xml_contents():
    with pytest.raises(ValueError) as error:
        profile_password("<profile>secret-text")
    assert "secret-text" not in str(error.value)


def test_renamed_profile_is_matched_by_ssid_before_reading_plaintext():
    backend = object.__new__(WindowsWifiBackend)
    backend._profile_names = lambda: ["Unrelated", "Saved alias"]
    calls = []

    def read(name, *, plaintext=False):
        calls.append((name, plaintext))
        ssid = "Target" if name == "Saved alias" else "Other"
        return build_profile_xml(ssid, "test-only-password")

    backend._read_profile = read
    assert backend.get_saved_password("Target") == "test-only-password"
    assert [name for name, plaintext in calls if plaintext] == ["Saved alias"]


def test_unregistered_profile_does_not_request_plaintext():
    backend = object.__new__(WindowsWifiBackend)
    backend._profile_names = lambda: ["Other"]
    calls = []

    def read(name, *, plaintext=False):
        calls.append(plaintext)
        return build_profile_xml("Other", "test-only-password")

    backend._read_profile = read
    assert backend.get_saved_password("Missing") is None
    assert calls == [False]
