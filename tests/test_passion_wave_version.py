"""PW-HA-013: one version name, valid without a restart while the code is unchanged."""

import json
import logging
from pathlib import Path
import shutil

import pytest

from custom_components.passion_wave import version

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components" / "passion_wave"


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """A copy of the integration as the Marketplace installs it."""
    target = tmp_path / "passion_wave"
    shutil.copytree(PACKAGE, target, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(version, "_running_code", version.code_fingerprint(target))
    monkeypatch.setattr(version, "_current", version.read_version(target))
    monkeypatch.setattr(version, "_restart_logged", False)
    sent = []
    monkeypatch.setattr(version, "async_dispatcher_send", lambda _hass, signal: sent.append(signal))
    return target, sent


def _set_version(root, value):
    path = root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["version"] = value
    path.write_text(json.dumps(manifest, indent=2))


def test_release_names():
    assert version.release_name("4.1.0b13") == "4.1.0-beta.13"
    assert version.release_name("4.1.0a2") == "4.1.0-alpha.2"
    assert version.release_name("4.1.0rc1") == "4.1.0-rc.1"
    assert version.release_name("4.1.0") == "4.1.0"
    with pytest.raises(ValueError):
        version.release_name("4.1")


def test_the_name_equals_the_release_in_every_part():
    assert version.integration_version() == (ROOT / "VERSION").read_text().strip()
    for path in PACKAGE.glob("*.py"):  # the manifest is the only place
        assert version.integration_version() not in path.read_text(), path.name


def test_only_the_name_changed_needs_no_restart(installed):
    root, sent = installed
    _set_version(root, "9.9.9b1")
    assert version._apply(None, version.read_version(root), version.code_fingerprint(root))
    assert version.integration_version() == "9.9.9-beta.1"
    assert sent == [version.SIGNAL_VERSION_CHANGED]
    assert not version._apply(None, version.read_version(root), version.code_fingerprint(root))
    assert len(sent) == 1


@pytest.mark.parametrize("changed", ["broker.py", "translations/de.json", "services.yaml"])
def test_changed_code_keeps_the_running_name_until_the_restart(installed, caplog, changed):
    root, sent = installed
    running = version.integration_version()
    _set_version(root, "9.9.9b1")
    path = root / changed
    path.write_text(path.read_text() + "\n")
    with caplog.at_level(logging.INFO):
        for _ in range(2):
            assert not version._apply(None, version.read_version(root), version.code_fingerprint(root))
    assert version.integration_version() == running and sent == []
    assert caplog.text.count("starts with the next restart") == 1


def test_other_manifest_changes_need_the_restart(installed):
    root, _sent = installed
    before = version.code_fingerprint(root)
    path = root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["dependencies"].append("mqtt")
    path.write_text(json.dumps(manifest))
    assert version.code_fingerprint(root) != before


def test_bytecode_does_not_count_as_a_change(installed):
    root, _sent = installed
    before = version.code_fingerprint(root)
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "broker.cpython-314.pyc").write_bytes(b"x")
    assert version.code_fingerprint(root) == before
