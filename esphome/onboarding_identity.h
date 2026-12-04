#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <utility>

#include "esp_partition.h"

namespace passionwave {

struct OnboardingIdentity {
  std::string name;
  std::string hash;
};

inline const OnboardingIdentity &onboarding_identity() {
  static const OnboardingIdentity identity = []() -> OnboardingIdentity {
    // PWI1, UTF-8 byte length, SHA-256 digest, UTF-8 name, 32-bit FNV-1a.
    constexpr size_t hash_start = 5;
    constexpr size_t name_start = hash_start + 32;
    constexpr size_t max_name_bytes = 48;
    constexpr size_t checksum_start = name_start + max_name_bytes;
    std::array<uint8_t, checksum_start + 4> record{};
    const auto *partition = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "pw_setup");
    if (partition == nullptr ||
        esp_partition_read(partition, 0, record.data(), record.size()) != ESP_OK) {
      return {};
    }

    constexpr std::array<uint8_t, 4> signature{'P', 'W', 'I', '1'};
    for (size_t i = 0; i < signature.size(); ++i) {
      if (record[i] != signature[i]) return {};
    }
    const auto name_length = record[4];
    if (name_length == 0 || name_length > max_name_bytes) return {};

    uint32_t checksum = 2166136261U;
    for (size_t i = 0; i < checksum_start; ++i) {
      checksum = (checksum ^ record[i]) * 16777619U;
    }
    for (size_t i = 0; i < 4; ++i) {
      if (record[checksum_start + i] != static_cast<uint8_t>(checksum >> (8 * i))) return {};
    }

    constexpr char hex[] = "0123456789abcdef";
    std::string hash;
    hash.reserve(64);
    for (size_t i = hash_start; i < name_start; ++i) {
      const auto byte = record[i];
      hash.push_back(hex[byte >> 4]);
      hash.push_back(hex[byte & 0x0F]);
    }
    return {std::string(reinterpret_cast<const char *>(record.data() + name_start), name_length),
            std::move(hash)};
  }();
  return identity;
}

}  // namespace passionwave
