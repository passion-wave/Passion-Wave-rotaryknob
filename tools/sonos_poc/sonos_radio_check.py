#!/usr/bin/env python3
"""Check which radio streams a Sonos player accepts, with the firmware's URI rule.

Searches the Radio-Browser directory the way the knob's web page does (MP3/AAC,
url_resolved) and sends SetAVTransportURI for each station. Prints one line per
station: accepted or the UPnP error code. With --play N it also plays each
accepted station for N seconds at volume 12. The prior source, volume and mute
are restored at the end.

  tools/sonos_poc/sonos_radio_check.py <sonos-ip> <search> [--limit 10] [--play 5]
  tools/sonos_poc/sonos_radio_check.py <sonos-ip> --url <stream> [--url <stream>]
"""
import argparse
import contextlib
import html
import importlib.util
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

spec = importlib.util.spec_from_file_location("p", str(Path(__file__).with_name("sonos_probe.py")))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

I = "<InstanceID>0</InstanceID>"
AVT = ("/MediaRenderer/AVTransport/Control", "AVTransport")
RC = ("/MediaRenderer/RenderingControl/Control", "RenderingControl")


def transport_uri(url, rule):
    """rule 'firmware' mirrors pw_sonos_protocol.h radio_transport_uri()."""
    if rule in ("firmware", "mp3radio-keep"):
        return "x-rincon-mp3radio://" + (url[7:] if url.startswith("http://") else url)
    if rule == "mp3radio-all":
        return "x-rincon-mp3radio://" + url.split("://", 1)[1]
    return url


def didl(title):
    return escape(
        '<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
        'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
        'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
        f'<item id="R:0/0/0" parentID="R:0/0" restricted="true"><dc:title>{escape(title)}</dc:title>'
        "<upnp:class>object.item.audioItem.audioBroadcast</upnp:class>"
        '<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">SA_RINCON65031_</desc>'
        "</item></DIDL-Lite>"
    )


def search(query, limit):
    q = urllib.parse.urlencode({"name": query, "hidebroken": "true", "order": "clickcount",
                                "reverse": "true", "limit": 40})
    req = urllib.request.Request(f"https://de1.api.radio-browser.info/json/stations/search?{q}",
                                 headers={"User-Agent": "passion-wave-lab/1"})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.load(r)
    out = []
    for s in data:
        url = s.get("url_resolved") or s.get("url") or ""
        if s.get("codec", "").upper() in ("MP3", "AAC", "AAC+") and url.startswith(("http://", "https://")):
            out.append((s["name"].strip()[:80], url, s.get("codec", "")))
    return out[:limit]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ip")
    ap.add_argument("query", nargs="?")
    ap.add_argument("--url", action="append", default=[])
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--play", type=float, default=0)
    ap.add_argument("--rule", default="firmware", choices=["firmware", "mp3radio-keep", "mp3radio-all", "direct"])
    a = ap.parse_args()
    avt = lambda action, args="": p.soap(a.ip, *AVT, action, I + args)  # noqa: E731
    rc = lambda action, args="": p.soap(a.ip, *RC, action, I + "<Channel>Master</Channel>" + args)  # noqa: E731
    stations = [(u.rsplit("/", 1)[-1] or u, u, "?") for u in a.url]
    if a.query:
        stations += search(a.query, a.limit)

    media = avt("GetMediaInfo")
    base_uri = html.unescape(p.tag(media, "CurrentURI"))
    base_meta = p.tag(media, "CurrentURIMetaData")
    base_state = p.tag(avt("GetTransportInfo"), "CurrentTransportState")
    base_vol = p.tag(rc("GetVolume"), "CurrentVolume")
    try:
        if a.play:
            rc("SetVolume", "<DesiredVolume>12</DesiredVolume>")
        for title, url, codec in stations:
            uri = transport_uri(url, a.rule)
            t0 = time.monotonic()
            try:
                avt("SetAVTransportURI", f"<CurrentURI>{escape(uri)}</CurrentURI>"
                                         f"<CurrentURIMetaData>{didl(title)}</CurrentURIMetaData>")
                verdict = f"ok {int((time.monotonic() - t0) * 1000)} ms"
            except RuntimeError as exc:
                verdict = f"ABGELEHNT ({str(exc).split(': ', 1)[-1]})"
            else:
                if a.play:
                    with contextlib.suppress(RuntimeError):
                        avt("Play", "<Speed>1</Speed>")
                    time.sleep(a.play)
                    verdict += " · " + p.tag(avt("GetTransportInfo"), "CurrentTransportState")
            print(f"{verdict:<40} {codec:<5} {title[:30]:<30} {uri[:90]}")
    finally:
        with contextlib.suppress(Exception):
            avt("Stop")
        avt("SetAVTransportURI", f"<CurrentURI>{escape(base_uri)}</CurrentURI>"
                                 f"<CurrentURIMetaData>{base_meta}</CurrentURIMetaData>")
        rc("SetVolume", f"<DesiredVolume>{base_vol}</DesiredVolume>")
        if base_state in ("PLAYING", "TRANSITIONING"):
            with contextlib.suppress(Exception):
                avt("Play", "<Speed>1</Speed>")
        print(f"Wiederhergestellt: Quelle, Lautstärke {base_vol}, Zustand vorher {base_state}")


if __name__ == "__main__":
    main()
