#pragma once
// 4.1 beta.4: cover URLs from the internet go through the weserv image
// service (as Music Assistant does for remote images): 368 px JPEG, the exact
// size of the full-screen cover. Music Assistant hands out the original image
// for many tracks (fanart.tv: 1000 px, 765 KB), which the S3 cannot take
// (320 KB limit, online_image buffer), and PNG/WebP station logos, which it
// cannot decode. LAN addresses (Home Assistant, the MA image proxy, Sonos)
// stay unchanged.

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>

namespace pw_cover_url {

inline constexpr const char *WESERV = "https://images.weserv.nl/";

inline std::string host_of(const std::string &url) {
  const size_t scheme = url.find("://");
  if (scheme == std::string::npos) return "";
  const size_t start = scheme + 3;
  size_t end = url.find_first_of("/?#", start);
  if (end == std::string::npos) end = url.size();
  std::string host = url.substr(start, end - start);
  const size_t at = host.rfind('@');
  if (at != std::string::npos) host = host.substr(at + 1);
  if (!host.empty() && host[0] == '[') return host;  // IPv6 literal: treated as local
  const size_t colon = host.find(':');
  if (colon != std::string::npos) host = host.substr(0, colon);
  for (auto &c : host) {
    if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
  }
  return host;
}

inline bool ends_with(const std::string &value, const char *suffix) {
  const std::string tail(suffix);
  return value.size() >= tail.size() && value.compare(value.size() - tail.size(), tail.size(), tail) == 0;
}

// Hosts weserv cannot reach: private and loopback IPv4, IPv6 literals,
// single-label names and the usual local suffixes.
inline bool is_local_host(const std::string &host) {
  if (host.empty() || host[0] == '[') return true;
  if (host.find('.') == std::string::npos) return true;
  if (ends_with(host, ".local") || ends_with(host, ".lan") || ends_with(host, ".home.arpa") ||
      ends_with(host, ".internal") || ends_with(host, ".localdomain"))
    return true;
  unsigned a = 0, b = 0, c = 0, d = 0;
  char tail = 0;
  if (std::sscanf(host.c_str(), "%u.%u.%u.%u%c", &a, &b, &c, &d, &tail) == 4) {
    if (a == 10 || a == 127 || a == 0) return true;
    if (a == 192 && b == 168) return true;
    if (a == 172 && b >= 16 && b <= 31) return true;
    if (a == 169 && b == 254) return true;
    if (a == 100 && b >= 64 && b <= 127) return true;  // CGNAT, Tailscale
  }
  return false;
}

inline std::string encode(const std::string &value) {
  static const char *hex = "0123456789ABCDEF";
  std::string out;
  out.reserve(value.size() * 3);
  for (unsigned char c : value) {
    const bool plain = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
                       c == '-' || c == '.' || c == '_' || c == '~';
    if (plain) {
      out.push_back(static_cast<char>(c));
    } else {
      out.push_back('%');
      out.push_back(hex[c >> 4]);
      out.push_back(hex[c & 15]);
    }
  }
  return out;
}

// The cover URL to download: internet images as `size` px JPEG through weserv,
// everything else unchanged. Returns `url` when the result would exceed
// `max_length`.
inline std::string thumbnail(const std::string &url, int size, size_t max_length) {
  if (url.rfind("http://", 0) != 0 && url.rfind("https://", 0) != 0) return url;
  if (url.rfind(WESERV, 0) == 0) return url;
  if (is_local_host(host_of(url))) return url;
  const std::string px = std::to_string(size);
  std::string out = std::string(WESERV) + "?url=" + encode(url) + "&w=" + px + "&h=" + px +
                    "&fit=cover&output=jpg&q=85";
  return out.size() <= max_length ? out : url;
}

// beta.6: rain radar in Sonos Direkt (no Home Assistant). The S3 sends the
// weather place of the web interface as "lat,lon"; the Bridge loads the
// German radar composite of the Deutscher Wetterdienst (open data) over a
// relief map from its WMS. GeoServer answers progressive JPEG, which the S3
// decoder cannot read, so the image goes through weserv as baseline JPEG.
// `bucket` changes every few minutes and keeps both caches fresh.
inline constexpr int RADAR_PX = 320;
inline constexpr double RADAR_HALF_KM[] = {132.0, 66.0, 33.0};  // zoom 0..2, shown as 264/132/66 km

inline bool parse_place(const std::string &text, double *lat, double *lon) {
  char *end = nullptr;
  const double a = std::strtod(text.c_str(), &end);
  if (end == text.c_str() || *end != ',') return false;
  const char *second = end + 1;
  const double b = std::strtod(second, &end);
  if (end == second || *end != '\0') return false;
  if (!(a >= -85.0 && a <= 85.0) || !(b >= -180.0 && b <= 180.0) || (a == 0.0 && b == 0.0)) return false;
  *lat = a;
  *lon = b;
  return true;
}

inline std::string direct_radar_url(const std::string &place, int zoom, unsigned long bucket) {
  double lat = 0, lon = 0;
  if (!parse_place(place, &lat, &lon)) return "";
  constexpr double radius = 6378137.0, pi = 3.14159265358979323846;
  const double x = lon * pi / 180.0 * radius;
  const double y = std::log(std::tan(pi / 4.0 + lat * pi / 360.0)) * radius;
  // Web Mercator stretches by 1/cos(lat); the ground width stays the same.
  const double half = RADAR_HALF_KM[zoom < 0 ? 0 : (zoom > 2 ? 2 : zoom)] * 1000.0 / std::cos(lat * pi / 180.0);
  char box[96];
  std::snprintf(box, sizeof(box), "%.0f,%.0f,%.0f,%.0f", x - half, y - half, x + half, y + half);
  const std::string wms = std::string(
      "https://maps.dwd.de/geoserver/dwd/wms?service=WMS&version=1.1.1&request=GetMap"
      "&layers=dwd:Natural_Earth_Map,dwd:Laender,dwd:Niederschlagsradar&styles=&srs=EPSG:3857&bbox=") +
      box + "&width=" + std::to_string(RADAR_PX) + "&height=" + std::to_string(RADAR_PX) +
      "&format=image/png&pw=" + std::to_string(bucket);
  return std::string(WESERV) + "?url=" + encode(wms) + "&output=jpg&q=80";
}

}  // namespace pw_cover_url

// beta.6: photo folder of one knob on Home Assistant, named after its
// PassionWave config entry (ULID or legacy hex). Anything else, e.g. a path
// fragment from a tampered text entity, keeps the fixed fallback files.
// beta.6: Home Assistant's own address (get_url, sent by photos.py). The
// default homeassistant.local does not resolve in every network; this base
// must be a plain http(s)://host[:port] without path, query or spaces.
inline bool pw_photo_base_valid(const std::string &base) {
  const bool http = base.rfind("http://", 0) == 0;
  const bool https = base.rfind("https://", 0) == 0;
  if ((!http && !https) || base.size() > 96) return false;
  const size_t host = http ? 7 : 8;
  if (base.size() == host) return false;
  for (size_t i = host; i < base.size(); i++) {
    const char c = base[i];
    const bool ok = (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
                    c == '.' || c == '-' || c == ':' || c == '[' || c == ']';
    if (!ok) return false;
  }
  return true;
}

inline bool pw_photo_entry_valid(const std::string &entry) {
  if (entry.size() < 8 || entry.size() > 40) return false;
  for (const char c : entry) {
    const bool ok = (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
    if (!ok) return false;
  }
  return true;
}
