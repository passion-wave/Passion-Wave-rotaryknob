"""4.1 beta.7: catalog playlists in Music Assistant mode, catalog backup and
bulk import, Spotify search without an own Spotify app.

Text checks on the firmware sources, as the other test_v41_* rule tests.
The integration side is in tests/test_passion_wave_carousel.py (picker
titles) and tests/test_passion_wave_search.py (search).
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
UI = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
WEB = (ESPHOME / "pw_web.h").read_text()
TITLES = (ESPHOME / "pw_queue_titles.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()


def script(source: str, name: str) -> str:
    start = source.index(f"  - id: {name}\n")
    end = source.find("\n  - id: ", start + 1)
    return source[start:end]


class CatalogPicker(unittest.TestCase):
    """2026-12-10: "Kontor Sunset Chill" played, the picker stayed open and
    the titles stayed at "Wird geladen"."""

    def test_catalog_start_waits_for_home_assistant(self) -> None:
        body = script(UI, "start_selected_media")
        branch = body[body.index('"c:" + std::to_string(seq)') - 1600:body.index('"c:" + std::to_string(seq)')]
        self.assertIn("pw_queue_titles::request_id('c', seq)", branch)
        self.assertIn("id(track_autoload_inflight) = true;", branch)
        self.assertIn("id(media_selection_request_id) = 1;", branch)  # long watchdog, not 15 s
        # beta.5/6 ended the loading state right after sending and nothing
        # closed the picker.
        after = body[body.index('"c:" + std::to_string(seq)'):]
        after = after[:after.index("} else {")]
        self.assertNotIn("media_selection_loading) = false", after)

    def test_answer_closes_the_picker_and_fills_the_titles(self) -> None:
        action = APP[APP.index("- service: pw_picker_titles"):]
        action = action[:action.index("- service: pw_test_input")]
        self.assertIn("get_noise_ctx().has_psk()) return;", action)
        self.assertIn("req != id(pending_track_request_id)) return;", action)  # stale answers
        self.assertIn("if (start) id(media_route_play_finished).execute(false);", action)
        self.assertIn("if (start) id(media_route_play_finished).execute(true);", action)
        self.assertIn("refs.emplace_back(std::string(item[\"r\"] | \"\"));", action)
        self.assertIn("if (offset <= titles.size())", action)

    def test_titles_come_from_the_queue_not_the_bridge_index(self) -> None:
        for name in ("request_selected_playlist_tracks", "request_more_playlist_tracks"):
            body = script(UI, name)
            queue = body.index("pw_queue_titles::active()")
            self.assertLess(queue, body.index("send_library_page_fetch"), name)
            self.assertIn(f"script.stop: {name}", body[queue:body.index("send_library_page_fetch")])
            self.assertIn('"W:" + std::to_string(seq)', body)
        self.assertIn("pw_queue_titles::start_pending(id(pending_track_request_id))) return;",
                      script(UI, "request_selected_playlist_tracks"))

    def test_a_title_starts_its_queue_item(self) -> None:
        body = script(UI, "start_selected_track")
        queue = body.index("pw_queue_titles::active() && !id(chosen_track_uri).empty()")
        self.assertLess(queue, body.index("send_media_library_play"))
        self.assertIn('"p:" + std::to_string(pw_queue_titles::next_seq())', body)
        self.assertIn("media_route_play_finished", body[queue:body.index("send_media_library_play")])

    def test_unanswered_title_requests_end(self) -> None:
        self.assertIn("pw_queue_titles::expired(id(pending_track_request_id), id(media_debug_track_request_ms), millis())",
                      APP)
        self.assertIn("constexpr uint32_t TIMEOUT_MS = 40000;", TITLES)  # after the 32 s start watchdog
        self.assertIn("- pw_queue_titles.h", APP)


class CatalogBackupAndBulk(unittest.TestCase):
    def test_import_writes_once_and_normalizes(self) -> None:
        route = WEB[WEB.index('if (post && path == "/api/catalog/import")'):]
        route = route[:route.index('if (post && (path == "/api/catalog/remove"')]
        self.assertIn("store.add_all(items, &added, &skipped)", route)
        self.assertIn("items.push_back(item_from_request_(entry));", route)
        self.assertIn("items.size() >= pw_catalog::MAX_ITEMS", route)
        self.assertIn("item.id = pw_catalog::normalize_id(o[\"id\"] | \"\");", WEB)

    def test_page_backs_up_loads_and_adds_many(self) -> None:
        self.assertIn('id="backupBtn"', PAGE)
        self.assertIn("api('catalog/import',{items})", PAGE)
        self.assertIn("api('catalog',{v:1,items:items.slice(0,100)})", PAGE)  # replace
        self.assertIn("api('catalog/import',{items:items.slice(0,100)})", PAGE)  # add

    def test_titles_are_cut_to_80_bytes(self) -> None:
        self.assertIn("enc.encode(t).length>80", PAGE)
        self.assertIn("title:cut80(r.title)", PAGE)
        self.assertNotIn("r.title.slice(0,80)", PAGE)


class SpotifySearchWithoutApp(unittest.TestCase):
    def test_route_only_with_home_assistant_and_bounded(self) -> None:
        route = WEB[WEB.index('if (path == "/api/search")'):]
        route = route[:route.index('if (post && path == "/api/update/check")')]
        self.assertIn("settings.mode == pw_catalog::Mode::SONOS) return this->send_(req, 409", route)
        self.assertIn("if (!valid_search_query(query))", route)
        self.assertIn("this->request_(Pending::SEARCH);", route)
        self.assertIn("constexpr size_t MAX_SEARCH_QUERY = 64;", WEB)
        self.assertIn("if (c < 0x20 || c == 0x7f) return false;", WEB)  # one line on the text sensor

    def test_loop_and_answer(self) -> None:
        self.assertIn('"s:" + std::to_string(++seq) + ":"', APP)
        action = APP[APP.index("- service: pw_search_results"):]
        action = action[:action.index("- service: pw_catalog_export")]
        self.assertIn("get_noise_ctx().has_psk()) return;", action)
        self.assertIn("payload.size() < pw_web::MAX_SEARCH_RESULTS", action)

    def test_page_uses_music_assistant_unless_sonos(self) -> None:
        self.assertIn("const viaMA=()=>S.mode!=='sonos';", PAGE)
        self.assertIn("if(viaMA())return maSearch(q.slice(0,64));", PAGE)
        self.assertIn('id="myLists"', PAGE)


if __name__ == "__main__":
    unittest.main()


class SearchFilterAndBrand(unittest.TestCase):
    """2026-12-10 evening: podcasts ("Handelsblatt Morning Briefing") were not
    found; the device should read "Orbit" with a small "by Passion Wave"."""

    def test_knob_forwards_a_checked_type_filter(self) -> None:
        self.assertIn("inline bool valid_search_types(const std::string &t)", WEB)
        self.assertIn("t[i] != 'p' && t[i] != 'a' && t[i] != 'c'", WEB)
        self.assertIn('types = o["t"] | "";', WEB)
        self.assertIn('this->search_query_ = types + ":" + query;', WEB)
        self.assertIn('return this->send_(req, 400, "{\\"error\\":\\"types\\"}");', WEB)

    def test_page_offers_the_filter_and_keeps_the_kind(self) -> None:
        self.assertIn('id="typeSeg"', PAGE)
        self.assertIn('<button data-t="c">Podcasts</button>', PAGE)
        self.assertIn("api('search',{q,t:searchTypes})", PAGE)
        # "ma:" entries need their kind: the knob refuses them without one.
        self.assertIn("api('catalog/add',{id:r.id,kind:r.kind||''", PAGE)

    def test_page_reads_orbit_by_passion_wave(self) -> None:
        self.assertIn("<title>Orbit · by Passion Wave</title>", PAGE)
        self.assertIn('<span id="name">Orbit</span><small>by Passion Wave</small>', PAGE)
        self.assertIn("conic-gradient(from 130deg,#0f766e,#3266d6,#cc3f83,#f2b84b,#0f766e)", PAGE)
        self.assertNotIn("'Passion Wave';$('#fw')", PAGE)
        built = (ESPHOME / "pw_web_ui.h").read_text()
        self.assertIn("gzip", built)

    def test_integration_is_named_orbit(self) -> None:
        import json
        manifest = json.loads((ROOT / "custom_components/passion_wave/manifest.json").read_text())
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(manifest["name"], "Orbit by Passion Wave")
        self.assertEqual(hacs["name"], "Orbit by Passion Wave")
        self.assertTrue((ROOT / "custom_components/passion_wave/brand/icon.png").exists())
