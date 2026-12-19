"""4.1 beta.14 rules: one test class per reported issue."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
CORE = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
WIFI = (ESPHOME / "pw_wifi.h").read_text()
WEB = (ESPHOME / "pw_web.h").read_text()
PAGE = (ROOT / "web/index.html").read_text()
PEERS = (ESPHOME / "pw_peers.h").read_text()
TITLES = (ESPHOME / "pw_queue_titles.h").read_text()


class NumbersAreKnownAfterTheStart(unittest.TestCase):
    """PW-UI-014: "Display aus am Netzteil" was unknown in Home Assistant."""

    def test_every_number_without_interval_is_published_at_boot(self):
        snapshot = CORE.split("- id: publish_configuration_snapshot", 1)[1].split("\n  - id: ", 1)[0]
        numbers = CORE.split("\nnumber:\n", 1)[1].split("\n\n", 1)[0]
        numbers = re.split(r"\n[a-z_]+:\n", numbers, maxsplit=1)[0]
        found = 0
        for block in re.split(r"\n(?=  - platform: )", numbers):
            if "update_interval: never" not in block:
                continue
            name = re.search(r"^    id: (\w+)$", block, re.M)[1]
            found += 1
            self.assertIn(f"id({name}).publish_state(", snapshot, name)
        self.assertGreaterEqual(found, 9)


class FailedStartNamesTheReason(unittest.TestCase):
    """PW-MEDIA-013: Spotify throttling looked like a dead button."""

    def test_reason_replaces_the_general_text(self):
        handler = APP.split("- service: pw_picker_titles", 1)[1].split("- service:", 1)[0]
        general = handler.index("id(media_route_play_finished).execute(false);")
        reason = handler.index('pw_queue_titles::reason_text(doc["reason"] | "")')
        self.assertLess(general, reason)

    def test_both_sides_use_the_same_reasons(self):
        carousel = (ROOT / "custom_components/passion_wave/carousel.py").read_text()
        for reason in ("throttled", "slow"):
            self.assertIn(f'strcmp(reason, "{reason}")', TITLES)
            self.assertIn(f'= "{reason}"', carousel)


class WifiSetupShowsTheResult(unittest.TestCase):
    """PW-WEB-003: the phone stayed on the network list without any message."""

    def test_access_point_returns_right_after_the_connection(self):
        on_connect = CORE.split("  on_connect:\n", 1)[1].split("  on_disconnect:", 1)[0]
        self.assertIn("pw_wifi::manager.on_connect();", on_connect)
        hold = WIFI.split("void on_connect() {", 1)[1].split("\n  }", 1)[0]
        self.assertIn("esp_wifi_set_mode(WIFI_MODE_APSTA)", hold)
        self.assertIn("this->hold_until_ = esphome::millis() + HOLD_AP_MS;", hold)

    def test_access_point_never_stays_open(self):
        hold = WIFI.split("void hold_ap_(", 1)[1].split("\n  }\n", 1)[0]
        self.assertIn("esp_wifi_set_mode(WIFI_MODE_STA);", hold)
        self.assertIn("if (!connected)", hold)  # lost again: needed for the setup

    def test_page_and_display_name_every_reason(self):
        wifi_core = (ESPHOME / "pw_wifi_core.h").read_text()
        for reason in ("password", "not_found", "no_address"):
            self.assertIn(f'return "{reason}";', wifi_core)
            self.assertIn(f"{reason}:'", PAGE)
            self.assertIn(f'wifi.reason == "{reason}"', APP)

    def test_page_opens_the_new_address_only_when_it_answers(self):
        self.assertIn("if(W.ip)nextKnob('http://'+W.ip+'/');", PAGE)
        self.assertIn("if(++hits>=2){clearInterval(nextTimer);location.href=url}", PAGE)
        self.assertIn("pw_wifi::manager.request_finish();", WEB)


class PlaylistsFromAnotherKnob(unittest.TestCase):
    """PW-WEB-005: take over selected entries of another Orbit knob."""

    def test_the_pin_is_neither_stored_nor_logged(self):
        for line in PEERS.splitlines():
            if "ESP_LOG" in line:
                self.assertNotIn("pin", line.lower().replace("pw_peers", ""), line)
        for forbidden in ("nvs_write", "settings.", "make_preference"):
            self.assertNotIn(forbidden, PEERS)
        self.assertIn("std::fill(job->pin.begin(), job->pin.end(), '\\0');", PEERS)
        picker = PAGE.split("take over entries from another knob", 1)[1].split("// ---- beta.7", 1)[0]
        self.assertNotIn("localStorage", picker)
        self.assertNotIn("sessionStorage", picker)

    def test_only_found_knobs_are_contacted(self):
        route = WEB.split('if (path == "/api/peers/catalog") {', 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("pw_peers::client.load(id, pin)", route)
        self.assertNotIn('o["ip"]', route)
        self.assertIn("if (peer.mac != mac) continue;", PEERS)

    def test_routes_need_the_parents_pin(self):
        auth = WEB.index("if (!this->authed_(req)) return this->send_(req, 401")
        self.assertGreater(WEB.index('if (path == "/api/peers")'), auth)

    def test_network_work_runs_outside_the_web_server_task(self):
        for name in ("scan_task_", "load_task_"):
            self.assertRegex(PEERS, rf"xTaskCreatePinnedToCore\(&Client::{name}")
        self.assertEqual(PEERS.count("pw_quiet::hold();"), 2)  # PW-FW-009

    def test_page_takes_over_only_the_ticked_entries(self):
        self.assertIn("api('catalog/import',{items:peerChosen()", PAGE)
        self.assertIn("#peerItems input:checked:not(:disabled)", PAGE)
        for error in ("peer_pin", "peer_wait", "peer_old", "peer_offline"):
            self.assertIn(f",{error}:'", PAGE)


if __name__ == "__main__":
    unittest.main()
