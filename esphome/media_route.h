#pragma once
// Route-neutral media commands (4.1).
//
// The V4 UI keeps one set of scripts for selection, transport and volume. A
// firmware profile may install a route (for example the direct Sonos client)
// that takes these commands instead of the Home Assistant bridge. Without an
// installed route every function reports "inactive" and the V4 bridge path is
// unchanged, so the end user never sees which route plays.

#include <cstdint>
#include <functional>
#include <string>

namespace media_route {

enum class Transport : uint8_t { PLAY_PAUSE = 0, NEXT = 1, PREVIOUS = 2 };

struct Route {
  std::function<bool()> ready;
  // Returns a non-zero request sequence, or 0 when the item cannot play here.
  std::function<uint32_t(const std::string &type, const std::string &uri, const std::string &title)> play;
  std::function<bool(int pct)> volume;
  std::function<bool(Transport)> transport;
  // Timer/alarm signal on the speaker at an absolute volume (percent > 0).
  std::function<bool(int pct)> chime;
};

inline Route route;

// A route is installed: the bridge must not receive the same command.
inline bool active() { return static_cast<bool>(route.play); }
inline bool ready() { return active() && route.ready && route.ready(); }

inline uint32_t play(const std::string &type, const std::string &uri, const std::string &title) {
  return ready() ? route.play(type, uri, title) : 0;
}
inline bool volume(int pct) { return ready() && route.volume && route.volume(pct); }
inline bool transport(Transport action) { return ready() && route.transport && route.transport(action); }
inline bool chime(int pct) { return pct > 0 && ready() && route.chime && route.chime(pct); }

}  // namespace media_route
