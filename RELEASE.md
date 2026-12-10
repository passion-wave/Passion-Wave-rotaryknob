# Firmware and integration 4.1.0-beta.6

Release summary: Photos from your Home Assistant albums on the knob, the rain radar in Sonos Direkt and a longer battery runtime

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.5)

- Photos from Home Assistant: in Music Assistant mode the web interface
  lists the photo albums Home Assistant offers (for example an iCloud
  album, a shared album or a local media folder). The chosen album appears
  on the knob under More → Fotos: three photos, renewed every 30 minutes.
  “Fotoquellen aktualisieren” reloads the list; a source that is still
  starting after a Home Assistant restart is offered again a minute later.
  In Sonos Direkt the card is greyed out with a one-line reason.
  The knob loads the photos from Home Assistant's own network address, so
  they also appear where homeassistant.local does not resolve; a photo
  that cannot be loaded shows “Kein Foto” instead of “Lade Bild”.
- Rain radar in Sonos Direkt: once a weather place is set in the web
  interface, the More page shows Radar next to System. It shows the radar
  of the Deutscher Wetterdienst for that place (Germany only), with the
  same three zoom levels as with Home Assistant.
- Battery: on battery and idle the Bridge lowers its clock to 80 MHz and
  returns to full speed with every input, for a longer battery runtime.
- The Bridge checks HTTPS downloads against the certificate store.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
