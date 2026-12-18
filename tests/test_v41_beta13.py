"""4.1 beta.13: night mode defaults and display off on the power supply (PW-UI-012).

Text checks on the firmware sources, as the other test_v41_* rule tests. The
night window, the 1 % steps and the backlight math are host tested in
tests/orbit_model_test.cpp.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
MODEL = (ESPHOME / "orbit_model.h").read_text()
CONTROLS = (ESPHOME / "orbit" / "controls.yaml").read_text()
CORE = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
WEB = (ESPHOME / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()
CATALOG = (ESPHOME / "pw_catalog.h").read_text()
QUIET = (ESPHOME / "pw_quiet.h").read_text()
ORBIT = (ESPHOME / "orbit_ui.h").read_text()
ASSETS = (ESPHOME / "orbit" / "orbit_assets.h").read_text()


def block(text, start, end):
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


def global_initial(text, name):
    match = re.search(r"- id: " + name + r"\b.*?initial_value: '([^']*)'", text, re.S)
    assert match, name
    return match.group(1)


class NightModeDefaults(unittest.TestCase):
    """Owner 2026-12-17: night mode on by default, 20-7 o'clock at 5 %."""

    def test_defaults_on_a_new_or_reset_knob(self):
        self.assertEqual(global_initial(CONTROLS, "display_night_enabled"), "true")
        self.assertEqual(global_initial(CONTROLS, "display_night_start"), "1200")
        self.assertEqual(global_initial(CONTROLS, "display_night_end"), "420")
        self.assertEqual(global_initial(CONTROLS, "display_night_brightness"), "5")

    def test_one_percent_steps_down_to_one_percent(self):
        self.assertIn("inline constexpr int night_brightness_minimum = 1;", MODEL)
        self.assertIn('{"night_brightness", NIGHT_BRIGHTNESS, 1, 100}', WEB)
        self.assertIn('id="nightBright" type="range" min="1" max="100" step="1"', PAGE)
        system = block(CONTROLS, "if (orbit::display.night_active()) {", "} else {")
        self.assertIn("orbit::night_brightness_step(id(display_night_brightness), steps)", system)


class DisplayOffOnPowerSupply(unittest.TestCase):
    """Owner 2026-12-17: the display can go off on the power supply too."""

    def test_setting_survives_a_restart_and_defaults_to_never(self):
        self.assertEqual(global_initial(CORE, "display_off_usb_minutes"), "0")
        setting = block(CORE, "- id: display_off_usb_minutes", "\n  - id:")
        self.assertIn("restore_value: yes", setting)

    def test_page_and_home_assistant_reach_it(self):
        self.assertIn('id="offUsb"', PAGE)
        self.assertIn("api('settings',{off_usb:", PAGE)
        self.assertIn('o["off_usb"]', WEB)
        self.assertIn("minutes >= 0 && minutes <= 240", WEB)
        self.assertIn('number("off_usb", this->live_.off_usb);', WEB)
        self.assertIn("pw_web::handler->take_off_usb()", APP)
        self.assertIn("live.off_usb = id(display_off_usb_minutes);", APP)
        self.assertIn('name: "Display aus am Netzteil"', CORE)

    def test_sleeps_on_the_power_supply_after_the_minutes(self):
        rule = block(CORE, "return id(external_power_detected) &&\n                     id(display_off_usb_minutes) > 0",
                     "- script.execute: sleep_display_below_full")
        for guard in ("!id(display_keep_awake)", "!id(timer_running)", "!id(alarm_alert_active)",
                      "id(display_off_usb_minutes)) * 60000UL"):
            self.assertIn(guard, rule)
        sleep = block(CORE, "- id: sleep_display_below_full", "- light.turn_off: display_backlight")
        self.assertIn("(id(external_power_detected) && id(display_off_usb_minutes) > 0)", sleep)

    def test_no_deep_sleep_on_the_power_supply(self):
        deep = block(CORE, "return id(display_sleeping) &&\n                     !id(external_power_detected)",
                     "deep_sleep.enter: battery_deep_sleep")
        self.assertIn("!id(external_power_detected)", deep)



