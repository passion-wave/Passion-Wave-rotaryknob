"""4.1 beta.11: owner findings of 2026-12-15 (PW-UI-009, PW-UI-010).

Text checks on the firmware sources, as the other test_v41_* rule tests. The
page orders, the night window and the backlight math are host tested in
tests/orbit_model_test.cpp.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORBIT = (ROOT / "esphome" / "orbit_ui.h").read_text()
MODEL = (ROOT / "esphome" / "orbit_model.h").read_text()
CONTROLS = (ROOT / "esphome" / "orbit" / "controls.yaml").read_text()
CORE = (ROOT / "esphome" / "rotaryknob-s3-ui-core.yaml").read_text()
APP = (ROOT / "esphome" / "v41-app.yaml").read_text()
WEB = (ROOT / "esphome" / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()


class BuddyTimePage(unittest.TestCase):
    """PW-UI-009: in Buddy there was no way out of Timer/Wecker."""

    def test_orders_live_in_the_tested_model(self):
        self.assertIn("enum class Page {", MODEL)
        self.assertNotIn("enum class Page {", ORBIT)
        self.assertIn("adjacent_page(buddy_swipe, this->page_, direction)", ORBIT)

    def test_more_page_has_no_time_button_in_buddy(self):
        more = ORBIT[ORBIT.index("case Page::More:"):ORBIT.index("case Page::Radar: return Input::Back;")]
        self.assertNotIn("Input::Timer", more)
        drawing = ORBIT[ORBIT.index("void more(Draw draw) const {"):ORBIT.index("void system_screen(")]
        self.assertNotIn('"Zeit"', drawing)
        self.assertIn("if (this->profile_.buddy()) return;", drawing)

    def test_timer_input_only_starts_or_pauses(self):
        self.assertIn("case Input::Timer: id(timer_start_pause).execute(); break;", CONTROLS)
        self.assertNotIn("if (current == Page::More) show(Page::Time);", CONTROLS)


class Brightness(unittest.TestCase):
    """PW-UI-010: far too bright at night in a child's room."""

    def test_scale_reaches_ten_percent(self):
        self.assertIn("inline constexpr int brightness_minimum = 10;", MODEL)
        self.assertIn('{"brightness", BRIGHTNESS, 10, 100}', WEB)
        self.assertIn('id="bright" type="range" min="10"', PAGE)
        number = CORE[CORE.index('name: "Display Helligkeit"'):]
        number = number[:number.index("set_action:")]
        self.assertIn("min_value: 10", number)

    def test_knob_turn_on_system_page_sets_brightness(self):
        rotate = CONTROLS[CONTROLS.index("- id: orbit_rotate"):]
        system = rotate[rotate.index("if (current == Page::System) {"):rotate.index("const int scaled =")]
        self.assertIn("id(display_brightness_number).make_call()", system)
        self.assertIn("id(display_night_brightness)", system)
        self.assertIn("orbit::display.night_active()", system)
        self.assertIn('"Helligkeit %d %%"', ORBIT)
        self.assertIn('"Nachthelligkeit %d %%"', ORBIT)

    def test_night_mode_settings_round_trip(self):
        for key in ("night_mode", "night_start", "night_end", "night_brightness"):
            self.assertIn(f'number("{key}", this->live_.{key});', WEB)
            self.assertIn(f"live.{key} =", APP)
        for entry in ('{"night_mode", NIGHT_MODE, 0, 1}', '{"night_start", NIGHT_START, 0, 1439}',
                      '{"night_end", NIGHT_END, 0, 1439}', '{"night_brightness", NIGHT_BRIGHTNESS, 1, 100}'):
            self.assertIn(entry, WEB)
        for element in ('id="nightSeg"', 'id="nightStart"', 'id="nightEnd"', 'id="nightBright"'):
            self.assertIn(element, PAGE)
        self.assertIn("if (night_changed) id(orbit_night_check).execute();", APP)

    def test_night_settings_survive_a_restart(self):
        for name in ("display_night_enabled", "display_night_start", "display_night_end",
                     "display_night_brightness"):
            block = CONTROLS[CONTROLS.index(f"- id: {name}"):]
            self.assertIn("restore_value: yes", block[:block.index("initial_value")])

    def test_night_check_runs_on_the_clock(self):
        self.assertIn("- script.execute: orbit_night_check", CONTROLS)
        check = CONTROLS[CONTROLS.index("- id: orbit_night_check"):CONTROLS.index("globals:")]
        self.assertIn("night.active(now.hour * 60 + now.minute)", check)
        self.assertIn("now.is_valid() &&", check)
        self.assertIn("id(orbit_apply_backlight).execute(", check)


if __name__ == "__main__":
    unittest.main()
