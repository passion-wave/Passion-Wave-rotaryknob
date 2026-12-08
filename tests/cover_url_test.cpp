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
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
