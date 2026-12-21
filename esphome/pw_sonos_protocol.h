#pragma once
// Pure Sonos UPnP protocol helpers for the 4.1 direct Sonos route.
//
// No ESP-IDF dependencies: everything here is unit-tested on the host
// (tests/test_sonos_protocol.py). The command sequences mirror the proof of
// concept in tools/sonos_poc/ that played radio and Spotify on a Roam 2
// (docs/v41-progress-log.md, steps 5-9).

#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <vector>

namespace pw_sonos {

enum class Kind : uint8_t { UNKNOWN = 0, RADIO, SPOTIFY_PLAYLIST, SPOTIFY_ALBUM, SPOTIFY_TRACK };

struct SpotifyRef {
  Kind kind{Kind::UNKNOWN};
  std::string id;  // 22-character base62 Spotify id
};

// ---------------------------------------------------------------- XML text --

inline std::string xml_escape(const std::string &in) {
  std::string out;
  out.reserve(in.size() + in.size() / 8);
  for (char c : in) {
    switch (c) {
      case '&': out += "&amp;"; break;
      case '<': out += "&lt;"; break;
      case '>': out += "&gt;"; break;
      case '"': out += "&quot;"; break;
      case '\'': out += "&apos;"; break;
      default: out += c;
    }
  }
  return out;
}

inline std::string xml_unescape(const std::string &in) {
  std::string out;
  out.reserve(in.size());
  for (size_t i = 0; i < in.size(); i++) {
    if (in[i] != '&') {
      out += in[i];
      continue;
    }
    const size_t end = in.find(';', i);
    if (end == std::string::npos || end - i > 10) {
      out += in[i];
      continue;
    }
    const std::string entity = in.substr(i + 1, end - i - 1);
    if (entity == "amp") out += '&';
    else if (entity == "lt") out += '<';
    else if (entity == "gt") out += '>';
    else if (entity == "quot") out += '"';
    else if (entity == "apos") out += '\'';
    else if (!entity.empty() && entity[0] == '#') {
      const long code = entity.size() > 1 && (entity[1] == 'x' || entity[1] == 'X')
                            ? std::strtol(entity.c_str() + 2, nullptr, 16)
                            : std::strtol(entity.c_str() + 1, nullptr, 10);
      if (code <= 0 || code > 0x10FFFF) {
        out += in.substr(i, end - i + 1);
      } else if (code < 0x80) {
        out += static_cast<char>(code);
      } else if (code < 0x800) {
        out += static_cast<char>(0xC0 | (code >> 6));
        out += static_cast<char>(0x80 | (code & 0x3F));
      } else if (code < 0x10000) {
        out += static_cast<char>(0xE0 | (code >> 12));
        out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (code & 0x3F));
      } else {
        out += static_cast<char>(0xF0 | (code >> 18));
        out += static_cast<char>(0x80 | ((code >> 12) & 0x3F));
        out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (code & 0x3F));
      }
    } else {
      out += in.substr(i, end - i + 1);
    }
    i = end;
  }
  return out;
}

// Text of the first <tag ...>...</tag>; tag may carry a namespace prefix.
inline std::string xml_tag(const std::string &xml, const std::string &tag) {
  const std::string open = "<" + tag;
  size_t start = 0;
  while ((start = xml.find(open, start)) != std::string::npos) {
    const size_t after = start + open.size();
    if (after < xml.size() && (xml[after] == '>' || xml[after] == ' ' || xml[after] == '/')) break;
    start = after;
  }
  if (start == std::string::npos) return "";
  const size_t gt = xml.find('>', start);
  if (gt == std::string::npos || xml[gt - 1] == '/') return "";
  const size_t close = xml.find("</" + tag + ">", gt + 1);
  if (close == std::string::npos) return "";
  return xml.substr(gt + 1, close - gt - 1);
}

// --------------------------------------------------------------- Timing ----

