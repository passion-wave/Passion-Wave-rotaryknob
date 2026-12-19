// 4.1 beta.14 (PW-WEB-005): which announcements are another Orbit knob.
#include <cstdio>

#include "../esphome/pw_peers_core.h"

static int failures = 0;
#define CHECK(x)                                             \
  do {                                                       \
    if (!(x)) {                                              \
      std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #x); \
      failures++;                                            \
    }                                                        \
  } while (0)

using pw_peers::add_peer;
using pw_peers::Peer;
using pw_peers::Txt;

static Txt txt(const char *project, const char *mac, const char *name) {
  return {{"mac", mac}, {"pw_name", name}, {"project_name", project}, {"pw_pair", "x"}};
}

int main(int argc, char **) {
  (void) argc;
  const std::string own = "AA:BB:CC:00:00:01";
  std::vector<Peer> peers;
  CHECK(add_peer(&peers, txt("passion-wave.rotaryknob-s3", "aabbcc000002", "Büro"), "knob-2", "10.0.0.2", own));
  CHECK(peers.size() == 1 && peers[0].mac == "aabbcc000002" && peers[0].name == "Büro" && peers[0].ip == "10.0.0.2");
  // Announced twice, the Bridge of the same knob, this knob itself.
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-s3", "AA:BB:CC:00:00:02", "Büro"), "knob-2", "10.0.0.2", own));
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-bridge", "aabbcc000003", "Büro"), "b", "10.0.0.3", own));
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-s3", "aabbcc000001", "Ich"), "me", "10.0.0.1", own));
  // Not usable: no address, no or a broken MAC.
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-s3", "aabbcc000004", "X"), "x", "", own));
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-s3", "", "X"), "x", "10.0.0.4", own));
  CHECK(!add_peer(&peers, txt("passion-wave.rotaryknob-s3", "../../api/pin", "X"), "x", "10.0.0.4", own));
  CHECK(!add_peer(&peers, {}, "x", "10.0.0.4", own));
  // A knob without a name is listed by its host name.
  CHECK(add_peer(&peers, txt("passion-wave.rotaryknob-s3", "aabbcc000005", ""), "knob-5", "10.0.0.5", own));
  CHECK(peers.back().name == "knob-5");
  CHECK(add_peer(&peers, txt("passion-wave.rotaryknob-s3", "aabbcc000006", "Anna"), "knob-6", "10.0.0.6", own));
  pw_peers::sort_peers(&peers);
  CHECK(peers[0].name == "Anna" && peers.size() == 3);
  for (int i = 16; i < 64; i++) {
    char mac[13];
    std::snprintf(mac, sizeof(mac), "aabbcc0001%02x", i);
    add_peer(&peers, txt("passion-wave.rotaryknob-s3", mac, "Viele"), "h", "10.0.1.1", own);
  }
  CHECK(peers.size() == pw_peers::MAX_PEERS);

  CHECK(std::string(pw_peers::error_for(200)).empty());
  CHECK(std::string(pw_peers::error_for(401)) == "peer_pin");
  CHECK(std::string(pw_peers::error_for(409)) == "peer_wait");  // 429 on the wire
  CHECK(std::string(pw_peers::error_for(429)) == "peer_wait");
  CHECK(std::string(pw_peers::error_for(404)) == "peer_old");
  CHECK(std::string(pw_peers::error_for(0)) == "peer_offline");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
