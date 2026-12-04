#!/usr/bin/env python3
"""Play radio variants on one Sonos player at a capped volume, then restore the exact prior state."""
import contextlib
import html
import importlib.util
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

spec = importlib.util.spec_from_file_location("p", str(Path(__file__).with_name("sonos_probe.py")))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

IP = sys.argv[1] if len(sys.argv) > 1 else sys.exit("Usage: sonos_radio_test.py <sonos-ip>")
VOL = 12
I = "<InstanceID>0</InstanceID>"
AVT = ("/MediaRenderer/AVTransport/Control", "AVTransport")
RC = ("/MediaRenderer/RenderingControl/Control", "RenderingControl")
CASES = [
    ("HTTPS direkt", "Radio Teddy Classics", "https://streamtdy.ir-media-tec.com/teddyclassics/mp3-128/web/play.mp3"),
    ("HTTP mit x-rincon-mp3radio", "Radio Teddy Kinder Disco", "x-rincon-mp3radio://streamtdy.ir-media-tec.com/disco/mp3-128/web/play.mp3"),
    ("HTTP direkt", "Radio Teddy Kinder Disco", "http://streamtdy.ir-media-tec.com/disco/mp3-128/web/play.mp3"),
]


def avt(action, args=""):
    return p.soap(IP, *AVT, action, I + args)


def rc(action, args=""):
    return p.soap(IP, *RC, action, I + "<Channel>Master</Channel>" + args)


def didl(title):
    return escape(
        '<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
        'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
        'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
        f'<item id="R:0/0/0" parentID="R:0/0" restricted="true"><dc:title>{escape(title)}</dc:title>'
        '<upnp:class>object.item.audioItem.audioBroadcast</upnp:class>'
        '<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">SA_RINCON65031_</desc>'
        "</item></DIDL-Lite>"
    )


def set_uri(uri, meta_escaped):
    avt("SetAVTransportURI", f"<CurrentURI>{escape(uri)}</CurrentURI><CurrentURIMetaData>{meta_escaped}</CurrentURIMetaData>")


# Baseline
media = avt("GetMediaInfo")
base_uri = html.unescape(p.tag(media, "CurrentURI"))
base_meta_escaped = p.tag(media, "CurrentURIMetaData")  # still XML-escaped as received
base_state = p.tag(avt("GetTransportInfo"), "CurrentTransportState")
base_vol = p.tag(rc("GetVolume"), "CurrentVolume")
base_mute = p.tag(rc("GetMute"), "CurrentMute")
print(f"Ausgangszustand: {base_state}, Lautstärke {base_vol}, stumm {base_mute}")

try:
    rc("SetMute", "<DesiredMute>0</DesiredMute>")
    rc("SetVolume", f"<DesiredVolume>{VOL}</DesiredVolume>")
    for label, title, uri in CASES:
        print(f"\n== {label}: {title}")
        t0 = time.monotonic()
        try:
            set_uri(uri, didl(title))
            avt("Play", "<Speed>1</Speed>")
        except Exception as exc:  # noqa: BLE001
            print(f"   abgelehnt: {exc}")
            continue
        print(f"   Befehle angenommen nach {(time.monotonic() - t0) * 1000:.0f} ms")
        playing_at, rel = None, []
        for _ in range(30):
            time.sleep(0.5)
            st = p.tag(avt("GetTransportInfo"), "CurrentTransportState")
            if st == "PLAYING" and playing_at is None:
                playing_at = time.monotonic() - t0
            if playing_at is not None and time.monotonic() - t0 > playing_at + 10:
                break
        pos = avt("GetPositionInfo")
        rel.append(p.tag(pos, "RelTime"))
        time.sleep(2)
        rel.append(p.tag(avt("GetPositionInfo"), "RelTime"))
        meta = html.unescape(html.unescape(p.tag(pos, "TrackMetaData")))
        stream = p.tag(meta, "r:streamContent") or "-"
        shown = p.tag(html.unescape(html.unescape(p.tag(avt("GetMediaInfo"), "CurrentURIMetaData"))), "dc:title") or "-"
        print(f"   PLAYING nach {playing_at:.1f} s" if playing_at else f"   kein PLAYING, Zustand {st}")
        print(f"   Position {rel[0]} -> {rel[1]}, Sendername laut Sonos: {shown}, Streamtitel: {stream}")
        print(f"   Lautstärke jetzt {p.tag(rc('GetVolume'), 'CurrentVolume')}")
finally:
    with contextlib.suppress(Exception):  # an already stopped player rejects Stop
        avt("Stop")
    set_uri(base_uri, base_meta_escaped)
    rc("SetVolume", f"<DesiredVolume>{base_vol}</DesiredVolume>")
    rc("SetMute", f"<DesiredMute>{base_mute}</DesiredMute>")
    m = avt("GetMediaInfo")
    print("\n== Wiederherstellung")
    print(f"   Zustand {p.tag(avt('GetTransportInfo'), 'CurrentTransportState')} (vorher {base_state}), "
          f"Lautstärke {p.tag(rc('GetVolume'), 'CurrentVolume')} (vorher {base_vol}), "
          f"stumm {p.tag(rc('GetMute'), 'CurrentMute')} (vorher {base_mute})")
    print(f"   Quelle identisch: {html.unescape(p.tag(m, 'CurrentURI')) == base_uri}, "
          f"Metadaten identisch: {p.tag(m, 'CurrentURIMetaData') == base_meta_escaped}")
