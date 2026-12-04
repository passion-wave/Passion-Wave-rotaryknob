# Firmware and integration 4.0.0-beta.2

Buddy Day and Night share one saved choice between four weather avatars. The
Orbit media picker uses the active profile’s dialog style, opens categories
directly and preserves the visible list position while loading more results.
Titles and artists occupy separate rows.

The Bridge and Home Assistant carry a playback request ID so that late
responses cannot resolve a later selection at the same catalog position.
Older installations continue to use their existing completion action.

See the [Buddy and media test catalog](docs/orbit-buddy-media-test-catalog.md)
for test cases and the Control receipt for automated qualification. Record live
transport, direct physical observations and release gates separately.
