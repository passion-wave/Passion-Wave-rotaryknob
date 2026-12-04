#!/usr/bin/env bash
# The development image uses the pinned toolchain and a persistent incremental
# build directory. It does not use or modify release artifacts.
# PW_HIL_PROFILE selects another USB lab profile with the same build path.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
source tools/release-toolchain.env
cache="${PW_HIL_CACHE:-$root/.esphome_cache/linux-amd64}"
mkdir -p "$cache/esphome" "$cache/ccache" "$root/esphome/.esphome"
exec docker run --rm --platform "$ESPHOME_PLATFORM_DEFAULT" \
  -v "$root:/config" -v "$cache/esphome:/root/.cache/esphome" \
  -v "$cache/ccache:/root/.ccache" -e IDF_CCACHE_ENABLE=1 -e CCACHE_DIR=/root/.ccache \
  -e ESPHOME_COMPILE_PROCESS_LIMIT="${PW_HIL_JOBS:-4}" \
  "$ESPHOME_IMAGE_DEFAULT" "${1:-compile}" "/config/esphome/${2:-${PW_HIL_PROFILE:-hil-s3.yaml}}"
