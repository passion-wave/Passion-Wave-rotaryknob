#!/usr/bin/env bash
# Build the 4.1 lab image and print only errors, warnings from 4.1 files and
# the memory summary (token-saving repeat). Full log: .hil/build/v41-build.log
#   tools/v41-build.sh [profile]   default hil-sonos-s3.yaml
set -uo pipefail
cd "$(dirname "$0")/.."
profile="${1:-hil-sonos-s3.yaml}"
log=.hil/build/v41-build.log
mkdir -p .hil/build
python3 tools/build-web-ui.py >/dev/null || exit 1
PW_HIL_PROFILE="$profile" .hil/venv/bin/python -m tools.hil build >"$log" 2>&1
rc=$?
clog="$(ls -td .hil/runs/*-build | head -1)/compile.log"
# Compiler output has colour codes and progress lines; join each diagnostic.
sed 's/\x1b\[K/\n/g; s/\x1b\[[0-9;]*m//g' "$clog" | tr -s ' ' |
  awk '/^\/config\/esphome\/[^ ]+:[0-9]+:[0-9]+:/{loc=$0; getline; getline; msg=$0; getline; msg=msg $0; getline; msg=msg $0; getline; msg=msg $0; print loc " " msg}' |
  grep -E "error|warning: .*(pw_|v41)" | sort -u | head -25
sed 's/\x1b\[K/\n/g; s/\x1b\[[0-9;]*m//g' "$clog" | grep -E "undefined reference|Error:|ERROR " | sort -u | head -10
sed 's/\x1b\[K/\n/g' "$clog" | grep -E "^(RAM|Flash):" | tail -2
tail -2 "$log"
echo "build exit $rc (log $log)"
exit $rc