// "H:MM:SS" or "HH:MM:SS(.fff)" -> seconds; NOT_IMPLEMENTED / empty -> 0.
inline uint32_t parse_hms(const std::string &value) {
  unsigned h = 0, m = 0, s = 0;
  size_t first = value.find(':');
  size_t second = first == std::string::npos ? std::string::npos : value.find(':', first + 1);
  if (second == std::string::npos) return 0;
  h = static_cast<unsigned>(std::strtoul(value.substr(0, first).c_str(), nullptr, 10));
  m = static_cast<unsigned>(std::strtoul(value.substr(first + 1, second - first - 1).c_str(), nullptr, 10));
  s = static_cast<unsigned>(std::strtoul(value.substr(second + 1).c_str(), nullptr, 10));
  return h * 3600 + m * 60 + s;
}

// ------------------------------------------------------- Content parsing ---

inline bool is_base62_id(const std::string &id) {
  if (id.size() != 22) return false;
  for (char c : id) {
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) return false;
  }
  return true;
}

// Accepts spotify:<kind>:<id> and https://open.spotify.com/<kind>/<id>?...
inline SpotifyRef parse_spotify(const std::string &ref) {
  static const struct { const char *name; Kind kind; } kinds[] = {
      {"playlist", Kind::SPOTIFY_PLAYLIST}, {"album", Kind::SPOTIFY_ALBUM}, {"track", Kind::SPOTIFY_TRACK}};
  for (const auto &k : kinds) {
    const std::string name = k.name;
    for (const char *sep : {":", "/"}) {
      const size_t at = ref.find(name + sep);
      if (at == std::string::npos) continue;
      const std::string id = ref.substr(at + name.size() + 1, 22);
      if (is_base62_id(id)) return {k.kind, id};
    }
  }
  return {};
}

inline bool is_http_url(const std::string &uri) {
  return uri.rfind("http://", 0) == 0 || uri.rfind("https://", 0) == 0;
}

// Every stream gets the Sonos radio scheme. A direct HTTPS URI makes Sonos
// guess the format from the file extension: Radio-Browser addresses such as
// ".../live/mp3/mid" were refused with UPnP error 714 (progress log step 22).
// HTTP drops its scheme; HTTPS keeps it inside the radio scheme, so TLS-only
// stations still work. The radio scheme also reports the stream title.
inline std::string radio_transport_uri(const std::string &url) {
  if (url.rfind("http://", 0) == 0) return "x-rincon-mp3radio://" + url.substr(7);
  if (url.rfind("https://", 0) == 0) return "x-rincon-mp3radio://" + url;
  return url;
}

// UPnP errorCode of a SOAP fault body, "-" when there is none.
inline std::string upnp_error(const std::string &fault) {
  const std::string code = xml_tag(fault, "errorCode");
  return code.empty() ? "-" : code;
}

// Radio streams that redirect report the redirect target's file name as
// dc:title ("stream.mp3?cid=...", Bayern 3, step 23). Such a title is never
// shown; the station name or the stream title is used instead.
inline bool looks_like_stream_file(const std::string &title) {
  if (title.empty()) return false;
  if (title.find("://") != std::string::npos) return true;
  if (title.find(' ') != std::string::npos) return false;
  return title.find('?') != std::string::npos || title.find('.') != std::string::npos;
}

// The transport plays Q:0 ("x-rincon-queue:<uuid>#0"), the queue the knob and
// the Sonos app fill. Music Assistant plays its own queue (#22 and up).
inline bool is_local_queue(const std::string &current_uri) {
  return current_uri.rfind("x-rincon-queue:", 0) == 0 && current_uri.size() > 17 &&
         current_uri.compare(current_uri.size() - 2, 2, "#0") == 0;
}

// Album art from TrackMetaData: Sonos sends a path on its own port
// ("/getaa?s=1&u=..."), services may send an absolute URL. Empty if unusable.
inline std::string album_art_url(const std::string &host, const std::string &art) {
  if (art.rfind("http://", 0) == 0 || art.rfind("https://", 0) == 0) return art.size() <= 512 ? art : "";
  if (art.empty() || art[0] != '/' || host.empty()) return "";
  const std::string url = "http://" + host + ":1400" + art;
  return url.size() <= 512 ? url : "";
}

