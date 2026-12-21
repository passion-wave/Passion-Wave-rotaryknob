# Active issues and release acceptance

This is the short current issue index. Resolved findings, earlier Beta evidence,
long logs and superseded acceptance windows are frozen in
[the archive](archive/known-issues-history.md). A release note or remote entity
state is not direct visual evidence.

## Current physical acceptance

| ID | State | Required evidence |
| --- | --- | --- |
| PW-UI-008 | Beta-14 Timo: real cover passed, note fallback failed; next fix implemented locally | On Timo and Marco, inspect at least five bright/dark fullscreen covers. No left/right background seam, white line or colored column may be visible, including while a fallback is shown. |
| PW-MEDIA-011 | Beta-14 Timo physical retest passed; Marco open | During rapid title changes, media page and cover screensaver must show the same current title, artist and cover from the selected-player presentation. No previous cover may appear first. |
| PW-QA-001 | open | Complete the full interaction, restart, network-loss, update/recovery and endurance matrix on each physical product. |
| PW-QA-002 | open | Record the same complete evidence independently for the second customer device. |

## Active technical follow-up

### PW-UI-009: Buddy mode traps the user in timer and alarm

Reported by the owner on 2026-12-15 (4.1.0-beta.10). In buddy mode there is no
way back out of the timer or alarm page, and the way into them is awkward.
Expected: timer/alarm is an additional buddy page reached by swiping, like the
other pages, and the same gesture leads back.

Implemented for beta.11: the Time page is the last Buddy swipe page (after
Weather) and a Buddy menu entry; the "Zeit" button on More is gone. The page
orders moved to `orbit_model.h` and are host tested in
`tests/orbit_model_test.cpp`. Physical check on a Buddy knob still open.

### PW-UI-010: Brightness control on the knob and night mode

Reported by the owner on 2026-12-15 (4.1.0-beta.10). At night in a child's room
the knob is far too bright. Today the brightness is only set in the web
interface, and its lowest value is 30 %. Expected:

- Brightness adjustable on the knob itself and in the web interface, with a
  lower minimum that is still readable.
- A night mode with a schedule and a target brightness (from–to, brightness
  xy %), set in the web interface.

Implemented for beta.11: brightness 10-100 % (was 30-100 %) in the web
interface and by turning on the knob's System page. Night mode in the web
interface (on/off, from, to, target 5-100 %), checked every 15 s against the
Home Assistant clock. In the window active views run at the target and every
backlight write, including the screensaver and the full-screen cover, is capped
at it. Turning on the System page during the night sets the night target.
Without a valid clock the night mode stays off. Physical check in a dark room
still open.

### PW-UI-011: Factory reset without reinstalling when the PIN is forgotten

Requested by the owner on 2026-12-16 (4.1.0-beta.11), for the next beta. The
only way back today without the recovery code (and outside Music Assistant
mode, where Home Assistant can set a new PIN) is a reinstall on
passion-wave.com. Expected: a reset to factory settings on the device itself,
without a reinstall and without a computer. It clears every setting, including
the PIN, the recovery code, the saved Wi-Fi networks on both chips (S3 and
bridge), profiles, the Home Assistant pairing and the display and night
settings. The installed firmware stays.

Design points:

- It must need physical access to the knob and a deliberate gesture with a
  confirmation, so a child cannot trigger it by accident, and it must not be
  reachable from the web interface without the PIN.
- Both chips are reset together. After the reset the knob starts the Wi-Fi
  setup (QR hint) as after a fresh install.
- The "PIN vergessen?" text in the web interface names this path instead of
  the reinstall.
- Regression tests: the reset clears all stored settings and Wi-Fi networks on
  both chips and keeps the firmware version; the gesture cannot fire from
  normal use.

