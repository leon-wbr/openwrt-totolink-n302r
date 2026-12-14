#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the VM. usage: repro.sh MODE   MODE=full (bg+fork clients, as in pr-body.md) or fork (control)
MODE=${1:-full}
echo 1 > /proc/sys/debug/exception-trace
logread -f -e 'rpcd' > /tmp/rpcd-log.$$ &
LR=$!
mkdir -p /usr/libexec/rpcd
cat > /usr/libexec/rpcd/crash <<'EOF'
#!/bin/sh
case $1 in
list) echo '{"fork":{},"bg":{}}' ;;
call)
	case $2 in
	fork) awk 'BEGIN { printf "{\"n\":%d}\n", 42 }' ;;
	bg) (sleep 1; echo late) & echo '{}' ;;
	esac
	;;
esac
EOF
chmod 755 /usr/libexec/rpcd/crash
/etc/init.d/rpcd restart; sleep 1
P0=$(pidof rpcd)
echo "pid before: $P0"
for i in 1 2 3 4; do
	if [ "$MODE" = full ]; then
		(while :; do ubus call crash bg >/dev/null 2>&1; done) &
	else
		(while :; do ubus call crash fork >/dev/null 2>&1; done) &
	fi
	(while :; do ubus call crash fork >/dev/null 2>&1; done) &
done
L=$P0
for t in $(seq 1 60); do
	sleep 1
	P=$(pidof rpcd)
	if [ "$P" != "$L" ]; then echo "pid changed at ${t}s: '$P'"; L=$P; fi
done
echo "pid after 60s: $(pidof rpcd)"
kill $(jobs -p) 2>/dev/null
sleep 2
killall -q sleep
echo "--- logread (this run)"
grep -i -E 'rpcd|segfault|crash' /tmp/rpcd-log.$$ | head -n 20
rm -f /tmp/rpcd-log.$$
