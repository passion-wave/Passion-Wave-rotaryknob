"""4.1 beta.4 regression: Music Assistant covers need the S3 cover task."""

from pathlib import Path
import re
import unittest

APP = (Path(__file__).parents[1] / "esphome" / "v41-app.yaml").read_text()


class CoverFetcherStartTest(unittest.TestCase):
    def test_fetcher_starts_outside_the_sonos_branch(self) -> None:
        # beta.4 started pw_cover::fetcher only inside `if (sonos) { ... }`,
        # so Music Assistant never downloaded a cover (test 2, 2026-12-08).
        boot = APP[: APP.index("pw_web::start();")]
        branch = re.search(r"if \(sonos\) \{(.*?)\n            \}", boot, re.S)
        self.assertIsNotNone(branch)
        self.assertNotIn("pw_cover::fetcher.start()", branch.group(1))
        self.assertIn("pw_cover::fetcher.start();", boot[branch.end():])

    def test_music_assistant_feeds_the_fetcher(self) -> None:
        self.assertIn("if (!sonos) {\n            const std::string &url = id(media_cover_url_cache);", APP)

    def test_orbit_gets_the_cover_without_legacy_widgets(self) -> None:
        # beta.5 alpha: Orbit nulls media_page_cover_image_widget, and the
        # sync block required it, so MA covers never reached Orbit although
        # the S3 decoded them ("S3 Cover Status": Cover aktiv).
        self.assertIn("if (frame != shown) {\n              orbit::display.cover(", APP)
        self.assertNotIn("frame != shown && media_cover_image_widget != nullptr", APP)


if __name__ == "__main__":
    unittest.main()
