# Firmware and integration 4.0.0-beta.4

This beta brings the Buddy media picker, media permissions, control settings
and radar recovery into one review candidate.

## Repository scope

- All profiles share the configured media selection. Each category supports an
  explicit allowlist or allowing the catalog with exclusions. Playback started
  outside the knob still supplies its title and cover.
- Buddy has configurable day and night volume limits. The assigned light in
  Buddy Night can reach 100%.
- Home Assistant can render the radar from a recent Bright Sky observation if
  the camera has no overlay. The package includes an offline Natural Earth map.
  The S3 checks its JPEG allocation budget and avoids an intermediate allocation
  when decoding library pages.
- Radio and podcast requests use their respective media types.

## Automated evidence

The Control candidate receipt records the exact source revisions, toolchain,
qualification gates and verified firmware hashes.

## Manual acceptance

Verify both permission modes in Buddy and Precision, repeated media selection,
the configured volume limits, and long scrolling. Open and refresh the radar
while the media catalog is loading. Verify the Marketplace installation and
the logical update from Beta.2 with Bridge first, followed by the display.
Restore Buddy Night after the living-room retest.
