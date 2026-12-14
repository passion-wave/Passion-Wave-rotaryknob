"""The Marketplace archive must stay below Home Assistant's 100 MB limit.

On 14.12. the Marketplace logged "The archive expands to 208741134 bytes,
the limit is 104857600 bytes" for v4.1.0-beta.9 and only installed through
its slower per-file fallback. GitHub's archive honours export-ignore.
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 100 * 1024 * 1024


def _tracked_sizes() -> dict[str, int]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode().split("\0")
    sizes = {}
    for name in filter(None, out):
        path = ROOT / name
        if path.is_file():
            sizes[name] = path.stat().st_size
    return sizes


def _export_ignored(names: list[str]) -> set[str]:
    out = subprocess.run(
        ["git", "check-attr", "--stdin", "-z", "export-ignore"],
        cwd=ROOT, input="\0".join(names).encode(), capture_output=True, check=True,
    ).stdout.decode().split("\0")
    ignored = set()
    for i in range(0, len(out) - 2, 3):
        if out[i + 2] == "set":
            ignored.add(out[i])
    return ignored


class MarketplaceArchiveTests(unittest.TestCase):
    def test_release_binaries_are_left_out_of_the_archive(self) -> None:
        text = (ROOT / ".gitattributes").read_text()
        self.assertIn("release/** export-ignore", text)

    def test_archive_stays_below_the_marketplace_limit(self) -> None:
        sizes = _tracked_sizes()
        ignored = _export_ignored(sorted(sizes))
        exported = sum(size for name, size in sizes.items() if name not in ignored)
        self.assertLess(exported, LIMIT // 2, f"archive would be {exported} bytes")

    def test_integration_and_marketplace_files_stay_in_the_archive(self) -> None:
        names = ["hacs.json", "custom_components/passion_wave/manifest.json"]
        self.assertFalse(_export_ignored(names))


if __name__ == "__main__":
    unittest.main()
