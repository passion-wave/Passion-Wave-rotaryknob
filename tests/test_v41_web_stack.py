"""4.1 beta.5: JSON builders that run on the web server task stay short.

ESPHome's web_server_idf runs handlers on a task with 4096 + 256 bytes of
stack. Every temporary std::string of one full-expression lives until its
end and GCC reserves all their slots when the function is entered, even in a
branch that is not taken. beta.5 alpha dev7-dev14 grew the single-expression
/api/status builder by ten fields: the first /api/status request after an OTA
overflowed the stack, the S3 crashed 0.7 s after Wi-Fi and the bootloader
rolled back (found with markers relayed over the Bridge, progress log 41).
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "esphome"
LIMIT = 8  # longest chain today: 5 parts


def chains(path: pathlib.Path):
    text = re.sub(r"//[^\n]*", "", path.read_text())
    for statement in text.split(";"):
        yield statement.count(" + "), " ".join(statement.split())[:100]


class WebStackTest(unittest.TestCase):
    def test_no_long_string_chains_on_the_web_task(self):
        for name in ("pw_web.h", "pw_catalog.h"):
            for count, statement in chains(ROOT / name):
                self.assertLessEqual(count, LIMIT, f"{name}: {statement}")

    def test_status_builds_in_steps(self):
        source = (ROOT / "pw_web.h").read_text()
        body = source[source.index("std::string status_(bool authed) {"):]
        body = body[:body.index("\n  }\n")]
        self.assertIn('text("weather_place", settings.weather_place);', body)
        self.assertIn('number("keep_awake", this->live_.keep_awake);', body)


if __name__ == "__main__":
    unittest.main()
