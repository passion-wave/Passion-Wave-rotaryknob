#pragma once
// beta.12 (PW-UI-011): factory reset without a reinstall.
//
// Every setting of a chip lives in its NVS partition: ESPHome's preferences
// (restored globals, the dynamic API key, the Wi-Fi component), the
// remembered networks (pw_wifi), the parent PIN, recovery code, profiles and
// catalog (namespace pw41) and the Wi-Fi driver's own copy. Erasing that
// partition is what ESPHome's factory_reset button does. The firmware
// (app partitions, otadata) and the installer identity (pw_setup) stay.

#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "esphome/core/preferences.h"
#include "pw_reset_core.h"

namespace pw_reset {

inline void erase_and_reboot(const char *who) {
  // Warning level: the S3 logs WARN and above, and the last line before the
  // erase is what a field log needs.
  ESP_LOGW("pw_reset", "Factory reset (%s): erasing all settings and restarting", who);
  esphome::delay(100);  // NOLINT: let the log and the last link frame leave
  esphome::global_preferences->reset();
  esphome::App.safe_reboot();
}

}  // namespace pw_reset
