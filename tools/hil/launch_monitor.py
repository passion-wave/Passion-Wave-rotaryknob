"""Render a LaunchAgent for the current checkout without embedding credentials."""

import argparse
import hashlib
import plistlib
from pathlib import Path


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    root = Path(__file__).resolve().parents[2]
    storage = root / ".hil"
    suffix = hashlib.sha256(str(root).encode()).hexdigest()[:10]
    label = f"com.passionwave.hil.{suffix}"
    data = {
        "Label": label,
        "ProgramArguments": [str(storage / "venv/bin/python"), "-m", "tools.hil.monitor"],
        "WorkingDirectory": str(root),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 20,
        "StandardOutPath": str(storage / "monitor.stdout.log"),
        "StandardErrorPath": str(storage / "monitor.stderr.log"),
    }
    destination = args.destination / f"{label}.plist"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("wb") as stream:
        plistlib.dump(data, stream)
    print(destination)