Implemented for beta.12: on the System page five quick taps on the title
"System" (within 4 s) open the dialog "Werksreset". It shows a random code
(10-89); turning the knob moves a dial from 0, and "Zurücksetzen" is offered
only while the dial is exactly at the code. The house, a long press or
leaving the page closes it. On confirm the S3 asks the Bridge over the link
(`FACTORY_RESET`, magic and token, up to three tries in about 3 s); the
Bridge answers `FACTORY_RESET_ACK`, then erases its NVS partition and
restarts. The S3 erases its own NVS only after that answer, so the Bridge
cannot hand the old networks back over the Wi-Fi sync; without an answer
nothing is erased and the dialog says "Bridge antwortet nicht". Erasing NVS
removes every setting of a chip: ESPHome preferences with the restored
globals and the Home Assistant API key, the remembered networks, the Wi-Fi
driver's copy, PIN, recovery code, profiles and catalog (`pw41`). Firmware
and the installer identity (`pw_setup`) stay. After the restart the knob
shows the Wi-Fi setup as after a fresh install; in Home Assistant the knob
has to be connected again (its API key is gone). The web interface has no
reset; its "PIN vergessen?" text names the knob path. Tests:
`tests/orbit_model_test.cpp` (dialog rules), `tests/reset_core_test.cpp`
(link frames), `tests/test_v41_beta12.py` (wiring, Bridge-first order, no
settings outside NVS).

Physical check on 2026-12-17 (office knob, beta.12, triggered remotely with
`pw_test_input`): five title taps opened the dialog, the dial was turned one
step at a time with a confirm tap after each step, and at the code both chips
went offline in the same second (Bridge 21:17:39, S3 21:17:38) and did not
rejoin the home network. Note for remote tests: the screensaver (30 s) closes
the dialog, so "Wach halten" has to be on, or the whole sequence has to run
without a pause. The owner confirmed that the knob then showed the Wi-Fi
setup with the QR codes, as after a fresh install. Still open: onboarding it
again from the phone and reconnecting it in Home Assistant.

### Orbit display backlight

On 2026-12-02 the user reported that the Precision night profile was nearly
unreadable on the USB test unit. Home Assistant reported a 15% brightness
setting. With the default 2.8 gamma curve, this requested about 0.5% PWM duty.
The S3 now uses linear PWM and a 40% minimum for active Orbit views. Standby
continues to use the profile's own brightness.

Automated checks verified the linear PWM configuration and the active and
standby targets. The reading test on the physical panel is still open.

### Orbit UI bench

The S3 bench reproduced the extra redraw after returning from a utility page.
The empty backing screen removed that delay in the navigation benchmark.
The [development state](../DEVELOPMENT_STATE.md) records the RGB565 comparisons,
touch and encoder tests, and separate BRIO observations.

### PW-MEDIA-012: Fullscreen fallback seams and delayed real cover

Directly observed on Timo on 2026-08-24 with integration, S3 and Bridge on
Beta-14: playlist playback started on Move 2, current title and artist appeared
immediately and the cover screensaver showed the same metadata. Its temporary
music-note fallback had white vertical strips on both sides, however, and the
real cover replaced it only after about 30 seconds. The matching Home Assistant
player, S3 runtime title and rendered title agreed remotely, so this is an
asset/presentation latency defect rather than stale metadata.

The next candidate keeps the complete fullscreen page root black, requires the
368×368 cover before entering fullscreen and decodes the first transferred JPEG
into both the 124×124 page surface and the 368×368 overscan surface. Physical
retest remains required; this implementation evidence does not close the issue.

In the same Timo session, five remotely triggered next-track commands returned
success and the Music Assistant player title, S3 runtime title and rendered
LVGL title matched after every transition. On 2026-08-25 the user additionally
observed those transitions directly on Timo: no old title or artist appeared,
no old cover appeared, and playback never showed `Keine Wiedergabe`. Until the
real image was ready, only the music-note fallback was visible. The real cover
for `I Try` was free of white and colored edge strips. This physically passes
PW-MEDIA-011 on Timo and the real-cover portion of PW-UI-008; the white side
strips on the note fallback remain the reproducible Timo failure. Marco was not
physically accessible and remains unverified.

### PW-HA-008: Onboarding endpoint choices are hard to distinguish

