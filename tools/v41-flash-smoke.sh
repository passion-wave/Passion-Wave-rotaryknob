#!/usr/bin/env bash
# Flash the last lab build, capture the boot log, run the silent smoke test and
# decode any crash backtrace (token-saving repeat). Prints only the summary.
#   tools/v41-flash-smoke.sh [--no-flash] [log-seconds]
set -uo pipefail
cd "$(dirname "$0")/.."
flash=1; [[ "${1:-}" == --no-flash ]] && { flash=0; shift; }
secs="${1:-60}"
if (( flash )); then
  PW_HIL_PROFILE=hil-sonos-s3.yaml .hil/venv/bin/python -m tools.hil flash 2>&1 | grep -E '"sha256"|"ok": false' | head -2
fi
.hil/venv/bin/python -m tools.hil logs --seconds "$secs" >/dev/null 2>&1 &
logs_pid=$!
sleep 2
(( flash )) || .hil/venv/bin/python -m tools.hil reset >/dev/null 2>&1
python3 tools/v41-smoke.py
wait $logs_pid
run="$(ls -td .hil/runs/*-logs | head -1)"
grep -a -E "pw41|pw_web|pw_catalog|\[E\]|abort\(\)|Guru|panic" "$run/logs.txt" | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-160 | sort | uniq -c | sort -rn | head -12
bt="$(grep -a -m1 '^Backtrace' "$run/logs.txt" | sed 's/Backtrace://' | tr ' ' '\n' | cut -d: -f1 | tr '\n' ' ')"
if [[ -n "${bt// /}" ]]; then
  echo "CRASH backtrace:"
  ~/.espressif/tools/xtensa-esp-elf/esp-14.2.0_20241119/xtensa-esp-elf/bin/xtensa-esp32s3-elf-addr2line -pfC \
    -e esphome/.esphome/build/passion_wave_hil_s3/build/firmware.elf $bt | grep -v "^??" | sed 's#/IDF_BUILD/../src/##; s# at /TOOLCHAIN.*##' | cut -c1-150 | head -12
fi
.hil/venv/bin/python -m tools.hil state 2>/dev/null | python3 -c "import json,sys;d=json.load(sys.stdin);print('heap free',d['heap'],'min',d['heap_min'],'psram',d['psram'],'uptime',d['ms']//1000,'s reset',d['reset'])" || echo "heap: state unavailable"
echo "log: $run/logs.txt"
