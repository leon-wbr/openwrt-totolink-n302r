#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# T-emu-7 in parallel QEMU shards, each on its own ports (EMU_PORT_BASE) and run dirs; un-niced, since the parachute's
# timings are part of what's tested. Logs in $LOGS/t7-<n>.log; a failing test is rerun alone (serially) once.
#   LOGS=dir tests/emu/shards.sh "a b c d w s" "e f g_led h i" "g_overlay j k l m" "n o p r"
set -uo pipefail
cd "$(dirname "$0")/../.."
LOGS=${LOGS:?LOGS=dir}; mkdir -p "$LOGS"
run() {   # log, port base, test letters
  local log=$1 port=$2; shift 2
  EMU_PORT_BASE=$port python3 -I -m unittest discover -v -s tests/emu -t . -p emu_tests.py \
    $(for t in "$@"; do echo "-k T7_openwrt.test_${t}_"; done) >"$log" 2>&1
}
i=0
for s in "$@"; do
  i=$((i + 1)); run "$LOGS/t7-$i.log" $((12000 + i * 100)) $s &
done
wait
failed=$(grep -hE '^(FAIL|ERROR): test_' "$LOGS"/t7-[0-9]*.log | sed -E 's/^[A-Z]+: test_([a-z]+(_led|_overlay)?)_.*/\1/' | sort -u)
for t in $failed; do
  run "$LOGS/t7-rerun-$t.log" 12900 "$t" && echo "rerun $t: ok" || echo "rerun $t: FAILED"
done
grep -hE '^Ran|^OK|^FAILED' "$LOGS"/t7-*.log
grep -hE ' \.\.\. (ok|FAIL|ERROR|skipped)' "$LOGS"/t7-*.log | sed -E 's/^.*\.\.\. //' | sort | uniq -c
