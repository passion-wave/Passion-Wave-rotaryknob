#pragma once
// beta.7: titles of a catalog playlist in Music Assistant mode.
//
// With the 4.1 catalog the knob's playlist list is the catalog, not the HA
// library the Bridge indexes. beta.5 already starts the entry by its catalog
// ID ("c:" request, carousel.py); the title list still asked the Bridge for
// the playlist at the same index, and nothing closed the picker after the
// start (seen 2026-12-10: music played, picker stayed, titles "Wird geladen").
//
// Now Home Assistant answers the start itself once Music Assistant took the
// playlist: action pw_picker_titles with the first page of the MA queue, or
// an error. Later pages come with "W:<seq>:<start>:<count>". A title is the
// queue item; tapping it starts that item ("p:<seq>:<queue item id>").
//
// Requests are matched by an ID "<kind><seq>" kept in the existing
// pending_track_request_id, so the picker's loading state stays one value.

#include <cstdint>
#include <cstring>
#include <string>

#include "media_route.h"
#include "pw_catalog.h"

namespace pw_queue_titles {

constexpr int PAGE = 20;                // carousel.py MAX_COUNT
// No answer: leave "Wird geladen". Longer than the picker's 32 s start
// watchdog, so a late answer to a start still fills the titles.
constexpr uint32_t TIMEOUT_MS = 40000;

// Titles come from the Music Assistant queue (same condition as the "c:"
// start in start_selected_media).
inline bool active() {
  return !media_route::active() && !pw_catalog::store.empty() &&
         pw_catalog::settings.mode == pw_catalog::Mode::MUSIC_ASSISTANT;
}

// One counter for "c", "W" and "p": answers carry "<kind><seq>".
inline uint32_t next_seq() {
  static uint32_t seq = 0;
  return ++seq;
}

inline std::string request_id(char kind, uint32_t seq) { return std::string(1, kind) + std::to_string(seq); }

// A start ("c") is waiting for Home Assistant: no separate title request.
inline bool start_pending(const std::string &pending) { return !pending.empty() && pending[0] == 'c'; }

// True when a pending title request is older than TIMEOUT_MS (any route).
inline bool expired(const std::string &pending, uint32_t requested_ms, uint32_t now) {
  return !pending.empty() && requested_ms != 0 && now - requested_ms >= TIMEOUT_MS;
}

// beta.14: why a start failed, as carousel.py reports it; nullptr = unknown.
constexpr uint32_t REASON_MS = 8000;
inline const char *reason_text(const char *reason) {
  if (std::strcmp(reason, "throttled") == 0) return "Spotify überlastet · später erneut";
  if (std::strcmp(reason, "slow") == 0) return "Start dauert länger · bitte warten";
  return nullptr;
}

}  // namespace pw_queue_titles
