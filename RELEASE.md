# Firmware and integration 4.1.0-beta.7

Release summary: Orbit by Passion Wave: Spotify and podcast search without an own Spotify app, catalog backup and bulk import, and catalog playlists that close the picker and list their titles

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.6)

- Name: the device is now Orbit, by Passion Wave. The web interface shows
  "Orbit" with the Passion Wave mark and a small "by Passion Wave"; in Home
  Assistant and the Marketplace the integration is "Orbit by Passion Wave".
- Catalog playlists in Music Assistant mode: choosing a playlist from the
  catalog closes the media picker once it plays and lists its titles (more
  titles load while scrolling, a tapped title plays). Before, the picker
  stayed open with "Wird geladen". The start is also faster: Home
  Assistant no longer reads the whole catalog from the knob before every
  start.
- Spotify search without an own Spotify app: in Music Assistant mode the web
  interface searches through Music Assistant's Spotify login. A filter
  chooses All, Playlists, Albums or Podcasts; "Meine … aus Music Assistant"
  lists the library of the chosen type. Podcasts play through Music
  Assistant. Playlists without a name are listed as "Playlist ohne Namen".
- Backup and bulk import: the web interface downloads the catalog as a file
  and restores it (replace or add), and adds many Spotify links or stream
  addresses at once, one per line.
- Now playing with Music Assistant: when Music Assistant reports its player
  as idle with an old title while the speaker plays on, the knob shows the
  speaker's own title and play state (Sonos and other speakers that Music
  Assistant drives under the same ID).

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
