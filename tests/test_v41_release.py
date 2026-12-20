"""4.1.0 regressions: what a customer sees without the owner's own scripts."""

import math
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1]
ESPHOME = ROOT / "esphome"
BRIDGE = (ESPHOME / "dual-mcu-esp32-core.yaml").read_text()
S3 = (ESPHOME / "dual-mcu-s3-core.yaml").read_text()
UI = (ESPHOME / "rotaryknob-s3-ui-core.yaml").read_text()
ORBIT = (ESPHOME / "orbit_ui.h").read_text()
APP = (ESPHOME / "v41-app.yaml").read_text()


class RadarWithoutScriptsTest(unittest.TestCase):
    """PW-HA-008: the radar uses the home zone of Home Assistant."""

    def test_bridge_reads_the_home_zone(self) -> None:
        for axis in ("latitude", "longitude"):
            self.assertIn(f"entity_id: zone.home\n    attribute: {axis}", BRIDGE)

    def test_local_script_first_then_dwd_then_fixed_file(self) -> None:
        block = BRIDGE[BRIDGE.index("url = id(bridge_radar_image_path);"):]
        block = block[: block.index("AssetKind::MEDIA_COVER")]
        self.assertLess(block.index("url.replace("), block.index("direct_radar_url(home, zoom"))
        self.assertLess(block.index("direct_radar_url(home, zoom"), block.index("${rain_radar_image_url}"))

    def test_missing_data_never_reads_no_rain(self) -> None:
        self.assertIn('tenths < 0 ? "Regenradar"', UI)
        self.assertFalse("Richtung nicht verfügbar" in UI)

    def test_shown_distance_matches_the_map(self) -> None:
        self.assertIn('{"264 km", "132 km", "66 km"}', UI)
        self.assertIn("{132.0, 66.0, 33.0}", (ESPHOME / "pw_cover_url.h").read_text())


class ReproducibilityGateTest(unittest.TestCase):
    """4.1.0: the gate for production versions ran for the first time."""

    def test_accepts_the_output_it_compares_with(self) -> None:
        script = (ROOT / "tools/reproducible-public-release.sh").read_text()
        self.assertIn("-- . ':(exclude)release/public'", script)

    def test_two_runner_workflow_accepts_production_versions(self) -> None:
        workflow = (ROOT / ".github/workflows/rc-reproducibility.yml").read_text()
        pattern = re.compile(re.search(r"grep -Eq '([^']+)' VERSION", workflow)[1])
        for version, allowed in (("4.1.0", True), ("4.1.0-rc.1", True), ("4.1.0-beta.13", False)):
            self.assertEqual(bool(pattern.search(version)), allowed, version)

    def test_hosted_build_names_the_delegated_gate(self) -> None:
        self.assertIn("gate two-runner-repro", (ROOT / "tools/qualify-release.sh").read_text())


class WeatherLabelsTest(unittest.TestCase):
    """PW-UI-016: the lower arc labels stay clear of the forecast row."""

    def test_lower_labels_end_above_the_row(self) -> None:
        buddy, low = map(int, re.search(r"low_angle = this->profile_.buddy\(\) \? (\d+) : (\d+);", ORBIT).groups())
        end = int(re.search(r"end_at = polar\(radius - 24, right_end - (\d+)\)", ORBIT)[1])
        buddy_row, row = (int(y) for y in re.findall(r"if \(available\) this->weather_row\(draw, weather, (\d+)\)", ORBIT))
        for radius, angle, line in ((134, 140 + low, row), (134, 140 + buddy, buddy_row), (136, 400 - end, row)):
            y = 180 + radius * math.sin(math.radians(angle))
            self.assertGreaterEqual(line - y, 18, f"label at {y:.0f} touches the row at {line}")

    def test_drop_only_with_an_amount(self) -> None:
        self.assertIn("if (today) this->icon(draw, Icon::DROP, at.x", ORBIT)


class HouseOnlyWithFloorPlanTest(unittest.TestCase):
    def test_hidden_until_home_assistant_offers_one(self) -> None:
        self.assertIn("bool house_{false};", ORBIT)
        self.assertIn("if (!this->house_ && link.icon == Icon::HOME) continue;", ORBIT)
        self.assertIn("if (!this->house_ && near(center, 207, touch_radius + 12)) return Input::Settings;", ORBIT)
        self.assertIn("id(house_known) = true;", S3)
        self.assertIn("orbit::display.house(id(house_known));", APP)


if __name__ == "__main__":
    unittest.main()
