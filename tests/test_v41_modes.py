"""PW-MEDIA-014: shuffle and "repeat title" reach the player on both routes."""

from pathlib import Path
import re
import unittest

ESPHOME = Path(__file__).resolve().parents[1] / "esphome"
CORE = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
DUAL = (ESPHOME / "dual-mcu-s3-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
SONOS = (ESPHOME / "pw_sonos.h").read_text()


class ModesReachThePlayer(unittest.TestCase):
    def test_a_tap_asks_the_installed_route_before_the_button_changes(self):
        for name, mode in (("media_toggle_shuffle", "SHUFFLE"), ("media_toggle_repeat_one", "REPEAT_ONE")):
            body = re.search(rf"- id: {name}\n(.*?)\n  - id: ", CORE, re.S)[1]
            asked = body.index(f"media_route::mode(media_route::Mode::{mode}, wanted)")
            self.assertLess(asked, body.index("= wanted;", asked))
            self.assertIn("mode_hold.wish(", body)
            self.assertIn(f"dual_mcu::HAAction::MEDIA_{mode}", body)  # bridge route stays

    def test_the_sonos_mode_is_sent_read_and_shown(self):
        self.assertIn("media_route::route.mode =", SONOS)
        self.assertIn('avt("GetTransportSettings")', SONOS)
        poll = SONOS.split("bool poll_()", 1)[1]
        self.assertIn("this->refresh_mode_()", poll)
        self.assertIn("id(media_shuffle_enabled) = s.shuffle;", APP)
        self.assertIn("id(media_repeat_single_enabled) = s.repeat_one;", APP)

    def test_a_mode_waits_while_the_speaker_appends(self):
        waits = SONOS.split("static bool waits_for_append_", 1)[1].split("}", 1)[0]
        self.assertIn("Op::MODE", waits)

    def test_every_bridge_state_respects_the_pending_tap(self):
        lines = DUAL.splitlines()
        writes = [i for i, line in enumerate(lines) if "id(media_shuffle_enabled) =" in line]
        self.assertEqual(len(writes), 2)
        for i in writes:
            self.assertIn("mode_hold.report(", lines[i - 1])


if __name__ == "__main__":
    unittest.main()