Physically observed while recommissioning Timo on 2026-08-24 with the Beta-14
integration: the Display/S3 and Bridge selectors do not make the required
choice sufficiently obvious. Replace the current visually similar labels with
an unambiguous product grouping that foregrounds processor role, friendly
device name, MAC suffix and IP/host. Prefer an automatically matched S3/Bridge
pair when exactly one physical product is discoverable, while retaining an
explicit identity confirmation and a clear warning against mixing processors
from different RotaryKnobs. Add config-flow tests for one-product and
multi-product discovery.

The next candidate adds one required product/location name and constructs the
three Home Assistant titles from it, for example `Wohnzimmer_rotaryknob`,
`Wohnzimmer_rotaryknob_Display` and `Wohnzimmer_rotaryknob_Bridge`. Both
processor selectors now foreground role, friendly name, MAC/ID suffix and
host. A final confirmation screen shows the exact resulting Display/Bridge
assignment before the flow can continue. ESPHome's standard Improv Serial
implementation does not accept the generic hostname/device-name RPCs, so the
name is applied by the PassionWave integration to the Home Assistant entries
after secure pairing instead of pretending to persist it during browser Wi-Fi
provisioning. Physical setup-flow verification remains open.

### PW-HA-009: Configured identity can be invisible after recommissioning

Observed on Timo on 2026-08-24 after deleting its old PassionWave and ESPHome
entries, reflashing both processors and completing discovery: a repeated
discovery flow aborted with `already_configured`, but no Timo device was
visible below the PassionWave integration. The display nevertheless received a
valid clock. Capture the actual Home Assistant config-entry, device-registry
and entity-registry state before any further deletion. The setup flow should
either expose and load the existing logical product, continue an incomplete
connection flow, or present a recovery action instead of an unactionable
`already_configured` abort.

### PW-HA-010: Cross-product processor pairing is not rejected

Remotely verified after the Timo Beta-14 recommissioning on 2026-08-24: the
config flow accepted Timo S3 `a13c8c` together with Marco Bridge `9186b4` and
wrote Timo's PassionWave Config Entry ID into Marco's Bridge registration
entity. The resulting logical Timo update entity reported `Bridge
3.0.1-beta.6 / S3 3.0.1-beta.14` while both connection flags were true. Block
updates and functional acceptance for a cross-paired product. The config flow
must validate one physical-product identity before writing registration state,
must not overwrite a Bridge already owned by another PassionWave entry and
must present both processor identities on a final confirmation screen. Add a
regression test that attempts to combine processors from two RotaryKnobs and
proves that neither existing registration is mutated.

Recovery was remotely verified on 2026-08-24 without a firmware write: Timo's
real Bridge `918d3c` was paired, the existing Timo PassionWave options were
changed to that registration entity and the Marco PassionWave entry was
reloaded. Afterwards each Bridge contained its own logical Config Entry ID,
Timo reported both transports connected and its combined installed version was
`3.0.1-beta.14`. This recovery does not close the product defect or replace the
still-open physical acceptance checks.

The next candidate excludes S3 and Bridge processors already owned by a
different PassionWave Config Entry, validates ownership again on submission
and again on the final confirmation step, and refuses an existing Bridge
registration value that names another live PassionWave entry. The current
entry remains selectable in its own Options Flow. Automated regression tests
cover the previous Marco-Bridge/Timo-Display combination and prove it is
rejected before registration can be written. Physical multi-product
onboarding remains open.

### PW-WEB-002: Bridge restart required before Wi-Fi setup

Physically observed on Timo during the 2026-08-24 Beta-14 clean install: after
the second-stage Bridge image reached `Installation complete`, the Wi-Fi dialog
did not become available until the Bridge was reset. This is a real onboarding
requirement, not evidence that the flash failed. The installer must show the
RESET or two-second USB power-cycle instruction prominently before the Bridge
install action and provide a separate Improv reconnect action afterwards.
Investigate whether a future Bridge image can enter Improv reliably without the
manual restart; until then the documented restart is the supported workaround.

### PW-MEDIA-009: Playlist track list physical completion

