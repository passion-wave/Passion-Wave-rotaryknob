#!/usr/bin/env python3
"""Render the Passion Wave brand mark for the Home Assistant integration.

The mark is the website's `.brand-mark` (Passion-Wave-web assets/styles.css):
a conic gradient (from 130deg: brand, blue, pink, accent, brand) inside a
white ring of 5/28 of the diameter, on a transparent background.

Home Assistant 2026.3+ serves custom_components/<domain>/brand/*.png through
/api/brands/integration/<domain>/<image>. Writes icon.png (256 px) and
icon@2x.png (512 px). Pure Python, no Pillow needed.

    python3 tools/build-brand-icon.py
"""
import math
import struct
import zlib
from pathlib import Path

STOPS = ["#0f766e", "#3266d6", "#cc3f83", "#f2b84b", "#0f766e"]  # CSS variables
START_DEG = 130.0
RING = 5.0 / 28.0  # white inset ring, share of the diameter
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


def render(size):
    radius = size / 2.0
    inner = radius * (1.0 - 2.0 * RING)
    rows = []
    for y in range(size):
        row = bytearray([0])  # PNG filter: none
        for x in range(size):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    px = x + (sx + 0.5) / SAMPLES - radius
                    py = y + (sy + 0.5) / SAMPLES - radius
                    d = math.hypot(px, py)
                    if d > radius:
                        continue
                    if d > inner:
                        colour = (255.0, 255.0, 255.0)
                    else:
                        colour = conic(math.degrees(math.atan2(px, -py)))
                    for k in range(3):
                        acc[k] += colour[k]
                    acc[3] += 1.0
            n = SAMPLES * SAMPLES
            alpha = acc[3] / n
            if acc[3] > 0:
                row += bytes(int(round(acc[k] / acc[3])) for k in range(3))
            else:
                row += b"\x00\x00\x00"
            row.append(int(round(alpha * 255)))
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
    for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
        (out / name).write_bytes(png(size, render(size)))
        print(f"wrote {out / name} ({size} px)")


if __name__ == "__main__":
    main()
