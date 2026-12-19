"""4.1 beta.9: Wi-Fi setup on the knob, remembered networks on both chips.

The book itself is tested on the host (tests/wifi_core_test.cpp). These
rules pin the wiring that only shows on the device: boot order, the UART
frames on both chips, the web routes and the display prompt.
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1]
APP = (ROOT / "esphome" / "v41-app.yaml").read_text()
S3_CORE = (ROOT / "esphome" / "dual-mcu-s3-core.yaml").read_text()
BRIDGE = (ROOT / "esphome" / "dual-mcu-esp32-core.yaml").read_text()
LINK = (ROOT / "esphome" / "dual_mcu_link.h").read_text()
WIFI = (ROOT / "esphome" / "pw_wifi.h").read_text()
CORE = (ROOT / "esphome" / "pw_wifi_core.h").read_text()
WEB = (ROOT / "esphome" / "pw_web.h").read_text()
PAGE = (ROOT / "web" / "index.html").read_text()
FACTORY_S3 = (ROOT / "esphome" / "factory-s3.yaml").read_text()
FACTORY_BRIDGE = (ROOT / "esphome" / "factory-esp32.yaml").read_text()


def boot_priority(text: str, call: str) -> int:
    index = text.index(call)
    return int(re.findall(r"priority: (-?\d+)", text[:index])[-1])


class BootTest(unittest.TestCase):
    def test_networks_reach_esphome_before_wifi_starts(self) -> None:
        # ESPHome's Wi-Fi sets up at priority 250 and starts connecting then.
        self.assertGreater(boot_priority(APP, "pw_wifi::manager.boot();"), 250)
        self.assertGreater(boot_priority(BRIDGE, "pw_wifi::manager.boot();"), 250)

    def test_esphome_saved_network_is_taken_over(self) -> None:
        # Every knob up to beta.8 has its Improv network under this key.
        self.assertIn("ESPHOME_SAVED_KEY = 88491487UL", WIFI)
        self.assertIn("if (!loaded) changed |= this->adopt_(ESPHOME_SAVED_KEY);", WIFI)
        # ESPHome would replace the list with the build-key network at start.
        boot = WIFI[WIFI.index("void boot() {"):WIFI.index("void loop(bool link_up)")]
        self.assertLess(boot.index("invalidate_build_key_()"), boot.index("this->apply_(false)"))

    def test_both_chips_include_the_manager(self) -> None:
        for text in (APP, BRIDGE):
            self.assertIn("- pw_wifi_core.h", text)
            self.assertIn("- pw_wifi.h", text)

    def test_factory_images_keep_no_network(self) -> None:
        # Flashing without Wi-Fi is the factory default: no compiled network.
        for text in (FACTORY_S3, FACTORY_BRIDGE):
            self.assertIn("ssid: !remove", text)
            self.assertIn("password: !remove", text)
        self.assertIn("captive_portal:", FACTORY_S3)
        self.assertIn("improv_serial:", FACTORY_S3)


class LinkTest(unittest.TestCase):
    def test_frame_types(self) -> None:
        self.assertIn("WIFI_SYNC = 64,", LINK)
        self.assertIn("WIFI_NETWORK = 65,", LINK)

    def test_both_chips_dispatch_wifi_frames(self) -> None:
        for text in (S3_CORE, BRIDGE):
            block = text[text.index("case dual_mcu::MessageType::WIFI_SYNC:"):]
            block = block[: block.index("break;")]
            self.assertIn("case dual_mcu::MessageType::WIFI_NETWORK:", block)
            self.assertIn("pw_wifi::manager.on_frame(frame.type, frame.payload.data(), frame.length);", block)

    def test_both_chips_run_the_loop_with_their_link_state(self) -> None:
        self.assertIn("pw_wifi::manager.loop(id(dual_mcu_esp32_link_connected).state);", APP)
        self.assertIn("pw_wifi::manager.loop(id(dual_mcu_link_connected).state);", BRIDGE)

    def test_network_frame_fits_the_link(self) -> None:
        self.assertIn("MAX_PAYLOAD = 192;", LINK)
        self.assertIn("MAX_NETWORK_FRAME = 1 + 4 + 1 + MAX_SSID + 1 + MAX_PASSWORD;", CORE)


class WebTest(unittest.TestCase):
    def test_page_answers_on_the_setup_access_point(self) -> None:
        can = WEB[WEB.index("bool canHandle("):WEB.index("bool isRequestHandlerTrivial")]
        self.assertIn("wifi->is_ap_active()", can)

    def test_page_is_registered_before_the_captive_portal(self) -> None:
        # Unconfigured knob: Wi-Fi (250) starts the captive portal during its
        # own setup; the first registered handler answers every GET.
        self.assertGreater(boot_priority(APP, "pw_web::register_handler();"), 250)
        start = WEB[WEB.index("inline void start() {"):]
        self.assertLess(start.index("register_handler();"), start.index("->init();"))

    def test_wifi_routes_need_the_pin_once_set(self) -> None:
        auth = WEB.index('if (!this->authed_(req)) return this->send_(req, 401')
        self.assertGreater(WEB.index('if (path == "/api/wifi")'), auth)
        self.assertGreater(WEB.index('path == "/api/wifi/connect"'), auth)

    def test_passwords_never_leave_the_knob(self) -> None:
        json = WEB[WEB.index("static std::string wifi_json_()"):WEB.index("std::string speakers_()")]
        self.assertNotIn("password", json.replace('password.empty()', ''))

    def test_http_thread_never_touches_the_wifi_component(self) -> None:
        # Requests go through the manager's queue to the ESPHome loop.
        routes = WEB[WEB.index('if (path == "/api/wifi")'):WEB.index('if (path == "/api/speakers")')]
        self.assertNotIn("global_wifi_component", routes)
        self.assertIn("request_connect(ssid, password)", routes)

    def test_status_tells_the_page_to_open_the_wifi_setup(self) -> None:
        self.assertIn('flag("wifi_setup", (wifi.ap_active && !wifi.connected) || wifi.holding_ap);', WEB)
        self.assertIn("if(S.wifi_setup&&location.hostname!==S.wifi_ip){if(S.pin_set&&!S.authed)return showLogin();return showWifiSetup()}", PAGE)

    def test_page_has_the_guided_setup_and_the_network_list(self) -> None:
        for needle in ('id="wifiSetup"', 'id="ws-1"', 'id="ws-2"', 'id="ws-3"', "api('wifi/connect'",
                       'id="wifiCard"', "api('wifi/forget'", "api('wifi/remember'"):
            self.assertIn(needle, PAGE)


class DisplayTest(unittest.TestCase):
    def test_prompt_shows_without_an_ip(self) -> None:
        self.assertIn("const bool show = wifi_prompt || (!live.ip.empty() &&", APP)

    def test_two_step_qr_joins_the_access_point_then_opens_the_page(self) -> None:
        self.assertIn("pw_wifi::join_qr(wifi.ap_ssid, wifi.ap_password)", APP)
        self.assertIn('"http://" + ap_ip + "/"', APP)

    def test_access_point_returns_on_a_second_outage(self) -> None:
        # ESPHome 2026.7 sets ap_setup_ once per boot and never clears it:
        # the second outage after a reconnect opened no access point (beta.9
        # bench run, outage test twice in one boot).
        self.assertIn("this->reopen_ap_(wifi, connected, disabled, now);", WIFI)
        self.assertIn("esp_wifi_set_mode(next)", WIFI)
        self.assertIn("global_captive_portal->start();", WIFI)
        self.assertIn("REOPEN_AP_AFTER_MS = 70000", WIFI)

    def test_tap_hides_the_prompt_only_for_a_while(self) -> None:
        self.assertIn("id(pw_wifi_prompt_hidden_ms) = millis();", APP)
        self.assertIn("wifi.prompt == pw_wifi::Prompt::SETUP ? 120000 : 600000", APP)

    def test_open_setup_page_keeps_the_knob_awake(self) -> None:
        self.assertIn("if (pw_wifi::manager.touched_recently()) id(ui_last_activity_ms) = millis();", APP)

    def test_home_assistant_can_remember_and_forget(self) -> None:
        self.assertIn("- service: pw_wifi_remember", APP)
        self.assertIn("pw_wifi::manager.request_remember(ssid, password);", APP)
        self.assertIn("- service: pw_wifi_forget", APP)

    def test_wifi_events_reach_the_warn_level_log(self) -> None:
        self.assertNotIn("ESP_LOGI(TAG", WIFI)

    def test_outage_test_action_on_both_chips(self) -> None:
        self.assertIn("- service: pw_wifi_test", APP)
        self.assertIn("- action: pw_wifi_test", BRIDGE)


if __name__ == "__main__":
    unittest.main()
