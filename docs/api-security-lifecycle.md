# ESPHome API security lifecycle

## Decision

An unencrypted ESPHome Native API is acceptable only in the short-lived public
factory-onboarding state. It is not the target configuration for an installed
RotaryKnob.

The customer Marketplace workflow requires Home Assistant 2026.11 or newer. The existing ESPHome security lifecycle is:

1. enter the product name in the web installer and flash the credential-free
   factory images. The browser writes the same name and random SHA-256 setup
   identifier into a dedicated data sector on each processor;
2. provision Wi-Fi locally with Improv Serial;
3. install PassionWave and select the RotaryKnob once using the name and short
   setup ID. PassionWave matches the two announced roles by their full setup ID;
4. let PassionWave generate and provision one unique 32-byte API encryption
   key for each processor over the zero-PSK Noise provisioning connection and
   create the matching ESPHome entries;
5. let each processor persist its key and close its provisioning window;
6. use encrypted Native API for all later Home Assistant connections;
7. install an authenticated managed update profile that keeps the provisioned
   API key from NVS before treating the device as fully commissioned.

Factory and managed firmware share the same versioned S3 and ESP32 cores. They
are deployment profiles, not separate product revisions.

The setup ID is public discovery metadata and stays in the dedicated sector
through OTA updates. It is separate from the independent API keys. The local
browser prepares the sector and leaves the qualified firmware download intact.
The standard bootloader and OTA application offsets are the same in both factory
and managed partition layouts.

## Why the factory image starts without a key

A public binary cannot contain a private, per-installation key. A shared key in
all shipped images would be public and would not authenticate an individual
device. Conversely, a random key compiled into a public binary would be unknown
to the buyer and reproduce the unwanted Home Assistant encryption-key prompt.

ESPHome 2026.7 supports an `api.encryption` block without a compiled key and
the encrypted zero-PSK Noise provisioning path. PassionWave connects through
that path, generates a random per-endpoint key, installs it on the controller
and passes the same key to the official Home Assistant ESPHome config flow.
The customer neither sees nor copies the key.

The provisioning window is limited to 20 minutes. If it expires before
adoption, a physical reset or power cycle reopens it. The public factory image
still has a fixed fallback access-point password and unauthenticated ESPHome
OTA. API provisioning therefore removes the customer-visible encryption-key
step, but does not by itself make the public factory profile a final managed
deployment.

A knob in Sonos Direkt mode is never adopted, so every power-on opens the
window again and any client on the Wi-Fi can connect with the public zero key.
API actions that change the knob (`pw_set_parent_pin`, `pw_catalog_import`)
therefore act only when a real key is installed; a child with a laptop must
not get past the parent PIN this way. The parent PIN itself, its recovery code
and why there is no shared backup key are described in
`docs/v41-progress-log.md` (step 29).

## Managed profile requirements

One physical RotaryKnob contains two chips with independent network endpoints
and therefore needs two distinct API keys:

```text
One RotaryKnob
├── S3/display API key
└── ESP32/bridge API key
```

Additional RotaryKnobs repeat this two-endpoint model. Every installation still
uses only two firmware roles: one common S3 core and one common ESP32 core.
Small private device overlays provide the hostname, friendly name, Wi-Fi
credentials, OTA password and installation-specific Home Assistant targets.
The API key is never a build substitution: every later image declares
`api.encryption` without `key`, so ESPHome keeps using the endpoint-specific
key provisioned into NVS.

Keys must never be committed, copied into release binaries, printed in
diagnostics or shared between customers. The public `secrets.example.yaml`
contains placeholders only.

Every endpoint must retain its own provisioned Native API key across later OTA
updates. A profile count or shared build source does not imply a shared key.
Before rotating any existing installation key, verify both independent serial
recovery paths and the exact endpoint identity to avoid an unknown-key lockout.

## Migration without losing access

API encryption and the Home Assistant config entry are paired once during
onboarding. Later OTA updates must not rotate or replace that key:

1. build both managed profiles from the same release;
2. verify that their `api.encryption` blocks contain no compiled `key`;
3. update the Bridge first and verify its encrypted Native API plus UART link;
4. update the S3 and verify its encrypted Native API;
5. run the light, media, radar and floorplan smoke tests;
6. for a multi-device installation, repeat the same role images for each
   additional physical RotaryKnob.

Compiling a repository-wide API key into an update image breaks the existing HA
pairing and is forbidden. A wrong or lost provisioned key does not brick the
board, but recovery then requires USB or another still-authorized update path.

## Responsiveness

API encryption stays enabled in the managed performance profile. The local UI
and rotary handling do not wait for Home Assistant round trips. Existing
latency measurements already include encrypted Native API traffic; removing
encryption is therefore not an accepted latency optimization.

## Current project state

- Public `factory-s3.yaml` and `factory-esp32.yaml`: keyless at build time, with
  a 20-minute ESPHome provisioning window and automatic per-endpoint API key
  creation by the PassionWave integration.
- Every private Managed entrypoint: encrypted Native API using the key already
  retained in NVS, plus password-protected OTA through one shared Managed
  deployment layer.
- Installed production pair: migrated to encrypted Managed profiles on
  2026-07-27.
- Installed second pair: encrypted; the consolidated profiles retain its
  stable hostnames and use the same Managed transport policy.
- New endpoints receive individual keys automatically during onboarding.

References:

- [ESPHome security best practices](https://esphome.io/guides/security_best_practices/)
- [ESPHome Native API encryption](https://esphome.io/components/api/)
