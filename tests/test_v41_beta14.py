"""4.1 beta.14 rules: one test class per reported issue."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ESPHOME = ROOT / "esphome"
CORE = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()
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


if __name__ == "__main__":
    unittest.main()
