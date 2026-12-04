# Firmware and integration 4.0.0-beta.5

The Web installer writes the same customer name and setup SHA-256 to a dedicated
flash sector on both processors. The records survive OTA and the qualified
factory files remain immutable.

## Repository scope

- Both processors announce their installer identity over local discovery.
- Home Assistant offers one verified pair by name and setup ID and provisions
  the two independent API keys automatically.
- Installed devices retain their existing logical identity, keys and OTA slots.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Install a device with Chrome or Edge, starting with a fresh installer session.
Use a WLAN with another RotaryKnob already configured. Confirm both roles
advertise the installer ID, select the device once, and verify both encrypted
connections. Repeat with the test device's bridge absent and verify that the
other device's bridge is never offered as a match.
