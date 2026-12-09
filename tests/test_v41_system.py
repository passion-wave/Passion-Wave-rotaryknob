"""4.1 beta.5 regressions: System page, HA-only pages, battery, web settings."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1]
ORBIT = (ROOT / "esphome" / "orbit_ui.h").read_text()
CONTROLS = (ROOT / "esphome" / "orbit" / "controls.yaml").read_text()
APP = (ROOT / "esphome" / "v41-app.yaml").read_text()
WEB = (ROOT / "esphome" / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()


class SystemPageTest(unittest.TestCase):
    def test_settings_open_the_reduced_system_page(self) -> None:
        # Owner decision 2A: the knob keeps Wi-Fi/IP, HA, version, vibration.
        block = CONTROLS[CONTROLS.index("case Input::Settings:"):]
        block = block[: block.index("break;")]
        self.assertIn("show(Page::System);", block)
        self.assertNotIn("show_settings_page", block)

    def test_ip_is_centred_on_its_own_row(self) -> None:
        # beta.4: "IP 192.168.x.y" was left-aligned and cut off at the edge.
        self.assertIn('info.ip.c_str() : "nicht verbunden", center, y + 24', ORBIT)

    def test_battery_caption_only_without_charger(self) -> None:
        self.assertIn("if (info.battery < 0 || info.charging) return;", ORBIT)
        # beta.5 alpha: y=342 lay outside text_radius (172) and Orbit
        # skipped the caption: never visible. Keep it inside the circle.
        y = int(re.search(r"this->text\(draw, value, center, (\d+), this->type\(\)\.caption, info\.battery", ORBIT).group(1))
        self.assertLess(y + 12 - 180, 172)
        self.assertGreater(y, 325)  # below the Zurück plate (283-325)


class HomeAssistantOnlyTest(unittest.TestCase):
    def test_sonos_hides_radar_house_photos(self) -> None:
        self.assertIn("orbit::display.ha_available(!sonos);", APP)
        # beta.6: the radar stays when Sonos Direkt has a weather place (DWD).
        self.assertIn("return page == Page::Radar && !this->radar_shown();", ORBIT)
        self.assertIn("bool radar_shown() const { return this->ha_ || this->radar_direct_; }", ORBIT)
        self.assertIn("if (!this->ha_) break;", ORBIT)

    def test_web_greys_them_out_with_a_reason(self) -> None:
        self.assertIn("$$('#haList li').forEach(li=>li.style.opacity=sonos?.45:1);", PAGE)
        # beta.6: the radar row is active in Sonos Direkt once a place is set.
        self.assertIn("$('#haRadar').style.opacity=sonos&&!S.weather_place?.45:1;", PAGE)
        self.assertIn("Nur mit Home Assistant", PAGE)


class WebDeviceSettingsTest(unittest.TestCase):
    def test_moved_settings_reach_the_firmware(self) -> None:
        for key in ("haptic", "rotary_effect", "timer_effect", "screensaver", "keep_awake"):
            self.assertIn(f'"{key}"', WEB)
        for target in ("haptic_enabled_switch", "haptic_effect_number", "timer_done_haptic_effect_number",
                       "screensaver_timeout_number", "display_keep_awake_switch"):
            self.assertIn(target, APP)



class BridgeFirstUpdateTest(unittest.TestCase):
    def test_web_update_starts_with_the_bridge(self) -> None:
        # beta.4: the page updated only the S3 (Sonos Direkt), leaving the
        # Bridge on the old version.
        block = APP[APP.index("case pw_web::Pending::UPDATE_INSTALL: {"):]
        block = block[: block.index("break;")]
        self.assertIn("MessageType::BRIDGE_UPDATE", block)
        self.assertIn("id(dual_mcu_bridge_version) == id(pw_update_bridge_target)", APP)
        bridge = (ROOT / "esphome" / "dual-mcu-esp32-core.yaml").read_text()
        self.assertIn("case dual_mcu::MessageType::BRIDGE_UPDATE:", bridge)
        self.assertIn("id(bridge_install_firmware).execute(target);", bridge)

    def test_integration_runs_the_device_update(self) -> None:
        broker = (ROOT / "custom_components" / "passion_wave" / "broker.py").read_text()
        self.assertIn('elif command_type == "device_update":', broker)



class RadarDecodeHeapTest(unittest.TestCase):
    def test_decoder_needs_psram_not_a_large_internal_block(self) -> None:
        # beta.4: "Radar nicht verfügbar" (code 13) although the buffers are in
        # PSRAM; the check wanted ~25 KB of contiguous internal RAM.
        s3 = (ROOT / "esphome" / "dual-mcu-s3-core.yaml").read_text()
        check = s3[s3.index("constexpr size_t jpeg_minimum_heap"):]
        check = check[: check.index("JPEG deferred")]
        self.assertIn("MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) < jpeg_minimum_heap", check)
        self.assertNotIn("MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) <\n                    jpeg_minimum_heap", check)



class StartLogoTest(unittest.TestCase):
    def test_logo_stays_three_seconds(self) -> None:
        # Owner test 2 (B5): no logo at start; wanted: 3 s.
        self.assertIn("file: ../assets/boot/boot-logo.png", APP)
        self.assertIn("if (millis() - shown_at < 3000) {", APP)
        self.assertTrue((ROOT / "assets" / "boot" / "boot-logo.png").is_file())

    def test_logo_waits_for_lvgl(self) -> None:
        # dev7 crashed at boot: the 100 ms interval fired before lv_init.
        guard = APP.index("if (!lv_is_initialized() || lv_display_get_default() == nullptr) return;")
        self.assertLess(guard, APP.index("logo = lv_obj_create(lv_layer_top());"))


if __name__ == "__main__":
    unittest.main()
