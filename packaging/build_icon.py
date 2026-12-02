"""Generate installer and preview images from the shared application mark."""

from pathlib import Path

from our_wifi.branding import make_icon_image

root = Path(__file__).resolve().parent.parent
image = make_icon_image(256)
image.save(root / "packaging/our-wifi.ico", sizes=[(n, n) for n in (16, 20, 24, 32, 48, 64, 128, 256)])
image.save(root / "docs/icon-preview.png")
