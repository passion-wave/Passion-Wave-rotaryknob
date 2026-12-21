#!/usr/bin/env bash
# Updates a knob over the network with ready-made public binaries, without a
# build: ESPHome native OTA (port 3232, no password in the public firmware).
#
#   tools/ota-push.sh [--bridge HOST] [--display HOST] DIR VERSION
#
# DIR holds s3/ and esp32/ with passion-wave-rotaryknob-<family>-VERSION.ota.bin,
# for example release/public or Passion-Wave-web/firmware/rotaryknob.
# The Bridge goes first and must answer on its API port again before the display
# follows, so both never run different versions for long. Also works for a
# downgrade (rollback test). Runs the digest-pinned ESPHome image.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/release-toolchain.env"
IMAGE="${ESPHOME_IMAGE:-${ESPHOME_IMAGE_DEFAULT}}"
PLATFORM="${ESPHOME_PLATFORM:-${ESPHOME_PLATFORM_DEFAULT}}"

usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
BRIDGE="" DISPLAY_HOST=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bridge) BRIDGE="$2"; shift 2 ;;
    --display) DISPLAY_HOST="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) break ;;
  esac
done
[[ $# -eq 2 && -n "${BRIDGE}${DISPLAY_HOST}" ]] || usage
DIR="$(cd "$1" && pwd)" VERSION="$2"

push() {  # push HOST FAMILY
  local file="$2/passion-wave-rotaryknob-$2-${VERSION}.ota.bin"
  [[ -f "${DIR}/${file}" ]] || { echo "Fehlt: ${DIR}/${file}" >&2; exit 1; }
  echo "==> $(date +%T) ${file} -> $1"
  set +e
  docker run --rm --platform "${PLATFORM}" -v "${DIR}:/pub:ro" --entrypoint python3 "${IMAGE}" -c '
import logging, pathlib, sys
from esphome import espota2
logging.basicConfig(level=logging.WARNING)
code, _ = espota2.run_ota([sys.argv[1]], 3232, "", pathlib.Path(sys.argv[2]))
print("==> OTA erfolgreich" if code == 0 else "==> OTA fehlgeschlagen")
sys.exit(code)' "$1" "/pub/${file}" 2>&1 | tr '\r' '\n' | grep -vE '^\s*$|Uploading: \['
  local code="${PIPESTATUS[0]}"
  set -e
  [[ "${code}" -eq 0 ]] || { echo "OTA auf $1 fehlgeschlagen" >&2; exit 1; }
}

wait_for() {  # wait_for LABEL COMMAND...
  local label="$1"; shift
  for _ in $(seq 60); do "$@" >/dev/null 2>&1 && { echo "==> $(date +%T) ${label} ist wieder da"; return; }; sleep 2; done
  echo "${label} meldet sich nach 2 Minuten nicht" >&2; exit 1
}

if [[ -n "${BRIDGE}" ]]; then
  push "${BRIDGE}" esp32
  sleep 3; wait_for "Bridge" nc -z -G 2 "${BRIDGE}" 6053
  [[ -n "${DISPLAY_HOST}" ]] && sleep 10  # Bridge finishes its own start first
fi
if [[ -n "${DISPLAY_HOST}" ]]; then
  push "${DISPLAY_HOST}" s3
  sleep 3; wait_for "Display" curl -fsS -m 3 "http://${DISPLAY_HOST}/api/status"
fi
