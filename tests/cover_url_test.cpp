// Host test for esphome/pw_cover_url.h (beta.4: internet covers via weserv).
#include <cstdio>
#include <string>
#include "../esphome/pw_cover_url.h"

int main() {
  int failures = 0;
  auto expect = [&](const std::string &got, const std::string &want, const char *what) {
    if (got != want) { std::printf("FAIL %s:\n  %s\n  %s\n", what, got.c_str(), want.c_str()); failures++; }
  };
  using pw_cover_url::thumbnail;
  expect(thumbnail("https://assets.fanart.tv/fanart/you-dont-know-me-530a595d569f1.jpg", 368, 512),
         "https://images.weserv.nl/?url=https%3A%2F%2Fassets.fanart.tv%2Ffanart%2Fyou-dont-know-me-530a595d569f1.jpg"
         "&w=368&h=368&fit=cover&output=jpg&q=85",
         "internet image through weserv");
  expect(thumbnail("http://cdn-profiles.tunein.com/s9212/images/logoq.png?t=1", 368, 512),
         "https://images.weserv.nl/?url=http%3A%2F%2Fcdn-profiles.tunein.com%2Fs9212%2Fimages%2Flogoq.png%3Ft%3D1"
         "&w=368&h=368&fit=cover&output=jpg&q=85",
         "PNG logo converted to JPEG");
  const char *local[] = {
    "http://192.168.2.100:8095/imageproxy/abc?size=512&fmt=jpg",
    "http://10.0.0.5/cover.jpg", "http://172.20.1.1/x.jpg", "http://127.0.0.1/",
    "http://homeassistant.local:8123/api/media_player_proxy/media_player.x?token=1",
    "http://homeassistant:8123/api/x", "http://100.101.1.2/x.jpg", "http://[fe80::1]/x.jpg",
    "https://images.weserv.nl/?url=x&w=256", "/api/media_player_proxy/x", "",
  };
  for (const char *url : local) expect(thumbnail(url, 368, 512), url, url);
  expect(thumbnail("http://172.32.1.1/x.jpg", 368, 512).rfind("https://images.weserv.nl/", 0) == 0 ? "weserv" : "plain",
         "weserv", "172.32 is public");
  const std::string long_url = "https://example.org/" + std::string(470, 'a');
  expect(thumbnail(long_url, 368, 512), long_url, "too long stays unchanged");
  expect(pw_cover_url::host_of("https://User@Example.ORG:8443/a"), "example.org", "host");
  // beta.6: rain radar in Sonos Direkt from the DWD over weserv.
  {
    double lat = 0, lon = 0;
    expect(pw_cover_url::parse_place("48.1374,11.5755", &lat, &lon) ? "ok" : "no", "ok", "place");
    for (const char *bad : {"", "0,0", "48.1", "48.1,", "x,11", "91,11", "48,200", "48.1,11.5x"})
      expect(pw_cover_url::parse_place(bad, &lat, &lon) ? "ok" : "no", "no", bad);
    const std::string url = pw_cover_url::direct_radar_url("48.1374,11.5755", 1, 42);
    expect(url.rfind("https://images.weserv.nl/?url=https%3A%2F%2Fmaps.dwd.de%2Fgeoserver%2Fdwd%2Fwms%3F", 0) == 0 ? "ok" : url,
           "ok", "radar through weserv");
    expect(url.find("Niederschlagsradar") != std::string::npos && url.find("pw%3D42") != std::string::npos &&
           url.size() < 500 && url.substr(url.size() - 16) == "&output=jpg&q=80" ? "ok" : url, "ok", "radar layers");
    // 60 km half width at 48.14 deg: 89.9 km in Web Mercator around x=1288572.
    expect(url.find("bbox%3D1198") != std::string::npos ? "ok" : url, "ok", "radar box");
    expect(pw_cover_url::direct_radar_url("nowhere", 1, 1), "", "no place, no radar");
    expect(pw_cover_url::direct_radar_url("48.1,11.5", 9, 1) == pw_cover_url::direct_radar_url("48.1,11.5", 2, 1) ? "ok" : "no",
           "ok", "zoom clamped");
  }
  // beta.6: per-knob photo folder only for a plain config entry id.
  expect(pw_photo_entry_valid("01M96H2M84SFVS3698731YXG6K") ? "ok" : "no", "ok", "ULID entry");
  expect(pw_photo_entry_valid("0123456789abcdef0123456789abcdef") ? "ok" : "no", "ok", "hex entry");
  for (const char *bad : {"", "unknown", "../../x", "01M96H2M84/../x", "a b c d e f g", "01M96H2M84SFVS369873?x=1"})
    expect(pw_photo_entry_valid(bad) ? "ok" : "no", "no", bad);
  for (const char *good : {"http://192.168.2.100:8123", "https://ha.example.org", "http://[fd00::1]:8123"})
    expect(pw_photo_base_valid(good) ? "ok" : "no", "ok", good);
  for (const char *bad : {"", "http://", "ftp://ha:8123", "http://ha:8123/", "http://ha/x", "http://ha?x=1",
                          "http://h a", "homeassistant.local:8123"})
    expect(pw_photo_base_valid(bad) ? "ok" : "no", "no", bad);
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
