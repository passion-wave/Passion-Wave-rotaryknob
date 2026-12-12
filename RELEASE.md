# Firmware and integration 4.1.0-beta.8

Release summary: Covers from the Sonos player load on the knob again

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.7)

- Covers from the Sonos player: when the knob shows the native Sonos player
  (beta.7 fallback for a stuck Music Assistant player), its cover now loads.
  Home Assistant sends the cover with its own network address; before, the
  knob tried homeassistant.local, which it cannot resolve, and showed no
  cover.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
