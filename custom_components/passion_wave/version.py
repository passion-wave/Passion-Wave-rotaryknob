"""Installed version of the integration (PW-HA-013).

The version name lives only in ``manifest.json``. Integration, Bridge and S3
always carry the same name; a constant in the Python code kept the old name in
memory until Home Assistant restarted, even when nothing but the name changed.

The name on disk is valid for the running code as long as all other files are
the ones this process started with. With changed code the old name stays until
the restart, because the old code is what runs.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import re

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

_LOGGER = logging.getLogger(__name__)
_ROOT = Path(__file__).parent
_MANIFEST = "manifest.json"
_HA_VERSION = re.compile(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?")
_CHANNELS = {"a": "alpha", "b": "beta", "rc": "rc"}

SIGNAL_VERSION_CHANGED = "passion_wave_version_changed"


def release_name(ha_version: str) -> str:
    """Name on the knob and in releases: ``1.2.3b4`` is ``1.2.3-beta.4``."""
    match = _HA_VERSION.fullmatch(ha_version)
    if match is None:
        raise ValueError(f"unexpected manifest version {ha_version!r}")
    base, channel, number = match.groups()
    return f"{base}-{_CHANNELS[channel]}.{number}" if channel else base


def read_version(root: Path = _ROOT) -> str:
    """Version name of the files on disk."""
    return release_name(json.loads((root / _MANIFEST).read_text(encoding="utf-8"))["version"])


def code_fingerprint(root: Path = _ROOT) -> str:
    """Everything that only a restart can load: all files but the manifest version."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or "__pycache__" in relative.parts or path.name.startswith("."):
            continue
        data = path.read_bytes()
        if relative.as_posix() == _MANIFEST:
            manifest = json.loads(data)
            manifest.pop("version", None)
            data = json.dumps(manifest, sort_keys=True).encode()
        digest.update(f"{relative.as_posix()}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


# Home Assistant imports integrations in an executor thread.
_running_code = code_fingerprint()
_current = read_version()
_restart_logged = False


def integration_version() -> str:
    """Version name of the running integration."""
    return _current


def _read_installed() -> tuple[str, str] | None:
    try:
        return read_version(), code_fingerprint()
    except (OSError, ValueError, KeyError):  # the Marketplace is replacing the files
        return None


async def async_refresh(hass: HomeAssistant) -> bool:
    """Take over a new name when only the name changed; True when it did."""
    installed = await hass.async_add_executor_job(_read_installed)
    return installed is not None and _apply(hass, *installed)


@callback
def _apply(hass: HomeAssistant, version: str, code: str) -> bool:
    global _current, _restart_logged  # noqa: PLW0603 - one integration per process
    if version == _current:
        return False
    if code != _running_code:
        if not _restart_logged:
            _restart_logged = True
            _LOGGER.info("PassionWave %s is installed; it starts with the next restart", version)
        return False
    _LOGGER.info("PassionWave %s is active without a restart (was %s)", version, _current)
    _current = version
    async_dispatcher_send(hass, SIGNAL_VERSION_CHANGED)
    return True
