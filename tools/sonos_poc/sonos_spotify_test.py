#!/usr/bin/env python3
"""Play a Spotify playlist/album/track on a Sonos player through the Sonos-native Spotify account `sn`.

Usage: sonos_spotify_test.py <sonos-ip> <spotify-link-or-uri> <sn> [volume]

Replaces the player's queue. Volume is capped for the start; mute is restored afterwards.
"""
import contextlib
import html
import importlib.util
import re
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

spec = importlib.util.spec_from_file_location("p", str(Path(__file__).with_name("sonos_probe.py")))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

I = "<InstanceID>0</InstanceID>"
AVT = ("/MediaRenderer/AVTransport/Control", "AVTransport")
RC = ("/MediaRenderer/RenderingControl/Control", "RenderingControl")
# Spotify item type -> (DIDL id prefix, URI prefix, UPnP class, flags)
KINDS = {
    "playlist": ("1006206c", "x-rincon-cpcontainer:1006206c", "object.container.playlistContainer", 8300),
    "album": ("1004206c", "x-rincon-cpcontainer:1004206c", "object.container.album.musicAlbum", 108),
    "track": ("00032020", "x-sonos-spotify:", "object.item.audioItem.musicTrack", 8232),
}


def parse_spotify(ref):
    m = re.search(r"(playlist|album|track)[/:]([0-9A-Za-z]{22})", ref)
    if not m:
        sys.exit(f"Keine Spotify-Playlist/Album/Titel erkannt: {ref}")
    return m.group(1), m.group(2)


def spotify_service(ip):
    services = html.unescape(p.soap(ip, "/MusicServices/Control", "MusicServices", "ListAvailableServices", ""))
    m = re.search(r'<Service [^>]*?Id="(\d+)"[^>]*?Name="Spotify"', services)
    if not m:
        sys.exit("Spotify ist auf diesem Sonos nicht verfügbar.")
    sid = int(m.group(1))
    return sid, sid * 256 + 7  # Sonos service type used in the account token


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    ip, ref, sn = sys.argv[1], sys.argv[2], int(sys.argv[3])
    vol = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    kind, sp_id = parse_spotify(ref)
    sid, stype = spotify_service(ip)
    udn = p.tag(p.urllib.request.urlopen(f"http://{ip}:1400/xml/device_description.xml", timeout=4)
                .read().decode(), "UDN").removeprefix("uuid:")
    item_prefix, uri_prefix, upnp_class, flags = KINDS[kind]
    encoded = f"spotify%3a{kind}%3a{sp_id}"
    uri = f"{uri_prefix}{encoded}?sid={sid}&flags={flags}&sn={sn}"
    meta = (
        '<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
        'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
        'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
        f'<item id="{item_prefix}{encoded}" parentID="" restricted="true"><dc:title></dc:title>'
        f"<upnp:class>{upnp_class}</upnp:class>"
        f'<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">'
        f"SA_RINCON{stype}_X_#Svc{stype}-0-Token</desc></item></DIDL-Lite>"
    )
    print(f"Spotify {kind} {sp_id} | sid={sid} Diensttyp={stype} sn={sn}")

    def avt(action, args="", timeout=4):
        return p.soap(ip, *AVT, action, I + args, timeout=timeout)

    def rc(action, args=""):
        return p.soap(ip, *RC, action, I + "<Channel>Master</Channel>" + args)

    current = html.unescape(p.tag(avt("GetMediaInfo"), "CurrentURI"))
    if current.startswith("x-rincon:"):
        # Group member: transport commands are rejected. Leave the group like the Sonos app does for one room.
        print(f"Lautsprecher folgt Gruppe {current[9:]}; löse ihn als eigenen Raum heraus.")
        avt("BecomeCoordinatorOfStandaloneGroup")
        time.sleep(1)
    base_vol = p.tag(rc("GetVolume"), "CurrentVolume")
    base_mute = p.tag(rc("GetMute"), "CurrentMute")
    t0 = time.monotonic()
    with contextlib.suppress(Exception):
        avt("Stop")
    rc("SetVolume", f"<DesiredVolume>{min(vol, int(base_vol))}</DesiredVolume>")
    rc("SetMute", "<DesiredMute>0</DesiredMute>")
    avt("RemoveAllTracksFromQueue")
    t_add = time.monotonic()
    added = avt("AddURIToQueue", timeout=120, args=
                f"<EnqueuedURI>{escape(uri)}</EnqueuedURI><EnqueuedURIMetaData>{escape(meta)}</EnqueuedURIMetaData>"
                "<DesiredFirstTrackNumberEnqueued>0</DesiredFirstTrackNumberEnqueued><EnqueueAsNext>0</EnqueueAsNext>")
    print(f"Eingereiht: {p.tag(added, 'NumTracksAdded')} Titel in {time.monotonic() - t_add:.1f} s, "
          f"Warteschlange {p.tag(added, 'NewQueueLength')}")
    avt("SetAVTransportURI", f"<CurrentURI>x-rincon-queue:{udn}#0</CurrentURI><CurrentURIMetaData></CurrentURIMetaData>")
    avt("Seek", "<Unit>TRACK_NR</Unit><Target>1</Target>")
    avt("Play", "<Speed>1</Speed>")
    print(f"Befehlskette fertig nach {(time.monotonic() - t0) * 1000:.0f} ms")
    playing_at = None
    for _ in range(40):
        time.sleep(0.5)
        if p.tag(avt("GetTransportInfo"), "CurrentTransportState") == "PLAYING":
            playing_at = time.monotonic() - t0
            break
    time.sleep(3)
    pos = avt("GetPositionInfo")
    track = html.unescape(p.tag(pos, "TrackURI"))
    meta_now = html.unescape(p.tag(pos, "TrackMetaData"))
    print(f"PLAYING nach {playing_at:.1f} s" if playing_at else "Kein PLAYING erreicht")
    print(f"Titel {p.tag(pos, 'Track')}: {p.tag(meta_now, 'dc:title')[:50]} – {p.tag(meta_now, 'dc:creator')[:40]}")
    print(f"Konto im Titel: sn={re.search(r'sn=(\d+)', track).group(1) if 'sn=' in track else '-'}, "
          f"Position {p.tag(pos, 'RelTime')}, Lautstärke {p.tag(rc('GetVolume'), 'CurrentVolume')}")
    rc("SetMute", f"<DesiredMute>{base_mute}</DesiredMute>")
    return 0 if playing_at else 1


if __name__ == "__main__":
    sys.exit(main())
