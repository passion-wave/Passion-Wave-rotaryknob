#!/usr/bin/env python3
"""Render a compact Rain-Warner map for the round ESP32 display.

The renderer combines a Rain Warner camera frame or a recent Bright Sky
observation with a cached dark map. It emits three baseline JPEG zoom levels.
"""

from __future__ import annotations

import argparse
from array import array
import base64
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
import json
import math
import os
import pathlib
import sys
import tempfile
import urllib.parse
import urllib.request
import zlib

from PIL import Image, ImageDraw, ImageFont


TILE_SIZE = 256
COVERAGE_KM = 264.0
OUTPUT_SIZE = 320
OVERLAY_SIZE = 960
MAP_ZOOM = 8
TILE_URL = "https://basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png"
RADAR_URL = "https://api.brightsky.dev/radar"
USER_AGENT = "PassionWaveRadar/1.0 (Home Assistant)"
WGS84_ECCENTRICITY = 0.08181919084262149


def fetch(url: str, maximum: int = 5 * 1024 * 1024, timeout: int = 8) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("download exceeds configured limit")
    return data


def tile_position(latitude: float, longitude: float, zoom: int) -> tuple[float, float]:
    latitude = max(-85.0511, min(85.0511, latitude))
    scale = 2**zoom
    lat_radians = math.radians(latitude)
    x = (longitude + 180.0) / 360.0 * scale
    y = (
        1.0
        - math.log(math.tan(lat_radians) + 1.0 / math.cos(lat_radians))
        / math.pi
    ) / 2.0 * scale
    return x * TILE_SIZE, y * TILE_SIZE


def cached_tile(cache: pathlib.Path, zoom: int, x: int, y: int) -> Image.Image | None:
    tile_count = 2**zoom
    x %= tile_count
    if y < 0 or y >= tile_count:
        return None
    filename = cache / f"{zoom}_{x}_{y}.png"
    try:
        if filename.exists():
            with Image.open(filename) as image:
                if image.size == (TILE_SIZE, TILE_SIZE):
                    return image.convert("RGB")
    except (OSError, ValueError):
        pass
    try:
        data = fetch(TILE_URL.format(z=zoom, x=x, y=y), 1024 * 1024, timeout=4)
        with Image.open(io.BytesIO(data)) as image:
            if image.size != (TILE_SIZE, TILE_SIZE):
                return None
            tile = image.convert("RGB")
        filename.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=filename.parent, prefix="tile_", suffix=".tmp", delete=False
        ) as temporary:
            temporary.write(data)
            temporary_name = temporary.name
        try:
            os.replace(temporary_name, filename)
        finally:
            pathlib.Path(temporary_name).unlink(missing_ok=True)
        return tile
    except (OSError, ValueError):
        return None


def map_window(latitude: float, longitude: float) -> tuple[float, float, float, float]:
    center_x, center_y = tile_position(latitude, longitude, MAP_ZOOM)
    world_pixels = (2**MAP_ZOOM) * TILE_SIZE
    meters_per_pixel = (
        40_075_016.686 * math.cos(math.radians(latitude)) / world_pixels
    )
    radius = COVERAGE_KM * 500.0 / meters_per_pixel
    return center_x - radius, center_y - radius, center_x + radius, center_y + radius