Home Assistant object normalization and real page results are automated/live
verified. The remaining gate is direct display selection and start of tracks
from short and long playlists on both devices.

### PW-MEDIA-010: Latest-command-wins physical completion

The integration serializes Music Assistant commands and discards obsolete
generations. Perform rapid different and repeated selections on hardware and
verify that an older queue build never replaces the latest chosen track.

### PW-FW-009: S3 update fails while the knob runs in Sonos Direkt mode

Seen on 2026-12-17 on the office knob (S3, 4.1.0-beta.11 to beta.12). In
Sonos Direkt (Spotify) mode the S3 OTA download stopped four times between
30 and 88 % with `ota_error:18` (ESPHome `OTA_CONNECTION_ERROR`), started from
Home Assistant and from the knob web interface, also after a restart and with
the knob next to the router. The Bridge of the same knob updated normally.
After the owner switched the knob to Home Assistant mode the same update
finished in under a minute. Probable cause: in Sonos Direkt mode the S3 keeps
its own network work running (Sonos polling, cover and radar downloads,
Spotify requests) and the download socket starves or times out.

Expected: an update works in every mode. Fix direction: while an update is
running, the S3 pauses its own network work in Sonos Direkt mode (polling,
cover, radar, search) and resumes it afterwards, or the update first switches
to a quiet state. Regression tests: a host or rule test that every network
task of the Sonos Direkt path checks the "update running" state and stays
quiet while it is set; physically one S3 update in Sonos Direkt mode on the
office knob.

Implemented for beta.13: ESPHome's HTTP update downloads in its own task
while the main loop goes on, so the Sonos poll and append tasks, cover,
carousel and weather fetchers and the radar proxy kept their requests running
on the same core and TLS heap. `pw_quiet::updating` (new `pw_quiet.h`) is set
right before every S3 `perform()` and follows the update state every 500 ms;
while it is set these tasks start no new request, and a failed download
clears it. Tests: `tests/test_v41_beta13.py`. The physical check is the
beta.13 update itself only from beta.13 on (beta.12 still downloads without
the pause).

### PW-HA-011: No Home Assistant re-pairing after a factory reset

Seen on 2026-12-17 on the office knob after the PW-UI-011 reset. Both
processors came back with an empty key and advertise
`api_provisioning=zero-psk`, but the setup identity in `pw_setup` is kept, so
`pw_pair` is unchanged. The PassionWave zeroconf step opens the re-pair form
(`async_step_repair`) only when the pair hash differs; with the same hash it
aborts as already configured. Home Assistant then shows only two ESPHome
reauth requests that ask for a key the customer never had.

Expected: an existing PassionWave entry whose processors advertise
`api_provisioning=zero-psk` opens the same re-pair form as a reinstall
(media and light settings stay), and the ESPHome reauth requests of these two
processors are suppressed or closed after the re-pair. Regression test: a
config-flow test with an existing entry, the same pair hash and a zero-PSK
endpoint must reach `repair`, not `already_configured`.

Implemented for beta.13: the zeroconf step also opens the re-pair form when
the pair hash is unchanged but the display accepts the zero key
(`async_accepts_zero_key` in `pairing.py`); a paired knob refuses it and stays
`already_configured`. After a successful re-pair the ESPHome reauth requests
of both processors are closed. The form text names the reset. Tests:
`tests/test_passion_wave_config_flow.py` (reset knob reaches `repair`, paired
knob stays configured, only the two reauth requests are closed).

Confirmed on the office knob on 2026-12-19: after the Home Assistant restart
the `repair` form opened for the existing entry, the owner re-paired, player
and light stayed and both ESPHome requests were gone. What is left is
PW-HA-012 and PW-HA-013.

### PW-HA-012: Misleading ESPHome entries until the re-pair

Reported by the owner on 2026-12-19. After a factory reset Home Assistant
lists "... Bridge - ESPHome" and "... Display - ESPHome" next to the
PassionWave entry. They ask for a key the customer never had, and beta.13
closes them only after the re-pair.

