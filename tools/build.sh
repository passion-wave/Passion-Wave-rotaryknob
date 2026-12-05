#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/esphome-common.sh" "${1:-scrollwheel_JC3636K518C.yaml}"

# Deterministic builds keep ESP-IDF in /root/.cache, interactive builds in
# /config/.esphome. A CMake cache from the other mode aborts the compile
# ("run idf.py fullclean"), so drop only that cache, never the sources.
cmake_cache="${BUILD_DIR}/build/CMakeCache.txt"
if [[ -f "${cmake_cache}" ]] && grep -q "/idf/penvs/" "${cmake_cache}"; then
  if [[ -n "${SOURCE_DATE_EPOCH:-}" ]]; then want="/root/.cache/esphome/idf/penvs/"; else want="/.esphome/idf/penvs/"; fi
  if ! grep -q "${want}" "${cmake_cache}"; then
    echo "Resetting CMake cache from the other ESP-IDF environment: ${BUILD_DIR}/build"
    rm -rf "${BUILD_DIR}/build"
  fi
fi

docker_esphome compile "/config/${CONFIG_FILE}"
FACTORY_BIN="$(factory_bin)"

echo
echo "Build artifact:"
echo "  ${FACTORY_BIN}"
