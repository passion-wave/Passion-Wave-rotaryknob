#pragma once
// 4.1 beta.4: cover URLs from the internet go through the weserv image
// service (as Music Assistant does for remote images): 368 px JPEG, the exact
// size of the full-screen cover. Music Assistant hands out the original image
// for many tracks (fanart.tv: 1000 px, 765 KB), which the S3 cannot take
// (320 KB limit, online_image buffer), and PNG/WebP station logos, which it
// cannot decode. LAN addresses (Home Assistant, the MA image proxy, Sonos)
// stay unchanged.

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

}  // namespace pw_cover_url
