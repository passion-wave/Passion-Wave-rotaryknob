"""4.1 beta.5: regressions from the owner's test 3 (2026-12-08).

Each test names the finding it guards. Text checks on the firmware sources,
as the other test_v41_* rule tests.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = (ROOT / "esphome" / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()
APP = (ROOT / "esphome" / "v41-app.yaml").read_text()
CORE = (ROOT / "esphome" / "rotaryknob-s3-ui-core.yaml").read_text()
ORBIT = (ROOT / "esphome" / "orbit_ui.h").read_text()
CONTROLS = (ROOT / "esphome" / "orbit" / "controls.yaml").read_text()
TEST_INPUT = (ROOT / "esphome" / "pw_test_input.h").read_text()

# Status lines web_server_idf knows; every other code goes out as 500.
IDF_CODES = {200, 204, 400, 401, 404, 409, 422}


class WebStatusCodes(unittest.TestCase):
    """S3: "Sonos Favoriten übernehmen" answered 202 and the page saw 500."""

    def test_send_maps_unknown_codes(self):
        self.assertIn("beginResponse(wire_code_(code)", WEB)
        mapping = WEB[WEB.index("static int wire_code_"):WEB.index("void send_(")]
        for code in IDF_CODES:
            self.assertIn(f"case {code}:", mapping)

    def test_no_raw_status_send(self):
        # N7: req->send(304) became "500" with an empty body, so the browser
        # kept the page of the previous firmware.
        self.assertNotRegex(WEB, r"req->send\(\d+\)")
        self.assertNotIn("If-None-Match", WEB)
        for code in re.findall(r"beginResponse\((\d+)", WEB):
            self.assertIn(int(code), IDF_CODES)

    def test_page_reloads_after_firmware_change(self):
        self.assertIn("S.firmware!==FW){location.reload()", PAGE)


class SonosDirect(unittest.TestCase):
    def test_radio_without_directory(self):
        # S3: radio-browser.info was down; a stream address still works.
        self.assertIn("Eigene Stream-Adresse", PAGE)
        self.assertIn("radio-browser.info) gerade gestört", PAGE)

    def test_music_assistant_entries_are_marked(self):
        # S3 "Keine Inhalte": ma: entries play only in Music Assistant mode.
        self.assertIn("it.id.startsWith('ma:')?'<span class=\"tag\">nur Music Assistant", PAGE)
        self.assertIn("Keine Playlists freigegeben", CORE)


class CoverTouch(unittest.TestCase):
    def test_cover_click_ignores_swipes(self):
        # Bug "Cover swipe landet in einem Touch" and A5: LVGL clicks after a
        # swipe and after a carousel tap left the full-screen cover.
        block = CORE[CORE.index("on_click:\n              # beta.5: LVGL reports a click"):]
        block = block[:block.index("on_long_press")]
        self.assertIn("touch_swipe_nav_suppress_until_ms", block)
        self.assertIn("!id(touch_swipe_moved)", block)
        self.assertIn("!pw_carousel::carousel.visible()", block)

    def test_moved_touch_is_no_selection(self):
        self.assertIn("if (abs_dx >= 24 || abs_dy >= 24) id(touch_swipe_moved) = true;", CORE)
        self.assertIn("if (!id(touch_swipe_moved) && abs_dx < 40 && abs_dy < 40) pw_carousel::carousel.activate();",
                      CORE)


class KnobPages(unittest.TestCase):
    def test_logo_stays_in_front(self):
        # N1: Orbit builds on the same top layer and covered the logo.
        self.assertIn("lv_obj_move_foreground(logo)", APP)

    def test_system_page_house_and_marquee(self):
        # N4: firmware name readable, back with the house.
        screen = ORBIT[ORBIT.index("void system_screen"):ORBIT.index("void battery_caption")]
        self.assertIn("this->marquee(draw, info.version.c_str()", screen)
        self.assertIn("Icon::HOME", screen)
        self.assertIn("if (near(center, system_home_y, 34)) return Input::Back;", ORBIT)
        self.assertIn("current == Page::Profiles || current == Page::System) {\n                show(Page::More);",
                      CONTROLS)

    def test_weather_arc_marks_now(self):
        # N2: where "now" is on the rain arc.
        arcs = ORBIT[ORBIT.index("void weather_arcs"):ORBIT.index("void weather_screen")]
        self.assertIn('"jetzt"', arcs)
        self.assertIn('"+3 h"', arcs)
        self.assertNotIn('"2 h"', arcs)


class TimerAndAlarm(unittest.TestCase):
    def test_tabs_and_fields(self):
        screen = ORBIT[ORBIT.index("void time_screen"):ORBIT.index("void time_badge")]
        self.assertIn('"Timer"', screen)
        self.assertIn('"Wecker"', screen)
        self.assertIn('"Antippen, dann drehen"', screen)
        # HIL dev20: the hint was cut off at 200 px; the reset needs a ring.
        self.assertIn("center, 300, type.caption, field >= 0 ? color.fg1 : color.fg3, 240);", screen)
        self.assertIn("circle(draw, time_reset_x, time_button_y, 24, transparent", screen)
        self.assertIn("return Input::TimeSelect;", ORBIT)

    def test_turn_sets_the_chosen_field(self):
        self.assertIn("if (current == Page::Time && orbit::display.time_field() >= 0) {", CONTROLS)
        self.assertIn("id(alarm_toggle).execute();", CONTROLS)

    def test_badge_on_every_page(self):
        self.assertIn("this->time_badge(draw);", ORBIT)

    def test_turn_starts_from_the_shown_time(self):
        # HIL dev20: 01:00 shown, duration 10 s -> turning showed 04:10.
        turn = CONTROLS[CONTROLS.index("orbit::display.time_field() >= 0) {"):]
        turn = turn[:turn.index("orbit::display.time_touch();")]
        self.assertIn("std::clamp(id(timer_remaining_seconds), 0, 5999);", turn)
        self.assertNotIn("id(timer_duration_seconds) / 60", turn)

    def test_time_page_turns_through_orbit(self):
        # HIL dev21: page 23 was excluded, the legacy branch changed minutes.
        self.assertNotIn("id(current_page) != 23 &&", CORE)

    def test_boot_shows_the_stored_duration(self):
        # HIL dev21: 01:00 shown after boot, stored 04:10 -> turning jumped.
        boot = CORE[CORE.index("    - priority: -100"):CORE.index("reset_reason_to_text")]
        self.assertIn("id(timer_remaining_seconds) = std::clamp(id(timer_duration_seconds), 1, 5999);", boot)

    def test_badge_clear_of_the_bezel(self):
        # HIL dev20: at y 26 / x 96 the badge sat under the bezel.
        badge = ORBIT[ORBIT.index("void time_badge"):ORBIT.index("void more(")]
        self.assertIn("const int y = cover ? 62 : 34;", badge)
        self.assertIn("const int left = cover ? 140 - width : center - width / 2;", badge)
        self.assertIn("this->dirty_strip(14, 80);", ORBIT)


class Settings(unittest.TestCase):
    def test_defaults(self):
        # B3: dimming on battery after 1 minute; off 30 s later.
        self.assertRegex(CORE, r"- id: display_dim_delay_seconds\n    type: int\n    restore_value: yes\n"
                               r"    initial_value: '60'")
        self.assertRegex(CORE, r"- id: display_sleep_no_playback_seconds\n    type: int\n    restore_value: yes\n"
                               r"    initial_value: '90'")

    def test_brightness_published_at_boot(self):
        # HIL dev20: number.*_display_helligkeit stayed "unknown" in HA.
        self.assertIn("id(display_brightness_number).publish_state(\n            id(display_brightness_percent));", CORE)

    def test_page_has_the_new_settings(self):
        # B1 (speaker volume for timer/alarm), B3, brightness feature, B4.
        for element in ('id="alarmVol"', 'id="bright"', 'id="dimBat"'):
            self.assertIn(element, PAGE)
        for key in ('{"brightness", BRIGHTNESS, 10, 100}', '{"dim_battery", DIM_BATTERY, 15, 120}',
                    '{"alarm_volume", ALARM_VOLUME, 0, 100}', 'text("boot", this->live_.boot);'):
            self.assertIn(key, WEB)
        self.assertIn("aus dem Tiefschlaf geweckt", PAGE)

    def test_device_requests_start_empty(self):
        # A slot without initializer would be 0 = "set to 0" at the first loop.
        count = WEB[WEB.index("enum Device {"):WEB.index("DEVICE_COUNT };")].count(",")
        init = re.search(r"device_request_\[DEVICE_COUNT\]\{([^}]*)\}", WEB).group(1)
        self.assertEqual(init.count("-1"), count)

    def test_brightness_scales_backlight(self):
        # beta.11: the scale is applied in orbit_model.h backlight_level().
        self.assertIn("backlight_level(palettes[this->profile_.index].backlight, this->backlight_scale_", ORBIT)
        self.assertIn("orbit::display.brightness(id(display_brightness_percent));", CORE)


class CatalogPlayback(unittest.TestCase):
    def test_music_assistant_plays_catalog_entries_by_id(self):
        # Bug 20:37: "Sunset Chill" asked, another HA library entry played.
        # beta.7: one counter for c/W/p (pw_queue_titles.h), see test_v41_beta7.
        self.assertIn('id(pw_queue_request).publish_state("c:" + std::to_string(seq) + ":" + entry);', CORE)
        self.assertIn("const uint32_t seq = pw_queue_titles::next_seq();", CORE)
        self.assertIn("return !media_route::active() && pw_catalog::store.empty() &&", CORE)


class TestInput(unittest.TestCase):
    def test_paired_only(self):
        block = APP[APP.index("- service: pw_test_input"):APP.index("- service: pw_catalog_export")]
        self.assertIn("has_psk()", block)

    def test_commands(self):
        for verb in ('"rotate"', '"tap"', '"hold"', '"swipe"'):
            self.assertIn(verb, TEST_INPUT)
        self.assertIn("#ifdef PW_TEST_INPUT", CORE)


if __name__ == "__main__":
    unittest.main()
