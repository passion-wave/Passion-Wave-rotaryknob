// Host test for esphome/pw_wifi_core.h (4.1 beta.9): the Wi-Fi book both
// chips share, its UART frames, the join QR code and the display prompt.
#include <cstdio>
#include <string>
#include "../esphome/pw_wifi_core.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

using pw_wifi::Book;
using pw_wifi::Network;

// Sends every entry of `from` to `to`, as the UART push does.
static void push(const Book &from, Book &to) {
  for (const auto &n : from.entries()) {
    uint8_t frame[pw_wifi::MAX_NETWORK_FRAME];
    const size_t size = pw_wifi::encode_network(n, frame);
    Network decoded;
    if (size > 0 && pw_wifi::decode_network(frame, size, &decoded)) to.merge(decoded);
  }
}

int main() {
  {  // remembering: validation, no change for the same password, newest first
    Book b;
    CHECK(b.remember("Home", "password1"));
    CHECK(!b.remember("Home", "password1"));
    CHECK(!b.remember("", "password1"));
    CHECK(!b.remember("Home", "short"));
    CHECK(!b.remember(std::string(33, 'x'), "password1"));
    CHECK(!b.remember("Bad\nSSID", "password1"));
    CHECK(b.remember("Cafe", ""));  // open network
    CHECK(b.remember("Holiday", "holiday-pass"));
    const auto live = b.live();
    CHECK(live.size() == 3 && live[0].ssid == "Holiday" && live[2].ssid == "Home");
    CHECK(b.remember("Home", "password2"));  // new password: newest again
    CHECK(b.live()[0].ssid == "Home" && b.live()[0].password == "password2");
    CHECK(b.knows("Home", "password2") && !b.knows("Home", "password1"));
  }
  {  // 64 characters only as hex (the raw PSK)
    Book b;
    CHECK(b.remember("Hex", std::string(64, 'a')));
    CHECK(!b.remember("NotHex", std::string(64, 'z')));
  }
  {  // the holiday case: the home network stays when a new one is added
    Book b;
    b.remember("Home", "password1");
    b.remember("Holiday", "holiday-pass");
    CHECK(b.has("Home") && b.has("Holiday") && b.live_count() == 2);
  }
  {  // limit: the oldest live network goes, tombstones are bounded too
    Book b;
    for (int i = 0; i < 10; i++) b.remember("Net" + std::to_string(i), "password" + std::to_string(i));
    CHECK(b.live_count() == pw_wifi::MAX_LIVE);
    CHECK(!b.has("Net0") && !b.has("Net1") && b.has("Net9"));
    for (int i = 2; i < 9; i++) b.forget("Net" + std::to_string(i));
    CHECK(b.live_count() == 1 && b.entries().size() <= pw_wifi::MAX_ENTRIES);
  }
  {  // two chips converge: each learns a network, both end with both
    Book s3, bridge;
    s3.remember("Home", "password1");
    bridge.remember("Office", "password2");
    push(s3, bridge);
    push(bridge, s3);
    CHECK(s3.digest() == bridge.digest());
    CHECK(s3.has("Office") && bridge.has("Home"));
    // pushing again changes nothing (idempotent)
    const uint32_t before = s3.digest();
    push(bridge, s3);
    CHECK(s3.digest() == before);
  }
  {  // a newer password wins on both chips, whichever side pushes first
    Book s3, bridge;
    s3.remember("Home", "password1");
    push(s3, bridge);
    bridge.remember("Home", "password2");
    push(s3, bridge);  // the older S3 entry must not overwrite
    CHECK(bridge.knows("Home", "password2"));
    push(bridge, s3);
    CHECK(s3.knows("Home", "password2") && s3.digest() == bridge.digest());
  }
  {  // forgetting reaches the peer and is not undone by an old push
    Book s3, bridge;
    s3.remember("Home", "password1");
    s3.remember("Old", "password0");
    push(s3, bridge);
    Book stale = bridge;  // what the Bridge held before
    s3.forget("Old");
    push(s3, bridge);
    CHECK(!bridge.has("Old"));
    push(stale, s3);
    CHECK(!s3.has("Old"));
    // remembering it again later brings it back everywhere
    s3.remember("Old", "password0");
    push(s3, bridge);
    CHECK(bridge.has("Old") && bridge.digest() == s3.digest());
  }
  {  // equal stamps from both sides still converge deterministically
    Book a, b;
    a.remember("Home", "password1");
    b.remember("Home", "password9");
    push(a, b);
    push(b, a);
    CHECK(a.digest() == b.digest());
  }
  {  // limit with merges: both chips drop the same entries
    Book a, b;
    for (int i = 0; i < 6; i++) a.remember("A" + std::to_string(i), "password-a" + std::to_string(i));
    for (int i = 0; i < 6; i++) b.remember("B" + std::to_string(i), "password-b" + std::to_string(i));
    push(a, b);
    push(b, a);
    push(a, b);
    CHECK(a.digest() == b.digest() && a.live_count() == pw_wifi::MAX_LIVE);
  }
  {  // live digest: only what ESPHome should try
    Book a, b;
    a.remember("Home", "password1");
    a.remember("Gone", "password2");
    a.forget("Gone");
    b.remember("Home", "password1");
    CHECK(a.live_digest() == b.live_digest());
    CHECK(a.digest() != b.digest());
  }
  {  // persistence round trip, corrupt blobs are refused
    Book a;
    a.remember("Home", "password1");
    a.remember("Holiday", "holiday-pass");
    a.forget("Holiday");
    Book::Blob blob;
    a.to_blob(&blob);
    Book b;
    CHECK(b.from_blob(blob) && b.digest() == a.digest());
    blob.version = 7;
    CHECK(!b.from_blob(blob));
  }
  {  // frames: round trip, malformed input refused
    Network n{"Home", "password1", 42, false};
    uint8_t frame[pw_wifi::MAX_NETWORK_FRAME];
    const size_t size = pw_wifi::encode_network(n, frame);
    CHECK(size == 1 + 4 + 1 + 4 + 1 + 9);
    Network d;
    CHECK(pw_wifi::decode_network(frame, size, &d) && d.ssid == "Home" && d.password == "password1" && d.stamp == 42);
    CHECK(!pw_wifi::decode_network(frame, size - 1, &d));
    frame[0] = 'X';
    CHECK(!pw_wifi::decode_network(frame, size, &d));
    Network gone{"Home", "secret-is-dropped", 43, true};
    const size_t gsize = pw_wifi::encode_network(gone, frame);
    CHECK(pw_wifi::decode_network(frame, gsize, &d) && d.deleted && d.password.empty());
    Network longest{std::string(32, 's'), std::string(64, 'f'), 1, false};
    CHECK(pw_wifi::encode_network(longest, frame) == pw_wifi::MAX_NETWORK_FRAME);
    CHECK(pw_wifi::MAX_NETWORK_FRAME <= 192);  // dual_mcu::MAX_PAYLOAD
    pw_wifi::Sync s{0xA1B2C3D4u, 3, pw_wifi::SYNC_CONNECTED};
    uint8_t sync[pw_wifi::SYNC_SIZE];
    pw_wifi::Sync r;
    CHECK(pw_wifi::decode_sync(sync, pw_wifi::encode_sync(s, sync), &r) && r.digest == s.digest && r.live == 3 &&
          r.flags == pw_wifi::SYNC_CONNECTED);
  }
  {  // join QR code for the setup access point
    CHECK(pw_wifi::join_qr("Passion Wave Setup S3", "passion-wave") ==
          "WIFI:T:WPA;S:Passion Wave Setup S3;P:passion-wave;;");
    CHECK(pw_wifi::join_qr("a;b", "") == "WIFI:T:nopass;S:a\\;b;;");
    CHECK(pw_wifi::join_qr("x", "p:w\"d,\\1") == "WIFI:T:WPA;S:x;P:p\\:w\\\"d\\,\\\\1;;");
  }
  {  // display prompt
    using pw_wifi::Prompt;
    pw_wifi::PromptInput in;
    in.ap_active = true;
    CHECK(pw_wifi::prompt_for(in) == Prompt::SETUP);  // flashed without Wi-Fi
    in.configured = true;
    in.offline_ms = 10000;
    CHECK(pw_wifi::prompt_for(in) == Prompt::NONE);   // still searching
    in.offline_ms = pw_wifi::LOST_AFTER_MS;
    CHECK(pw_wifi::prompt_for(in) == Prompt::LOST);   // Wi-Fi lost
    in.ap_active = false;
    CHECK(pw_wifi::prompt_for(in) == Prompt::NONE);   // no access point: no QR
    in.connected = true;
    in.joined_ago_ms = 1000;
    CHECK(pw_wifi::prompt_for(in) == Prompt::JOINED);
    in.joined_ago_ms = pw_wifi::JOINED_SHOW_MS;
    CHECK(pw_wifi::prompt_for(in) == Prompt::NONE);
    in.holding_ap = true;  // beta.14: the result stays as long as the access point
    CHECK(pw_wifi::prompt_for(in) == Prompt::JOINED);
  }
  {  // beta.14 (PW-WEB-003): result of one connection attempt
    using pw_wifi::AttemptWatch;
    using pw_wifi::Failure;
    AttemptWatch w;
    CHECK(w.poll(1000) == Failure::NONE);  // no attempt
    w.begin(1000);
    w.on_disconnect(8);  // left the old network: no verdict
    w.on_disconnect(8);
    CHECK(w.poll(2000) == Failure::NONE);
    w.on_disconnect(15);
    CHECK(w.poll(5000) == Failure::NONE);  // once also happens with a weak signal
    w.on_disconnect(15);
    CHECK(w.poll(8000) == Failure::PASSWORD);
    CHECK(!w.active() && w.poll(9000) == Failure::NONE);  // reported once
    w.begin(0);
    w.on_disconnect(201);  // ESPHome scans afterwards, no second refusal comes
    CHECK(w.poll(15000) == Failure::NONE);
    CHECK(w.poll(pw_wifi::ATTEMPT_SINGLE_MS + 1) == Failure::NOT_FOUND);
    w.begin(0);
    w.on_associated();  // joined, but the router gives no address
    CHECK(w.poll(pw_wifi::ATTEMPT_MS) == Failure::NONE);
    CHECK(w.poll(pw_wifi::ATTEMPT_MS + 1) == Failure::NO_ADDRESS);
    w.begin(0);
    w.on_disconnect(202);
    w.on_associated();  // the second try works: no early verdict
    CHECK(w.poll(pw_wifi::ATTEMPT_SINGLE_MS + 1) == Failure::NONE);
    w.succeed();
    CHECK(w.poll(pw_wifi::ATTEMPT_MS * 2) == Failure::NONE);
    w.begin(0);
    CHECK(w.poll(pw_wifi::ATTEMPT_MS + 1) == Failure::OTHER);  // silence
    w.begin(0xFFFFF000u);  // the clock wraps during the attempt
    CHECK(w.poll(100) == Failure::NONE);
    CHECK(std::string(pw_wifi::failure_name(Failure::PASSWORD)) == "password");
  }
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