class DarkClockAtNight(unittest.TestCase):
    """PW-UI-013: the bright ground of a day theme lit the room at night."""

    def test_only_the_clock_takes_the_night_colours(self):
        render = block(ORBIT, "void render_page(Draw draw) const {", "void draw_screen(")
        self.assertIn("this->night_look_ = this->night_ && draw.screen == Page::Standby;", render)
        self.assertIn("this->night_look_ = false;", render)
        self.assertIn("night_palette_index(this->profile_.index)", block(ORBIT, "const Palette &col() const", "}"))
        self.assertIn("this->walls_[this->profile_.day() && !this->night_look_]", ORBIT)

    def test_clock_redraws_when_the_window_starts_and_ends(self):
        night = block(ORBIT, "bool night(bool active, int percent)", "return true;")
        self.assertIn("this->page_ == Page::Standby) this->dirty();", night)

    def test_every_night_palette_is_light_on_dark(self):
        def luma(rgb):
            return (299 * (rgb >> 16) + 587 * (rgb >> 8 & 255) + 114 * (rgb & 255)) // 1000
        found = re.findall(r"// (\w+)/night\n(.*?)\n\s*\d+, \d+\}", ASSETS, re.S)
        self.assertEqual(len(found), 5)
        for name, body in found:
            inks = [int(value, 16) for value in re.findall(r"0x([0-9A-F]{6})", body)]
            self.assertLess(luma(inks[0]), 40, name)      # bg
            self.assertGreater(luma(inks[6]), 180, name)  # fg1, the digits


class ModeIsAnExplicitSetupStep(unittest.TestCase):
    """PW-WEB-004: after a reset the setup went straight to the speaker."""

    def test_firmware_remembers_the_choice(self):
        self.assertIn("bool mode_chosen{false};", CATALOG)
        self.assertIn('this->mode_chosen = doc["mode_chosen"] | true;', CATALOG)
        self.assertIn('field("mode_chosen", this->mode_chosen ? "true" : "false", false);', CATALOG)
        self.assertIn("if (ok) settings.mode_chosen = true;", WEB)
        self.assertIn('flag("mode_chosen", settings.mode_chosen);', WEB)

    def test_page_keeps_the_step_open_until_chosen(self):
        self.assertNotIn("$('#st-mode').classList.add('done')", PAGE)
        self.assertIn("$('#st-mode').classList.toggle('done',S.mode_chosen===true)", PAGE)
        self.assertIn("S.mode_chosen!==false&&S.configured", PAGE)
        self.assertIn("if(b.dataset.mode===S.mode){if(S.mode_chosen)return;", PAGE)


class QuietNetworkDuringTheUpdate(unittest.TestCase):
    """PW-FW-009: the S3 update broke off in Sonos Direkt."""

    def test_every_background_task_waits(self):
        for name, marker in (("pw_sonos.h", "pw_quiet::hold();"), ("pw_cover.h", "pw_quiet::hold();"),
                             ("pw_carousel.h", "pw_quiet::hold();"), ("pw_weather.h", "pw_quiet::hold();"),
                             ("dual_mcu_radar_proxy.h", "if (pw_quiet::active()) return false;")):
            text = (ESPHOME / name).read_text()
            self.assertIn('#include "pw_quiet.h"', text, name)
            self.assertIn(marker, text, name)
        sonos = (ESPHOME / "pw_sonos.h").read_text()
        self.assertEqual(sonos.count("pw_quiet::hold();"), 2, "poll task and append task")

    def test_flag_follows_the_update_state(self):
        self.assertIn("pw_quiet::updating = id(passion_wave_firmware_update)->state == "
                      "update::UPDATE_STATE_INSTALLING;", APP)
        self.assertEqual(APP.count("pw_quiet::updating = true;"), 2, "both web install paths")
        self.assertIn("pw_quiet::updating = true;", CORE.split("- update.perform: passion_wave_firmware_update")[0][-400:])
        self.assertIn("while (active()) vTaskDelay(pdMS_TO_TICKS(500));", QUIET)

    def test_header_is_copied_into_every_build(self):
        for name in ("dual-mcu-s3-core.yaml", "dual-mcu-esp32-core.yaml", "rotaryknob-s3-ui-core.yaml",
                     "v41-app.yaml"):
            self.assertIn("    - pw_quiet.h\n", (ESPHOME / name).read_text(), name)


if __name__ == "__main__":
    unittest.main()
