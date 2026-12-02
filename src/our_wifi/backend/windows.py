"""Windows WiFi backend using the Native WiFi API (wlanapi.dll) via ctypes.

wlanapi is used instead of parsing ``netsh`` output because netsh output is
localized (e.g. Chinese on zh-TW Windows) and its encoding is unreliable.
"""

from __future__ import annotations

import ctypes
import logging
import time
import xml.etree.ElementTree as ET
from ctypes import POINTER, Structure, byref, c_ubyte, c_ulong, c_ushort, c_void_p, c_wchar, c_wchar_p
from ctypes.wintypes import BOOL, DWORD, HANDLE
from xml.sax.saxutils import escape

from our_wifi.backend import VisibleNetwork

log = logging.getLogger(__name__)

# Drivers are required to finish a scan within 4 seconds.
SCAN_WAIT_SEC = 4.0

ERROR_SUCCESS = 0
ERROR_INVALID_STATE = 5023  # returned when querying the connection while disconnected

WLAN_CLIENT_VERSION_VISTA = 2
WLAN_INTF_OPCODE_CURRENT_CONNECTION = 7
WLAN_INTERFACE_STATE_CONNECTED = 1
WLAN_CONNECTION_MODE_PROFILE = 0
DOT11_BSS_TYPE_INFRASTRUCTURE = 1
WLAN_PROFILE_GET_PLAINTEXT_KEY = 4


class GUID(Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort), ("Data4", c_ubyte * 8)]


class WLAN_INTERFACE_INFO(Structure):
    _fields_ = [("InterfaceGuid", GUID), ("strInterfaceDescription", c_wchar * 256), ("isState", DWORD)]


class WLAN_INTERFACE_INFO_LIST(Structure):
    _fields_ = [("dwNumberOfItems", DWORD), ("dwIndex", DWORD), ("InterfaceInfo", WLAN_INTERFACE_INFO * 1)]


class WLAN_PROFILE_INFO(Structure):
    _fields_ = [("strProfileName", c_wchar * 256), ("dwFlags", DWORD)]


class WLAN_PROFILE_INFO_LIST(Structure):
    _fields_ = [("dwNumberOfItems", DWORD), ("dwIndex", DWORD), ("ProfileInfo", WLAN_PROFILE_INFO * 1)]


class DOT11_SSID(Structure):
    _fields_ = [("uSSIDLength", c_ulong), ("ucSSID", c_ubyte * 32)]


class WLAN_AVAILABLE_NETWORK(Structure):
    _fields_ = [
        ("strProfileName", c_wchar * 256),
        ("dot11Ssid", DOT11_SSID),
        ("dot11BssType", DWORD),
        ("uNumberOfBssids", c_ulong),
        ("bNetworkConnectable", BOOL),
        ("wlanNotConnectableReason", DWORD),
        ("uNumberOfPhyTypes", c_ulong),
        ("dot11PhyTypes", DWORD * 8),
        ("bMorePhyTypes", BOOL),
        ("wlanSignalQuality", c_ulong),
        ("bSecurityEnabled", BOOL),
        ("dot11DefaultAuthAlgorithm", DWORD),
        ("dot11DefaultCipherAlgorithm", DWORD),
        ("dwFlags", DWORD),
        ("dwReserved", DWORD),
    ]


class WLAN_AVAILABLE_NETWORK_LIST(Structure):
    _fields_ = [("dwNumberOfItems", DWORD), ("dwIndex", DWORD), ("Network", WLAN_AVAILABLE_NETWORK * 1)]


class WLAN_ASSOCIATION_ATTRIBUTES(Structure):
    _fields_ = [
        ("dot11Ssid", DOT11_SSID),
        ("dot11BssType", DWORD),
        ("dot11Bssid", c_ubyte * 6),
        ("dot11PhyType", DWORD),
        ("uDot11PhyIndex", c_ulong),
        ("wlanSignalQuality", c_ulong),
        ("ulRxRate", c_ulong),
        ("ulTxRate", c_ulong),
    ]


class WLAN_CONNECTION_ATTRIBUTES(Structure):
    # Trailing wlanSecurityAttributes omitted: we only read leading fields.
    _fields_ = [
        ("isState", DWORD),
        ("wlanConnectionMode", DWORD),
        ("strProfileName", c_wchar * 256),
        ("wlanAssociationAttributes", WLAN_ASSOCIATION_ATTRIBUTES),
    ]


class WLAN_CONNECTION_PARAMETERS(Structure):
    _fields_ = [
        ("wlanConnectionMode", DWORD),
        ("strProfile", c_wchar_p),
        ("pDot11Ssid", POINTER(DOT11_SSID)),
        ("pDesiredBssidList", c_void_p),
        ("dot11BssType", DWORD),
        ("dwFlags", DWORD),
    ]


