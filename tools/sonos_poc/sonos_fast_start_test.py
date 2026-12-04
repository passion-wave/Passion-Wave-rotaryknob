#!/usr/bin/env python3
"""Fast start for long Spotify playlists on Sonos: a few known tracks first, the rest while playing.

Usage: sonos_fast_start_test.py <speaker-uuid> <spotify-playlist> <sn> [volume] [first]

1. Learn: the first <first> track entries (URI + DIDL) come from the speaker's current queue
   (it must hold this playlist, e.g. started from the knob). Otherwise one full enqueue runs first.
2. Fast start: clear the queue, add only those tracks, play. Measures time to PLAYING.
3. Background: append the whole playlist while it plays. Polls state and position to detect stalls.
4. Remove the duplicated first tracks from the appended part and verify the queue order.

Prints no addresses or identifiers. Volume is capped for the test; volume and mute are restored.
"""
import contextlib
import html
import importlib.util
import itertools
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

spec = importlib.util.spec_from_file_location("p", str(Path(__file__).with_name("sonos_probe.py")))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

I = "<InstanceID>0</InstanceID>"
AVT = ("/MediaRenderer/AVTransport/Control", "AVTransport")
RC = ("/MediaRenderer/RenderingControl/Control", "RenderingControl")
CD = ("/MediaServer/ContentDirectory/Control", "ContentDirectory")
DIDL_OPEN = ('<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
             'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
             'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
             'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">')


def hms(value):
    parts = value.split(":")
    try:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except (IndexError, ValueError):
        return -1.0


def resolve(uuid):
    for ip, location in p.discover().items():
        with contextlib.suppress(Exception):
            desc = urllib.request.urlopen(location, timeout=3).read().decode()
            if p.tag(desc, "UDN").removeprefix("uuid:") == uuid:
                return ip
    sys.exit("Ziel-Lautsprecher nicht gefunden.")


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    uuid, ref, sn = sys.argv[1], sys.argv[2], int(sys.argv[3])
    vol = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    first = int(sys.argv[5]) if len(sys.argv) > 5 else 3
    m = re.search(r"playlist[/:]([0-9A-Za-z]{22})", ref)
    if not m:
        sys.exit("Keine Spotify-Playlist erkannt.")
    ip = resolve(uuid)
    sid = 9
    stype = sid * 256 + 7
    token = f"SA_RINCON{stype}_X_#Svc{stype}-0-Token"
    encoded = f"spotify%3aplaylist%3a{m.group(1)}"
    container_uri = f"x-rincon-cpcontainer:1006206c{encoded}?sid={sid}&flags=8300&sn={sn}"
    container_meta = (DIDL_OPEN + f'<item id="1006206c{encoded}" parentID="" restricted="true"><dc:title></dc:title>'
                      "<upnp:class>object.container.playlistContainer</upnp:class>"
                      f'<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">{token}</desc>'
                      "</item></DIDL-Lite>")

    def avt(action, args="", timeout=4):
        return p.soap(ip, *AVT, action, I + args, timeout=timeout)

    def rc(action, args=""):
        return p.soap(ip, *RC, action, I + "<Channel>Master</Channel>" + args)

    def queue(start, count):
        r = p.soap(ip, *CD, "Browse",
                   f"<ObjectID>Q:0</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag><Filter>*</Filter>"
                   f"<StartingIndex>{start}</StartingIndex><RequestedCount>{count}</RequestedCount>"
                   "<SortCriteria></SortCriteria>", timeout=10)
        didl = html.unescape(p.tag(r, "Result"))
        items = re.findall(r"<item .*?</item>", didl, re.DOTALL)
        return int(p.tag(r, "TotalMatches") or 0), items

    def item_uri(item):
        return html.unescape(p.tag(re.sub(r"<res [^>]*>", "<res>", item), "res"))

    def item_meta(item):
        # Queue DIDL (id "Q:0/n") is rejected for enqueueing (UPnP 800). Build the
        # track metadata like the knob does: Spotify track id plus account token.
        uri = item_uri(item)
        track = re.search(r"spotify%3atrack%3a[0-9A-Za-z]{22}", uri)
        title = escape(html.unescape(p.tag(item, "dc:title")))
        return (DIDL_OPEN + f'<item id="00032020{track.group(0) if track else ""}" parentID="" restricted="true">'
                f"<dc:title>{title}</dc:title><upnp:class>object.item.audioItem.musicTrack</upnp:class>"
                f'<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">{token}</desc>'
                "</item></DIDL-Lite>")

    def add(uri, meta, timeout=4):
        return avt("AddURIToQueue", timeout=timeout, args=
                   f"<EnqueuedURI>{escape(uri)}</EnqueuedURI><EnqueuedURIMetaData>{escape(meta)}"
                   "</EnqueuedURIMetaData><DesiredFirstTrackNumberEnqueued>0</DesiredFirstTrackNumberEnqueued>"
                   "<EnqueueAsNext>0</EnqueueAsNext>")

    current = html.unescape(p.tag(avt("GetMediaInfo"), "CurrentURI"))
    if current.startswith("x-rincon:"):
        print("Lautsprecher folgt einer Gruppe; löse ihn heraus.")
        avt("BecomeCoordinatorOfStandaloneGroup")
        time.sleep(1)
    was_playing = p.tag(avt("GetTransportInfo"), "CurrentTransportState") == "PLAYING"
    base_vol = p.tag(rc("GetVolume"), "CurrentVolume")
    base_mute = p.tag(rc("GetMute"), "CurrentMute")
    rc("SetVolume", f"<DesiredVolume>{min(vol, int(base_vol))}</DesiredVolume>")
    rc("SetMute", "<DesiredMute>0</DesiredMute>")

    try:
        return run(avt, rc, queue, item_uri, item_meta, add, uuid, first, container_uri, container_meta)
    finally:
        if not was_playing:
            with contextlib.suppress(Exception):
                avt("Pause")
        rc("SetVolume", f"<DesiredVolume>{base_vol}</DesiredVolume>")
        rc("SetMute", f"<DesiredMute>{base_mute}</DesiredMute>")


