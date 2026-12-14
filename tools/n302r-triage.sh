#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# After U4, over a LAN cable (Mac at 192.168.1.100/24): which state is the N302R in?
#   tools/n302r-triage.sh            probe .1 and .6 without logging in (a login can disarm the parachute)
#   tools/n302r-triage.sh logs       our image is up: ssh with the pinned key, save dmesg, para.log & co.
#   tools/n302r-triage.sh recover    download mode: TFTP backup/recovery-cr6c-r6cr.bin to 192.168.1.6 (N302R_RECOVERY_SHA256=its sha256)
set -u
cd "$(dirname "$0")/.." || exit 1
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
HOSTS=router/u4_known_hosts
KEY=$HOME/.ssh/tt-n302r
REC=$MAIN/backup/recovery-cr6c-r6cr.bin
REC_SHA=${N302R_RECOVERY_SHA256:-}  # recorded when the recovery file was made from the unit's backup
OUT=${N302R_OUT:-$MAIN/out/n302r-triage}
R=${N302R_IP:-192.168.1.1} D=${N302R_DL:-192.168.1.6} TP=${N302R_TFTP_PORT:-69}

say() { printf '%s\n' "$*"; }
yes_no() { "$@" >/dev/null 2>&1 && echo yes || echo no; }
arp_known() { arp -n "$1" 2>/dev/null | grep -qE '([0-9a-f]{1,2}:){5}'; }
tftp_answers() {  # a read request for a missing file: the bootloader's TFTP server answers DATA or ERROR
	python3 -I - "$1" "$TP" <<-'EOF'
	import socket, sys
	s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
	s.settimeout(3)
	s.sendto(b"\0\1triage-probe\0octet\0", (sys.argv[1], int(sys.argv[2])))
	try:
	    msg, _ = s.recvfrom(1024)
	except OSError:
	    sys.exit(1)
	sys.exit(0 if msg[:2] in (b"\0\3", b"\0\5") else 1)
	EOF
}

probe() {
	if ifconfig | grep -q 'inet 192\.168\.1\.'; then
		say "mac:   $(ifconfig | grep -o 'inet 192\.168\.1\.[0-9]*' | head -1)"
	else
		say "mac:   no 192.168.1.x address on any interface; do the Setup step first"
		return 2
	fi
	local p1 p6 ssh22 key boa t6
	p1=$(yes_no ping -c 2 -t 4 "$R")
	ssh22=$(yes_no nc -z -G 3 "$R" 22)
	key=none
	if [ "$ssh22" = yes ]; then
		if ssh-keyscan -T 4 -t ed25519 "$R" 2>/dev/null | awk '{print $2, $3}' | grep -qxF "$(awk '{print $2, $3}' $HOSTS)"; then
			key=ours
		else
			key=other
		fi
	fi
	boa=$(curl -s -m 4 -o /dev/null -D - "http://$R/" 2>/dev/null | grep -qi '^Server: Boa' && echo yes || echo no)
	p6=$(yes_no ping -c 2 -t 4 "$D")
	t6=$(yes_no tftp_answers "$D")
	arp_known "$R" && a1=yes || a1=no
	arp_known "$D" && a6=yes || a6=no
	say "$R  arp=$a1 ping=$p1 ssh=$ssh22 hostkey=$key boa-web=$boa"
	say "$D  arp=$a6 ping=$p6 tftp=$t6"
	say ""
	if [ "$key" = ours ]; then
		say "CASE A: our image is running. Run: tools/n302r-triage.sh logs   (before anything else)"
	elif [ "$boa" = yes ]; then
		say "CASE S: the stock firmware answers (Boa). The write never happened or is still running: don't power-cycle."
	elif [ "$t6" = yes ] || [ "$a6" = yes ] || [ "$p6" = yes ]; then
		say "CASE D: bootloader download mode. Run: tools/n302r-triage.sh recover"
	elif [ "$a1" = yes ] || [ "$p1" = yes ]; then
		say "CASE ?: something is on $R but neither our ssh nor Boa answer. Wait 2 min, probe again, then see the page."
	else
		say "CASE N: nothing answers. Power-cycle once, wait 3 min, probe again; still nothing means UART (see the page)."
	fi
}

logs() {
	mkdir -p "$OUT"
	local f
	f=$OUT/logs-$(date +%Y%m%d-%H%M%S).txt
	ssh -i "$KEY" -o UserKnownHostsFile=$HOSTS -o StrictHostKeyChecking=yes -o ConnectTimeout=5 root@"$R" \
		'for c in "cat /proc/version /proc/uptime /proc/cmdline" "para status" "cat /tmp/para.log" "cat /tmp/dropbear.log" \
		"dmesg" "lsmod" "ifconfig -a" "brctl show" "cat /proc/interrupts" "cat /proc/mtd" "ps" "free" \
		"iwpriv wlan0 get_mib ssid" "iwpriv wlan0 get_mib channel"; do echo "=== $c"; sh -c "$c" 2>&1; done' |
		grep -viE 'passphrase|psk' >"$f"
	say "saved $f ($(wc -l <"$f") lines)"
	grep -E '^=== para status' -A2 "$f"
}

recover() {
	[ -f "$REC" ] || { say "missing $REC"; return 1; }
	[ -n "$REC_SHA" ] || { say "set N302R_RECOVERY_SHA256 to the recovery file's recorded sha256"; return 1; }
	[ "$(shasum -a 256 "$REC" | cut -d' ' -f1)" = "$REC_SHA" ] || { say "$REC: wrong sha256, not sending it"; return 1; }
	tftp_answers "$D" || say "warning: no TFTP answer to the probe from $D; trying the upload anyway"
	say "sending $(basename "$REC") to $D (about 6000 blocks); then the bootloader burns it and reboots: don't power off"
	python3 -I - "$PWD/tests/emu" "$REC" "$D" "$TP" <<-'EOF' || return 1
	import sys
	sys.path.insert(0, sys.argv[1])
	import emu
	emu.tftp_put(open(sys.argv[2], "rb").read(), host=sys.argv[3], port=int(sys.argv[4]), timeout=300)
	print("TFTP upload OK")
	EOF
	say "now wait about 3 minutes, then: tools/n302r-triage.sh   (expect CASE S: stock is back)"
}

case "${1:-probe}" in
probe) probe ;;
logs) logs ;;
recover) recover ;;
*) say "usage: $0 [probe|logs|recover]"; exit 2 ;;
esac