def _decode_ssid(s: DOT11_SSID) -> str:
    return bytes(s.ucSSID[: s.uSSIDLength]).decode("utf-8", errors="replace")


def _encode_ssid(ssid: str) -> DOT11_SSID:
    raw = ssid.encode("utf-8")
    if len(raw) > 32:
        raise ValueError(f"SSID longer than 32 bytes: {ssid!r}")
    s = DOT11_SSID()
    s.uSSIDLength = len(raw)
    s.ucSSID[: len(raw)] = raw
    return s


def build_profile_xml(ssid: str, password: str) -> str:
    """WPA2-Personal profile: manual connect, allowed to reach non-broadcasting SSIDs.

    ``connectionMode=manual`` keeps Windows from auto-switching (the tool is
    manual-switch only). ``nonBroadcast=true`` makes Windows probe the SSID by
    name, which reaches hotspots that stopped sending beacons.
    """
    if not 8 <= len(password) <= 63:
        raise ValueError(f"WPA2 password for {ssid!r} must be 8-63 characters")
    ssid_hex = ssid.encode("utf-8").hex().upper()
    return f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
  <name>{escape(ssid)}</name>
  <SSIDConfig>
    <SSID><hex>{ssid_hex}</hex><name>{escape(ssid)}</name></SSID>
    <nonBroadcast>true</nonBroadcast>
  </SSIDConfig>
  <connectionType>ESS</connectionType>
  <connectionMode>manual</connectionMode>
  <MSM>
    <security>
      <authEncryption>
        <authentication>WPA2PSK</authentication>
        <encryption>AES</encryption>
        <useOneX>false</useOneX>
      </authEncryption>
      <sharedKey>
        <keyType>passPhrase</keyType>
        <protected>false</protected>
        <keyMaterial>{escape(password)}</keyMaterial>
      </sharedKey>
    </security>
  </MSM>
</WLANProfile>"""


class WlanError(OSError):
    pass


def _check(rc: int, what: str) -> None:
    if rc != ERROR_SUCCESS:
        raise WlanError(rc, f"{what} failed: {ctypes.FormatError(rc)} (code {rc})")


def profile_password(xml: str) -> str | None:
    """Return a clear shared key, rejecting encrypted or unsupported key material."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise ValueError("Windows WiFi 設定格式錯誤") from None
    shared = root.find(".//{*}sharedKey")
    if shared is None:
        return None
    if shared.findtext("{*}protected") != "false":
        raise PermissionError("Windows 不允許讀取此熱點密碼，請在設定手動填入")
    key = shared.findtext("{*}keyMaterial")
    if shared.findtext("{*}keyType") != "passPhrase" or not key or not 8 <= len(key) <= 63:
        raise ValueError("此網路的密碼格式目前不支援匯出")
    return key