def run(avt, rc, queue, item_uri, item_meta, add, uuid, first, container_uri, container_meta):
    # 1. Learn the first entries from the queue.
    total, items = queue(0, first)
    print(f"Warteschlange vorher: {total} Titel")
    if total < 100:
        print("Warteschlange hält die Playlist nicht: einmal komplett einreihen (Lernlauf).")
        avt("RemoveAllTracksFromQueue")
        t = time.monotonic()
        add(container_uri, container_meta, timeout=120)
        print(f"Lernlauf: {time.monotonic() - t:.1f} s")
        total, items = queue(0, first)
    learned = [(item_uri(i), item_meta(i)) for i in items]
    titles = [html.unescape(p.tag(i, "dc:title"))[:40] for i in items]
    print(f"Gelernt: {len(learned)} Einträge: {' | '.join(titles)}")

    # 2. Fast start with the learned entries only.
    t0 = time.monotonic()
    with contextlib.suppress(Exception):
        avt("Stop")
    avt("RemoveAllTracksFromQueue")
    for uri, meta in learned:
        add(uri, meta)
    udn = uuid
    avt("SetAVTransportURI", f"<CurrentURI>x-rincon-queue:{udn}#0</CurrentURI><CurrentURIMetaData></CurrentURIMetaData>")
    avt("SetPlayMode", "<NewPlayMode>NORMAL</NewPlayMode>")
    avt("Seek", "<Unit>TRACK_NR</Unit><Target>1</Target>")
    avt("Play", "<Speed>1</Speed>")
    commands_ms = (time.monotonic() - t0) * 1000
    playing_at = None
    while time.monotonic() - t0 < 15:
        if p.tag(avt("GetTransportInfo"), "CurrentTransportState") == "PLAYING":
            playing_at = time.monotonic() - t0
            break
        time.sleep(0.2)
    print(f"Schnellstart: Befehle {commands_ms:.0f} ms, PLAYING nach "
          + (f"{playing_at:.1f} s" if playing_at else "– (nicht erreicht)"))
    if not playing_at:
        return 1
    time.sleep(2)

    # 3. Append the whole playlist in the background and watch playback.
    result = {}

    def append():
        t = time.monotonic()
        try:
            r = add(container_uri, container_meta, timeout=120)
            result.update(added=p.tag(r, "NumTracksAdded"), length=p.tag(r, "NewQueueLength"))
        except Exception as exc:  # noqa: BLE001 - report any failure of the background step
            result["error"] = str(exc)
        result["seconds"] = time.monotonic() - t

    worker = threading.Thread(target=append)
    t_append = time.monotonic()
    worker.start()
    samples = []
    while worker.is_alive() or time.monotonic() - t_append < 3:
        t = time.monotonic()
        try:
            state = p.tag(avt("GetTransportInfo", timeout=6), "CurrentTransportState")
            pos = avt("GetPositionInfo", timeout=6)
            samples.append((t - t_append, time.monotonic() - t, state, hms(p.tag(pos, "RelTime")),
                            p.tag(pos, "Track")))
        except Exception as exc:  # noqa: BLE001
            samples.append((t - t_append, time.monotonic() - t, f"Fehler {exc}", -1.0, "?"))
        time.sleep(0.5)
    worker.join()
    states = {s[2] for s in samples}
    slowest = max(s[1] for s in samples)
    gaps = [b[3] - a[3] - (b[0] - a[0]) for a, b in itertools.pairwise(samples) if a[3] >= 0 and b[3] >= 0]
    lag = min(gaps) if gaps else 0.0
    wall = samples[-1][0] - samples[0][0]
    progressed = samples[-1][3] - samples[0][3]
    print(f"Anhängen: {result.get('seconds', 0):.1f} s, {result.get('added', '?')} Titel, "
          f"Länge {result.get('length', '?')}" + (f", FEHLER {result['error']}" if "error" in result else ""))
    print(f"Wiedergabe währenddessen: Zustände {sorted(states)}, Position +{progressed:.1f} s in {wall:.1f} s, "
          f"größter Rückstand {-lag:.1f} s, langsamste Abfrage {slowest:.1f} s, Titel {samples[-1][4]}")

    # 4. Remove the duplicated first tracks from the appended part.
    n = len(learned)
    total, dup = queue(n, n)
    same = [item_uri(i) for i in dup] == [u for u, _ in learned]
    _, after_dup = queue(2 * n, 1)
    expected_next = item_uri(after_dup[0]) if after_dup else ""
    if same:
        avt("RemoveTrackRangeFromQueue", f"<UpdateID>0</UpdateID><StartingIndex>{n + 1}</StartingIndex>"
                                         f"<NumberOfTracks>{n}</NumberOfTracks>")
        total2, head = queue(0, n + 1)
        ok = ([item_uri(i) for i in head[:n]] == [u for u, _ in learned]
              and item_uri(head[n]) == expected_next)
        print(f"Duplikate entfernt: Warteschlange {total} → {total2} Titel, Reihenfolge "
              + ("korrekt" if ok else "FALSCH"))
    else:
        print("Angehängter Teil beginnt nicht mit den gelernten Titeln – nichts entfernt.")
    tail = avt("GetTransportInfo")
    pos = avt("GetPositionInfo")
    print(f"Ende: {p.tag(tail, 'CurrentTransportState')}, Titel {p.tag(pos, 'Track')}, "
          f"Position {p.tag(pos, 'RelTime')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
