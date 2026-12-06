# Firmware and integration 4.1.0-beta.2

Release summary: Timer/alarm ring with vibration and speaker signal, reinstall re-pairing, reachable player choice, prompt update check, Marketplace tag handling

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-beta.1)

- Timer and alarm end wake the display and ring until the knob is turned,
  the display is touched, STOP is pressed or two minutes passed. New
  settings: “Timer-Alarm Vibration” (Aus / Einmal / Wiederholen bis Stopp,
  independent of the click feedback) and “Timer-Alarm Lautsprecher”
  (0–100 %, 0 = no sound). Sonos Direkt plays the speaker's own chime;
  Music Assistant plays a short chime as an announcement (Music Assistant's
  announcement minimum volume applies). “Alarm testen” tries it out.
- A knob installed again through the website is paired again into its
  existing PassionWave entry (“Neu koppeln”); media player, lights and
  approvals stay. Before, the entry reported a problem until it was deleted
  and added again.
- The setup dialog offers only reachable Music Assistant players.
- The firmware update entity shows the latest version right after a Home
  Assistant restart instead of up to six hours later.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
