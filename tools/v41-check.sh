#!/usr/bin/env bash
# 4.1 fast checks in one call (token-saving repeat): host C++ tests, Python
# rule tests and the HA integration tests touched by 4.1. Prints one line per
# gate and the failing output only.
#   tools/v41-check.sh            all gates
#   tools/v41-check.sh host       C++ host tests only
set -uo pipefail
cd "$(dirname "$0")/.."
scope="${1:-all}"
out="$(mktemp -d)"
status=0
gate() {  # name, command...
  local name="$1"; shift
  if "$@" >"$out/$name.log" 2>&1; then echo "PASS $name"; else echo "FAIL $name ($out/$name.log)"; tail -20 "$out/$name.log"; status=1; fi
}
host_cpp() {
  for t in sonos_protocol catalog_core web_api recovery orbit_model carousel_core cover_url taps wifi_core reset_core peers_core media_route; do
    [[ -f "tests/${t}_test.cpp" ]] || continue
    c++ -std=c++17 -Wall -Wextra -Werror -o "$out/$t" "tests/${t}_test.cpp" && "$out/$t" tests/fixtures/catalog | grep -qx OK || return 1
  done
}
gate host-cpp host_cpp
gate firmware-rules python3 -m unittest -q tests/test_v41_*.py
if [[ "$scope" == all ]]; then
  [[ -f tools/build-web-ui.py ]] && gate web-ui python3 tools/build-web-ui.py --check
  tests=()
  for t in catalog media_allowlist media media_twin playback_result config_flow v41 carousel photos; do
    [[ -f "tests/test_passion_wave_$t.py" ]] && tests+=("tests/test_passion_wave_$t.py")
  done
  gate ha-tests tools/test-ha-integration.sh ghcr.io/home-assistant/home-assistant:2026.11.2 "${tests[@]}"
fi
exit $status
