# Firmware and integration 4.1.0-beta.4

Release summary: Music Assistant covers load directly on the knob (playlist covers return, no more dropouts), covers fill the screen, theme volume slider on the full-screen cover, covers from the internet as small JPEGs, radio carousel over the station list, tap on the small cover opens the full-screen cover, keep awake and vibration survive a restart, Sonos Direkt carousel only on the Sonos queue, update waits for both processors

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.3)

- Sonos Direkt: the cover carousel opens only while the speaker plays its
  Sonos queue. While Music Assistant plays on the speaker, a sideways swipe
  skips as before instead of offering an unrelated queue.
- “Wach halten” and the rotation vibration keep their setting across a
  restart (both were switched off at every start). The rotation vibration
  is switched on once after the update, its intended default.
- Covers from the internet (for example fanart.tv originals of 700 KB and
  more, PNG and WebP station logos) are fetched as small JPEGs through the
  weserv image service, as Music Assistant does itself. Before, such a
  cover was dropped and the full-screen cover did not appear; covers now
  load faster. Carousel covers are 256 px JPEGs.
- Music Assistant covers: the knob downloads them itself, as with Sonos
  Direkt. Before, they went through the Bridge (about 7 s for a Spotify or
  playlist cover) and were then rejected, so many tracks showed no cover
  and covers vanished after a song change. A failed download is retried.
- The full-screen cover fills the round screen: non-square covers and small
  station logos are scaled and cropped instead of leaving bars at the sides.
- Turning the knob on the full-screen cover shows the same volume slider as
  the media page of the active theme (before: a separate pink arc).
- Cover carousel with a single radio station playing: it pages through the
  knob's radio list (“Nächster Sender”); a tap starts the station.
- A tap on the small cover of the media page opens the full-screen cover
  (Sonos Direkt: the cover screensaver).
- A firmware update from Home Assistant waits until both processors are
  connected instead of failing with “Not connected”.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
