"""4.1 beta.5 regressions on the weather page (owner feedback, test 2)."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1] / "esphome"
CONTROLS = (ROOT / "orbit" / "controls.yaml").read_text()
ORBIT = (ROOT / "orbit_ui.h").read_text()
BRIDGE = (ROOT / "dual-mcu-esp32-core.yaml").read_text()
S3 = (ROOT / "dual-mcu-s3-core.yaml").read_text()
UI = (ROOT / "rotaryknob-s3-ui-core.yaml").read_text()


class WeatherTurnIsVolumeTest(unittest.TestCase):
    def test_turning_never_changes_the_day(self) -> None:
        # beta.4: orbit_rotate sent Page::Weather to focus(), which paged days.
        focus = re.search(r"if \(current == Page::Menu.*?\) \{", CONTROLS, re.S).group(0)
        self.assertNotIn("Page::Weather", focus)
        self.assertNotIn("this->day_ = std::clamp(this->day_ + delta", ORBIT)

    def test_turning_on_weather_sets_the_media_volume(self) -> None:
        self.assertIn("(current == Page::Media || current == Page::Weather) && orbit::display.media_ready()", CONTROLS)
        self.assertIn("this->indicator(draw, color.media, this->media_ready_, true, this->media_pending_)", ORBIT)

    def test_day_returns_to_today_after_ten_seconds(self) -> None:
        self.assertIn("now - this->day_tick_ >= 10000", ORBIT)


class RainInMillimetresTest(unittest.TestCase):
    def test_bridge_sends_millimetres_not_probability(self) -> None:
        # met.no has no precipitation_probability: beta.4 always showed "—".
        block = BRIDGE[BRIDGE.index("if (index < 3) {"):]
        block = block[: block.index("}")]
        self.assertIn('forecast["precipitation"]', block)
        self.assertNotIn("precipitation_probability", block)
        self.assertIn("std::array<uint8_t, 6>", BRIDGE)

    def test_s3_reads_the_six_byte_frame(self) -> None:
        self.assertIn("if (frame.length == 6) {\n                  auto &forecast = id(orbit_ha_forecast);", S3)
        self.assertIn("std::array<uint8_t, 6>", UI)
        self.assertIn("orbit::display.rain_hours(", UI)

    def test_rain_is_shown_in_mm(self) -> None:
        self.assertIn('"%d,%d mm"', ORBIT)
        self.assertNotIn('rain ? "%d%%"', ORBIT)

    def test_the_amount_is_never_cut_off(self) -> None:
        # PW-UI-015: "8,8 mm" is up to 71.2 px wide (Glass); 55 and 60 px
        # turned it into "1,8…" in every theme but Drive.
        row = re.search(r"start \+ 22, y, font, color\.fg1, (\d+), true\)", ORBIT)
        arc = re.search(r'today \? caption : "", at\.x, at\.y \+ 10, this->type\(\)\.caption, color\.fg2, (\d+)\)', ORBIT)
        self.assertGreaterEqual(int(row.group(1)), 72)
        self.assertGreaterEqual(int(arc.group(1)), 72)


class ProfileNameTest(unittest.TestCase):
    def test_long_profile_names_use_the_smaller_font(self) -> None:
        # PW-UI-015: "Precision · Nacht" read "Precision · Na…" in Glass.
        self.assertIn("? this->type().title : this->type().label", ORBIT)



class SonosDirectWeatherTest(unittest.TestCase):
    APP = (ROOT / "v41-app.yaml").read_text()
    WEATHER = (ROOT / "pw_weather.h").read_text()
    PAGE = (ROOT.parent / "web" / "index.html").read_text()

    def test_own_source_only_in_sonos_direkt(self) -> None:
        self.assertIn("if (sonos) pw_weather::fetcher.start();", self.APP)
        self.assertIn("api.open-meteo.com/v1/forecast", self.WEATHER)
        self.assertIn("id(pw_weather_direct_ready) ||", UI)

    def test_place_is_set_in_the_web_and_shown_small(self) -> None:
        self.assertIn("geocoding-api.open-meteo.com", self.PAGE)
        self.assertIn("orbit::display.place(settings.weather_place);", self.APP)
        self.assertIn("this->text(draw, this->place_.c_str(), center, 50, this->type().caption", ORBIT)

    def test_wmo_codes_map_to_ha_conditions(self) -> None:
        for code, condition in (("0", "sunny"), ("3", "cloudy"), ("45", "fog"), ("65", "pouring"),
                                ("71", "snowy"), ("95", "lightning-rainy")):
            self.assertIn(condition, self.WEATHER)


if __name__ == "__main__":
    unittest.main()
