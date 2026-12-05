#!/usr/bin/env python3
"""Write the setup identity sector that the web installer writes (lab use).

Both processors of one knob must carry the same name and setup hash; the
PassionWave integration then offers them as one RotaryKnob. Record layout as
in esphome/onboarding_identity.h: "PWI1", name length, SHA-256 digest,
name (48 bytes, zero padded), FNV-1a 32 (little endian) over all before it.

  tools/lab-setup-identity.py "Labor Knob" SEED out.bin
The digest is SHA-256 of SEED, so the same SEED gives both chips one pair.
"""
import hashlib
import sys

name, seed, out = sys.argv[1], sys.argv[2], sys.argv[3]
raw = " ".join(name.split()).encode()
if not raw or len(raw) > 32:
    raise SystemExit("name must be 1-32 bytes")
record = b"PWI1" + bytes([len(raw)]) + hashlib.sha256(seed.encode()).digest() + raw.ljust(48, b"\0")
checksum = 2166136261
for byte in record:
    checksum = ((checksum ^ byte) * 16777619) & 0xFFFFFFFF
record += checksum.to_bytes(4, "little")
open(out, "wb").write(record.ljust(4096, b"\xff"))
print(hashlib.sha256(seed.encode()).hexdigest())
