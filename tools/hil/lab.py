"""Host primitives shared by the HIL CLI and bench suites."""

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import termios
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops
from serial import Serial
from serial.tools import list_ports

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".hil"
FIRMWARE = ROOT / "esphome/.esphome/build/passion_wave_hil_s3/build/firmware.factory.bin"
FLASH_BYTES = 16 * 1024 * 1024
BASELINE = LOCAL / "baseline"


class LabError(RuntimeError):
    pass


def read_json(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    Path(stream.name).replace(path)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def usb_devices():
    return [port for port in list_ports.comports() if port.vid is not None]


def describe(port):
    return {"port": port.device, "vid": f"{port.vid:04x}", "pid": f"{port.pid:04x}",
            "serial": port.serial_number, "product": port.product}


def target(config):
    expected = config.get("usb", {})
    fields = ("vid", "pid", "serial")
    if len(set(fields) & expected.keys()) != len(fields) or not re.fullmatch(
        r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", expected.get("rom_mac", "")
    ):
        raise LabError("Bind the verified USB serial and ROM MAC in .hil/config.json")
    matches = [
        port for port in usb_devices()
        if all(str(describe(port)[field]).casefold() == expected[field].casefold() for field in fields)
    ]
    if len(matches) != 1:
        raise LabError(f"Expected one bound USB device, found {len(matches)}")
    return matches[0].device


@contextmanager
def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise LabError(f"Already in use ({path.name})") from exc
        yield


def hardware_lock(config):
    mac = config["usb"]["rom_mac"].casefold().replace(":", "")
    return lock(Path.home() / ".local/state/pw-hil" / f"esp32s3-{mac}.lock")


def run_logged(command, log, timeout):
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as stream:
        try:
            result = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise LabError(f"Timed out after {timeout}s ({log})") from exc
    if result.returncode:
        raise LabError(f"{Path(command[0]).name} exited with {result.returncode} ({log})")


def rom(config, log, *args, timeout=240, baud=921600):
    command = [sys.executable, "-m", "esptool", "--chip", "esp32s3",
               "--port", target(config), "--baud", str(baud), *args]
    run_logged(command, log, timeout)
    return log.read_text(errors="replace")


def probe(config, folder):
    data = rom(config, folder / "rom-mac.log", "read-mac")
    mac = re.search(r"^MAC:\s+([0-9a-f:]{17})", data, re.I | re.M)
    if not mac or mac[1].casefold() != config["usb"]["rom_mac"].casefold():
        raise LabError("ROM MAC does not match the USB bench binding")
    security = rom(config, folder / "rom-security.log", "get-security-info")
    if "Secure Boot: Disabled" not in security or "Flash Encryption: Disabled" not in security:
        raise LabError("Raw backup/restore requires a bench with unencrypted flash and Secure Boot off")
    details = rom(config, folder / "rom-flash-id.log", "flash-id")
    if "Detected flash size: 16MB" not in details:
        raise LabError("Unexpected flash capacity")
    return {"chip": "esp32s3", "bytes": FLASH_BYTES, "usb": "USB-Serial/JTAG"}


def backup(config):
    image = BASELINE / "s3-flash.bin"
    if image.exists():
        raise LabError("Baseline exists. Archive it before capturing another baseline")
    details = probe(config, BASELINE)
    temporary = BASELINE / "s3-flash.partial"
    rom(config, BASELINE / "read.log", "read-flash", "0", "0x1000000", str(temporary))
    rom(config, BASELINE / "verify.log", "verify-flash", "0", str(temporary))
    if temporary.stat().st_size != FLASH_BYTES:
        raise LabError("Incomplete flash backup")
    temporary.replace(image)
    return record_baseline(config, details)


def record_baseline(config, details):
    image = BASELINE / "s3-flash.bin"
    if image.stat().st_size != FLASH_BYTES or "Verification successful" not in (
        BASELINE / "verify.log"
    ).read_text():
        raise LabError("Verified full-device baseline required")
    evidence = {**details, "rom_mac": config["usb"]["rom_mac"].casefold(),
                "sha256": sha(image), "readback_verified": True}
    write_json(BASELINE / "recovery.json", evidence)
    return evidence


def recovery_image(config):
    image = BASELINE / "s3-flash.bin"
    receipt = read_json(BASELINE / "recovery.json", {})
    if not image.exists() or image.stat().st_size != FLASH_BYTES or (
        receipt.get("rom_mac") != config["usb"]["rom_mac"].casefold()
        or receipt.get("sha256") != sha(image) or not receipt.get("readback_verified")
    ):
        raise LabError("Missing or invalid recovery image for the selected board")
    return image


def restore(config, folder):
    image = recovery_image(config)
    probe(config, folder)
    rom(config, folder / "restore.log", "write-flash", "0", str(image), timeout=480)
    rom(config, folder / "restore-verify.log", "verify-flash", "0", str(image))
    return {"recovery": "written and verified by ROM"}


def flash(config, folder):
    recovery_image(config)
    receipt = read_json(LOCAL / "build" / "receipt.json", {})
    if not FIRMWARE.exists() or receipt.get("sha256") != sha(FIRMWARE):
        raise LabError("Run hil build before flashing its verified development artifact")
    probe(config, folder)
    try:
        rom(config, folder / "flash.log", "write-flash", "0", str(FIRMWARE))
        wait_firmware(config, folder / "boot.log")
    except (OSError, LabError, KeyboardInterrupt) as original:
        try:
            restore(config, folder)
        except (OSError, LabError) as recovery:
            raise LabError(f"Flash failed. Recovery failed too ({recovery})") from original
        raise LabError(f"Flash failed. Original flash restored ({original})") from original
    return receipt


class NativeUsbSerial(Serial):
    """Leave ESP32-S3 USB CDC modem signals alone on a normal port open."""

    def _update_dtr_state(self):
        pass

    def _update_rts_state(self):
        pass


class Bench:
    def __init__(self, path, log):
        self.log = log
        self.seq = int.from_bytes(os.urandom(3), "little")
        # Set line policy before open. Never use RTS/DTR as application input.
        self.serial = NativeUsbSerial(
            baudrate=115200, timeout=0.15, write_timeout=1, exclusive=True
        )
        self.serial.port = path
        self.first_command = True

    def __enter__(self):
        self.serial.open()
        attrs = termios.tcgetattr(self.serial.fileno())
        attrs[2] &= ~termios.HUPCL
        termios.tcsetattr(self.serial.fileno(), termios.TCSANOW, attrs)
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.log_stream = self.log.open("ab", buffering=0)
        return self

    def __exit__(self, *_):
        self.serial.close()
        self.log_stream.close()

    def request(self, *args):
        self.seq += 1
        self.serial.write(("\nPW1 " + str(self.seq) + " " + " ".join(map(str, args)) + "\n").encode())
        prefix = f"PW1 {self.seq} ".encode()
        deadline = time.monotonic() + (8 if self.first_command else 3)
        self.first_command = False
        line = b""
        while time.monotonic() < deadline:
            line += self.serial.read_until(size=2048)
            if line.endswith(b"\n"):
                if line.startswith(prefix):
                    try:
                        reply = json.loads(line[len(prefix):])
                    except ValueError as exc:
                        raise LabError("Malformed USB reply") from exc
                    if not isinstance(reply, dict):
                        raise LabError("Malformed USB reply")
                    if not reply.get("ok"):
                        raise LabError(reply.get("error", "Firmware rejected request"))
                    return reply
                if line.strip() and not line.startswith(b"PW1 "):
                    self.log_stream.write(line)
                line = b""
            elif len(line) > 4096:
                self.log_stream.write(line + b"\n")
                line = b""
        raise LabError("No matching USB HIL reply")

    def state(self):
        return self.request("S")

    def touch(self, start, end=None, hold=0.09):
        self.request("T", 0, *start)
        try:
            if end is None:
                time.sleep(hold)
            else:
                for step in range(1, 6):
                    time.sleep(0.035)
                    point = tuple(a + (b - a) * step // 5 for a, b in zip(start, end))
                    self.request("T", 1, *point)
        finally:
            self.request("T", 2, *(end or start))

    def capture(self, path):
        frame = self.request("P")
        if (frame["format"], frame["width"], frame["height"], frame["bytes"]) != (
            "rgb565le", 360, 360, 259200
        ):
            raise LabError("Unexpected framebuffer geometry or format")
        raw = bytearray()
        deadline = time.monotonic() + 8
        while len(raw) < frame["bytes"] and time.monotonic() < deadline:
            raw.extend(self.serial.read(min(32768, frame["bytes"] - len(raw))))
        if len(raw) != frame["bytes"]:
            raise LabError(f"Incomplete frame ({len(raw)} of {frame['bytes']} bytes)")
        image = rgb565(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return {"sha256_rgb565": hashlib.sha256(raw).hexdigest(),
                "width": image.width, "height": image.height}


def rgb565(raw, size=(360, 360)):
    return Image.frombytes("RGB", size, bytes(raw), "raw", "BGR;16")


def wait_firmware(config, log, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with Bench(target(config), log) as bench:
                while time.monotonic() < deadline:
                    try:
                        return bench.state()
                    except LabError:
                        continue
        except OSError:
            time.sleep(0.5)
        except LabError:
            time.sleep(0.5)
    raise LabError(f"Development firmware did not respond ({log})")


def compare(actual, reference, diff=None):
    with Image.open(actual) as actual_image, Image.open(reference) as reference_image:
        a, b = actual_image.convert("RGB"), reference_image.convert("RGB")
    if a.size != b.size:
        raise LabError(f"Image geometry differs ({a.size} vs {b.size})")
    delta = ImageChops.difference(a, b)
    if diff is not None:
        diff.parent.mkdir(parents=True, exist_ok=True)
        delta.save(diff)
    changed = sum(pixel != (0, 0, 0) for pixel in delta.get_flattened_data())
    return {"same": changed == 0, "changed_pixels": changed,
            "pixels": a.width * a.height, "bounds": delta.getbbox()}
