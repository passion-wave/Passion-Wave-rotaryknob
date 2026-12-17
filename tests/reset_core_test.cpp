// Host test for the factory reset link frames in esphome/pw_reset_core.h
// (beta.12, PW-UI-011).
#include <cstdio>
#include "../esphome/pw_reset_core.h"

int main() {
  int failures = 0;
  auto expect = [&](long long got, long long want, const char *what) {
    if (got != want) { std::printf("FAIL %s: %lld != %lld\n", what, got, want); failures++; }
  };
  auto frame = pw_reset::encode(0xA1B2C3D4u);
  uint32_t token = 0;
  expect(static_cast<long long>(frame.size()), 12, "magic + token");
  expect(pw_reset::decode(frame.data(), frame.size(), &token), 1, "round trip");
  expect(token, 0xA1B2C3D4u, "token kept");
  expect(frame[8], 0xD4, "token little endian");
  expect(pw_reset::decode(frame.data(), frame.size() - 1, &token), 0, "short frame refused");
  expect(pw_reset::decode(nullptr, frame.size(), &token), 0, "no payload refused");
  auto wrong = frame;
  wrong[0] = 'X';
  expect(pw_reset::decode(wrong.data(), wrong.size(), &token), 0, "wrong magic refused");
  auto zero = pw_reset::encode(0);
  expect(pw_reset::decode(zero.data(), zero.size(), &token), 0, "token 0 refused");
  uint8_t empty[12] = {};
  expect(pw_reset::decode(empty, sizeof(empty), &token), 0, "zeroed payload refused");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
