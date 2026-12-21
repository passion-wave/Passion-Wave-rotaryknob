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
enum class Mode : uint8_t { SHUFFLE = 0, REPEAT_ONE = 1 };

struct Route {
  std::function<bool()> ready;
  // Returns a non-zero request sequence, or 0 when the item cannot play here.
  std::function<uint32_t(const std::string &type, const std::string &uri, const std::string &title)> play;
  std::function<bool(int pct)> volume;
  std::function<bool(Transport)> transport;
  // Shuffle or "repeat title". False: not possible now, show no change.
  std::function<bool(Mode, bool on)> mode;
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
inline bool mode(Mode which, bool on) { return ready() && route.mode && route.mode(which, on); }
inline bool chime(int pct) { return pct > 0 && ready() && route.chime && route.chime(pct); }

// Bridge route (PW-MEDIA-014): a tap shows at once, but a state sent before
// Home Assistant applied it must not switch the button back. The wish stays
// until it is confirmed; after HOLD_MS the last reported state counts again.
struct ModeHold {
  static constexpr uint32_t HOLD_MS = 3000;
  bool active{false}, want_shuffle{false}, want_repeat{false};
  bool seen{false}, shuffle{false}, repeat_one{false};  // last reported state
  uint32_t since{0};

  void wish(uint32_t now, bool want_shuffle_, bool want_repeat_) {
    this->active = true;
    this->since = now;
    this->want_shuffle = want_shuffle_;
    this->want_repeat = want_repeat_;
  }
  // A reported state arrived. True: show it.
  bool report(uint32_t now, bool shuffle_, bool repeat_one_) {
    this->seen = true;
    this->shuffle = shuffle_;
    this->repeat_one = repeat_one_;
    if (this->active && now - this->since < HOLD_MS &&
        (shuffle_ != this->want_shuffle || repeat_one_ != this->want_repeat))
      return false;
    this->active = false;
    return true;
  }
  // True once when a wish was never confirmed: show the last reported state.
  bool expired(uint32_t now) {
    if (!this->active || now - this->since < HOLD_MS) return false;
    this->active = false;
    return this->seen;
  }
};
inline ModeHold mode_hold;

}  // namespace media_route
