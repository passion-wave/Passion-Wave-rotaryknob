#!/usr/bin/env python3
"""Verify the writable setup sector and emit its browser manifest descriptor."""

import json
from pathlib import Path
import struct
import sys


def main() -> None:
    image = Path(sys.argv[1]).read_bytes()
    partitions = Path(sys.argv[2]).read_bytes()
    if image[0x8000:0x8000 + len(partitions)] != partitions:
        raise SystemExit("Factory image does not contain its compiled partition table")

    entry = struct.Struct("<HBBLL16sL")
    for magic, kind, subtype, offset, size, label, flags in entry.iter_unpack(partitions):
        if magic != 0x50AA:
            break
        if label.rstrip(b"\0") != b"pw_setup":
            continue
        if (kind, subtype, size, flags) != (1, 0x40, 4096, 0):
            raise SystemExit("Invalid RotaryKnob setup partition")
        if offset % size or offset < len(image):
            raise SystemExit("RotaryKnob setup partition overlaps the factory image")
        print(json.dumps({"format": 1, "offset": offset, "size": size}))
        return
    raise SystemExit("Factory partition table lacks the RotaryKnob setup sector")


if __name__ == "__main__":
    main()