// Previous (product owner, step 23): a single press restarts the current
// track; a second press within 2 s goes back one track.
static constexpr uint32_t PREVIOUS_WINDOW_MS = 2000;
inline bool previous_goes_back(uint32_t now_ms, uint32_t last_ms, bool had_previous) {
  return had_previous && now_ms - last_ms < PREVIOUS_WINDOW_MS;
}

// ------------------------------------------------------------ Spotify ------

// Sonos service type used in the account token: sid * 256 + 7 (sid 9 -> 2311).
inline uint32_t service_type(uint32_t sid) { return sid * 256 + 7; }

// Finds the numeric Id of <Service ... Name="Spotify" ...> in an
// (unescaped) ListAvailableServices descriptor list. Returns 0 if absent.
inline uint32_t find_service_id(const std::string &services, const std::string &name = "Spotify") {
  const std::string needle = "Name=\"" + name + "\"";
  size_t at = services.find(needle);
  while (at != std::string::npos) {
    const size_t open = services.rfind("<Service ", at);
    if (open != std::string::npos) {
      const size_t id_at = services.find("Id=\"", open);
      if (id_at != std::string::npos && id_at < at)
        return static_cast<uint32_t>(std::strtoul(services.c_str() + id_at + 4, nullptr, 10));
    }
    at = services.find(needle, at + needle.size());
  }
  return 0;
}

struct Enqueue {
  std::string uri;
  std::string metadata;  // DIDL-Lite, not yet escaped for SOAP
};

inline Enqueue spotify_enqueue(const SpotifyRef &ref, uint32_t sid, uint32_t sn, const std::string &title = "") {
  const char *kind = ref.kind == Kind::SPOTIFY_PLAYLIST ? "playlist"
                     : ref.kind == Kind::SPOTIFY_ALBUM  ? "album" : "track";
  const char *item_prefix = ref.kind == Kind::SPOTIFY_PLAYLIST ? "1006206c"
                            : ref.kind == Kind::SPOTIFY_ALBUM  ? "1004206c" : "00032020";
  const char *uri_prefix = ref.kind == Kind::SPOTIFY_TRACK ? "x-sonos-spotify:"
                           : ref.kind == Kind::SPOTIFY_ALBUM ? "x-rincon-cpcontainer:1004206c"
                                                             : "x-rincon-cpcontainer:1006206c";
  const char *upnp_class = ref.kind == Kind::SPOTIFY_PLAYLIST ? "object.container.playlistContainer"
                           : ref.kind == Kind::SPOTIFY_ALBUM  ? "object.container.album.musicAlbum"
                                                              : "object.item.audioItem.musicTrack";
  const unsigned flags = ref.kind == Kind::SPOTIFY_PLAYLIST ? 8300 : ref.kind == Kind::SPOTIFY_ALBUM ? 108 : 8232;
  const std::string encoded = std::string("spotify%3a") + kind + "%3a" + ref.id;
  const uint32_t type = service_type(sid);
  Enqueue out;
  out.uri = std::string(uri_prefix) + encoded + "?sid=" + std::to_string(sid) + "&flags=" + std::to_string(flags) +
            "&sn=" + std::to_string(sn);
  out.metadata =
      "<DIDL-Lite xmlns:dc=\"http://purl.org/dc/elements/1.1/\" "
      "xmlns:upnp=\"urn:schemas-upnp-org:metadata-1-0/upnp/\" "
      "xmlns:r=\"urn:schemas-rinconnetworks-com:metadata-1-0/\" "
      "xmlns=\"urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/\">"
      "<item id=\"" + std::string(item_prefix) + encoded + "\" parentID=\"\" restricted=\"true\">"
      "<dc:title>" + xml_escape(title) + "</dc:title><upnp:class>" + upnp_class + "</upnp:class>"
      "<desc id=\"cdudn\" nameSpace=\"urn:schemas-rinconnetworks-com:metadata-1-0/\">SA_RINCON" +
      std::to_string(type) + "_X_#Svc" + std::to_string(type) + "-0-Token</desc></item></DIDL-Lite>";
  return out;
}

