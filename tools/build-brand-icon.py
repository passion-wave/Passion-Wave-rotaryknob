#!/usr/bin/env python3
"""Render the Orbit mark for the Home Assistant integration.

Same geometry as `orbitMark` in Passion-Wave-web site/layout.mjs: a ring in the
brand colours that opens on the left, with a dot in the middle, transparent
background.

Home Assistant 2026.3+ serves custom_components/<domain>/brand/*.png through
/api/brands/integration/<domain>/<image>. Writes icon.png (256 px) and
icon@2x.png (512 px), and the same with a white dot as dark_icon*.png for the
dark theme. Pure Python, no Pillow needed.

    python3 tools/build-brand-icon.py
"""
import math
import struct
import zlib
from pathlib import Path

STOPS = ["#0f766e", "#3266d6", "#cc3f83", "#f2b84b", "#0f766e"]  # CSS variables
START_DEG = 130.0
RADIUS, WIDTH, GAP, DOT = 38.0, 14.5, 26.0, 6.0  # in a drawing of 100 x 100
HALF = 47.0  # half of the drawing that fills the icon
SAMPLES = 4  # supersampling per axis


def rgb(hex_colour):
    return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))


COLOURS = [rgb(c) for c in STOPS]


def conic(angle_deg):
    # CSS conic-gradient: 0deg points up, clockwise.
    t = ((angle_deg - START_DEG) % 360.0) / 360.0 * (len(COLOURS) - 1)
    i = min(int(t), len(COLOURS) - 2)
    f = t - i
    a, b = COLOURS[i], COLOURS[i + 1]
    return tuple(a[k] + (b[k] - a[k]) * f for k in range(3))


def mark(x, y, dot):
    """Colour at a point of the drawing, or None. The centre is 0, 0."""
    distance = math.hypot(x, y)
    if distance <= DOT:
        return dot
    angle = math.degrees(math.atan2(x, -y)) % 360.0
    if abs(angle - 270.0) >= GAP / 2:
        return conic(angle) if abs(distance - RADIUS) <= WIDTH / 2 else None
    for end in (270.0 - GAP / 2, 270.0 + GAP / 2):  # round ends
        cx, cy = RADIUS * math.sin(math.radians(end)), -RADIUS * math.cos(math.radians(end))
        if math.hypot(x - cx, y - cy) <= WIDTH / 2:
            return conic(end)
    return None


def render(size, dot):
    scale = 2.0 * HALF / size
    rows = []
    for y in range(size):
        row = bytearray([0])  # PNG filter: none
        for x in range(size):
            hits = [colour for sy in range(SAMPLES) for sx in range(SAMPLES)
                    if (colour := mark((x + (sx + 0.5) / SAMPLES) * scale - HALF,
                                       (y + (sy + 0.5) / SAMPLES) * scale - HALF, dot))]
            row += bytes(round(sum(c[k] for c in hits) / len(hits)) if hits else 0 for k in range(3))
            row.append(round(len(hits) / SAMPLES ** 2 * 255))
        rows.append(bytes(row))
    return b"".join(rows)


def png(size, pixels):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(pixels, 9)) + chunk(b"IEND", b""))


def main():
    out = Path(__file__).resolve().parents[1] / "custom_components/passion_wave/brand"
    out.mkdir(exist_ok=True)
    for prefix, dot in (("", "#0e1526"), ("dark_", "#ffffff")):
        for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
            (out / (prefix + name)).write_bytes(png(size, render(size, rgb(dot))))
            print(f"wrote {out / (prefix + name)} ({size} px)")


if __name__ == "__main__":
    main()
