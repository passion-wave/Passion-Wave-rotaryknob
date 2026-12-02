# Firmware and integration 4.0.0-beta.1

Orbit brings Glass, Drive, Precision, Hearth and Buddy to the RotaryKnob in
Day and Night. The display retains the V3 light, media, weather, timer, alarm,
radar, photos and house routes. Kelvin is available for assigned lights that
report a colour-temperature range.

The knob applies continuous edits immediately on screen and sends the latest
value after 250 milliseconds without rotation. Buddy enforces its local
brightness and volume bounds and limits indirect commands. Home Assistant
keeps the existing V3 runtime envelope and sends Orbit capabilities only to
Bridges that advertise the additional action.

## Test evidence

- The browser reference generates 80 RGB565 frames from the supplied simulator.
- The Home Assistant suite runs the V3 runtime-envelope and V4 Kelvin tests.
- Consult the Control receipt for the supported ESPHome configurations, binary
  hashes and automated distribution checks.
- Physical colour, input, rendered transition and live adoption checks are
  tracked independently from automated checks.