// Fast start for long playlists (docs/v41-progress-log.md, step 15): the
// first queue entries of a playlist, read back from the speaker's queue.
struct QueueTrack {
  std::string id;     // Spotify track id (22 characters)
  std::string title;  // shown until Sonos reports its own metadata
};

// Parses a ContentDirectory Browse(Q:0) answer. Entries that are not Sonos
// Spotify tracks are returned with an empty id, so positions stay aligned.
inline std::vector<QueueTrack> parse_queue_tracks(const std::string &browse_response) {
  std::vector<QueueTrack> out;
  const std::string didl = xml_unescape(xml_tag(browse_response, "Result"));
  size_t at = 0;
  while ((at = didl.find("<item ", at)) != std::string::npos) {
    const size_t end = didl.find("</item>", at);
    if (end == std::string::npos) break;
    const std::string item = didl.substr(at, end - at);
    at = end;
    QueueTrack track;
    track.title = xml_unescape(xml_tag(item, "dc:title"));
    const size_t res = item.find("<res");
    const size_t open = res == std::string::npos ? res : item.find('>', res);
    const size_t close = open == std::string::npos ? open : item.find("</res>", open);
    if (close != std::string::npos) {
      const std::string uri = xml_unescape(item.substr(open + 1, close - open - 1));
      static const std::string marker = "spotify%3atrack%3a";
      const size_t id = uri.find(marker);
      if (id != std::string::npos && uri.rfind("x-sonos-spotify:", 0) == 0) {
        const std::string candidate = uri.substr(id + marker.size(), 22);
        if (is_base62_id(candidate)) track.id = candidate;
      }
    }
    out.push_back(track);
  }
  return out;
}

// Cover carousel (beta.3): queue entries with artist and absolute cover URL.
struct QueueEntry {
  std::string title;
  std::string artist;
  std::string art;
};
inline std::vector<QueueEntry> parse_queue_entries(const std::string &browse_response, const std::string &host) {
  std::vector<QueueEntry> out;
  const std::string didl = xml_unescape(xml_tag(browse_response, "Result"));
  size_t at = 0;
  while ((at = didl.find("<item ", at)) != std::string::npos) {
    const size_t end = didl.find("</item>", at);
    if (end == std::string::npos) break;
    const std::string item = didl.substr(at, end - at);
    at = end;
    QueueEntry entry;
    entry.title = xml_unescape(xml_tag(item, "dc:title"));
    entry.artist = xml_unescape(xml_tag(item, "dc:creator"));
    entry.art = album_art_url(host, xml_unescape(xml_tag(item, "upnp:albumArtURI")));
    out.push_back(std::move(entry));
  }
  return out;
}

inline std::string radio_metadata(const std::string &title) {
  return "<DIDL-Lite xmlns:dc=\"http://purl.org/dc/elements/1.1/\" "
         "xmlns:upnp=\"urn:schemas-upnp-org:metadata-1-0/upnp/\" "
         "xmlns:r=\"urn:schemas-rinconnetworks-com:metadata-1-0/\" "
         "xmlns=\"urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/\">"
         "<item id=\"R:0/0/0\" parentID=\"R:0/0\" restricted=\"true\"><dc:title>" + xml_escape(title) +
         "</dc:title><upnp:class>object.item.audioItem.audioBroadcast</upnp:class>"
         "<desc id=\"cdudn\" nameSpace=\"urn:schemas-rinconnetworks-com:metadata-1-0/\">SA_RINCON65031_</desc>"
         "</item></DIDL-Lite>";
}

// Learn mode (A1 step 6): the account number `sn` of a Sonos-app Spotify track.
// Returns -1 when the URI is not a Sonos-native Spotify track (e.g. Spotify
// Connect `x-sonos-vli:`), which the setup UI reports as "use the Sonos app".
inline int learned_account(const std::string &track_uri) {
  if (track_uri.find("spotify") == std::string::npos || track_uri.rfind("x-sonos-vli:", 0) == 0) return -1;
  const size_t at = track_uri.find("sn=");
  if (at == std::string::npos || (at > 0 && track_uri[at - 1] != '?' && track_uri[at - 1] != '&')) return -1;
  return static_cast<int>(std::strtol(track_uri.c_str() + at + 3, nullptr, 10));
}

