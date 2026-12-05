// Host test for the update version guard in esphome/pw_web.h (newer_version
// is copied by tools/v41-check.sh into a standalone header to avoid ESPHome).
#include <cstdio>
#include <string>
#include "../esphome/pw_version.h"

int main() {
  int failures = 0;
  auto expect = [&](bool got, bool want, const char *what) {
    if (got != want) { std::printf("FAIL %s\n", what); failures++; }
  };
  using pw_web::newer_version;
  expect(newer_version("3.0.1-beta.6", "4.1.0-alpha.1"), false, "no downgrade to 3.x");
  expect(newer_version("4.1.0-alpha.2", "4.1.0-alpha.1"), true, "alpha.2 > alpha.1");
  expect(newer_version("4.1.0-beta.1", "4.1.0-alpha.9"), true, "beta > alpha");
  expect(newer_version("4.1.0", "4.1.0-rc.3"), true, "release > rc");
  expect(newer_version("4.1.0-alpha.1", "4.1.0-alpha.1"), false, "same");
  expect(newer_version("4.0.9", "4.1.0-alpha.1"), false, "older minor");
  expect(newer_version("", "4.1.0-alpha.1"), false, "empty");
  expect(newer_version("4.10.0", "4.9.0"), true, "numeric minor");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
