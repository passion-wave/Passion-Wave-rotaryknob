#!/usr/bin/env python3
"""Writes the raw serial output of a knob to a file for a fixed time.

    python3 tools/serial-capture.py PORT SECONDS FILE

Unlike tools/serial-logs.sh (interactive screen) this runs unattended, for
example while a test or a measurement runs. DTR and RTS stay low when the port
opens, so most adapters do not reset the chip. Some CH340 bridges still reset
once on open. Do not open the Bridge port within about a minute after an OTA.
Needs pyserial.
"""
import sys
import time

import serial


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    port, seconds, target = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    link = serial.Serial()
    link.port, link.baudrate, link.timeout = port, 115200, 0.3
    link.dtr = link.rts = False
    link.open()
    end, size = time.monotonic() + seconds, 0
    with open(target, "wb") as out:
        while time.monotonic() < end:
            chunk = link.read(4096)
            if chunk:
                out.write(chunk)
                size += len(chunk)
    link.close()
    print(f"{size} Bytes in {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
