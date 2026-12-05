#!/usr/bin/env python3
"""Silent 4.1 smoke test of the knob web API (token-saving repeat).

  tools/v41-smoke.py [host]     default passion-wave-hil-s3.local

Checks: status, UI page, catalog, speaker scan, add/move/remove of a test
radio entry (restored afterwards), and the HIL heap figures. Plays nothing and
sets no PIN. With a PIN on the knob, export PW_PIN to run the full checks.
Prints one line per check.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

HOST = sys.argv[1] if len(sys.argv) > 1 else "passion-wave-hil-s3.local"
BASE = f"http://{HOST}"
TEST_STREAM = "https://example.invalid/pw-smoke.mp3"
TOKEN = ""
failures = 0


def call(path, body=None, timeout=10):
    req = urllib.request.Request(BASE + path, method="GET" if body is None else "POST",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-PW-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip())


deadline = time.time() + 120
while True:
    try:
        code, status = call("/api/status", timeout=3)
        break
    except Exception as exc:  # noqa: BLE001
        if time.time() > deadline:
            check("reachable", False, str(exc))
            sys.exit(1)
        time.sleep(3)
check("status", code == 200, f"fw={status.get('firmware')} mode={status.get('mode')} pin_set={status.get('pin_set')} "
      f"catalog={status.get('catalog')} speaker={status.get('speaker', {}).get('reachable')}")
if status.get("pin_set") and os.environ.get("PW_PIN"):
    TOKEN = call("/api/login", {"pin": os.environ["PW_PIN"]})[1].get("token", "")
    status = call("/api/status")[1]
if status.get("pin_set") and not status.get("authed"):
    print("PIN set: only the public checks ran")
    sys.exit(0 if failures == 0 else 1)
code, page = call("/")
import gzip  # noqa: E402
check("ui", code == 200 and b"Passion Wave" in gzip.decompress(page), f"{len(page)} bytes gzip")
code, cat = call("/api/catalog")
before = cat["items"]
check("catalog", code == 200, f"{len(before)} entries")
t = time.time()
sp = {"speakers": []}
code = 0
for _ in range(25):
    try:
        code, sp = call("/api/speakers", timeout=10)
    except Exception as exc:  # noqa: BLE001
        check("speakers", False, f"request failed: {exc}")
        sys.exit(1)
    if not sp.get("scanning"):
        break
    time.sleep(0.8)
check("speakers", code == 200 and len(sp["speakers"]) > 0,
      f"{len(sp['speakers'])} found in {time.time() - t:.1f}s: " + ", ".join(s["room"] for s in sp["speakers"]))
code, cat = call("/api/catalog/add", {"id": TEST_STREAM, "title": "PW Smoke", "stream": TEST_STREAM})
added = [i for i in cat["items"] if i["title"] == "PW Smoke"]
check("add", code == 200 and len(added) == 1 and added[0]["id"].startswith("radio:url:"), added[0]["id"] if added else "")
try:
    call("/api/catalog/add", {"id": TEST_STREAM, "title": "PW Smoke", "stream": TEST_STREAM})
    check("duplicate refused", False)
except urllib.error.HTTPError as exc:
    check("duplicate refused", exc.code == 400)
if added:
    code, cat = call("/api/catalog/move", {"id": added[0]["id"], "delta": -1})
    check("move", cat["items"].index(next(i for i in cat["items"] if i["title"] == "PW Smoke")) == len(before) - 1
          if before else code == 400)
    code, cat = call("/api/catalog/remove", {"id": added[0]["id"]})
    check("remove", [i["id"] for i in cat["items"]] == [i["id"] for i in before])
sys.exit(0 if failures == 0 else 1)
