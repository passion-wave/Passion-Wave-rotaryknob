#pragma once
// Parent-PIN recovery code (host test: tests/recovery_test.cpp). No ESPHome
// dependency.
//
// The code is shown once when the first PIN is set (and on request), written
// down by the parents and stored on the knob only as a salted hash. 16
// Crockford base32 characters carry 80 random bits, so a stolen settings
// blob or an online guess does not reveal it (online guesses are throttled in
// pw_web.h as well).

#include <cstdint>
#include <cstddef>
#include <string>

namespace pw_recovery {

constexpr size_t RANDOM_BYTES = 10;  // 80 bits = 16 base32 characters
constexpr size_t LENGTH = 16;
constexpr const char *ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";  // Crockford: no I L O U

// 10 random bytes -> "XXXX-XXXX-XXXX-XXXX".
inline std::string format(const uint8_t *bytes, size_t len) {
  std::string raw;
  uint32_t buffer = 0;
  int bits = 0;
  for (size_t i = 0; i < len; i++) {
    buffer = (buffer << 8) | bytes[i];
    bits += 8;
    while (bits >= 5) {
      raw += ALPHABET[(buffer >> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) raw += ALPHABET[(buffer << (5 - bits)) & 31];
  std::string out;
  for (size_t i = 0; i < raw.size(); i++) {
    if (i > 0 && i % 4 == 0) out += '-';
    out += raw[i];
  }
  return out;
}

// What the parent typed -> canonical 16 characters, or "" if it cannot be a
// code. Case, spaces and dashes are ignored; O reads as 0, I and L as 1
// (Crockford), so a handwritten code still matches.
inline std::string normalize(const std::string &typed) {
  std::string out;
  for (char c : typed) {
    if (c == '-' || c == ' ') continue;
    if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    if (c == 'O') c = '0';
    if (c == 'I' || c == 'L') c = '1';
    bool known = false;
    for (const char *a = ALPHABET; *a; a++) known = known || *a == c;
    if (!known) return "";
    out += c;
  }
  return out.size() == LENGTH ? out : "";
}

// 4 to 8 digits, as the web page and Home Assistant accept it.
inline bool valid_pin(const std::string &pin) {
  bool ok = pin.size() >= 4 && pin.size() <= 8;
  for (char c : pin) ok = ok && c >= '0' && c <= '9';
  return ok;
}

}  // namespace pw_recovery
