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


if __name__ == "__main__":
    unittest.main()
