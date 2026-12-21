// Host test for esphome/pw_sonos_protocol.h. Expected values are the exact
// strings that played on a Sonos Roam 2 in proof of concept A1
// (docs/v41-progress-log.md, steps 5-9).
#include <cstdio>
#include <string>

#include "../esphome/pw_sonos_protocol.h"

static int failures = 0;

#define CHECK_EQ(actual, expected)                                                           \
  do {                                                                                       \
    const auto a_ = (actual);                                                                \
    const auto e_ = (expected);                                                              \
    if (!(a_ == e_)) {                                                                       \
      std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #actual);                          \
      failures++;                                                                            \
    }                                                                                        \
  } while (0)

int main() {
  using namespace pw_sonos;

  // Spotify references from links and URIs.
  auto pl = parse_spotify("https://open.spotify.com/playlist/37i9dQZF1DXaIrEwuQ3hyy?si=abc&utm_source=copy-link");
  CHECK_EQ(pl.kind, Kind::SPOTIFY_PLAYLIST);
  CHECK_EQ(pl.id, std::string("37i9dQZF1DXaIrEwuQ3hyy"));
  CHECK_EQ(parse_spotify("spotify:album:4aawyAB9vmqN3uQ7FjRGTy").kind, Kind::SPOTIFY_ALBUM);
  CHECK_EQ(parse_spotify("spotify:track:7xWvRVssTTECvWCDNgCzSH").kind, Kind::SPOTIFY_TRACK);
  CHECK_EQ(parse_spotify("spotify:playlist:tooshort").kind, Kind::UNKNOWN);
  CHECK_EQ(parse_spotify("https://example.com/radio.mp3").kind, Kind::UNKNOWN);

  // Enqueue URI and token exactly as proven on the Roam 2 (sid 9, sn 5).
  const Enqueue e = spotify_enqueue(pl, 9, 5);
  CHECK_EQ(e.uri, std::string("x-rincon-cpcontainer:1006206cspotify%3aplaylist%3a37i9dQZF1DXaIrEwuQ3hyy"
                              "?sid=9&flags=8300&sn=5"));
  CHECK_EQ(e.metadata.find("SA_RINCON2311_X_#Svc2311-0-Token") != std::string::npos, true);
  CHECK_EQ(e.metadata.find("item id=\"1006206cspotify%3aplaylist%3a37i9dQZF1DXaIrEwuQ3hyy\"") != std::string::npos,
           true);
  CHECK_EQ(service_type(9), 2311u);
  const Enqueue t = spotify_enqueue(parse_spotify("spotify:track:7xWvRVssTTECvWCDNgCzSH"), 9, 5);
  CHECK_EQ(t.uri, std::string("x-sonos-spotify:spotify%3atrack%3a7xWvRVssTTECvWCDNgCzSH?sid=9&flags=8232&sn=5"));

  // AddURIToQueue escapes URI and DIDL once for the SOAP body.
  const Soap add = add_to_queue(e);
  CHECK_EQ(add.action, std::string("AddURIToQueue"));
  CHECK_EQ(add.body.find("?sid=9&amp;flags=8300&amp;sn=5</EnqueuedURI>") != std::string::npos, true);
  CHECK_EQ(add.body.find("&lt;DIDL-Lite") != std::string::npos, true);
  CHECK_EQ(add.soap_action(), std::string("\"urn:schemas-upnp-org:service:AVTransport:1#AddURIToQueue\""));

  // Radio URIs: every stream gets the Sonos radio scheme; HTTPS keeps its
  // scheme inside it. A direct HTTPS URI without a file extension was refused
  // with UPnP 714 (Bayern 3, step 22).
  CHECK_EQ(radio_transport_uri("http://streamtdy.ir-media-tec.com/disco/mp3-128/web/play.mp3"),
           std::string("x-rincon-mp3radio://streamtdy.ir-media-tec.com/disco/mp3-128/web/play.mp3"));
  CHECK_EQ(radio_transport_uri("https://streamtdy.ir-media-tec.com/teddyclassics/mp3-128/web/play.mp3"),
           std::string("x-rincon-mp3radio://https://streamtdy.ir-media-tec.com/teddyclassics/mp3-128/web/play.mp3"));
  CHECK_EQ(radio_transport_uri("https://dispatcher.rndfnk.com/br/br3/live/mp3/mid"),
           std::string("x-rincon-mp3radio://https://dispatcher.rndfnk.com/br/br3/live/mp3/mid"));
  const Soap radio = set_uri(radio_transport_uri("https://example.org/a?b=1&c=2"), radio_metadata("X"));
  CHECK_EQ(radio.body.find("<CurrentURI>x-rincon-mp3radio://https://example.org/a?b=1&amp;c=2</CurrentURI>") !=
               std::string::npos,
           true);
  CHECK_EQ(upnp_error("<s:Fault><detail><UPnPError><errorCode>714</errorCode></UPnPError></detail></s:Fault>"),
           std::string("714"));
  CHECK_EQ(upnp_error(""), std::string("-"));

  // Redirect targets reported as dc:title are file names, not titles (step 23).
  CHECK_EQ(looks_like_stream_file("stream.mp3?cid=01FBPVFWX7C216W6WY4M4M7MF7&sid=3N3z"), true);
  CHECK_EQ(looks_like_stream_file("irm-rtclassics-mp3-128-8111762?sABC=6o1445ps#1#cynl.zc3#jro"), true);
  CHECK_EQ(looks_like_stream_file("https://example.org/live"), true);
  CHECK_EQ(is_local_queue("x-rincon-queue:RINCON_000E58000000001400#0"), true);
  CHECK_EQ(is_local_queue("x-rincon-queue:RINCON_000E58000000001400#22"), false);
  CHECK_EQ(is_local_queue("x-rincon-queue:RINCON_000E58000000001400#10"), false);
  CHECK_EQ(is_local_queue("x-rincon-mp3radio://example.org/live"), false);
  CHECK_EQ(is_local_queue(""), false);
  CHECK_EQ(looks_like_stream_file("Bayern 3"), false);
  CHECK_EQ(looks_like_stream_file("Smile"), false);
  CHECK_EQ(looks_like_stream_file("Mr. Brightside (Live)"), false);
  CHECK_EQ(looks_like_stream_file(""), false);

  // Previous: first press restarts, a second press within 2 s goes back.
  CHECK_EQ(previous_goes_back(5000, 0, false), false);
  CHECK_EQ(previous_goes_back(6500, 5000, true), true);
  CHECK_EQ(previous_goes_back(7000, 5000, true), false);
  CHECK_EQ(previous_goes_back(100, 0xFFFFFF00u, true), true);  // millis() wrap
  CHECK_EQ(album_art_url("192.0.2.10", "/getaa?s=1&u=x-sonos-spotify%3a"),
           std::string("http://192.0.2.10:1400/getaa?s=1&u=x-sonos-spotify%3a"));
  CHECK_EQ(album_art_url("h", "https://i.scdn.co/image/ab67"), std::string("https://i.scdn.co/image/ab67"));
  CHECK_EQ(album_art_url("h", ""), std::string(""));
  CHECK_EQ(album_art_url("", "/getaa?x"), std::string(""));
  CHECK_EQ(album_art_url("h", "/" + std::string(600, 'a')), std::string(""));
  CHECK_EQ(seek_start().body.find("<Unit>REL_TIME</Unit><Target>0:00:00</Target>") != std::string::npos, true);
  CHECK_EQ(radio_metadata("Radio Teddy & Co").find("<dc:title>Radio Teddy &amp; Co</dc:title>") != std::string::npos,
           true);

  // Volume is clamped before it reaches the speaker.
  CHECK_EQ(set_volume(140).body.find("<DesiredVolume>100</DesiredVolume>") != std::string::npos, true);
  CHECK_EQ(set_volume(-3).body.find("<DesiredVolume>0</DesiredVolume>") != std::string::npos, true);

  // Learn mode: Sonos-app playback has sn, Spotify Connect has none.
  CHECK_EQ(learned_account("x-sonos-spotify:spotify%3atrack%3a7xWvRVssTTECvWCDNgCzSH?sid=9&flags=8232&sn=5"), 5);
  CHECK_EQ(learned_account("x-sonos-vli:RINCON_0000000000001400:2,spotify:00000000000000000000000000000000"), -1);
  CHECK_EQ(learned_account("x-rincon-mp3radio://example/stream.mp3"), -1);

  // Service discovery from ListAvailableServices.
  const std::string services =
      "<Services><Service Capabilities=\"1\" Id=\"2\" Name=\"Deezer\" Version=\"1\"/>"
      "<Service Capabilities=\"513\" Id=\"9\" Name=\"Spotify\" Version=\"1.1\" Uri=\"x\"/></Services>";
  CHECK_EQ(find_service_id(services), 9u);
  CHECK_EQ(find_service_id(services, "TuneIn"), 0u);

  // Fast start: queue entries read back from Browse(Q:0), re-enqueued as tracks.
  const std::string browse =
      "<s:Envelope><s:Body><u:BrowseResponse><Result>"
      "&lt;DIDL-Lite&gt;&lt;item id=&quot;Q:0/1&quot; parentID=&quot;Q:0&quot;&gt;"
      "&lt;res protocolInfo=&quot;sonos.com-spotify:*:audio/x-spotify:*&quot;&gt;"
      "x-sonos-spotify:spotify%3atrack%3a7xWvRVssTTECvWCDNgCzSH?sid=9&amp;amp;flags=8224&amp;amp;sn=5&lt;/res&gt;"
      "&lt;dc:title&gt;Kapitel 01: Teuflische K&#252;che&lt;/dc:title&gt;&lt;/item&gt;"
      "&lt;item id=&quot;Q:0/2&quot;&gt;&lt;res&gt;x-rincon-mp3radio://example/a.mp3&lt;/res&gt;"
      "&lt;dc:title&gt;Radio &amp;amp; Co&lt;/dc:title&gt;&lt;/item&gt;&lt;/DIDL-Lite&gt;"
      "</Result><NumberReturned>2</NumberReturned><TotalMatches>3830</TotalMatches></u:BrowseResponse>"
      "</s:Body></s:Envelope>";
  const auto queued = parse_queue_tracks(browse);
  CHECK_EQ(queued.size(), static_cast<size_t>(2));
  CHECK_EQ(queued[0].id, std::string("7xWvRVssTTECvWCDNgCzSH"));
  CHECK_EQ(queued[0].title, std::string("Kapitel 01: Teuflische K\xC3\xBC" "che"));
  CHECK_EQ(queued[1].id, std::string(""));
  CHECK_EQ(queued[1].title, std::string("Radio & Co"));
  const Enqueue first_track = spotify_enqueue({Kind::SPOTIFY_TRACK, queued[0].id}, 9, 5, "A & B");
  CHECK_EQ(first_track.metadata.find("<item id=\"00032020spotify%3atrack%3a7xWvRVssTTECvWCDNgCzSH\"") !=
               std::string::npos, true);
  CHECK_EQ(first_track.metadata.find("<dc:title>A &amp; B</dc:title>") != std::string::npos, true);
  CHECK_EQ(browse_queue(3, 3).body.find("<ObjectID>Q:0</ObjectID>") != std::string::npos, true);
  CHECK_EQ(browse_queue(3, 3).body.find("<StartingIndex>3</StartingIndex><RequestedCount>3</RequestedCount>") !=
               std::string::npos, true);
  // Cover carousel: entries with artist and cover, cover made absolute.
  const std::string carousel =
      "<Result>&lt;DIDL-Lite&gt;&lt;item id=&quot;Q:0/1&quot;&gt;&lt;dc:title&gt;Eins&lt;/dc:title&gt;"
      "&lt;dc:creator&gt;Die &amp;amp; Band&lt;/dc:creator&gt;"
      "&lt;upnp:albumArtURI&gt;/getaa?s=1&amp;amp;u=x&lt;/upnp:albumArtURI&gt;&lt;/item&gt;"
      "&lt;item id=&quot;Q:0/2&quot;&gt;&lt;dc:title&gt;Zwei&lt;/dc:title&gt;&lt;/item&gt;&lt;/DIDL-Lite&gt;</Result>"
      "<NumberReturned>2</NumberReturned><TotalMatches>12</TotalMatches>";
  const auto entries = parse_queue_entries(carousel, "192.0.2.59");
  CHECK_EQ(entries.size(), static_cast<size_t>(2));
  CHECK_EQ(entries[0].artist, std::string("Die & Band"));
  CHECK_EQ(entries[0].art, std::string("http://192.0.2.59:1400/getaa?s=1&u=x"));
  CHECK_EQ(entries[1].art, std::string(""));
  CHECK_EQ(seek_track(7).body.find("<Unit>TRACK_NR</Unit><Target>7</Target>") != std::string::npos, true);
  CHECK_EQ(remove_track_range(4, 3).body.find("<StartingIndex>4</StartingIndex><NumberOfTracks>3</NumberOfTracks>") !=
               std::string::npos, true);

  // XML helpers and time.
  CHECK_EQ(xml_unescape("a&amp;b&lt;c&gt;&#252;&#x20AC;"), std::string("a&b<c>\xC3\xBC\xE2\x82\xAC"));
  CHECK_EQ(xml_tag("<r><dc:title>Die drei ??? Kids</dc:title><dc:titleX>no</dc:titleX></r>", "dc:title"),
           std::string("Die drei ??? Kids"));
  CHECK_EQ(xml_tag("<TrackURI></TrackURI>", "TrackURI"), std::string(""));
  CHECK_EQ(xml_tag("<a/>", "a"), std::string(""));
  CHECK_EQ(parse_hms("0:03:12"), 192u);
  CHECK_EQ(parse_hms("1:00:00.500"), 3600u);
  CHECK_EQ(parse_hms("NOT_IMPLEMENTED"), 0u);

  // SSDP response parsing.
  std::string uuid, host;
  const std::string ssdp =
      "HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age = 1800\r\n"
      "LOCATION: http://192.0.2.59:1400/xml/device_description.xml\r\n"
      "usn: uuid:RINCON_0000000000001400::urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n";
  CHECK_EQ(parse_ssdp(ssdp, &uuid, &host), true);
  CHECK_EQ(uuid, std::string("RINCON_0000000000001400"));
  CHECK_EQ(host, std::string("192.0.2.59"));
  CHECK_EQ(parse_ssdp("HTTP/1.1 200 OK\r\nLOCATION: http://192.0.2.1/x\r\n\r\n", &uuid, &host), false);

  // Sonos favorites (FV:2): Spotify containers carry the account number, http
  // streams play directly, TuneIn needs its own account token.
  const std::string fv =
      "<s:Envelope><s:Body><u:BrowseResponse><Result>"
      "&lt;DIDL-Lite&gt;"
      "&lt;item id=&quot;FV:2/1&quot; parentID=&quot;FV:2&quot;&gt;&lt;dc:title&gt;Kinder &amp;amp; Co&lt;/dc:title&gt;"
      "&lt;res protocolInfo=&quot;x-rincon-cpcontainer:*:*:*&quot;&gt;"
      "x-rincon-cpcontainer:1006206cspotify%3aplaylist%3a37i9dQZF1DXaIrEwuQ3hyy?sid=9&amp;amp;flags=8300&amp;amp;sn=3"
      "&lt;/res&gt;&lt;upnp:albumArtURI&gt;https://i.scdn.co/image/ab67616d0000b273&lt;/upnp:albumArtURI&gt;&lt;/item&gt;"
      "&lt;item id=&quot;FV:2/2&quot; parentID=&quot;FV:2&quot;&gt;&lt;dc:title&gt;Album&lt;/dc:title&gt;"
      "&lt;res&gt;x-rincon-cpcontainer:1004206cspotify%3Aalbum%3A4aawyAB9vmqN3uQ7FjRGTy?sid=9&amp;amp;sn=3&lt;/res&gt;"
      "&lt;upnp:albumArtURI&gt;/getaa?s=1&amp;amp;u=x&lt;/upnp:albumArtURI&gt;&lt;/item&gt;"
      "&lt;item id=&quot;FV:2/3&quot; parentID=&quot;FV:2&quot;&gt;&lt;dc:title&gt;DLF&lt;/dc:title&gt;"
      "&lt;res&gt;x-rincon-mp3radio://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3&lt;/res&gt;&lt;/item&gt;"
      "&lt;item id=&quot;FV:2/4&quot; parentID=&quot;FV:2&quot;&gt;&lt;dc:title&gt;TuneIn&lt;/dc:title&gt;"
      "&lt;res&gt;x-sonosapi-stream:s24896?sid=254&amp;amp;flags=8224&amp;amp;sn=0&lt;/res&gt;&lt;/item&gt;"
      "&lt;/DIDL-Lite&gt;</Result><NumberReturned>4</NumberReturned></u:BrowseResponse></s:Body></s:Envelope>";
  const auto favs = parse_favorites(fv, "192.0.2.59");
  CHECK_EQ(favs.size(), static_cast<size_t>(4));
  if (favs.size() == 4) {
    CHECK_EQ(favs[0].kind, std::string("spotify"));
    CHECK_EQ(favs[0].ref, std::string("spotify:playlist:37i9dQZF1DXaIrEwuQ3hyy"));
    CHECK_EQ(favs[0].title, std::string("Kinder & Co"));
    CHECK_EQ(favs[0].sn, 3);
    CHECK_EQ(favs[0].art, std::string("https://i.scdn.co/image/ab67616d0000b273"));
    CHECK_EQ(favs[1].ref, std::string("spotify:album:4aawyAB9vmqN3uQ7FjRGTy"));
    CHECK_EQ(favs[1].art, std::string("http://192.0.2.59:1400/getaa?s=1&u=x"));
    CHECK_EQ(favs[2].kind, std::string("radio"));
    CHECK_EQ(favs[2].ref, std::string("http://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3"));
    CHECK_EQ(favs[2].sn, -1);
    CHECK_EQ(favs[3].kind, std::string(""));
  }
  CHECK_EQ(favorite_from("x-sonos-vli:RINCON_1:2,spotify%3atrack%3a7xWvRVssTTECvWCDNgCzSH", "t", "", "").kind,
           std::string(""));
  CHECK_EQ(favorite_from("aac://https://example.com/live.aac", "t", "", "").ref,
           std::string("https://example.com/live.aac"));
  CHECK_EQ(browse_favorites(0, 20).body.find("<ObjectID>FV:2</ObjectID>") != std::string::npos, true);
  CHECK_EQ(browse_favorites(20, 20).body.find("<StartingIndex>20</StartingIndex><RequestedCount>20</RequestedCount>") !=
               std::string::npos,
           true);

  // PW-MEDIA-014: shuffle and repeat are one value on the speaker.
  for (const char *name : {"NORMAL", "REPEAT_ALL", "REPEAT_ONE", "SHUFFLE_NOREPEAT", "SHUFFLE", "SHUFFLE_REPEAT_ONE"}) {
    PlayMode mode;
    CHECK_EQ(parse_play_mode(name, &mode), true);
    CHECK_EQ(std::string(play_mode_name(mode)), std::string(name));
  }
  PlayMode kept{true, Repeat::ALL};
  CHECK_EQ(parse_play_mode("", &kept), false);  // no answer: nothing changes
  CHECK_EQ(kept.shuffle && kept.repeat == Repeat::ALL, true);
  CHECK_EQ(set_play_mode({}).body.find("<NewPlayMode>NORMAL</NewPlayMode>") != std::string::npos, true);
  CHECK_EQ(set_play_mode({true, Repeat::ONE}).body.find("<NewPlayMode>SHUFFLE_REPEAT_ONE</NewPlayMode>") !=
               std::string::npos, true);

  if (failures) {
    std::printf("%d failure(s)\n", failures);
    return 1;
  }
  std::printf("OK\n");
  return 0;
}
