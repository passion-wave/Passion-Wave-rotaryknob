# Firmware and integration 4.1.0-beta.4

Release summary: Sonos Direkt carousel only on the Sonos queue, keep awake and rotation vibration survive a restart, smaller MA carousel covers, firmware update waits for both processors

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.3)

- Sonos Direkt: the cover carousel opens only while the speaker plays its
  Sonos queue. While Music Assistant plays on the speaker, a sideways swipe
  skips as before instead of offering an unrelated queue.
- “Wach halten” and the rotation vibration keep their setting across a
  restart (both were switched off at every start).
- Music Assistant carousel covers load at 256 px instead of the full size
  (about one sixth of the data).
- A firmware update from Home Assistant waits until both processors are
  connected instead of failing with “Not connected”.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
