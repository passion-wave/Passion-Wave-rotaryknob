#!/usr/bin/env python3
"""Read-only Sonos LAN probe: SSDP discovery plus transport, position and volume state."""
import re
import socket
import sys
import urllib.error
import urllib.request

MSEARCH = (
    "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
    "MX: 2\r\nST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n"
)


def discover(timeout=3.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.settimeout(timeout)
    s.sendto(MSEARCH.encode(), ("239.255.255.250", 1900))
    found = {}
    try:
        while True:
            data, addr = s.recvfrom(4096)
            loc = re.search(r"(?im)^location:\s*(\S+)", data.decode(errors="replace"))
            if loc:
                found[addr[0]] = loc.group(1)
    except TimeoutError:
        pass
    return found


def tag(xml, name):
    m = re.search(rf"<{name}>(.*?)</{name}>", xml, re.DOTALL)
    return m.group(1) if m else ""


def soap(ip, path, service, action, args="", timeout=4):
    body = (
        '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
        f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">{args}</u:{action}>'
        "</s:Body></s:Envelope>"
    )
    req = urllib.request.Request(
        f"http://{ip}:1400{path}", data=body.encode(),
        headers={"Content-Type": 'text/xml; charset="utf-8"',
                 "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"'},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        code = tag(exc.read().decode(errors="replace"), "errorCode") or "?"
        raise RuntimeError(f"{action} abgelehnt: HTTP {exc.code}, UPnP-Fehler {code}") from None


def main():
    players = discover()
    if not players:
        print("Keine Sonos-Geräte gefunden.")
        return 1
    for ip, loc in sorted(players.items()):
        desc = urllib.request.urlopen(loc, timeout=4).read().decode(errors="replace")
        print(f"\n== {ip}  {tag(desc, 'roomName')} | {tag(desc, 'modelName')} | "
              f"SW {tag(desc, 'displaySoftwareVersion')} | {tag(desc, 'UDN')}")
        inst = "<InstanceID>0</InstanceID>"
        try:
            t = soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetTransportInfo", inst)
            p = soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetPositionInfo", inst)
            m = soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetMediaInfo", inst)
            v = soap(ip, "/MediaRenderer/RenderingControl/Control", "RenderingControl", "GetVolume",
                     inst + "<Channel>Master</Channel>")
            print(f"   Zustand {tag(t, 'CurrentTransportState')}, Lautstärke {tag(v, 'CurrentVolume')}")
            print(f"   Quelle  {tag(m, 'CurrentURI')}")
            print(f"   Titel-URI {tag(p, 'TrackURI')}")
        except Exception as exc:  # noqa: BLE001 - probe output only
            print(f"   Status nicht lesbar: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
