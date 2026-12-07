#pragma once
// 4.1 media catalog rules (step A3). No ESPHome dependency: the host test
// (tests/catalog_core_test.cpp) and the Python reference
// (custom_components/passion_wave/catalog.py) check the same fixtures in
// tests/fixtures/catalog/.
//
// The content ID is the key of a catalog entry and is understood by both
// routes where possible:
//   spotify:<playlist|album|track>:<22 base62>  both routes
//   radio:rb:<radio-browser station uuid>       both routes (stream stored beside it)
//   radio:url:<16 hex>                          both routes, manual stream
//   ma:<scheme>://<type>/<id>                   Music Assistant only (E9)

#include <cstdint>
#include <cstdio>
#include <string>

namespace pw_catalog {

enum Route : uint8_t { ROUTE_SONOS = 1, ROUTE_MA = 2, ROUTE_ALL = 3 };

constexpr size_t MAX_ITEMS = 100;
constexpr size_t MAX_TITLE = 80;
constexpr size_t MAX_URL = 400;
constexpr size_t MAX_JSON = 48 * 1024;
constexpr int VERSION = 1;

struct Item {
  std::string id;
  std::string kind;  // playlist | radio | podcast (picker tab)
  std::string title;
  std::string cover;   // optional http(s) URL
  std::string stream;  // radio only: http(s) stream URL
  uint8_t routes{0};   // 0 = derive from the ID
};

inline bool starts_with(const std::string &s, const char *prefix) {
  return s.rfind(prefix, 0) == 0;
}

inline bool is_base62(const std::string &id) {
  if (id.size() != 22) return false;
  for (char c : id) {
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) return false;
  }
  return true;
}

inline bool is_http_url(const std::string &url) {
  if (url.size() > MAX_URL) return false;
  const bool scheme = starts_with(url, "http://") || starts_with(url, "https://");
  if (!scheme) return false;
  for (unsigned char c : url) {
    if (c <= 0x20 || c == '"' || c == '<' || c == '>' || c == 0x7f) return false;
  }
  return url.size() > (starts_with(url, "https://") ? 8u : 7u);
}

inline bool is_uuid(const std::string &s) {
  if (s.size() != 36) return false;
  for (size_t i = 0; i < s.size(); i++) {
    const char c = s[i];
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (c != '-') return false;
    } else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
      return false;
    }
  }
  return true;
}

// FNV-1a 64 of the stream URL: a stable ID for a manually entered station.
inline std::string radio_url_id(const std::string &url) {
  uint64_t h = 0xcbf29ce484222325ULL;
  for (unsigned char c : url) {
    h ^= c;
    h *= 0x100000001b3ULL;
  }
  char buf[17];
  std::snprintf(buf, sizeof(buf), "%016llx", static_cast<unsigned long long>(h));
  return std::string("radio:url:") + buf;
}

// Spotify link or URI -> canonical "spotify:<type>:<id>", else "".
inline std::string spotify_uri(const std::string &raw) {
  static const char *const TYPES[] = {"playlist", "album", "track"};
  for (const char *type : TYPES) {
    const std::string uri_prefix = std::string("spotify:") + type + ":";
    const std::string path = std::string("/") + type + "/";
    std::string id;
    if (starts_with(raw, uri_prefix.c_str())) {
      id = raw.substr(uri_prefix.size());
    } else if (starts_with(raw, "https://open.spotify.com/")) {
      size_t at = raw.find(path, 24);
      if (at == std::string::npos) continue;
      id = raw.substr(at + path.size());
    } else {
      continue;
    }
    const size_t end = id.find_first_of("?#/&");
    if (end != std::string::npos) id = id.substr(0, end);
    if (is_base62(id)) return uri_prefix + id;
  }
  return "";
}

inline bool is_ma_uri(const std::string &uri) {
  // <scheme>://<type>/<id>, scheme and type lower case letters or '_'.
  const size_t sep = uri.find("://");
  if (sep == std::string::npos || sep == 0 || uri.size() > MAX_URL) return false;
  for (size_t i = 0; i < sep; i++) {
    const char c = uri[i];
    if (!((c >= 'a' && c <= 'z') || c == '_')) return false;
  }
  const size_t slash = uri.find('/', sep + 3);
  if (slash == std::string::npos || slash == sep + 3 || slash + 1 >= uri.size()) return false;
  for (size_t i = sep + 3; i < slash; i++) {
    if (uri[i] < 'a' || uri[i] > 'z') return false;
  }
  for (size_t i = slash + 1; i < uri.size(); i++) {
    if (static_cast<unsigned char>(uri[i]) <= 0x20) return false;
  }
  return true;
}

