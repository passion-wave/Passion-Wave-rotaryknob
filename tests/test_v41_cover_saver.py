"""4.1 beta.5: one cover screensaver in both modes (owner decision 3A)."""

from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1] / "esphome"
ORBIT = (ROOT / "orbit_ui.h").read_text()
UI = (ROOT / "rotaryknob-s3-ui-core.yaml").read_text()
CONTROLS = (ROOT / "orbit" / "controls.yaml").read_text()


class CoverSaverTest(unittest.TestCase):
    def test_orbit_standby_has_no_cover_disc(self) -> None:
        standby = ORBIT[ORBIT.index("void standby_screen"):]
        standby = standby[: standby.index("\n  void ", 10)]
        self.assertNotIn("cover_disc(", standby)

    def test_full_screen_cover_in_both_modes(self) -> None:
        # beta.4: Sonos Direkt never reached it (no media_cover_url_cache).
        start = UI.index("const bool cover_allowed_page =")
        condition = UI[start: UI.index("show_media_cover_page", start)]
        self.assertNotIn("!id(media_cover_url_cache).empty()", condition)
        self.assertIn("id(screensaver_timeout_seconds) * 1000U", condition)
        self.assertIn("? 10000U", condition)

    def test_cover_tap_opens_full_screen_in_both_modes(self) -> None:
        tap = CONTROLS[CONTROLS.index("case Input::Cover:"):]
        tap = tap[: tap.index("break;")]
        self.assertNotIn("dual_mcu_ha_bridge_enabled", tap)


if __name__ == "__main__":
    unittest.main()