Expected: the customer sees one PassionWave entry only. Close the two reauth
requests as soon as the `repair` form opens, and again when ESPHome opens
them anew while the re-pair is pending. Regression test: config-flow test
with both reauth flows open, only `repair` is left after the form opens.

Implemented for beta.14: `repair_watch.py` follows ESPHome's key requests,
closes the ones of our two processors (also their notice under "Repairs") and
opens the re-pair of the PassionWave entry. Tests:
`tests/test_passion_wave_repair_watch.py`, `tests/test_passion_wave_repair_flow.py`
(real flow manager). Open: one physical factory reset with beta.14.

### PW-HA-013: Fewer Home Assistant restarts, one version name

Requested by the owner on 2026-12-19; a restart stops the whole house for
about two minutes (measured twice: 2:00 and 1:57). Planned for beta.14:

- Integration, Bridge and S3 always carry the same version name (owner
  decision). Separate version numbers are not an option.
- The release notes and the release steps say whether Home Assistant has to
  restart. It does not when only the version number of the integration
  changed (beta.11 and beta.12): the integration then reads its version from
  the installed `manifest.json` instead of a constant that stays in memory.
  Changed Python code still needs one restart.
- The re-pair after a factory reset starts without a restart: the integration
  notices the rejected key of its own processors and opens `repair` itself.

Open: the Marketplace marks every integration update as "restart required";
check whether that hint can be avoided for a release without code changes.
Regression tests: version read from the manifest, same version in all parts,
re-pair offered from a rejected key without a new discovery.

Implemented for beta.14: `version.py` is the only source of the name and reads
`manifest.json`. It takes over a new name (every 15 minutes and before a
firmware update) while all other files are the ones Home Assistant started
with; with changed files the old name stays until the restart. Tests:
`tests/test_passion_wave_version.py`.

### PW-HA-014: "Ignore" on the re-pair card deletes the entry

Found on 2026-12-19 in the code of beta.13. The re-pair was offered as a
discovery card with the unique ID of the existing entry. Home Assistant
replaces an entry when a flow with its ID finishes, and "Ignore" finishes one:
the PassionWave entry with player, lights and approvals would be gone.

Implemented for beta.14: the re-pair is a reauth flow of the entry, which has
no "Ignore" button. Tests: `tests/test_passion_wave_config_flow.py`.

### PW-WEB-003: Wi-Fi setup hotspot gives no result and no way back

Reported by the owner on 2026-12-17 while setting up the office knob after
the reset. On the setup hotspot the customer chooses the home network; the
knob then leaves the hotspot and the phone stays on the network list without
any message whether the network was accepted or rejected.

Expected:

- The knob tries the home network while the hotspot stays on (AP and station
  at the same time). The page shows "Verbinde …", then either "Verbunden mit
  <Netz>" with the new address, or a clear error (password wrong, network not
  found, no address) and stays on the hotspot for another try.
- After a success the hotspot stays on for about a minute with a "Weiter zum
  Knopf" button. When the phone is back in the home network the page opens
  the knob's new address (polling the address, then navigating there).
- The knob display shows the same result and the new address, as a fallback
  when the phone's captive-portal window closes itself on leaving the
  hotspot (iOS and Android do this; then no page can redirect).

Regression tests: host test of the attempt states and error texts, a rule
test that the hotspot stays on until the result is shown, physically one
setup with a wrong and one with a correct password.

Implemented for beta.14: the knob names the reason (password, network not
found, no address) on the page and on its display. After a success the hotspot
stays on for 60 seconds; the page opens the new address as soon as it answers,
"Weiter zum Knopf" does the same by hand. Tests: `tests/wifi_core_test.cpp`,
`tests/test_v41_beta14.py`, `tests/web_page_test.mjs` (headless Chrome, mocked
knob). Physical check with a wrong and a correct password open.

### PW-WEB-004: Setup skips the operating mode