def map_background(
    latitude: float, longitude: float, size: int, cache: pathlib.Path
) -> Image.Image:
    left, top, right, bottom = map_window(latitude, longitude)
    tile_left = math.floor(left / TILE_SIZE)
    tile_top = math.floor(top / TILE_SIZE)
    tile_right = math.floor(right / TILE_SIZE)
    tile_bottom = math.floor(bottom / TILE_SIZE)
    canvas = Image.new(
        "RGB",
        ((tile_right - tile_left + 1) * TILE_SIZE,
         (tile_bottom - tile_top + 1) * TILE_SIZE),
        (12, 17, 23),
    )
    coordinates = [
        (x, y)
        for y in range(tile_top, tile_bottom + 1)
        for x in range(tile_left, tile_right + 1)
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        tiles = pool.map(lambda point: cached_tile(cache, MAP_ZOOM, *point), coordinates)
        for (x, y), tile in zip(coordinates, tiles):
            if tile is not None:
                canvas.paste(tile, ((x - tile_left) * TILE_SIZE, (y - tile_top) * TILE_SIZE))
    crop = (
        int(round(left - tile_left * TILE_SIZE)),
        int(round(top - tile_top * TILE_SIZE)),
        int(round(right - tile_left * TILE_SIZE)),
        int(round(bottom - tile_top * TILE_SIZE)),
    )
    return canvas.crop(crop).resize((size, size), Image.Resampling.LANCZOS)


def stereographic_t(phi: float) -> float:
    correction = WGS84_ECCENTRICITY * math.sin(phi)
    return math.tan(math.pi / 4 - phi / 2) / (
        (1 - correction) / (1 + correction)
    ) ** (WGS84_ECCENTRICITY / 2)


def radar_pixel(latitude: float, longitude: float) -> tuple[float, float]:
    # Bright Sky publishes the WGS84 polar stereographic definition for this grid.
    standard_parallel = math.radians(60)
    standard_scale = math.cos(standard_parallel) / math.sqrt(
        1 - (WGS84_ECCENTRICITY * math.sin(standard_parallel)) ** 2
    )
    radius = (
        6378137 * standard_scale * stereographic_t(math.radians(latitude))
        / stereographic_t(standard_parallel)
    )
    azimuth = math.radians(longitude - 10)
    return (
        (543196.83521776402 + radius * math.sin(azimuth)) / 1000,
        (radius * math.cos(azimuth) - 3622588.8619310018) / 1000,
    )


def brightsky_overlay(latitude: float, longitude: float) -> Image.Image | None:
    now = datetime.now(timezone.utc)
    earliest = now - timedelta(minutes=20)
    params = urllib.parse.urlencode({
        "lat": round(latitude, 2), "lon": round(longitude, 2), "distance": 190000,
        "date": earliest.isoformat(), "last_date": now.isoformat(), "format": "compressed",
    })
    try:
        payload = json.loads(fetch(f"{RADAR_URL}?{params}", 512 * 1024))
        bbox = payload["bbox"]
        if len(bbox) != 4 or any(type(value) is not int for value in bbox):
            raise ValueError("Invalid radar grid bounds")
        y_min, x_min, y_max, x_max = bbox
        width, height = x_max - x_min + 1, y_max - y_min + 1
        if not (0 < width <= 400 and 0 < height <= 400):
            raise ValueError("Invalid radar grid dimensions")
        observations = []
        for item in payload["radar"]:
            stamp = datetime.fromisoformat(item["timestamp"])
            product, _, source = item["source"].rpartition("::")
            if (product in {"RADARCOMP::RV", "RADOLAN::RV"} and earliest <= stamp <= now
                    and stamp == datetime.fromisoformat(source)):
                observations.append((stamp, item["precipitation_5"]))
        if not observations:
            return None

        _, encoded = max(observations, key=lambda observation: observation[0])
        inflater = zlib.decompressobj()
        expected = width * height * 2
        raw = inflater.decompress(base64.b64decode(encoded, validate=True), expected + 1)
        if len(raw) != expected or not inflater.eof or inflater.unused_data:
            raise ValueError("Invalid radar grid byte count")
        cells = array("h")
        cells.frombytes(raw)
        if sys.byteorder != "little":
            cells.byteswap()
        if max(cells) < 0:
            return None
    except (OSError, ValueError, TypeError, KeyError, zlib.error) as error:
        print(f"Bright Sky radar overlay unavailable ({type(error).__name__})", file=sys.stderr)
        return None

    colors = [
        (0, 0, 0, 0), (68, 153, 249, 145), (49, 201, 168, 175),
        (242, 207, 81, 200), (243, 135, 47, 220), (220, 57, 78, 245),
    ]
    thresholds = (1, 5, 16, 32, 64)
    grid = Image.new("RGBA", (width, height))
    grid.putdata([colors[bisect_right(thresholds, value)] for value in cells])

    left, top, right, bottom = map_window(latitude, longitude)
    world_pixels = (2**MAP_ZOOM) * TILE_SIZE

    def source_pixel(x: int, y: int) -> tuple[float, float]:
        world_x = left + x * (right - left) / OVERLAY_SIZE
        world_y = top + y * (bottom - top) / OVERLAY_SIZE
        lon = world_x * 360.0 / world_pixels - 180.0
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * world_y / world_pixels))))
        gx, gy = radar_pixel(lat, lon)
        return gx - x_min + 0.5, gy - y_min + 0.5

    # A local mesh accounts for the curvature between the radar and map grids.
    mesh = []
    step = OVERLAY_SIZE // 8
    for y in range(0, OVERLAY_SIZE, step):
        for x in range(0, OVERLAY_SIZE, step):
            x1, y1 = x + step, y + step
            corners = (source_pixel(x, y) + source_pixel(x, y1)
                       + source_pixel(x1, y1) + source_pixel(x1, y))
            mesh.append(((x, y, x1, y1), corners))
    return grid.transform(
        (OVERLAY_SIZE, OVERLAY_SIZE), Image.Transform.MESH, mesh,
        resample=Image.Resampling.BILINEAR,
    )


