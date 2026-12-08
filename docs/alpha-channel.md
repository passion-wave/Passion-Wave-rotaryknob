# Alpha mode: fast iterations on the own test knob

Alpha mode is the development loop between two betas. It builds locally,
flashes the own RotaryKnob directly over ESPHome OTA in the LAN and copies the
integration into the Home Assistant configuration. It never publishes anything.
Beta and production always run through `Passion-Wave-control/tools/release`
(pin, CI candidate, receipt, asset release, Marketplace, logical device update).

## Use

```
tools/alpha check            host, rule and HA integration tests (one line)
tools/alpha s3               build the S3 as x.y.z-alpha.0+devN, OTA, verify
tools/alpha bridge           the same for the Bridge
tools/alpha both             Bridge, then S3
tools/alpha ha               copy custom_components/passion_wave into HA
tools/alpha all              check + both + ha
tools/alpha status           versions on the knob
```

Every step prints one line (`PASS build+ota-s3 212s`). On failure it prints
the first error lines and the log path under `.hil/alpha/`. The OTA step
announces itself with `OTA <chip> -> <host> mit <version>`.

Local settings live in the untracked `.hil/alpha.env`:

```
S3_HOST=<S3 address>
BRIDGE_HOST=<Bridge address>
HA_CONFIG=/Volumes/config
```

## Rules

- Dev versions are `x.y.z-alpha.0+devN`. The knob and Home Assistant read them
  as alpha.0, below every official alpha, beta and release, so the next
  official update always takes the knob back to a released state.
- The script refuses `main`, `release/*` and the targets `beta`, `prod`,
  `release`.
- A sleeping S3 is not reachable: turn on "Wach halten" first.
- Python changes to the integration need a Home Assistant restart after
  `tools/alpha ha`.
- Audible tests on a speaker still need the owner's go.
