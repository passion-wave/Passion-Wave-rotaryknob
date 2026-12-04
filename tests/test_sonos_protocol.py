"""Host build and run of the Sonos protocol unit test (4.1 direct Sonos route)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("c++") is None, reason="no host C++ compiler")
def test_sonos_protocol_host(tmp_path):
    binary = tmp_path / "sonos_protocol_test"
    subprocess.run(
        ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-o", str(binary),
         str(ROOT / "tests/sonos_protocol_test.cpp")],
        check=True,
    )
    result = subprocess.run([str(binary)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "OK"
