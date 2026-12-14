#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Runs ubusd and rpcd with the plugin, issues concurrent "bg" and "fork" calls, and reports
# whether rpcd survived. Usage: repro.sh [seconds] [parallel clients]
secs=${1:-30} par=${2:-8} sock=/var/run/ubus.sock
mkdir -p /usr/libexec/rpcd /var/run
install -m 755 /p/repro/plugin /usr/libexec/rpcd/crash
export ASAN_OPTIONS=halt_on_error=1:detect_leaks=0
ubusd -s $sock &
sleep 0.5
rpcd -s $sock 2>/tmp/rpcd.log &
rpcd=$!
sleep 1
ubus -s $sock list crash >/dev/null || { echo "plugin not registered"; cat /tmp/rpcd.log; exit 2; }
end=$(($(date +%s) + secs))
worker() {
	while [ "$(date +%s)" -lt "$end" ] && kill -0 $rpcd 2>/dev/null; do
		ubus -s $sock call crash "$1" >/dev/null 2>&1
	done
}
i=0 w=
while [ $i -lt "$par" ]; do
	if [ $((i % 2)) = 0 ]; then worker bg & else worker fork & fi
	w="$w $!" i=$((i + 1))
done
wait $w
sleep 1
if kill -0 $rpcd 2>/dev/null && ! grep -q ERROR /tmp/rpcd.log; then
	echo "PASS: rpcd alive after ${secs}s with $par clients"
	exit 0
fi
echo "FAIL: rpcd died"
grep -A20 -m1 "ERROR: AddressSanitizer" /tmp/rpcd.log || tail -20 /tmp/rpcd.log
exit 1
