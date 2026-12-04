#!/usr/bin/env python3
"""Learn mode: watch Sonos players read-only until a Sonos-app Spotify track reveals its account `sn`."""
import html
import importlib.util
import re
import sys
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("p", str(Path(__file__).with_name("sonos_probe.py")))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

I = "<InstanceID>0</InstanceID>"
TIMEOUT = float(sys.argv[1]) if len(sys.argv) > 1 else 180.0


def snapshot(ip):
    pos = p.soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetPositionInfo", I)
    media = p.soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetMediaInfo", I)
    state = p.tag(p.soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetTransportInfo", I),
                  "CurrentTransportState")
    return state, html.unescape(p.tag(pos, "TrackURI")), html.unescape(p.tag(media, "CurrentURI")), pos, media


def main():
    players = p.discover()
    print(f"Beobachte {len(players)} Sonos-Geräte bis zu {TIMEOUT:.0f} s ...", flush=True)
    seen = {}
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        for ip in players:
            try:
                state, track, current, pos, _media = snapshot(ip)
            except Exception:  # noqa: BLE001, S112 - a sleeping player is skipped this round
                continue
            key = (state, track, current)
            if seen.get(ip) != key:
                seen[ip] = key
                print(f"[{ip}] {state} | Quelle {current[:90]} | Titel {track[:90]}", flush=True)
            m = re.search(r"[?&]sn=(\d+)", track) or re.search(r"[?&]sn=(\d+)", current)
            if m and "spotify" in (track + current).lower():
                sid = re.search(r"[?&]sid=(\d+)", track + current)
                meta = html.unescape(p.tag(pos, "TrackMetaData"))
                token = re.search(r"SA_RINCON(\d+)_X_#Svc\d+-[0-9a-f]*-?Token", meta)
                print(f"\nANGELERNT: sn={m.group(1)}, sid={sid.group(1) if sid else '-'}, "
                      f"Metadaten-Diensttyp={token.group(1) if token else '-'}")
                print(f"Titel-URI-Muster: {re.sub(r'%3a[0-9A-Za-z]{22}', '%3a<id>', track)}")
                print(f"Quelle-URI-Muster: {re.sub(r'%3a[0-9A-Za-z]{22}', '%3a<id>', current)}")
                print(f"Metadaten-desc: {p.tag(meta, 'desc')}")
                return 0
            if current.startswith("x-sonos-vli:") and "spotify" in current:
                print(f"[{ip}] Hinweis: Spotify-App (Connect) erkannt, keine Kontokennung. Bitte Sonos-App nutzen.",
                      flush=True)
        time.sleep(2)
    print("Keine Spotify-Wiedergabe mit Kontokennung erkannt.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
