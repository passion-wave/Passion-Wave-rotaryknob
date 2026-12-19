#pragma once
// 4.1 beta.14 (PW-WEB-005): other Orbit knobs in the network, the part without
// ESPHome (host test: tests/peers_core_test.cpp).
//
// Both processors of every knob announce "_passionwave._tcp". Only the S3 of
// another knob carries a catalog.

#include <algorithm>
#include <cctype>
#include <string>
#include <utility>
#include <vector>

namespace pw_peers {

constexpr size_t MAX_PEERS = 16;
constexpr size_t MAX_NAME = 48;
constexpr const char *S3_PROJECT = "passion-wave.rotaryknob-s3";

struct Peer {
  std::string mac;   // 12 hex digits: the page names a knob by this ID only
  std::string name;  // "Büro"
  std::string ip;
};

using Txt = std::vector<std::pair<std::string, std::string>>;

inline std::string txt_value(const Txt &txt, const char *key) {
  for (const auto &entry : txt) {
    if (entry.first == key) return entry.second;
  }
  return "";
}

inline std::string normalize_mac(const std::string &mac) {
  std::string out;
  for (unsigned char c : mac) {
    if (c == ':' || c == '-') continue;
    if (!std::isxdigit(c)) return "";
    out += static_cast<char>(std::tolower(c));
  }
  return out.size() == 12 ? out : "";
}

// Takes over one announcement. False: no catalog there, this knob itself,
// known already, or not usable.
inline bool add_peer(std::vector<Peer> *peers, const Txt &txt, const std::string &hostname, const std::string &ip,
                     const std::string &own_mac) {
  if (txt_value(txt, "project_name") != S3_PROJECT || ip.empty() || peers->size() >= MAX_PEERS) return false;
  const std::string mac = normalize_mac(txt_value(txt, "mac"));
  if (mac.empty() || mac == normalize_mac(own_mac)) return false;
  for (const auto &peer : *peers) {
    if (peer.mac == mac) return false;
  }
  std::string name = txt_value(txt, "pw_name");
  if (name.empty() || name.size() > MAX_NAME) name = hostname.empty() ? "Orbit " + mac.substr(6) : hostname;
  peers->push_back({mac, name, ip});
  return true;
}

inline void sort_peers(std::vector<Peer> *peers) {
  std::sort(peers->begin(), peers->end(),
            [](const Peer &a, const Peer &b) { return a.name != b.name ? a.name < b.name : a.mac < b.mac; });
}

// What the page shows for an answer of the other knob; "" = fine.
inline const char *error_for(int status) {
  if (status == 200) return "";
  if (status == 401) return "peer_pin";
  // The knob's web server sends its 429 as 409 (pw_web.h, wire_code_).
  if (status == 409 || status == 429) return "peer_wait";
  if (status == 404) return "peer_old";  // firmware before 4.1 has no catalog
  return "peer_offline";
}

}  // namespace pw_peers