// Raw input (Spotify link, content ID, or stream URL) -> content ID, else "".
inline std::string normalize_id(const std::string &raw) {
  const std::string spotify = spotify_uri(raw);
  if (!spotify.empty()) return spotify;
  if (starts_with(raw, "radio:rb:")) return is_uuid(raw.substr(9)) ? raw : "";
  if (starts_with(raw, "radio:url:")) {
    const std::string hex = raw.substr(10);
    if (hex.size() != 16) return "";
    for (char c : hex) {
      if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return "";
    }
    return raw;
  }
  if (starts_with(raw, "ma:")) return is_ma_uri(raw.substr(3)) ? raw : "";
  if (is_http_url(raw)) return radio_url_id(raw);
  return "";
}

inline uint8_t default_routes(const std::string &id) {
  return starts_with(id, "ma:") ? ROUTE_MA : ROUTE_ALL;
}

// Picker tab for an ID; an "ma:" ID keeps the given kind.
inline std::string kind_for(const std::string &id, const std::string &given) {
  if (starts_with(id, "spotify:")) return "playlist";
  if (starts_with(id, "radio:")) return "radio";
  if (given == "playlist" || given == "radio" || given == "podcast") return given;
  return "";
}

// Normalizes `item` in place. Returns "" or the name of the first bad field.
inline std::string validate(Item &item) {
  const std::string id = normalize_id(item.id);
  if (id.empty() || id != item.id) return "id";
  const std::string kind = kind_for(id, item.kind);
  if (kind.empty() || (!item.kind.empty() && item.kind != kind)) return "kind";
  item.kind = kind;
  if (item.title.empty() || item.title.size() > MAX_TITLE) return "title";
  for (unsigned char c : item.title) {
    if (c < 0x20) return "title";
  }
  if (!item.cover.empty() && !is_http_url(item.cover)) return "cover";
  const bool radio_needs_stream = starts_with(id, "radio:");
  if (radio_needs_stream ? !is_http_url(item.stream) : !item.stream.empty()) return "stream";
  if (starts_with(id, "radio:url:") && radio_url_id(item.stream) != id) return "stream";
  const uint8_t allowed = default_routes(id);
  if (item.routes == 0) item.routes = allowed;
  if ((item.routes & ~allowed) != 0) return "routes";
  return "";
}

// Catalog entry for a Sonos favorite (kind "spotify" with a Spotify URI, or
// "radio" with a stream URL). Long titles are cut at a UTF-8 boundary. The
// result still has to pass validate().
inline Item item_from_favorite(const std::string &kind, const std::string &ref, const std::string &title,
                               const std::string &art) {
  Item item;
  if (kind == "spotify") {
    item.id = spotify_uri(ref);
  } else if (kind == "radio" && is_http_url(ref)) {
    item.id = radio_url_id(ref);
    item.stream = ref;
  }
  item.title = title;
  if (item.title.size() > MAX_TITLE) {
    size_t cut = MAX_TITLE;
    while (cut > 0 && (static_cast<unsigned char>(item.title[cut]) & 0xC0) == 0x80) cut--;
    item.title.resize(cut);
  }
  if (is_http_url(art) && art.size() <= MAX_URL) item.cover = art;
  return item;
}

// What a route plays for an item: the Spotify URI, the stream URL (radio), or
// the Music Assistant URI. "" when the route cannot play it.
inline std::string play_uri(const Item &item, Route route) {
  if ((item.routes & route) == 0) return "";
  if (starts_with(item.id, "spotify:")) return item.id;
  if (starts_with(item.id, "radio:")) return item.stream;
  if (starts_with(item.id, "ma:")) return item.id.substr(3);
  return "";
}

inline std::string json_escape(const std::string &in) {
  std::string out;
  out.reserve(in.size() + 8);
  for (unsigned char c : in) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[8];
          std::snprintf(buf, sizeof(buf), "\\u%04x", c);
          out += buf;
        } else {
          out += static_cast<char>(c);
        }
    }
  }
  return out;
}

// Appends one entry in canonical form (catalog.dumps() in Python). Works for
// any string type, e.g. a PSRAM-backed one on the device.
template<class Str> void append_json(Str &out, const Item &item) {
  auto put = [&](const std::string &s) { out.append(s.data(), s.size()); };
  put("{\"id\":\"" + json_escape(item.id) + "\",\"kind\":\"" + item.kind + "\",\"title\":\"" +
      json_escape(item.title) + "\"");
  if (!item.cover.empty()) put(",\"cover\":\"" + json_escape(item.cover) + "\"");
  if (!item.stream.empty()) put(",\"stream\":\"" + json_escape(item.stream) + "\"");
  if (item.routes != default_routes(item.id)) put(",\"routes\":" + std::to_string(item.routes));
  out.push_back('}');
}

// Compact catalog JSON, identical to catalog.dumps() in Python.
template<class Items> std::string to_json(const Items &items) {
  std::string out = "{\"v\":1,\"items\":[";
  bool first = true;
  for (const Item &item : items) {
    if (!first) out += ',';
    first = false;
    append_json(out, item);
  }
  return out + "]}";
}

}  // namespace pw_catalog