def write_zoom_levels(
    composite: Image.Image, output: pathlib.Path, radar_available: bool
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    for level, crop_size in enumerate((960, 480, 240)):
        crop_size = min(crop_size, composite.width, composite.height)
        left = (composite.width - crop_size) // 2
        top = (composite.height - crop_size) // 2
        image = composite.crop(
            (left, top, left + crop_size, top + crop_size)
        ).resize((OUTPUT_SIZE, OUTPUT_SIZE), Image.Resampling.LANCZOS)
        if not radar_available:
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((76, 195, 244, 224), radius=13, fill=(9, 16, 22))
            draw.text(
                (160, 209), "Radardaten fehlen", anchor="mm",
                font=ImageFont.load_default(size=17), fill=(244, 246, 248),
            )
        target = output / f"rain_radar_z{level}.jpg"
        with tempfile.NamedTemporaryFile(
            dir=output, prefix=f"radar_z{level}_", suffix=".jpg", delete=False
        ) as temporary:
            image.convert("RGB").save(
                temporary,
                "JPEG",
                quality=82,
                optimize=True,
                progressive=False,
                subsampling=2,
            )
            temporary_name = temporary.name
        os.replace(temporary_name, target)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="", help="Optional local Home Assistant camera URL")
    parser.add_argument("--latitude", required=True, type=float)
    parser.add_argument("--longitude", required=True, type=float)
    parser.add_argument("--output", default="/config/www/scrollwheel")
    parser.add_argument(
        "--cache", default="/config/.cache/scrollwheel_radar_tiles"
    )
    args = parser.parse_args()

    if not (math.isfinite(args.latitude) and -60 <= args.latitude <= 75 and
            math.isfinite(args.longitude) and -180 <= args.longitude <= 180):
        parser.error("The radar needs a valid latitude and longitude")

    radar = None
    if args.url:
        parsed = urllib.parse.urlparse(args.url)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            parser.error("The camera URL must point to the local Home Assistant instance")
        try:
            with Image.open(io.BytesIO(fetch(args.url))) as camera_image:
                # The opaque Rain Warner placeholder would cover the entire map.
                transparent = "A" in camera_image.getbands() or "transparency" in camera_image.info
                if transparent and camera_image.width == camera_image.height == OVERLAY_SIZE:
                    radar = camera_image.convert("RGBA")
        except (OSError, ValueError) as error:
            print(f"Local radar camera unavailable ({type(error).__name__})", file=sys.stderr)
    if radar is None:
        radar = brightsky_overlay(args.latitude, args.longitude)
    radar_available = radar is not None
    size = radar.width if radar is not None else OVERLAY_SIZE
    base = map_background(
        args.latitude, args.longitude, size, pathlib.Path(args.cache)
    ).convert("RGBA")
    composite = Image.alpha_composite(base, radar) if radar is not None else base

    # Rain Warner's transparent overlay uses a dark center marker intended for
    # light maps. Redraw the exact device location for the dark display map.
    draw = ImageDraw.Draw(composite)
    center_x, center_y = composite.width // 2, composite.height // 2
    marker = max(8, composite.width // 80)
    draw.ellipse(
        (center_x - marker, center_y - marker,
         center_x + marker, center_y + marker),
        fill=(9, 16, 22, 230),
        outline=(204, 182, 138, 255),
        width=max(2, composite.width // 320),
    )
    draw.ellipse(
        (center_x - marker // 3, center_y - marker // 3,
         center_x + marker // 3, center_y + marker // 3),
        fill=(244, 246, 248, 255),
    )
    write_zoom_levels(composite, pathlib.Path(args.output), radar_available)


if __name__ == "__main__":
    main()