Reported by the owner on 2026-12-17 during the setup after the factory reset.
The step list on the start page marks "Betriebsart wählen" as done in every
case (`render()` in `web/index.html` adds `done` unconditionally). After a
reset the knob starts in the default mode Sonos Direkt, so the setup goes
straight to "Sonos-Lautsprecher wählen"; the choice itself is only in the
collapsed card "Betriebsart: … · ändern" further down.

Expected: after a fresh install or reset the mode is an explicit step. The
firmware reports whether the mode was chosen (`mode_chosen`, cleared by the
reset), the step stays open until then and opens the mode choice when tapped.
Regression tests: a rule test that the step is only done with `mode_chosen`,
and a firmware test that a reset clears it.

Implemented for beta.13: `mode_chosen` in the settings (`pw_catalog.h`),
reported by `/api/status`. Settings saved before beta.13 count as chosen, a
new or reset knob starts without it. The step is a link to the mode card,
which stays open until the choice; choosing the current mode confirms it
without a restart. Tests: `tests/test_v41_beta13.py`.

### PW-UI-012: Night mode defaults and display off on the power supply

Requested by the owner on 2026-12-17. Night mode is on by default, 20:00 to
07:00 at 5 %, also after a factory reset. The night brightness goes down to
1 %, in 1 % steps up to 5 % and in 5 % steps above (knob and web page). New
setting "Display aus am Netzteil" (web page and Home Assistant, 0 = never,
the default): on the power supply the display goes off after these minutes
without input, as on battery; touch or a turn wakes it, a timer or alarm
keeps it on, there is no deep sleep on the power supply.

Implemented for beta.13. The backlight is a 1 kHz LEDC output without gamma
correction, so 1 % is a real duty step; whether 1-4 % are still visible and
free of flicker on the panel is checked on the knob. Tests:
`tests/orbit_model_test.cpp` (defaults, steps, minimum),
`tests/test_v41_beta13.py` (defaults, web and HA plumbing, sleep rule).
Existing knobs keep a night setting the owner saved; only knobs that never
saved one, and reset knobs, get the new defaults.

### PW-UI-013: Bright clock background at night

Reported by the owner on 2026-12-18: with a day theme the clock has dark
digits on a bright ground, which still shines at night although the backlight
is down. Expected: inverted colours in the night window, light digits on a
dark ground.

Implemented for beta.13: while night mode is active the clock (standby page)
draws with the night palette of the chosen theme; layout, the other pages and
the chosen profile stay. The clock redraws when the window starts or ends.
Tests: `tests/orbit_model_test.cpp`, `tests/test_v41_beta13.py`. Physical
check on the knob open.

### PW-WEB-006: Website and manual described an earlier product

The site still spoke English, named the device RotaryKnob, explained HACS and
sent customers to GitHub. Rebuilt for 4.1.0 in German for Orbit, with one
source for the web manual and the PDF. A problem report becomes an issue in a
private repository; the customer only sees the ticket number. The site
validator rejects the old terms. Open: provider details and the form's key,
both entered by the owner.

### PW-UI-016: Labels on the weather page overlapped

Found on 2026-12-20 while checking the website pictures, which are drawn with
the same geometry as the display. "+3 h" lay on the day's rain amount and the
minimum touched the maximum in the row below the temperature. Both arc labels
now sit 20 degrees above the arc ends. Fixed for 4.1.0, covered by
`tests/test_v41_release.py`. Physical check open.

### PW-UI-015: Rain amount and profile name were cut off

Found on 2026-12-20 while drawing the manual from the firmware code. The rain
amount read "1,8…" in four of five themes and "Precision · Nacht" read
"Precision · Na…" in the profile list. The text boxes are now wide enough, a
long profile name uses the smaller font. Fixed for 4.1.0, covered by
`tests/test_v41_weather.py`. Physical check open.

### PW-UI-014: "Display aus am Netzteil" is unknown in Home Assistant

Found on 2026-12-19 on all three knobs with beta.13. The number shows
"unknown" after every start of the S3 until it is changed, the setting itself
is not affected. `display_off_usb_number` has `update_interval: never` and is
missing in the boot publish block of `rotaryknob-s3-ui-core.yaml`, next to
`display_dim_usb_number`. Regression test: every template number with
`update_interval: never` is published at boot.

