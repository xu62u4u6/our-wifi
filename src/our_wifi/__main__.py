"""Entry point: ``python -m our_wifi`` (use pythonw to run without a console)."""

from __future__ import annotations

import ctypes
import logging
import sys

from our_wifi import system
from our_wifi.backend import get_backend
from our_wifi.branding import APP_NAME
from our_wifi.config import Config, ConfigError, app_dir, config_path, ensure_config_file, load_config
from our_wifi.monitor import Monitor
from our_wifi.tray import TrayApp


def _fatal(msg: str) -> None:
    logging.error(msg)
    # pythonw has no console, so show a message box.
    ctypes.windll.user32.MessageBoxW(None, msg, APP_NAME, 0x10)
    sys.exit(1)


def main() -> None:
    if "--settings" in sys.argv:
        from our_wifi.settings import main as settings_main

        sys.exit(settings_main())
    app_dir().mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=app_dir() / "our-wifi.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        encoding="utf-8",
    )

    if not system.acquire_single_instance():
        _fatal("已經在執行中，請看右下角系統匣。")

    path = config_path()
    created = ensure_config_file(path)
    try:
        config = load_config(path)
    except ConfigError as e:
        # Start anyway with no hotspots so the user can fix the file from the menu.
        logging.error("Config error: %s", e)
        config = Config()
        ctypes.windll.user32.MessageBoxW(None, f"{e}\n\n設定檔：{path}", APP_NAME, 0x30)

    try:
        backend = get_backend()
    except OSError as e:
        _fatal(f"無法使用 WiFi：{e}")

    app = TrayApp(lambda on_update: Monitor(backend, config, on_update), state_path=app_dir() / "state.json")
    if created:
        app._edit_config()
    logging.info("Started with %d hotspots", len(config.hotspots))
    app.run()


if __name__ == "__main__":
    main()
