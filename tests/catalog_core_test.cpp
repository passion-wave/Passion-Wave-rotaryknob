// Host test for esphome/pw_catalog_core.h against tests/fixtures/catalog/.
// The Python reference (custom_components/passion_wave/catalog.py) reads the
// same files in tests/test_passion_wave_catalog.py.
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "../esphome/pw_catalog_core.h"

using namespace pw_catalog;

static int failures = 0;

static std::vector<std::vector<std::string>> read_tsv(const std::string &path) {
  std::vector<std::vector<std::string>> rows;
  std::ifstream in(path);
  std::string line;
  while (std::getline(in, line)) {
    if (line.empty() || line[0] == '#') continue;
    std::vector<std::string> cols;
    std::string col;
    std::stringstream ss(line);
    while (std::getline(ss, col, '\t')) cols.push_back(col);
    if (!line.empty() && line.back() == '\t') cols.push_back("");
    rows.push_back(cols);
  }
  return rows;
}

static std::string expand(const std::string &v) {
  if (v.rfind("radio:url:@", 0) == 0) return radio_url_id(v.substr(11));
  if (v.rfind("@", 0) == 0) return radio_url_id(v.substr(1));
  return v;
}

static void fail(const std::string &what, const std::string &got, const std::string &want) {
  std::printf("FAIL %s: got '%s' want '%s'\n", what.c_str(), got.c_str(), want.c_str());
  failures++;
}

int main(int argc, char **argv) {
  const std::string dir = argc > 1 ? argv[1] : "tests/fixtures/catalog";
  int count = 0;
  for (auto &r : read_tsv(dir + "/ids.tsv")) {
    r.resize(4);
    const std::string id = normalize_id(r[0]);
    const std::string want = expand(r[1]);
    if (id != want) fail("normalize " + r[0], id, want);
    if (kind_for(id, "") != r[2]) fail("kind " + r[0], kind_for(id, ""), r[2]);
    const std::string routes = id.empty() ? "0" : std::to_string(default_routes(id));
    if (routes != r[3]) fail("routes " + r[0], routes, r[3]);
    count++;
  }
  std::vector<Item> valid;
  for (auto &r : read_tsv(dir + "/items.tsv")) {
    r.resize(7);
    Item item{expand(r[0]), r[1], r[2], r[3], r[4], static_cast<uint8_t>(std::stoi(r[5]))};
    const std::string err = validate(item);
    if (err != r[6]) fail("validate " + r[0] + " " + r[2], err, r[6]);
    if (err.empty()) valid.push_back(item);
    count++;
  }
  // Same JSON as catalog.dumps() in Python (valid.json is written by it).
  std::ifstream json_file(dir + "/valid.json");
  std::string want_json;
  std::getline(json_file, want_json);
  if (to_json(valid) != want_json) fail("to_json", to_json(valid), want_json);
  // play_uri per route.
  Item radio{radio_url_id("http://a.example/s.mp3"), "", "R", "", "http://a.example/s.mp3", 0};
  validate(radio);
  if (play_uri(radio, ROUTE_SONOS) != "http://a.example/s.mp3") fail("play radio", play_uri(radio, ROUTE_SONOS), "url");
  Item local{"ma:library://playlist/7", "playlist", "L", "", "", 0};
  validate(local);
  if (!play_uri(local, ROUTE_SONOS).empty()) fail("ma on sonos", play_uri(local, ROUTE_SONOS), "");
  if (play_uri(local, ROUTE_MA) != "library://playlist/7") fail("ma on ma", play_uri(local, ROUTE_MA), "library://playlist/7");
  // Sonos favorites -> catalog entries.
  Item fav = item_from_favorite("spotify", "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M", "Hits", "https://i.scdn.co/a");
  if (!validate(fav).empty() || fav.kind != "playlist" || fav.cover != "https://i.scdn.co/a") fail("fav spotify", fav.id, "ok");
  Item fav_radio = item_from_favorite("radio", "http://st01.example/dlf.mp3", "DLF", "");
  if (!validate(fav_radio).empty() || play_uri(fav_radio, ROUTE_SONOS) != "http://st01.example/dlf.mp3")
    fail("fav radio", fav_radio.id, "ok");
  Item fav_none = item_from_favorite("", "x-sonosapi-stream:s1", "TuneIn", "");
  if (validate(fav_none).empty()) fail("fav tunein", fav_none.id, "rejected");
  std::string long_title(MAX_TITLE - 1, 'a');
  long_title += "\xc3\xa4\xc3\xa4";  // umlauts across the limit
  Item fav_long = item_from_favorite("radio", "http://a.example/x", long_title, "ftp://x");
  if (fav_long.title.size() != MAX_TITLE - 1 || !fav_long.cover.empty() || !validate(fav_long).empty())
    fail("fav long title", std::to_string(fav_long.title.size()), std::to_string(MAX_TITLE - 1));
  if (count < 30) fail("fixture rows", std::to_string(count), ">=30");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
