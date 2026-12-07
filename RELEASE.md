# Firmware and integration 4.1.0-beta.3

Release summary: Cover carousel over the whole queue (Sonos Direkt and Music Assistant), Sonos favorites import, turn modes, USB dimming, integration logo, installer plug-orientation hint

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.2)

- Cover carousel: on the full-screen cover (Music Assistant) or the cover
  screensaver (Sonos Direkt) a sideways swipe shows the next or previous
  track of the queue with its cover; further swipes walk through the whole
  queue, a tap starts the shown track, a vertical swipe or 6 s without
  input returns to the playing track. Turning stays volume.
- Sonos Direkt shows the cover screensaver also while music plays.
- Sonos Direkt imports the speaker's Sonos favorites (Spotify and radio
  streams) into an empty approval list once, and on request in the web
  interface; the Spotify account number is learned from them.
- Turn behaviour selectable: “Gleichmäßig”, “Dynamisch” (default, as
  before) or “Boost” (Home Assistant and web interface; Buddy never
  accelerates).
- Dimming on USB power is adjustable (0–120 min, 0 = never) instead of a
  fixed 15 min.
- The PassionWave integration shows its logo in Home Assistant.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
