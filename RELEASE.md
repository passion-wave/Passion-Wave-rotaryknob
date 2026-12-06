# Firmware and integration 4.1.0-beta.1

Release summary: PIN recovery code and Home Assistant PIN reset, paired-only knob actions, installer setup identity

## Repository scope

- Role: S3, Bridge and Home Assistant implementation.
- Runtime/channel metadata: `VERSION` and the Control release contract.
- OIDs, toolchain digests, gate durations and payload hashes: generated release receipt.

## Customer-visible delta (since 4.1.0-alpha.1)

- Parent PIN recovery code: shown once when the first PIN is set; “PIN
  vergessen?” on the sign-in page resets the PIN with it and keeps settings
  and approvals. Five wrong codes lock for 15 minutes. Knobs set up with
  4.1.0-alpha.1 create their code under Gerät → Eltern-PIN.
- Music Assistant mode: PassionWave → Configure → “Eltern-PIN neu setzen”.
- Knob actions from Home Assistant (`pw_set_parent_pin`, `pw_catalog_import`)
  act only on a paired knob. In 4.1.0-alpha.1 an unpaired knob accepted a
  catalog import during the 20-minute provisioning window without a key.
- PassionWave options open with a menu (assignment or parent PIN).
- Website installer (deployed independently of this candidate): one setup
  identity for both processors again, so PassionWave finds a knob installed
  from the website.

## Automated evidence

Run the channel pipeline and attach the resulting receipt. Do not paste or
manually transcribe checksums; promotion verifies the receipt bytes directly.

## Manual acceptance

Record only directly observed clean-install, update, rollback and physical UI
results required by the selected channel. Remote entity state is not visual
evidence.