// A Sonos favorite (ContentDirectory FV:2) as the knob can use it locally,
// without a Sonos account: a Spotify playlist/album/track or an http(s)
// stream. Other services (TuneIn, Sonos Radio, Apple Music ...) need their
// own account token and come back with an empty kind.
struct Favorite {
  std::string kind;   // "spotify", "radio" or "" (not playable by the knob)
  std::string ref;    // "spotify:<type>:<id>" or the stream URL
  std::string title;
  std::string art;    // absolute cover URL or ""
  int sn{-1};         // Spotify account number in the favorite, -1 if none
};

// "%3a"/"%3A" -> ':' (the only escape Sonos uses in Spotify container ids).
inline std::string decode_colons(const std::string &in) {
  std::string out;
  for (size_t i = 0; i < in.size(); i++) {
    if (in[i] == '%' && i + 2 < in.size() && in[i + 1] == '3' && (in[i + 2] == 'a' || in[i + 2] == 'A')) {
      out.push_back(':');
      i += 2;
    } else {
      out.push_back(in[i]);
    }
  }
  return out;
}

inline Favorite favorite_from(const std::string &uri, const std::string &title, const std::string &art,
                              const std::string &host) {
  Favorite fav;
  fav.title = title;
  fav.art = album_art_url(host, art);
  std::string lower = uri;
  for (auto &c : lower) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  const size_t spotify = lower.find("spotify%3a");
  if (spotify != std::string::npos && uri.rfind("x-sonos-vli:", 0) != 0) {
    std::string ref = decode_colons(uri.substr(spotify));
    const size_t end = ref.find_first_of("?&");
    if (end != std::string::npos) ref = ref.substr(0, end);
    const SpotifyRef parsed = parse_spotify(ref);
    if (parsed.kind == Kind::SPOTIFY_PLAYLIST || parsed.kind == Kind::SPOTIFY_ALBUM ||
        parsed.kind == Kind::SPOTIFY_TRACK) {
      const char *type = parsed.kind == Kind::SPOTIFY_PLAYLIST ? "playlist"
                         : parsed.kind == Kind::SPOTIFY_ALBUM  ? "album"
                                                               : "track";
      fav.kind = "spotify";
      fav.ref = std::string("spotify:") + type + ":" + parsed.id;
      fav.sn = learned_account(uri);
    }
    return fav;
  }
  std::string stream;
  if (uri.rfind("x-rincon-mp3radio://", 0) == 0) stream = uri.substr(20);
  else if (uri.rfind("aac://", 0) == 0) stream = uri.substr(6);
  else if (uri.rfind("http://", 0) == 0 || uri.rfind("https://", 0) == 0) stream = uri;
  if (!stream.empty() && stream.rfind("http://", 0) != 0 && stream.rfind("https://", 0) != 0)
    stream = "http://" + stream;
  if (is_http_url(stream)) {
    fav.kind = "radio";
    fav.ref = stream;
  }
  return fav;
}

// Parses a ContentDirectory Browse(FV:2) answer, in the Sonos order.
inline std::vector<Favorite> parse_favorites(const std::string &browse_response, const std::string &host) {
  std::vector<Favorite> out;
  const std::string didl = xml_unescape(xml_tag(browse_response, "Result"));
  size_t at = 0;
  while ((at = didl.find("<item ", at)) != std::string::npos) {
    const size_t end = didl.find("</item>", at);
    if (end == std::string::npos) break;
    const std::string item = didl.substr(at, end - at);
    at = end;
    std::string uri;
    const size_t res = item.find("<res");
    const size_t open = res == std::string::npos ? res : item.find('>', res);
    const size_t close = open == std::string::npos ? open : item.find("</res>", open);
    if (close != std::string::npos) uri = xml_unescape(item.substr(open + 1, close - open - 1));
    out.push_back(favorite_from(uri, xml_unescape(xml_tag(item, "dc:title")),
                                xml_unescape(xml_tag(item, "upnp:albumArtURI")), host));
  }
  return out;
}

