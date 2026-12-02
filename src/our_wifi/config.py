"""User configuration stored as TOML in the per-user app data folder."""

from __future__ import annotations

import os
import json
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_POLL_INTERVAL_SEC = 30
MIN_POLL_INTERVAL_SEC = 10  # each scan takes ~4-9 s; shorter intervals just queue scans

TEMPLATE = """\
# 「我們的」WiFi 設定檔
# 熱點順序 = 選單顯示順序。存檔後在選單按「重新載入設定」。

# 輪巡間隔（秒）
poll_interval_sec = 30

# 每個熱點一段 [[hotspots]]
# name     : 選單顯示名稱
# ssid     : 熱點名稱（要和手機上的完全一致）
# password : 選填。有填就會建立 Windows WiFi 設定檔；
#            沒填則需要 Windows 裡已存過這個熱點。
# mine     : 自己的熱點設 true，最多一個；供本地模式提醒與切回按鈕使用。

# [[hotspots]]
# name = "小明的 iPhone"
# ssid = "Ming 的 iPhone"
# password = "12345678"
# mine = true
"""


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Hotspot:
    name: str
    ssid: str
    password: str | None = None
    mine: bool = False  # the user's own hotspot for connection reminders


@dataclass(frozen=True)
class Config:
    hotspots: list[Hotspot] = field(default_factory=list)
    poll_interval_sec: int = DEFAULT_POLL_INTERVAL_SEC


def app_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ["APPDATA"])
    else:
        base = Path.home() / ".config"
    return base / "our-wifi"


def config_path() -> Path:
    return app_dir() / "config.toml"


def ensure_config_file(path: Path) -> bool:
    """Write the template if missing. Returns True if a new file was created."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE, encoding="utf-8")
    return True


def parse_config(text: str) -> Config:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"設定檔格式錯誤：{e}") from e

    interval = data.get("poll_interval_sec", DEFAULT_POLL_INTERVAL_SEC)
    if type(interval) is not int or interval < MIN_POLL_INTERVAL_SEC:
        raise ConfigError(f"poll_interval_sec 必須是 ≥ {MIN_POLL_INTERVAL_SEC} 的整數")

    hotspots: list[Hotspot] = []
    seen: set[str] = set()
    raw_hotspots = data.get("hotspots", [])
    if not isinstance(raw_hotspots, list):
        raise ConfigError("hotspots 必須是熱點清單")
    for i, raw in enumerate(raw_hotspots, start=1):
        if not isinstance(raw, dict):
            raise ConfigError(f"第 {i} 個熱點格式錯誤")
        ssid = raw.get("ssid")
        if not isinstance(ssid, str) or not ssid:
            raise ConfigError(f"第 {i} 個熱點缺少 ssid")
        if len(ssid.encode("utf-8")) > 32:
            raise ConfigError(f"{ssid} 的 SSID 不可超過 32 個 UTF-8 位元組")
        if ssid in seen:
            raise ConfigError(f"ssid 重複：{ssid}")
        seen.add(ssid)
        password = raw.get("password") or None
        if password is not None and (
            not isinstance(password, str) or not 8 <= len(password) <= 63
        ):
            raise ConfigError(f"{ssid} 的密碼長度必須是 8–63 字元")
        name = raw.get("name") or ssid
        if not isinstance(name, str):
            raise ConfigError(f"{ssid} 的顯示名稱必須是文字")
        mine = raw.get("mine", False)
        if not isinstance(mine, bool):
            raise ConfigError(f"{ssid} 的 mine 必須是 true 或 false")
        hotspots.append(
            Hotspot(name=name, ssid=ssid, password=password, mine=mine)
        )
    if sum(h.mine for h in hotspots) > 1:
        raise ConfigError("只能有一個熱點標記 mine = true（你自己的熱點）")
    return Config(hotspots=hotspots, poll_interval_sec=interval)


def load_config(path: Path) -> Config:
    return parse_config(path.read_text(encoding="utf-8"))


def serialize_config(config: Config) -> str:
    """Serialize editable configuration, preserving Unicode and special characters."""
    lines = [f"poll_interval_sec = {config.poll_interval_sec}"]
    for hotspot in config.hotspots:
        lines.extend([
            "", "[[hotspots]]",
            f"name = {json.dumps(hotspot.name, ensure_ascii=False)}",
            f"ssid = {json.dumps(hotspot.ssid, ensure_ascii=False)}",
            f"mine = {str(hotspot.mine).lower()}",
        ])
        if hotspot.password:
            lines.append(f"password = {json.dumps(hotspot.password, ensure_ascii=False)}")
    text = "\n".join(lines) + "\n"
    parse_config(text)
    return text


def save_config(path: Path, config: Config) -> None:
    """Validate and atomically save configuration without truncating the original."""
    text = serialize_config(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_hotspots(config: Config) -> str:
    """Export shared names only; credentials and personal ownership stay local."""
    return json.dumps({
        "version": 1,
        "hotspots": [{"name": h.name, "ssid": h.ssid} for h in config.hotspots],
    }, ensure_ascii=False, indent=2) + "\n"


def import_hotspots(text: str, current: Config) -> Config:
    """Replace the shared list, retaining matching local credentials and ownership."""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ConfigError("JSON 格式錯誤") from error
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ConfigError("不支援的清單格式，請使用版本 1 的熱點 JSON")
    rows = data.get("hotspots")
    if not isinstance(rows, list):
        raise ConfigError("JSON 必須包含 hotspots 清單")
    local = {h.ssid: h for h in current.hotspots}
    hotspots = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("ssid"), str):
            raise ConfigError("每個熱點必須包含 SSID 文字")
        old = local.get(row["ssid"])
        hotspots.append(Hotspot(
            name=row.get("name") or row["ssid"], ssid=row["ssid"],
            password=old.password if old else None, mine=old.mine if old else False,
        ))
    result = Config(hotspots, current.poll_interval_sec)
    return parse_config(serialize_config(result))
