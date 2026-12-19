#pragma once
// 4.1 beta.9: Wi-Fi networks the knob remembers (both chips, no ESPHome).
//
// ESPHome keeps exactly one provisioned network. The knob remembers up to
// MAX_LIVE networks, so it finds the home Wi-Fi again after a holiday network
// was added. Both chips hold the same book: a network set on one chip (web
// page, Improv) reaches the other one over the UART link.
//
// Each SSID is a last-writer-wins register. A change gets a stamp one above
// every stamp the chip has seen (Lamport clock); a forgotten network stays as
// a tombstone so the peer does not bring it back. Merging is commutative and
// idempotent, so both chips converge to the same book and digest.
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace pw_wifi {

constexpr size_t MAX_SSID = 32;
constexpr size_t MAX_PASSWORD = 64;
constexpr size_t MAX_LIVE = 8;
constexpr size_t MAX_TOMBSTONES = 4;
constexpr size_t MAX_ENTRIES = MAX_LIVE + MAX_TOMBSTONES;

struct Network {
  std::string ssid;
  std::string password;
  uint32_t stamp{0};
  bool deleted{false};
};

// An SSID has 1-32 bytes; WPA needs 8-63 characters or 64 hex digits, an
// open network none. Control characters would break the frame and the page.
inline bool valid_ssid(const std::string &ssid) {
  if (ssid.empty() || ssid.size() > MAX_SSID) return false;
  for (unsigned char c : ssid) {
    if (c < 0x20 || c == 0x7f) return false;
  }
  return true;
}

inline bool valid_password(const std::string &password) {
  if (password.empty()) return true;
  if (password.size() < 8 || password.size() > MAX_PASSWORD) return false;
  for (unsigned char c : password) {
    if (c < 0x20 || c == 0x7f) return false;
  }
  if (password.size() == MAX_PASSWORD) {
    for (char c : password) {
      if (!std::isxdigit(static_cast<unsigned char>(c))) return false;
    }
  }
  return true;
}

inline uint32_t fnv1a(uint32_t hash, const void *data, size_t size) {
  const auto *bytes = static_cast<const uint8_t *>(data);
  for (size_t i = 0; i < size; i++) {
    hash ^= bytes[i];
    hash *= 16777619u;
  }
  return hash;
}

// Same order on both chips for equal stamps (a tie only happens when both
// chips change the same SSID before they talk).
inline bool wins(const Network &a, const Network &b) {
  if (a.stamp != b.stamp) return a.stamp > b.stamp;
  if (a.deleted != b.deleted) return a.deleted;  // forgetting wins a tie
  return a.password > b.password;
}

// Total order for dropping entries: the loser of wins(), then the SSID.
inline bool older(const Network &a, const Network &b) {
  if (wins(b, a)) return true;
  if (wins(a, b)) return false;
  return a.ssid > b.ssid;
}

class Book {
 public:
  const std::vector<Network> &entries() const { return this->entries_; }

  // Remembered networks, newest first.
  std::vector<Network> live() const {
    std::vector<Network> out;
    for (const auto &n : this->entries_) {
      if (!n.deleted) out.push_back(n);
    }
    std::sort(out.begin(), out.end(), [](const Network &a, const Network &b) {
      return a.stamp != b.stamp ? a.stamp > b.stamp : a.ssid < b.ssid;
    });
    return out;
  }
  size_t live_count() const {
    return static_cast<size_t>(
        std::count_if(this->entries_.begin(), this->entries_.end(), [](const Network &n) { return !n.deleted; }));
  }
  bool empty() const { return this->live_count() == 0; }
  bool knows(const std::string &ssid, const std::string &password) const {
    const Network *n = this->find_(ssid);
    return n != nullptr && !n->deleted && n->password == password;
  }
  bool has(const std::string &ssid) const {
    const Network *n = this->find_(ssid);
    return n != nullptr && !n->deleted;
  }

  // A network set on this chip. False when nothing changed (same password).
  bool remember(const std::string &ssid, const std::string &password) {
    if (!valid_ssid(ssid) || !valid_password(password) || this->knows(ssid, password)) return false;
    this->put_({ssid, password, this->next_stamp_(), false});
    return true;
  }

  // A network forgotten on this chip (stays as a tombstone).
  bool forget(const std::string &ssid) {
    if (!this->has(ssid)) return false;
    this->put_({ssid, "", this->next_stamp_(), true});
    return true;
  }

  // A network from the other chip. True when the book changed.
  bool merge(const Network &remote) {
    if (!valid_ssid(remote.ssid) || (!remote.deleted && !valid_password(remote.password))) return false;
    Network incoming = remote;
    if (incoming.deleted) incoming.password.clear();
    const Network *local = this->find_(incoming.ssid);
    if (local != nullptr && !wins(incoming, *local)) return false;
    if (local != nullptr && local->stamp == incoming.stamp && local->deleted == incoming.deleted &&
        local->password == incoming.password)
      return false;
    const uint32_t before = this->digest();
    this->put_(incoming);
    return this->digest() != before;
  }

  // Order-independent fingerprint of the whole book, tombstones included:
  // equal digests mean both chips hold the same book.
  uint32_t digest() const {
    std::vector<const Network *> sorted;
    for (const auto &n : this->entries_) sorted.push_back(&n);
    std::sort(sorted.begin(), sorted.end(), [](const Network *a, const Network *b) { return a->ssid < b->ssid; });
    uint32_t hash = 2166136261u;
    for (const Network *n : sorted) {
      hash = fnv1a(hash, n->ssid.data(), n->ssid.size());
      hash = fnv1a(hash, "\0", 1);
      hash = fnv1a(hash, n->password.data(), n->password.size());
      const uint8_t tail[5] = {static_cast<uint8_t>(n->stamp), static_cast<uint8_t>(n->stamp >> 8),
                               static_cast<uint8_t>(n->stamp >> 16), static_cast<uint8_t>(n->stamp >> 24),
                               static_cast<uint8_t>(n->deleted ? 1 : 0)};
      hash = fnv1a(hash, tail, sizeof(tail));
    }
    return hash;
  }

  // Fingerprint of what ESPHome should try: the live SSIDs and passwords.
  uint32_t live_digest() const {
    uint32_t hash = 2166136261u;
    auto list = this->live();
    std::sort(list.begin(), list.end(), [](const Network &a, const Network &b) { return a.ssid < b.ssid; });
    for (const auto &n : list) {
      hash = fnv1a(hash, n.ssid.data(), n.ssid.size());
      hash = fnv1a(hash, "\0", 1);
      hash = fnv1a(hash, n.password.data(), n.password.size());
      hash = fnv1a(hash, "\n", 1);
    }
    return hash;
  }

  void clear() { this->entries_.clear(); }

  // Persistent form: a fixed blob for ESPHome's preferences.
  struct Entry {
    char ssid[MAX_SSID + 1];
    char password[MAX_PASSWORD + 1];
    uint32_t stamp;
    uint8_t deleted;
  } __attribute__((packed));
  struct Blob {
    uint8_t version;
    uint8_t count;
    Entry entries[MAX_ENTRIES];
  } __attribute__((packed));
  static constexpr uint8_t BLOB_VERSION = 1;

  void to_blob(Blob *blob) const {
    std::memset(blob, 0, sizeof(Blob));
    blob->version = BLOB_VERSION;
    blob->count = static_cast<uint8_t>(std::min(this->entries_.size(), MAX_ENTRIES));
    for (size_t i = 0; i < blob->count; i++) {
      const Network &n = this->entries_[i];
      std::memcpy(blob->entries[i].ssid, n.ssid.data(), std::min(n.ssid.size(), MAX_SSID));
      std::memcpy(blob->entries[i].password, n.password.data(), std::min(n.password.size(), MAX_PASSWORD));
      blob->entries[i].stamp = n.stamp;
      blob->entries[i].deleted = n.deleted ? 1 : 0;
    }
  }
  bool from_blob(const Blob &blob) {
    if (blob.version != BLOB_VERSION || blob.count > MAX_ENTRIES) return false;
    this->entries_.clear();
    for (size_t i = 0; i < blob.count; i++) {
      const Entry &e = blob.entries[i];
      Network n;
      n.ssid.assign(e.ssid, strnlen(e.ssid, MAX_SSID));
      n.password.assign(e.password, strnlen(e.password, MAX_PASSWORD));
      n.stamp = e.stamp;
      n.deleted = e.deleted != 0;
      if (!valid_ssid(n.ssid) || this->find_(n.ssid) != nullptr) continue;
      if (!n.deleted && !valid_password(n.password)) continue;
      this->entries_.push_back(n);
    }
    this->trim_();
    return true;
  }

 private:
  const Network *find_(const std::string &ssid) const {
    for (const auto &n : this->entries_) {
      if (n.ssid == ssid) return &n;
    }
    return nullptr;
  }
  uint32_t next_stamp_() const {
    uint32_t top = 0;
    for (const auto &n : this->entries_) top = std::max(top, n.stamp);
    return top + 1;
  }
  void put_(const Network &n) {
    auto it = std::find_if(this->entries_.begin(), this->entries_.end(),
                           [&](const Network &e) { return e.ssid == n.ssid; });
    if (it != this->entries_.end()) {
      *it = n;
    } else {
      this->entries_.push_back(n);
    }
    this->trim_();
  }
  // Keep the newest MAX_LIVE networks and MAX_TOMBSTONES tombstones. The
  // order is total (wins), so both chips drop the same entries.
  void trim_() {
    for (bool deleted : {false, true}) {
      const size_t limit = deleted ? MAX_TOMBSTONES : MAX_LIVE;
      while (true) {
        std::vector<Network>::iterator oldest = this->entries_.end();
        size_t count = 0;
        for (auto it = this->entries_.begin(); it != this->entries_.end(); ++it) {
          if (it->deleted != deleted) continue;
          count++;
          if (oldest == this->entries_.end() || older(*it, *oldest)) oldest = it;
        }
        if (count <= limit) break;
        this->entries_.erase(oldest);
      }
    }
  }

  std::vector<Network> entries_;
};

// UART frames. WIFI_SYNC: digest (u32 LE), live count, flags. WIFI_NETWORK:
// op ('A' remember, 'F' forget), stamp (u32 LE), SSID and password with a
// length byte each. At most 1 + 4 + 1 + 32 + 1 + 64 = 103 bytes.
constexpr uint8_t SYNC_CONNECTED = 0x01;  // this chip is on Wi-Fi
constexpr uint8_t SYNC_AP = 0x02;         // this chip runs its setup access point
constexpr size_t SYNC_SIZE = 6;
constexpr size_t MAX_NETWORK_FRAME = 1 + 4 + 1 + MAX_SSID + 1 + MAX_PASSWORD;

struct Sync {
  uint32_t digest{0};
  uint8_t live{0};
  uint8_t flags{0};
};

inline size_t encode_sync(const Sync &s, uint8_t *out) {
  out[0] = static_cast<uint8_t>(s.digest);
  out[1] = static_cast<uint8_t>(s.digest >> 8);
  out[2] = static_cast<uint8_t>(s.digest >> 16);
  out[3] = static_cast<uint8_t>(s.digest >> 24);
  out[4] = s.live;
  out[5] = s.flags;
  return SYNC_SIZE;
}

inline bool decode_sync(const uint8_t *data, size_t size, Sync *s) {
  if (size != SYNC_SIZE) return false;
  s->digest = static_cast<uint32_t>(data[0]) | static_cast<uint32_t>(data[1]) << 8 |
              static_cast<uint32_t>(data[2]) << 16 | static_cast<uint32_t>(data[3]) << 24;
  s->live = data[4];
  s->flags = data[5];
  return true;
}

inline size_t encode_network(const Network &n, uint8_t *out) {
  if (!valid_ssid(n.ssid) || n.password.size() > MAX_PASSWORD) return 0;
  size_t i = 0;
  out[i++] = n.deleted ? 'F' : 'A';
  out[i++] = static_cast<uint8_t>(n.stamp);
  out[i++] = static_cast<uint8_t>(n.stamp >> 8);
  out[i++] = static_cast<uint8_t>(n.stamp >> 16);
  out[i++] = static_cast<uint8_t>(n.stamp >> 24);
  out[i++] = static_cast<uint8_t>(n.ssid.size());
  std::memcpy(out + i, n.ssid.data(), n.ssid.size());
  i += n.ssid.size();
  const std::string &password = n.deleted ? std::string() : n.password;
  out[i++] = static_cast<uint8_t>(password.size());
  std::memcpy(out + i, password.data(), password.size());
  return i + password.size();
}

inline bool decode_network(const uint8_t *data, size_t size, Network *n) {
  if (size < 7 || (data[0] != 'A' && data[0] != 'F')) return false;
  n->deleted = data[0] == 'F';
  n->stamp = static_cast<uint32_t>(data[1]) | static_cast<uint32_t>(data[2]) << 8 |
             static_cast<uint32_t>(data[3]) << 16 | static_cast<uint32_t>(data[4]) << 24;
  const size_t ssid_size = data[5];
  if (6 + ssid_size + 1 > size) return false;
  const size_t password_size = data[6 + ssid_size];
  if (6 + ssid_size + 1 + password_size != size) return false;
  n->ssid.assign(reinterpret_cast<const char *>(data + 6), ssid_size);
  n->password.assign(reinterpret_cast<const char *>(data + 7 + ssid_size), password_size);
  if (!valid_ssid(n->ssid)) return false;
  if (n->deleted) return password_size == 0;
  return valid_password(n->password);
}

// QR code that joins a phone to the knob's setup access point
// (ZXing "WIFI:" format; \ ; , : " are escaped).
inline std::string join_qr(const std::string &ssid, const std::string &password) {
  const auto escape = [](const std::string &in) {
    std::string out;
    for (char c : in) {
      if (c == '\\' || c == ';' || c == ',' || c == ':' || c == '"') out += '\\';
      out += c;
    }
    return out;
  };
  std::string qr = "WIFI:T:";
  qr += password.empty() ? "nopass" : "WPA";
  qr += ";S:" + escape(ssid) + ";";
  if (!password.empty()) qr += "P:" + escape(password) + ";";
  return qr + ";";
}

// beta.14 (PW-WEB-003): one connection attempt from the setup page. The phone
// gets a result instead of a page that just disappears.
enum class Failure : uint8_t { NONE, PASSWORD, NOT_FOUND, NO_ADDRESS, OTHER };

inline const char *failure_name(Failure f) {
  switch (f) {
    case Failure::PASSWORD: return "password";
    case Failure::NOT_FOUND: return "not_found";
    case Failure::NO_ADDRESS: return "no_address";
    case Failure::OTHER: return "other";
    default: return "";
  }
}

// ESP-IDF disconnect reasons (wifi_err_reason_t); plain numbers keep this
// file free of ESP-IDF. NONE: not a verdict about the new network, e.g. the
// knob left the old one.
inline Failure classify_disconnect(int reason) {
  switch (reason) {
    case 2:    // AUTH_EXPIRE
    case 14:   // MIC_FAILURE
    case 15:   // 4WAY_HANDSHAKE_TIMEOUT
    case 202:  // AUTH_FAIL
    case 204:  // HANDSHAKE_TIMEOUT
      return Failure::PASSWORD;
    case 201:  // NO_AP_FOUND
    case 210:  // NO_AP_FOUND_W_COMPATIBLE_SECURITY
    case 211:  // NO_AP_FOUND_IN_AUTHMODE_THRESHOLD
    case 212:  // NO_AP_FOUND_IN_RSSI_THRESHOLD
      return Failure::NOT_FOUND;
    case 3:    // AUTH_LEAVE
    case 8:    // ASSOC_LEAVE
      return Failure::NONE;
    default:
      return Failure::OTHER;
  }
}

constexpr uint32_t ATTEMPT_MS = 35000;
// One failed handshake also happens with a good password and a weak signal.
constexpr int ATTEMPT_VERDICTS = 2;
// ESPHome scans after a missing network; then no second refusal comes.
constexpr uint32_t ATTEMPT_SINGLE_MS = 20000;

class AttemptWatch {
 public:
  void begin(uint32_t now) {
    *this = AttemptWatch();
    this->started_ = now;
    this->active_ = true;
  }
  void on_associated() { this->associated_ = true; }
  void on_disconnect(int reason) {
    const Failure f = classify_disconnect(reason);
    if (!this->active_ || f == Failure::NONE) return;
    this->count_ = f == this->last_ ? this->count_ + 1 : 1;
    this->last_ = f;
    this->associated_ = false;
  }
  bool active() const { return this->active_; }
  void succeed() { this->active_ = false; }
  // The verdict once there is one, NONE while the attempt still runs.
  Failure poll(uint32_t now) {
    if (!this->active_) return Failure::NONE;
    const bool clear = this->last_ == Failure::PASSWORD || this->last_ == Failure::NOT_FOUND;
    if (clear && !this->associated_ &&
        (this->count_ >= ATTEMPT_VERDICTS || now - this->started_ > ATTEMPT_SINGLE_MS))
      return this->end_(this->last_);
    if (now - this->started_ <= ATTEMPT_MS) return Failure::NONE;
    if (this->associated_) return this->end_(Failure::NO_ADDRESS);
    return this->end_(this->last_ == Failure::NONE ? Failure::OTHER : this->last_);
  }

 private:
  Failure end_(Failure f) {
    this->active_ = false;
    return f;
  }
  bool active_{false};
  bool associated_{false};
  uint32_t started_{0};
  int count_{0};
  Failure last_{Failure::NONE};
};

// After a success the setup access point stays on, so the phone sees the
// result and the new address; "Weiter" on the page shortens it.
constexpr uint32_t HOLD_AP_MS = 60000;
constexpr uint32_t HOLD_AP_AFTER_FINISH_MS = 4000;
constexpr uint32_t FAILED_SHOW_MS = 20000;

// What the display asks for. SETUP: no network known yet. LOST: networks are
// known, none is reachable, the setup access point runs. JOINED: shortly
// after a network was set up on the knob.
enum class Prompt : uint8_t { NONE, SETUP, LOST, JOINED };

struct PromptInput {
  bool connected{false};
  bool ap_active{false};
  bool configured{false};      // at least one network remembered
  uint32_t offline_ms{0};      // since the last connection (or boot)
  uint32_t joined_ago_ms{UINT32_MAX};  // since a set-up network connected
  bool holding_ap{false};              // the setup access point still shows the result
};

constexpr uint32_t LOST_AFTER_MS = 45000;
constexpr uint32_t JOINED_SHOW_MS = 8000;

inline Prompt prompt_for(const PromptInput &in) {
  if (in.connected) return in.holding_ap || in.joined_ago_ms < JOINED_SHOW_MS ? Prompt::JOINED : Prompt::NONE;
  if (!in.configured) return in.ap_active ? Prompt::SETUP : Prompt::NONE;
  return in.ap_active && in.offline_ms >= LOST_AFTER_MS ? Prompt::LOST : Prompt::NONE;
}

}  // namespace pw_wifi
