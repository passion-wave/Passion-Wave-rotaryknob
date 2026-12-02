# Firmware and integration 4.0.0-alpha.1

Orbit adds five day and night display profiles to the 360 × 360 RotaryKnob.
This candidate includes the S3 renderer and rotary changes, the Bridge
capability extension, and the Home Assistant integration with retained V3
transport compatibility.

## Release evidence

- The Orbit HTML comparison renders 80 fixed RGB565 reference frames.
- Native Factory and OTA binary checks and the exact candidate fingerprints are
  reported by the Control release pipeline.
- The USB test device requires separate identification of the Bridge and
  Display ports before its Spotify firmware can be replaced.
- V4 display, touch, haptics, and the test hardware's live HA interaction
  require physical verification. The existing Timo and Marco V3 processors
  are outside the firmware rollout.