class WindowsWifiBackend:
    def __init__(self) -> None:
        self._api = ctypes.WinDLL("wlanapi.dll")
        self._api.WlanGetProfile.argtypes = [
            HANDLE, POINTER(GUID), c_wchar_p, c_void_p,
            POINTER(c_void_p), POINTER(DWORD), POINTER(DWORD),
        ]
        self._api.WlanGetProfile.restype = DWORD
        self._handle = HANDLE()
        negotiated = DWORD()
        _check(
            self._api.WlanOpenHandle(WLAN_CLIENT_VERSION_VISTA, None, byref(negotiated), byref(self._handle)),
            "WlanOpenHandle",
        )
        try:
            self._guid = self._first_interface_guid()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._handle:
            self._api.WlanCloseHandle(self._handle, None)
            self._handle = HANDLE()

    def _profile_names(self) -> list[str]:
        profiles = POINTER(WLAN_PROFILE_INFO_LIST)()
        _check(self._api.WlanGetProfileList(
            self._handle, byref(self._guid), None, byref(profiles)
        ), "WlanGetProfileList")
        try:
            count = profiles.contents.dwNumberOfItems
            items = ctypes.cast(profiles.contents.ProfileInfo, POINTER(WLAN_PROFILE_INFO * count)).contents
            return [str(item.strProfileName) for item in items]
        finally:
            self._api.WlanFreeMemory(profiles)

    def _read_profile(self, name: str, *, plaintext: bool = False) -> str:
        xml = c_void_p()
        flags = DWORD(WLAN_PROFILE_GET_PLAINTEXT_KEY if plaintext else 0)
        access = DWORD()
        _check(self._api.WlanGetProfile(
            self._handle, byref(self._guid), name, None,
            byref(xml), byref(flags), byref(access),
        ), "WlanGetProfile")
        try:
            return ctypes.wstring_at(xml)
        finally:
            self._api.WlanFreeMemory(xml)

    def get_saved_password(self, ssid: str) -> str | None:
        names = self._profile_names()
        if ssid in names:
            names.remove(ssid)
            names.insert(0, ssid)
        for name in names:
            try:
                root = ET.fromstring(self._read_profile(name))
            except (OSError, ET.ParseError):
                continue
            encoded = root.findtext(".//{*}SSID/{*}hex")
            if encoded:
                try:
                    matches = bytes.fromhex(encoded) == ssid.encode("utf-8")
                except ValueError:
                    matches = False
            else:
                matches = root.findtext(".//{*}SSID/{*}name") == ssid
            if matches:
                return profile_password(self._read_profile(name, plaintext=True))
        return None

    def _first_interface_guid(self) -> GUID:
        plist = POINTER(WLAN_INTERFACE_INFO_LIST)()
        _check(self._api.WlanEnumInterfaces(self._handle, None, byref(plist)), "WlanEnumInterfaces")
        try:
            if plist.contents.dwNumberOfItems == 0:
                raise WlanError(0, "No WiFi interface found")
            # Copy out before WlanFreeMemory releases the list.
            return GUID.from_buffer_copy(plist.contents.InterfaceInfo[0].InterfaceGuid)
        finally:
            self._api.WlanFreeMemory(plist)

    def _trigger_scan(self, ssid: str | None) -> None:
        dot11 = byref(_encode_ssid(ssid)) if ssid else None
        rc = self._api.WlanScan(self._handle, byref(self._guid), dot11, None, None)
        if rc != ERROR_SUCCESS:
            # A failed trigger only means staler results; keep going but leave a trace.
            log.warning("WlanScan(%r) failed: %s (code %d)", ssid, ctypes.FormatError(rc), rc)

    def _available(self) -> list[VisibleNetwork]:
        plist = POINTER(WLAN_AVAILABLE_NETWORK_LIST)()
        _check(
            self._api.WlanGetAvailableNetworkList(self._handle, byref(self._guid), 0, None, byref(plist)),
            "WlanGetAvailableNetworkList",
        )
        try:
            n = plist.contents.dwNumberOfItems
            arr = ctypes.cast(plist.contents.Network, POINTER(WLAN_AVAILABLE_NETWORK * n)).contents
            best: dict[str, int] = {}
            for net in arr:
                ssid = _decode_ssid(net.dot11Ssid)
                if ssid:
                    best[ssid] = max(best.get(ssid, 0), int(net.wlanSignalQuality))
            return [VisibleNetwork(s, q) for s, q in best.items()]
        finally:
            self._api.WlanFreeMemory(plist)

    def scan(self, directed_ssids: list[str]) -> list[VisibleNetwork]:
        self._trigger_scan(None)
        time.sleep(SCAN_WAIT_SEC)
        visible = self._available()
        seen = {n.ssid for n in visible}
        missing = [s for s in directed_ssids if s not in seen]
        if not missing:
            return visible
        for ssid in missing:
            self._trigger_scan(ssid)
            time.sleep(0.5)
        time.sleep(SCAN_WAIT_SEC)
        return self._available()

    def current_ssid(self) -> str | None:
        size = DWORD()
        pdata = POINTER(WLAN_CONNECTION_ATTRIBUTES)()
        rc = self._api.WlanQueryInterface(
            self._handle,
            byref(self._guid),
            WLAN_INTF_OPCODE_CURRENT_CONNECTION,
            None,
            byref(size),
            byref(pdata),
            None,
        )
        if rc == ERROR_INVALID_STATE:
            return None
        _check(rc, "WlanQueryInterface")
        try:
            attrs = pdata.contents
            if attrs.isState != WLAN_INTERFACE_STATE_CONNECTED:
                return None
            return _decode_ssid(attrs.wlanAssociationAttributes.dot11Ssid)
        finally:
            self._api.WlanFreeMemory(pdata)

    def ensure_profile(self, ssid: str, password: str) -> None:
        reason = DWORD()
        rc = self._api.WlanSetProfile(
            self._handle,
            byref(self._guid),
            0,
            c_wchar_p(build_profile_xml(ssid, password)),
            None,
            True,
            None,
            byref(reason),
        )
        _check(rc, f"WlanSetProfile({ssid!r}, reason={reason.value})")

    def connect(self, ssid: str) -> None:
        params = WLAN_CONNECTION_PARAMETERS()
        params.wlanConnectionMode = WLAN_CONNECTION_MODE_PROFILE
        params.strProfile = ssid
        params.pDot11Ssid = None
        params.pDesiredBssidList = None
        params.dot11BssType = DOT11_BSS_TYPE_INFRASTRUCTURE
        params.dwFlags = 0
        _check(self._api.WlanConnect(self._handle, byref(self._guid), byref(params), None), f"WlanConnect({ssid!r})")