Implemented for beta.14. Test: `tests/test_v41_beta14.py`. Check in Home
Assistant after the update open.

### PW-MEDIA-013: Playlist does not start while Spotify throttles

Reported by the owner on 2026-12-19 on Marco's knob: a playlist added by link
did not start. The knob and Home Assistant passed on the right ID and the
playlist is public. Music Assistant logged "Spotify rate limited the shared
client" for minutes and gave up ("asked to wait 70 seconds"). The knob stops
waiting after 32 s without a reason, and every further tap sends another
play request.

Expected: the knob names the reason ("Spotify ist gerade überlastet, bitte
später noch einmal"), and a second tap on the same entry does not send a new
request while one is pending. Regression tests: `tests/test_passion_wave_carousel.py`
(one pending start per entry, error text reaches the knob).

Implemented for beta.14: one pending start per entry, an answer with a reason
after at most 25 s ("Spotify überlastet" or "Start dauert länger"), before the
knob's 32 s watchdog. Tests: `tests/test_passion_wave_carousel.py`,
`tests/test_v41_beta14.py`. Physical check during a real Spotify limit open.

### PW-WEB-005: Take over playlists from another knob

Requested by the owner on 2026-12-19. The web page of a knob finds other
Orbit knobs in the network and takes over selected entries of their
catalog.

Plan: the S3 browses `_passionwave._tcp`, keeps the S3 processors and skips
itself. The parent chooses a knob, enters that knob's PIN and ticks the
entries. The S3 reads `/api/login` and `/api/catalog` of the other knob in a
task of its own (the web server task has only 4 KB of stack) and the choice
goes through the existing `/api/catalog/import`, which skips duplicates. The
other knob needs no new endpoint. The PIN is used once and never stored.
Regression tests: host test of the discovery filter, rule test that the PIN
is neither stored nor logged, page test for a partial choice.

Implemented for beta.14 (`esphome/pw_peers.h`, card "Von einem anderen Orbit
übernehmen"). Nothing is ticked at first, entries that exist already are
locked. Both knobs have to be awake and in the same network; mDNS does not
cross separate networks (VLAN). Tests: `tests/peers_core_test.cpp`,
`tests/test_v41_beta14.py`, `tests/web_page_test.mjs`. Physical check between
two knobs open.

### PW-LIGHT-004: WLED preset latency

Measured delay is dominated by WLED and stored preset transition time; the
empty-slot retry storm is fixed. Decide the desired transition policy and run
the remaining physical preset retest.

### PW-FW-008: ESPHome deprecations

Migrate `online_image`, `qspi_dbi` and announced build flags before their
removal release. They are warnings, not a current runtime failure.

### PW-HA-006: Weather source ownership

Move final weather-source selection from firmware configuration into the
PassionWave Config Entry.

### PW-HA-008: Radar and House depended on private scripts

Found on 2026-12-20 while writing the manual. In Music Assistant mode the
radar image came from a Pyscript in the owner's Home Assistant, so a customer
saw "Radar Timeout". The House page needs a floor plan image from another
script. For 4.1.0 the Bridge reads latitude and longitude of `zone.home` and
loads the DWD radar itself (a local script still wins), the headline says
"Regenradar" instead of "Kein Regen erwartet" without data, and House appears
only after Home Assistant has offered a floor plan. The shown distances now
match the map in both modes. Tests: `tests/test_v41_release.py`,
`tests/cover_url_test.cpp`. Physical check open.

Still open for 4.1.1: the weather comes from the fixed entity
`weather.forecast_home`. The manual tells customers with another entity name
how to rename it.

### PW-HA-007: Historical MQTT registry entries

The runtime is MQTT-free. Remove old registry entities only through an explicit
reviewed migration with user authorization.

### PW-MEDIA-014: Shuffle and "repeat title" do not work reliably

Reported by the owner on 2026-12-21. Fixed in the 4.1.1 beta; physical check on
a knob open in both modes. Knobs with the previous release keep the bug until
they update.

Direct Sonos mode: the two buttons have no function.

- `media_toggle_shuffle` and `media_toggle_repeat_one` only send the bridge
  action. The bridge is off in this mode and `media_route.h` has no command for
  the play mode, so the button changes its colour and the speaker gets nothing.
- `pw_sonos.h` never reads the mode (`GetTransportSettings`). The colour stays
  through new playlists, and changes in the Sonos app are not shown.

Music Assistant mode: the command is sent, but two cases go wrong.

- `presentation_state` falls back to the native Sonos player while the Music
  Assistant player is stale at "idle". Shuffle and repeat then also come from
  the native player, which does not know the queue modes. The button jumps back
  to off and the next tap sends "on" again, so it cannot be switched off.
- Starting a playlist leaves the modes of the previous one. Music Assistant
  (2.10.15 and 2.11.1 read) switches shuffle off only for media with its own
  order (album, podcast, audiobook) and never resets repeat. With "one" left
  over, a new playlist repeats its first title.

Fix:

- Sonos: `media_route::mode` hands the wish to the client. It reads the mode,
  sets the matching `SetPlayMode` value and shows what the speaker answers.
  The poll reads the mode every 5 s, so changes in the Sonos app appear.
  "Repeat all" from the app stays. For radio both buttons are greyed out.
- Music Assistant: shuffle and repeat come from the configured player
  (`broker.async_sync_runtime_state`). A playlist started on the knob or in the
  carousel switches shuffle and "repeat title" off first
  (`media.async_reset_play_modes`); "repeat all" stays.
- Both: a state sent before the tap was applied no longer switches the button
  back (`media_route::ModeHold`, at most 3 s).

Checked: all six play modes on a stopped Sonos speaker, host tests
`media_route` and `sonos_protocol`, integration tests `media_twin`,
`playback_result` and `carousel`, rules in `test_v41_modes.py`. Open on a knob,
in both modes: on, off, both together, new playlist, change from the app, radio,
and a tap while a large playlist is still being loaded.

### PW-UI-017: Display brightness below 10 % (next version)

Requested by the owner on 2026-12-20 after the 4.1.0 check on the office
knob. The normal brightness stops at 10 %: `orbit::brightness_minimum` on the
knob and in the Home Assistant number, and the range 10-100 in `pw_web.h`.
Only the night brightness goes down to 1 % (PW-UI-012). Planned: the same
range and steps for the normal brightness (1 % steps up to 5 %, 5 % steps
above), on the knob, the web page and in Home Assistant. Update the manual
chapter `site/manual/15-display.html` ("von 10 bis 100 Prozent") together
with it. Not part of 4.1.0; the 4.1.0 manual describes the current limits.

### PW-HA-015: Error log while the Bridge is away

Found on 2026-12-20. While the Bridge of a paired knob is offline, every
change of a configured light or the player logs "Task exception was never
retrieved" (401 entries in eleven hours): the tasks around
`_async_push_runtime_snapshot` in `__init__.py` do not catch
`HomeAssistantError`. No function is lost; the state is sent again after the
reconnect. Planned: catch it in one place and log once per outage. Also
replace `device_registry.async_get_device` in `device_link.py` (removed in
Home Assistant 2027.8).

### PW-FW-010: Bridge without Wi-Fi after an empty battery (unclear)

Seen once on 2026-12-20. The battery of the office knob was empty, then the
knob was plugged into a Mac. The S3 answered after ten seconds, the Bridge
was still missing after more than five minutes and came back with the reset
caused by opening its serial port. Possible causes: the serial chip held the
Bridge in reset or boot mode (only on a computer), or the Bridge did not start
after the empty battery (would also affect customers). Check: empty the
battery, connect a plain power supply, watch the Bridge.

## Evidence update rule

For each test record device, wall-clock time, installed integration/S3/Bridge
versions, selected player, expected result and whether evidence was automated,
remotely observed or physically observed. Move completed detail to the archive
when closing an issue; keep this file short and actionable.
