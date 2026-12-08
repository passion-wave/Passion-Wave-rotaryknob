# Firmware and integration 4.1.0-beta.5

Release summary: Music Assistant covers on the knob again, playlists play exactly the chosen entry, a redesigned weather page (turn = volume everywhere), weather without Home Assistant, timer and alarm on one page, a lean system page with display settings in the web interface, a start logo and web updates that install the Bridge first

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.4)

- Music Assistant: playlist and track covers appear again, small on the
  media page and as the full-screen cover (beta.4 downloaded them but never
  handed them to the display).
- Weather page: turning the knob changes the volume, as on every other
  page; a tap in the middle switches Now, Tomorrow and the day after and
  returns to Now after 10 s. A left arc runs from the day's low to its high
  with a red dot at the current temperature; a right arc shows the rain of
  the next three hours, hour by hour, starting at a white mark labelled
  “jetzt”. Rain is shown in mm.
- Sonos Direkt: the weather page works without Home Assistant. Choose the
  place in the web interface (Weather card); it is shown small on the page.
- Without Home Assistant (Sonos Direkt), Radar, House and Photos are hidden
  on the knob and greyed out in the web interface with a one-line reason.
- Radar and covers no longer fail with code 13 when the internal memory is
  fragmented; the decoder works from PSRAM.
- The setup QR code opens only after five short taps within 3 s; swipes
  never count as taps.
- The knob's system page shows only status (Wi-Fi with the IP address,
  centred and complete, Home Assistant, firmware) and a vibration switch;
  all other device settings (vibration patterns, screensaver delay, keep
  awake, dimming) moved to the web interface. A long firmware name runs
  through; the house button leads back.
- On battery the charge level is shown at the bottom centre.
- One cover screensaver in both modes: while music plays, the full-screen
  cover appears after 10 s on the media page and after the screensaver
  delay on other pages.
- Start logo: “Orbit” for 3 s after every start, also on the charger.
- Music Assistant: a playlist chosen on the knob plays exactly that entry
  of the knob's list. Before, Home Assistant started the entry at the same
  position of its own library, so another playlist could play.
- Full-screen cover: a swipe never counts as a tap any more (it selected a
  track in the cover carousel), and after a swipe or a carousel tap the
  cover stays full screen instead of jumping to the media page.
- Timer and alarm: one page with the tabs Timer and Wecker. Tap the minutes
  or seconds (hours or minutes), then turn to set them; without a chosen
  digit, turning is volume. A running timer or an armed alarm shows with
  its time at the top of every page.
- Web interface: brightness, dimming on battery (default now 1 minute,
  display off 30 s later), the speaker volume of a ringing timer or alarm
  (Music Assistant mode), and how the knob started last (for example “aus
  dem Tiefschlaf geweckt”).
- Sonos Direkt web interface: “Sonos Favoriten übernehmen” no longer
  reports error 500; the radio search names the directory when it is down
  and accepts a stream address instead; entries that play only with Music
  Assistant are marked. The knob says “Keine Playlists freigegeben” instead
  of “verfügbar”.
- The web page loads completely after every firmware update (an open tab
  reloads itself); before, the browser could keep the page of the previous
  firmware.
- Web interface firmware update: in Sonos Direkt the Bridge installs first,
  then the knob (step 1/2, 2/2); with Home Assistant the update runs as the
  logical device update of the integration. A hint appears when the
  Home Assistant integration is older than the firmware.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