// --------------------------------------------------------------- SOAP ------

struct Soap {
  std::string path;
  std::string service;
  std::string action;
  std::string body;
  std::string soap_action() const {
    return "\"urn:schemas-upnp-org:service:" + service + ":1#" + action + "\"";
  }
};

inline Soap soap(const char *path, const char *service, const std::string &action, const std::string &args) {
  Soap s;
  s.path = path;
  s.service = service;
  s.action = action;
  s.body = "<?xml version=\"1.0\"?><s:Envelope xmlns:s=\"http://schemas.xmlsoap.org/soap/envelope/\" "
           "s:encodingStyle=\"http://schemas.xmlsoap.org/soap/encoding/\"><s:Body><u:" + action +
           " xmlns:u=\"urn:schemas-upnp-org:service:" + service + ":1\">" + args + "</u:" + action +
           "></s:Body></s:Envelope>";
  return s;
}

static constexpr const char *AVT_PATH = "/MediaRenderer/AVTransport/Control";
static constexpr const char *RC_PATH = "/MediaRenderer/RenderingControl/Control";
static constexpr const char *MUSIC_SERVICES_PATH = "/MusicServices/Control";
static constexpr const char *INSTANCE = "<InstanceID>0</InstanceID>";

inline Soap avt(const std::string &action, const std::string &args = "") {
  return soap(AVT_PATH, "AVTransport", action, std::string(INSTANCE) + args);
}
inline Soap rc(const std::string &action, const std::string &args = "") {
  return soap(RC_PATH, "RenderingControl", action, std::string(INSTANCE) + "<Channel>Master</Channel>" + args);
}
inline Soap set_uri(const std::string &uri, const std::string &metadata) {
  return avt("SetAVTransportURI", "<CurrentURI>" + xml_escape(uri) + "</CurrentURI><CurrentURIMetaData>" +
                                      xml_escape(metadata) + "</CurrentURIMetaData>");
}
inline Soap add_to_queue(const Enqueue &e) {
  return avt("AddURIToQueue", "<EnqueuedURI>" + xml_escape(e.uri) + "</EnqueuedURI><EnqueuedURIMetaData>" +
                                  xml_escape(e.metadata) +
                                  "</EnqueuedURIMetaData><DesiredFirstTrackNumberEnqueued>0"
                                  "</DesiredFirstTrackNumberEnqueued><EnqueueAsNext>0</EnqueueAsNext>");
}
static constexpr const char *CONTENT_DIRECTORY_PATH = "/MediaServer/ContentDirectory/Control";
inline Soap browse_queue(uint32_t start, uint32_t count) {
  return soap(CONTENT_DIRECTORY_PATH, "ContentDirectory", "Browse",
              "<ObjectID>Q:0</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag><Filter>*</Filter>"
              "<StartingIndex>" + std::to_string(start) + "</StartingIndex><RequestedCount>" +
              std::to_string(count) + "</RequestedCount><SortCriteria></SortCriteria>");
}
// Sonos favorites ("Meine Sonos"), the list the Sonos app shows.
inline Soap browse_favorites(uint32_t start, uint32_t count) {
  return soap(CONTENT_DIRECTORY_PATH, "ContentDirectory", "Browse",
              "<ObjectID>FV:2</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag><Filter>*</Filter>"
              "<StartingIndex>" + std::to_string(start) + "</StartingIndex><RequestedCount>" + std::to_string(count) +
              "</RequestedCount><SortCriteria></SortCriteria>");
}
// Positions are 1-based.
inline Soap remove_track_range(uint32_t first_position, uint32_t count) {
  return avt("RemoveTrackRangeFromQueue", "<UpdateID>0</UpdateID><StartingIndex>" + std::to_string(first_position) +
                                              "</StartingIndex><NumberOfTracks>" + std::to_string(count) +
                                              "</NumberOfTracks>");
}
inline Soap play() { return avt("Play", "<Speed>1</Speed>"); }
// Queue positions are 1-based on the speaker.
inline Soap seek_track(uint32_t track_number) {
  return avt("Seek", "<Unit>TRACK_NR</Unit><Target>" + std::to_string(track_number) + "</Target>");
}
inline Soap seek_start() { return avt("Seek", "<Unit>REL_TIME</Unit><Target>0:00:00</Target>"); }
// Shuffle and repeat are one value on the speaker. "SHUFFLE" alone means
// shuffled and repeating the whole queue.
enum class Repeat : uint8_t { OFF, ONE, ALL };
struct PlayMode {
  bool shuffle{false};
  Repeat repeat{Repeat::OFF};
};
inline bool parse_play_mode(const std::string &name, PlayMode *out) {
  if (name == "NORMAL") *out = {false, Repeat::OFF};
  else if (name == "REPEAT_ALL") *out = {false, Repeat::ALL};
  else if (name == "REPEAT_ONE") *out = {false, Repeat::ONE};
  else if (name == "SHUFFLE_NOREPEAT") *out = {true, Repeat::OFF};
  else if (name == "SHUFFLE") *out = {true, Repeat::ALL};
  else if (name == "SHUFFLE_REPEAT_ONE") *out = {true, Repeat::ONE};
  else return false;
  return true;
}
inline const char *play_mode_name(const PlayMode &mode) {
  if (mode.repeat == Repeat::ONE) return mode.shuffle ? "SHUFFLE_REPEAT_ONE" : "REPEAT_ONE";
  if (mode.repeat == Repeat::ALL) return mode.shuffle ? "SHUFFLE" : "REPEAT_ALL";
  return mode.shuffle ? "SHUFFLE_NOREPEAT" : "NORMAL";
}
inline Soap set_play_mode(const PlayMode &mode) {
  return avt("SetPlayMode", std::string("<NewPlayMode>") + play_mode_name(mode) + "</NewPlayMode>");
}
inline Soap set_volume(int pct) {
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  return rc("SetVolume", "<DesiredVolume>" + std::to_string(pct) + "</DesiredVolume>");
}

