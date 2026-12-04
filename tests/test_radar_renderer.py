"""Rain Warner placeholders must never conceal the radar map."""

from array import array
import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import zlib

from PIL import Image
import pytest

from home_assistant import scrollwheel_radar_render as radar


def test_bundled_basemap_draws_geography_without_network(monkeypatch):
    def deny_network(*_args, **_kwargs):
        pytest.fail("The bundled map must render offline")

    monkeypatch.setattr(radar, "fetch", deny_network)
    basemap = Path(radar.__file__).with_name("scrollwheel_radar_basemap.json.gz")
    image = radar.map_background(48.14, 11.58, 320, basemap)
    assert image.size == (320, 320)
    assert len(image.getcolors(320 * 320)) > 2


def test_bright_sky_projection_matches_the_documented_grid():
    assert radar.radar_pixel(52, 7.6) == pytest.approx((371.244, 480.088), abs=0.001)
    assert radar.radar_pixel(55.86208711, 1.463301510) == pytest.approx((-0.5, -0.5), abs=0.001)


def test_bright_sky_reprojects_observations_and_rejects_stale_data(monkeypatch):
    cells = array("h", [32] * (351 * 351))
    if sys.byteorder != "little":
        cells.byteswap()
    encoded = base64.b64encode(zlib.compress(cells.tobytes())).decode()
    observation = datetime.now(timezone.utc) - timedelta(minutes=5)
    payload = {
        "bbox": [305, 196, 655, 546],
        "radar": [{"timestamp": observation.isoformat(),
                   "source": f"RADARCOMP::RV::{observation.isoformat()}",
                   "precipitation_5": encoded}],
    }
    monkeypatch.setattr(radar, "fetch", lambda *_: json.dumps(payload).encode())
    center = (radar.OVERLAY_SIZE // 2, radar.OVERLAY_SIZE // 2)
    image = radar.brightsky_overlay(52, 7.6)
    assert image is not None
    assert image.getpixel(center)[3] > 0

    stale = (observation - timedelta(hours=1)).isoformat()
    payload["radar"][0].update(timestamp=stale, source=f"RADARCOMP::RV::{stale}")
    assert radar.brightsky_overlay(52, 7.6) is None


@pytest.mark.parametrize("have_radar", [False, True])
def test_opaque_camera_placeholder_preserves_the_map(monkeypatch, tmp_path, have_radar):
    placeholder = io.BytesIO()
    Image.new("RGB", (960, 960), (200, 200, 210)).save(placeholder, "PNG")
    monkeypatch.setattr(radar, "fetch", lambda *_: placeholder.getvalue())
    monkeypatch.setattr(radar, "map_background", lambda *_: Image.new("RGB", (960, 960), (15, 42, 59)))
    overlay = Image.new("RGBA", (960, 960), (200, 30, 50, 255)) if have_radar else None
    monkeypatch.setattr(radar, "brightsky_overlay", lambda *_: overlay)
    monkeypatch.setattr(sys, "argv", [
        "radar", "--url", "http://127.0.0.1/camera", "--latitude", "52", "--longitude", "7.6",
        "--output", str(tmp_path),
    ])

    radar.main()

    for level in range(3):
        with Image.open(tmp_path / f"rain_radar_z{level}.jpg") as image:
            assert image.size == (320, 320)
            assert (image.getpixel((55, 55))[0] > 150) == have_radar
