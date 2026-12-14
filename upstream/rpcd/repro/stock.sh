#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# The same calls against a stock OpenWrt rootfs (its own ubusd, rpcd and BusyBox), no sanitizer.
# Usage: stock.sh [seconds] [parallel clients] [method for half the clients: bg, or fork as the control]
secs=${1:-60} par=${2:-8} bg=${3:-bg}
mkdir -p /var/run /var/lock /tmp/run /usr/libexec/rpcd
cp /p/repro/plugin /usr/libexec/rpcd/crash && chmod 755 /usr/libexec/rpcd/crash
ubusd &
sleep 1
rpcd &
rpcd=$!
sleep 1
ubus list crash >/dev/null || { echo "plugin not registered"; exit 2; }
echo "$(apk list --installed rpcd 2>/dev/null), pid $rpcd"
end=$(($(date +%s) + secs))
worker() {
	while [ "$(date +%s)" -lt "$end" ] && kill -0 $rpcd 2>/dev/null; do
		ubus call crash "$1" >/dev/null 2>&1
	done
}
i=0 w=
while [ $i -lt "$par" ]; do
	if [ $((i % 2)) = 0 ]; then worker $bg & else worker fork & fi
	w="$w $!" i=$((i + 1))
done
wait $w
sleep 1
if kill -0 $rpcd 2>/dev/null; then
	echo "PASS: rpcd alive after ${secs}s with $par clients"
	exit 0
fi
wait $rpcd
echo "FAIL: rpcd died after $(($(date +%s) - end + secs))s, exit status $?"
exit 1
