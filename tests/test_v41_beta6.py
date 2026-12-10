"""4.1 beta.6: photos from Home Assistant, Sonos Direkt radar, battery runtime.

Text checks on the firmware sources, as the other test_v41_* rule tests.
The integration side of the photos is in tests/test_passion_wave_photos.py,
the URL helpers in tests/cover_url_test.cpp.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
WEB = (ESPHOME / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
BRIDGE = (ESPHOME / "dual-mcu-esp32-core.yaml").read_text()
PROXY = (ESPHOME / "dual_mcu_radar_proxy.h").read_text()
ORBIT = (ESPHOME / "orbit_ui.h").read_text()
POWER = (ESPHOME / "responsive_power_policy.h").read_text()
FACTORY_BRIDGE = (ESPHOME / "factory-esp32.yaml").read_text()
UI = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()


class PhotoSources(unittest.TestCase):
    """Backlog 10: albums from Home Assistant, chosen in the web interface."""

    def test_page_asks_the_knob_only_in_music_assistant_mode(self) -> None:
        route = WEB[WEB.index('if (path == "/api/photos")'):]
        route = route[: route.index("if (post && path == \"/api/update/check\")")]
        self.assertIn('settings.mode == pw_catalog::Mode::SONOS) return this->send_(req, 409', route)
        self.assertIn("this->request_(Pending::PHOTOS);", route)
        self.assertIn("select.size() > 32", route)  # ids are 10 hex characters

    def test_loop_forwards_list_and_choice_to_home_assistant(self) -> None:
        self.assertIn('"f:" + std::to_string(++seq)', APP)
        self.assertIn('"F:" + std::to_string(++seq) + ":" + choice', APP)

    def test_answer_action_requires_pairing_and_bounds_the_payload(self) -> None:
        action = APP[APP.index("- service: pw_photo_sources"):]
        action = action[: action.index("- service: pw_catalog_export")]
        self.assertIn("has_psk()", action)
        self.assertIn("payload.size() < 8192", action)

    def test_bridge_loads_the_photos_of_its_own_entry(self) -> None:
        self.assertIn('"/local/passion-wave/photos/" + entry + "/photo-"', BRIDGE)
        self.assertIn("if (pw_photo_entry_valid(entry)) {", BRIDGE)

    def test_bridge_uses_the_address_home_assistant_sent(self) -> None:
        """homeassistant.local did not resolve on the owner's network."""
        self.assertIn("- action: pw_photo_base", BRIDGE)
        self.assertIn("url = (pw_photo_base_valid(base) ? base : std::string()) +", BRIDGE)
        self.assertIn("id: bridge_photo_base_text", BRIDGE)

    def test_a_failed_photo_is_not_shown_as_loading(self) -> None:
        self.assertIn('id(photo_slideshow_loading) ? "Lade Bild" : "Kein Foto"', UI)

    def test_page_offers_the_sources_only_with_home_assistant(self) -> None:
        self.assertIn("$('#photoBox').classList.toggle('hidden',sonos);", PAGE)
        self.assertIn("api('photos',{select:id})", PAGE)


class SonosRadar(unittest.TestCase):
    """Backlog 6: radar in Sonos Direkt from the DWD for the weather place."""

    def test_s3_sends_the_place_only_in_sonos_direkt(self) -> None:
        self.assertIn("const bool place_set = sonos && (settings.weather_lat != 0 || settings.weather_lon != 0);", APP)
        self.assertIn("dual_mcu::radar_client.set_place(place);", APP)
        self.assertIn("orbit::display.radar_direct(place_set);", APP)

    def test_place_fits_the_link_frame(self) -> None:
        link = (ESPHOME / "dual_mcu_link.h").read_text()
        payload = int(re.search(r"MAX_PAYLOAD = (\d+);", link).group(1))
        self.assertIn("place.size() < 40", PROXY)
        self.assertLessEqual(3 + 40, payload)
        self.assertIn("if (kind == AssetKind::RADAR && !this->place_.empty())", PROXY)

    def test_bridge_builds_the_dwd_url_from_the_place(self) -> None:
        self.assertIn("pw_cover_url::direct_radar_url(place, std::min<uint8_t>(argument, 2),", BRIDGE)
        self.assertIn("config.timeout_ms = https ? 10000 : 4000;", PROXY)

    def test_bridge_verifies_https_downloads(self) -> None:
        # Found on the bench: the DWD radar (https) failed at once with code 2
        # because the proxy had no CA store attached.
        self.assertIn("#include <esp_crt_bundle.h>", PROXY)
        self.assertIn("if (https) config.crt_bundle_attach = esp_crt_bundle_attach;", PROXY)
        self.assertIn('"radar_proxy", 12288,', PROXY)  # TLS handshake stack

    def test_more_page_shows_radar_next_to_system(self) -> None:
        self.assertIn("if (near(110, 150, touch_radius + 12)) return Input::Radar;", ORBIT)
        self.assertIn("if (near(250, 150, touch_radius + 12)) return Input::Settings;", ORBIT)
        self.assertIn('this->text(draw, "Radar", 110, 192,', ORBIT)

    def test_web_explains_the_sonos_radar(self) -> None:
        self.assertIn("Radar des Deutschen Wetterdienstes", PAGE)
        self.assertIn("nur Deutschland", PAGE)


class BatteryRuntime(unittest.TestCase):
    """beta.5 test 3, B3: plan the battery runtime optimisation."""

    def test_bridge_scales_its_cpu_on_battery_idle(self) -> None:
        self.assertIn("CONFIG_PM_ENABLE: y", BRIDGE)
        self.assertIn('responsive_power_policy_enabled: "true"', FACTORY_BRIDGE)
        self.assertIn("cpu_policy().update(external_power || latency_critical);", POWER)
        self.assertIn("static constexpr int IDLE_MHZ = 80;", POWER)
        self.assertIn("config.light_sleep_enable = false;", POWER)

    def test_scaling_is_compiled_only_where_power_management_exists(self) -> None:
        self.assertIn("#ifdef CONFIG_PM_ENABLE", POWER)
        s3 = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
        self.assertNotIn("CONFIG_PM_ENABLE", s3)  # the UI keeps 240 MHz for LVGL

    def test_bench_simulation_is_bounded(self) -> None:
        self.assertIn("std::clamp(static_cast<int>(seconds), 0, 600)", BRIDGE)

    def test_action_ints_are_cast_before_clamp(self) -> None:
        # ESPHome action ints are int32_t, which is long on Xtensa (ESP32), so
        # std::clamp(value, 0, n) does not deduce and the Bridge build fails.
        for path in sorted(ESPHOME.glob("*.yaml")):
            text = path.read_text()
            for block in re.split(r"\n\s*- action: ", text)[1:]:
                names = re.findall(r"^\s+(\w+): int\s*$", block.split("then:", 1)[0], re.M)
                for name in names:
                    with self.subTest(file=path.name, variable=name):
                        self.assertIsNone(
                            re.search(rf"std::clamp\(\s*{name}\s*,", block),
                            f"cast {name} to int before std::clamp",
                        )
        self.assertIn("id(bridge_s3_external_power) && !simulate_battery", BRIDGE)


if __name__ == "__main__":
    unittest.main()
