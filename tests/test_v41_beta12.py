"""4.1 beta.12: factory reset on the knob for a forgotten PIN (PW-UI-011).

Text checks on the firmware sources, as the other test_v41_* rule tests. The
dialog rules (five taps, code dial, confirm only at the code) are host tested
in tests/orbit_model_test.cpp, the link frames in tests/reset_core_test.cpp.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
ORBIT = (ESPHOME / "orbit_ui.h").read_text()
MODEL = (ESPHOME / "orbit_model.h").read_text()
CONTROLS = (ESPHOME / "orbit" / "controls.yaml").read_text()
LINK = (ESPHOME / "dual_mcu_link.h").read_text()
S3 = (ESPHOME / "dual-mcu-s3-core.yaml").read_text()
BRIDGE = (ESPHOME / "dual-mcu-esp32-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
RESET = (ESPHOME / "pw_reset.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()


def block(text, start, end):
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


class EverythingIsErased(unittest.TestCase):
    """All settings of both chips live in NVS; the reset erases it whole."""

    def test_reset_erases_the_whole_nvs_partition(self):
        self.assertIn("esphome::global_preferences->reset();", RESET)
        self.assertIn("esphome::App.safe_reboot();", RESET)

    def test_no_settings_outside_nvs(self):
        # The only data partitions besides OTA and PHY: NVS (erased) and the
        # installer identity pw_setup (kept, it is written by the installer).
        for name in ("factory-s3-partitions.csv", "factory-esp32-partitions.csv"):
            rows = [line.split(",")[0].strip() for line in (ESPHOME / name).read_text().splitlines()
                    if line.strip() and not line.startswith("#")]
            self.assertEqual(sorted(rows), sorted(["otadata", "phy_init", "app0", "app1", "nvs", "pw_setup"]), name)
        sources = "".join(p.read_text() for p in ESPHOME.glob("*.h")) + "".join(
            p.read_text() for p in ESPHOME.glob("*.yaml") if p.name != "secrets.yaml")
        for storage in ("littlefs", "LittleFS", "spiffs", "esp_vfs_fat", "fopen("):
            self.assertNotIn(storage, sources, storage)
        self.assertNotIn("esp_partition_write", sources)

    def test_both_chips_include_the_reset(self):
        for config in (APP, BRIDGE):
            includes = config[config.index("includes:"):]
            self.assertIn("- pw_reset_core.h", includes[:800])
            self.assertIn("- pw_reset.h", includes[:800])


class BridgeFirst(unittest.TestCase):
    """The S3 erases only after the Bridge confirmed: otherwise the Bridge
    would hand its remembered networks back over the Wi-Fi sync."""

    def test_link_message_types(self):
        self.assertIn("FACTORY_RESET = 66,", LINK)
        self.assertIn("FACTORY_RESET_ACK = 67,", LINK)

    def test_bridge_answers_then_erases(self):
        case = block(BRIDGE, "case dual_mcu::MessageType::FACTORY_RESET: {", "break;\n              }")
        self.assertIn("pw_reset::decode(frame.payload.data(), frame.length, &token)", case)
        self.assertLess(case.index("MessageType::FACTORY_RESET_ACK"), case.index("id(bridge_factory_reset).execute()"))
        script = block(BRIDGE, "- id: bridge_factory_reset", "- id: bridge_install_firmware")
        self.assertIn("delay: 300ms", script)
        self.assertIn('pw_reset::erase_and_reboot("bridge");', script)

    def test_s3_takes_only_its_own_answer(self):
        case = block(S3, "case dual_mcu::MessageType::FACTORY_RESET_ACK: {", "break;\n              }")
        self.assertIn("token == id(orbit_reset_token)", case)
        self.assertIn("id(orbit_reset_acked) = true;", case)

    def test_s3_erases_only_after_the_answer(self):
        script = block(CONTROLS, "- id: orbit_factory_reset", "\nglobals:")
        self.assertIn("mode: single", script)
        self.assertIn("MessageType::FACTORY_RESET,", script)
        self.assertIn("count: 3", script)
        final = script[script.rindex("- lambda: |-"):]
        self.assertLess(final.index("if (!id(orbit_reset_acked))"), final.index('pw_reset::erase_and_reboot("s3");'))
        self.assertIn("orbit::display.reset_failed();", final)
        self.assertEqual(CONTROLS.count("erase_and_reboot"), 1)

    def test_token_is_random_and_never_zero(self):
        self.assertIn("id(orbit_reset_token) = esp_random() | 1u;", CONTROLS)
        globals_ = CONTROLS[CONTROLS.index("\nglobals:"):]
        for name in ("orbit_reset_token", "orbit_reset_acked"):
            entry = globals_[globals_.index(f"- id: {name}"):][:120]
            self.assertNotIn("restore_value: yes", entry)


class OnlyOnTheKnob(unittest.TestCase):
    """Physical access and a deliberate gesture; no path without the PIN."""

    def test_dialog_rules_live_in_the_tested_model(self):
        self.assertIn("struct FactoryReset {", MODEL)
        self.assertIn("static constexpr int unlock_taps = 5;", MODEL)
        self.assertIn("FactoryReset reset_{};", ORBIT)

    def test_title_taps_open_and_confirm_needs_the_code(self):
        system = block(ORBIT, "case Page::System:\n        // beta.12", "case Page::Avatars:")
        self.assertIn("if (this->reset_.open()) {", system)
        self.assertIn("if (this->reset_.armed() &&", system)
        self.assertIn("return Input::ResetTitle;", system)
        self.assertLess(system.index("if (this->reset_.open()) {"), system.index("return Input::Toggle;"))
        touch = block(CONTROLS, "case Input::ResetTitle:", "case Input::ResetCancel:")
        self.assertIn("orbit::display.reset_title_tap(millis()", touch)
        self.assertIn("esp_random()", touch)
        self.assertIn("orbit::display.reset_confirm())", touch)
        self.assertIn("id(orbit_factory_reset).execute();", touch)

    def test_turn_is_the_code_dial_while_open(self):
        rotate = block(CONTROLS, "- id: orbit_rotate", "const int scaled =")
        system = rotate[rotate.index("if (current == Page::System) {"):]
        self.assertLess(system.index("orbit::display.reset_open()"), system.index("night_active()"))
        self.assertIn("orbit::display.reset_turn(steps);", system)

    def test_dialog_closes_when_the_page_is_left(self):
        self.assertIn("this->reset_.cancel();  // beta.12", ORBIT)

    def test_dialog_texts(self):
        screen = block(ORBIT, "void reset_screen(Draw draw) const {", "// One line of text that scrolls")
        for text in ('"Werksreset"', '"Löscht PIN, WLAN und"', '"Drehe auf %d"', '"Zurücksetzen"',
                     '"Bridge antwortet nicht"', '"Nichts wurde gelöscht."'):
            self.assertIn(text, screen)
        glyphs = re.search(r'id: orbit_glass_label\n(?:.*\n){2}\s+glyphs: "(.*)"',
                           (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()).group(1)
        for char in "üöß…":
            self.assertIn(char, glyphs)

    def test_web_interface_has_no_reset(self):
        web = (ESPHOME / "pw_web.h").read_text()
        self.assertNotIn("FACTORY_RESET", web)
        self.assertNotIn("erase_and_reboot", web)
        self.assertNotIn("erase_and_reboot", APP)

    def test_forgotten_pin_text_names_the_knob_reset(self):
        forgot = block(PAGE, '<details id="forgot"', "</details>")
        self.assertIn("ohne Neuinstallation", forgot)
        self.assertIn("fünfmal schnell auf „System“ tippen", forgot)
        self.assertNotIn("neu installieren", forgot)


if __name__ == "__main__":
    unittest.main()