// ---------------------------------------------------------------- SSDP -----

static constexpr const char *SSDP_SEARCH =
    "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
    "MX: 1\r\nST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n";

// Extracts RINCON uuid and host from one SSDP response. Header names are
// case-insensitive; the uuid comes from USN, the host from LOCATION.
inline bool parse_ssdp(const std::string &response, std::string *uuid, std::string *host) {
  auto header = [&](const char *name) -> std::string {
    const std::string key = name;
    size_t line = 0;
    while (line < response.size()) {
      size_t end = response.find("\r\n", line);
      if (end == std::string::npos) end = response.size();
      const size_t colon = response.find(':', line);
      if (colon != std::string::npos && colon < end && colon - line == key.size()) {
        bool same = true;
        for (size_t i = 0; i < key.size(); i++)
          if (std::tolower(static_cast<unsigned char>(response[line + i])) != key[i]) same = false;
        if (same) {
          size_t v = colon + 1;
          while (v < end && response[v] == ' ') v++;
          return response.substr(v, end - v);
        }
      }
      line = end + 2;
    }
    return "";
  };
  const std::string usn = header("usn");
  const std::string location = header("location");
  const size_t u = usn.find("uuid:RINCON_");
  const size_t h = location.find("://");
  if (u == std::string::npos || h == std::string::npos) return false;
  const size_t u_end = usn.find("::", u);
  *uuid = usn.substr(u + 5, (u_end == std::string::npos ? usn.size() : u_end) - u - 5);
  const size_t host_end = location.find_first_of(":/", h + 3);
  *host = location.substr(h + 3, (host_end == std::string::npos ? location.size() : host_end) - h - 3);
  return !uuid->empty() && !host->empty();
}

}  // namespace pw_sonos
