#pragma once

// beta.13 (PW-FW-009): quiet network while the firmware update downloads.
//
// ESPHome's HTTP update downloads in its own task while the main loop keeps
// running. In Sonos Direkt the S3 meanwhile polled the speaker, fetched
// covers, carousel thumbnails, weather and radar on the same core and with
// the same TLS heap; the update stopped between 30 and 88 % with
// OTA_CONNECTION_ERROR and only went through in Home Assistant mode. While
// `updating` is set, these background tasks start no new request.

#include <atomic>

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

namespace pw_quiet {

inline std::atomic<bool> updating{false};

inline bool active() { return updating.load(std::memory_order_relaxed); }

// Called by a background task before its next request: waits while an
// update runs. A failed update clears the flag and the task goes on.
inline void hold() {
  while (active()) vTaskDelay(pdMS_TO_TICKS(500));
}

}  // namespace pw_quiet
