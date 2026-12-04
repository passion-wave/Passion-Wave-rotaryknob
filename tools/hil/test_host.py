"""Small deterministic tests for transport, reports and watcher boundaries."""

import datetime as dt
import fcntl
import json
from types import SimpleNamespace

import pytest

from tools.hil import lab, monitor


def test_usb_binding_requires_unique_match(monkeypatch):
    bench = SimpleNamespace(vid=0x303A, pid=0x1001, device="/dev/cu.test",
                            serial_number="AA:BB:CC:DD:EE:FF", product="test")
    config = {"usb": {"vid": "303a", "pid": "1001", "serial": "aa:bb:cc:dd:ee:ff",
                      "rom_mac": "aa:bb:cc:dd:ee:ff"}}
    monkeypatch.setattr(lab, "usb_devices", lambda: [bench])
    assert lab.target(config) == bench.device
    monkeypatch.setattr(lab, "usb_devices", lambda: [bench, bench])
    with pytest.raises(lab.LabError, match="found 2"):
        lab.target(config)


def test_hardware_lock_conflict(tmp_path):
    path = tmp_path / "device.lock"
    with path.open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(lab.LabError, match="Already in use"), lab.lock(path):
            pytest.fail("the same lock was acquired twice")


def test_rgb565_and_pixel_diff(tmp_path):
    image = lab.rgb565(bytes.fromhex("00F8 E007 1F00"), (3, 1))
    original = tmp_path / "original.png"
    changed = tmp_path / "changed.png"
    assert list(image.get_flattened_data()) == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    image.save(original)
    assert lab.compare(original, original)["same"]
    image.putpixel((1, 0), (0, 0, 0))
    image.save(changed)
    assert lab.compare(changed, original)["bounds"] == (1, 0, 2, 1)


def test_monitor_reports_build_then_expired_build_then_usb_loss(tmp_path):
    current = 1800000000
    start = dt.datetime.fromtimestamp(current, dt.timezone.utc).isoformat()
    (tmp_path / "state.json").write_text(json.dumps({
        "active": True, "phase": "build", "started_at": start, "phase_deadline": current + 240,
        "iteration": 1, "events": [{"id": 1, "type": "start", "message": "Start"}],
        "budget_tokens": 150000, "goal": "HIL",
    }))
    config = {"project": "test", "monitor": {"status_every_seconds": 1800},
              "limits": {"seconds": 14400}}
    notification, cursor = monitor.status(tmp_path, config, {}, current, True)
    assert notification["notification"]["tag"] == "pw-hil-start"
    assert notification["tokens"] is None
    normal, cursor = monitor.status(tmp_path, config, cursor, current + 60, True)
    assert normal["notification"] is None
    blocked, cursor = monitor.status(tmp_path, config, cursor, current + 300, True)
    assert blocked["notification"]["tag"] == "pw-hil-blocked"
    usb, cursor = monitor.status(tmp_path, config, cursor, current + 360, False)
    assert usb["notification"]["tag"] == "pw-hil-usb"
    (tmp_path / "tokens.json").write_text('{"goal_tokens_used": 128000}')
    budget, cursor = monitor.status(tmp_path, config, cursor, current + 420, False)
    assert budget["notification"]["tag"] == "pw-hil-budget"
    assert budget["remaining_tokens"] == 22000
    regular, _ = monitor.status(tmp_path, config, cursor, current + 1801, False)
    assert regular["notification"]["tag"] == "pw-hil-status"
