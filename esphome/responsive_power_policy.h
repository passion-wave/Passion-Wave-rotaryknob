#pragma once

#include <cstdint>

#include <esp_err.h>
#include <esp_wifi.h>
#include <sdkconfig.h>
#ifdef CONFIG_PM_ENABLE
#include <esp_pm.h>
#endif

#include "esphome/core/log.h"

namespace responsive_power {

// beta.6 (battery runtime): dynamic CPU frequency with the same rule as
// Wi-Fi. Only firmware built with CONFIG_PM_ENABLE (the Bridge) scales; on
// external power and during the responsive window after input the minimum
// stays at 240 MHz, on battery idle it drops to 80 MHz. APB stays at 80 MHz
// on all PLL frequencies, so the 2 Mbit/s inter-MCU UART keeps its baud rate.
class CpuPolicy {
 public:
  static constexpr int FULL_MHZ = 240;
  static constexpr int IDLE_MHZ = 80;
  void update(bool full_speed) {
#ifdef CONFIG_PM_ENABLE
    const int minimum = full_speed ? FULL_MHZ : IDLE_MHZ;
    if (applied_ == minimum) return;
    esp_pm_config_t config{};
    config.max_freq_mhz = FULL_MHZ;
    config.min_freq_mhz = minimum;
    config.light_sleep_enable = false;
    const esp_err_t result = esp_pm_configure(&config);
    if (result == ESP_OK) {
      applied_ = minimum;
      ESP_LOGI("responsive_power", "CPU policy: minimum %d MHz", minimum);
    } else {
      ESP_LOGW("responsive_power", "CPU policy failed: %s", esp_err_to_name(result));
    }
#else
    (void) full_speed;
#endif
  }
  // Applied minimum in MHz; -1 before the first update or without scaling.
  int minimum_mhz() const { return applied_; }

 private:
  int applied_{-1};
};

inline CpuPolicy &cpu_policy() {
  static CpuPolicy instance;
  return instance;
}

// Switch Wi-Fi power-save only when the desired state changes. ESPHome owns
// Wi-Fi lifecycle and reconnects; failed calls are retried after reconnect.
class WifiPolicy {
 public:
  void update(bool external_power, bool latency_critical, uint32_t now_ms) {
    cpu_policy().update(external_power || latency_critical);
    const wifi_ps_type_t desired =
      (external_power || latency_critical) ? WIFI_PS_NONE : WIFI_PS_MIN_MODEM;
    if (applied_ == static_cast<int>(desired) ||
        static_cast<int32_t>(now_ms - retry_after_ms_) < 0)
      return;

    const esp_err_t result = esp_wifi_set_ps(desired);
    if (result == ESP_OK) {
      applied_ = static_cast<int>(desired);
      retry_after_ms_ = 0;
      ESP_LOGI("responsive_power", "Wi-Fi policy: %s",
               desired == WIFI_PS_NONE ? "responsive" : "idle modem-sleep");
      return;
    }

    retry_after_ms_ = now_ms + 2000U;
    ESP_LOGD("responsive_power", "Wi-Fi policy deferred: %s",
             esp_err_to_name(result));
  }

 private:
  int applied_{-1};
  uint32_t retry_after_ms_{0};
};

inline WifiPolicy &wifi_policy() {
  static WifiPolicy instance;
  return instance;
}

}  // namespace responsive_power
