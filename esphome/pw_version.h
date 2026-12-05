#pragma once
// Firmware version order for the 4.1 update guard (host test: tests/web_api_test.cpp).
#include <cstdio>
#include <string>

namespace pw_web {

// SemVer order with pre-releases (alpha < beta < rc < release). Only a newer
// version is offered: the public manifest may lag behind an alpha knob.
inline bool newer_version(const std::string &candidate, const std::string &current) {
  auto parse = [](const std::string &v, int out[5]) {
    int major = 0, minor = 0, patch = 0, pre = 0;
    char tag[8] = "";
    const int n = std::sscanf(v.c_str(), "%d.%d.%d-%7[a-z].%d", &major, &minor, &patch, tag, &pre);
    out[0] = major; out[1] = minor; out[2] = patch;
    const std::string t = n >= 4 ? tag : "";
    out[3] = t == "alpha" ? 0 : t == "beta" ? 1 : t == "rc" ? 2 : 3;
    out[4] = n >= 5 ? pre : 0;
    return n >= 3;
  };
  int a[5], b[5];
  if (!parse(candidate, a) || !parse(current, b)) return false;
  for (int i = 0; i < 5; i++) {
    if (a[i] != b[i]) return a[i] > b[i];
  }
  return false;
}

}  // namespace pw_web
