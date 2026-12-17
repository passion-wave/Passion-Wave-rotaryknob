#pragma once
// beta.12 (PW-UI-011): factory reset of both chips, the link frames.
//
// The S3 asks the Bridge with FACTORY_RESET (magic + token), the Bridge
// answers FACTORY_RESET_ACK with the same payload and then erases its
// settings. The S3 erases its own only after that answer: a Bridge that
// kept its remembered networks would hand them back over the Wi-Fi sync.
// Without ESPHome so the host test can check it (tests/reset_core_test.cpp).

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace pw_reset {

inline constexpr char MAGIC[8] = {'P', 'W', 'R', 'E', 'S', 'E', 'T', '1'};
inline constexpr size_t FRAME_SIZE = sizeof(MAGIC) + 4;

inline std::array<uint8_t, FRAME_SIZE> encode(uint32_t token) {
  std::array<uint8_t, FRAME_SIZE> out{};
  std::memcpy(out.data(), MAGIC, sizeof(MAGIC));
  for (size_t i = 0; i < 4; ++i) out[sizeof(MAGIC) + i] = static_cast<uint8_t>(token >> (8 * i));
  return out;
}

// True for a well-formed frame; *token gets its token. A token of 0 is
// never sent, so a zeroed payload is rejected too.
inline bool decode(const uint8_t *payload, size_t length, uint32_t *token) {
  if (payload == nullptr || length != FRAME_SIZE || std::memcmp(payload, MAGIC, sizeof(MAGIC)) != 0) return false;
  uint32_t value = 0;
  for (size_t i = 0; i < 4; ++i) value |= static_cast<uint32_t>(payload[sizeof(MAGIC) + i]) << (8 * i);
  if (value == 0) return false;
  if (token != nullptr) *token = value;
  return true;
}

}  // namespace pw_reset
