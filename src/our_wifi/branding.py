"""Shared name and a deterministic monochrome hammer, sickle and WiFi mark."""

from __future__ import annotations

from PIL import Image, ImageDraw

APP_NAME = "「我們的」WiFi"
ICON_COLOR = (214, 48, 48)


def make_icon_image(size: int = 64) -> Image.Image:
    """Render a transparent mark with supersampling for small Windows icons."""
    scale = max(size * 4, 256) / 64
    image = Image.new("RGBA", (round(64 * scale), round(64 * scale)))
    draw = ImageDraw.Draw(image)

    def polygon(points: list[tuple[float, float]]) -> None:
        draw.polygon([(round(x * scale), round(y * scale)) for x, y in points], fill=ICON_COLOR)

    # The hammer crosses the sickle; broad shapes stay legible at 16 pixels.
    polygon([(8, 27), (22, 13), (29, 20), (15, 34)])
    polygon([(19, 26), (24, 21), (50, 49), (45, 54)])

    def curve(start, control1, control2, end):
        return [
            tuple(
                (1 - t) ** 3 * start[axis]
                + 3 * (1 - t) ** 2 * t * control1[axis]
                + 3 * (1 - t) * t ** 2 * control2[axis]
                + t ** 3 * end[axis]
                for axis in (0, 1)
            )
            for t in (step / 24 for step in range(25))
        ]

    sickle = curve((38, 25), (57, 29), (60, 45), (46, 55))
    sickle += curve((46, 55), (34, 64), (19, 58), (13, 50))
    sickle += [(19, 44)]
    sickle += curve((19, 44), (28, 54), (40, 52), (46, 43))
    sickle += curve((46, 43), (51, 35), (45, 28), (38, 25))
    polygon(sickle)
    polygon([(17, 45), (23, 51), (15, 59), (9, 53)])

    # Render two signal arcs and a dot.
    for radius in (13, 7):
        draw.arc(
            tuple(round(value * scale) for value in (48 - radius, 23 - radius, 48 + radius, 23 + radius)),
            start=225, end=315, fill=ICON_COLOR, width=round(3.5 * scale),
        )
    draw.ellipse(tuple(round(value * scale) for value in (46.2, 21.2, 49.8, 24.8)), fill=ICON_COLOR)
    return image.resize((size, size), Image.Resampling.LANCZOS)
