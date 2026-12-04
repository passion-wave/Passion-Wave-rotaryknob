# Firmware and integration 4.0.0-beta.3

This candidate advances the integration and both processors to the same
release version for the customer OTA test from `4.0.0-beta.2`. Buddy Night
can brighten the assigned light up to 100%. The display exposes persistent
day and night volume limits in Home Assistant.
The display avoids an intermediate allocation when decoding library pages.
The asset worker checks contiguous internal memory before starting JPEG decode.

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

The logical Home Assistant entry must finish the Bridge update and reconnect
before it updates the display. Verify both reported processor versions and
their connectivity, then check the display and restore Buddy Night. The
podcast start and media recovery findings from the previous beta remain open.
