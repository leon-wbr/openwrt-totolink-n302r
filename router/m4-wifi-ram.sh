#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# M4 RAM test (docs/m4-wifi-ram-test.md), steps 4-7, on the UART shell of a RAM-booted 6.18 (not the stock firmware:
# tt's allow-list doesn't apply here). Writes no flash. Each step ends in a PASS or FAIL line.
#   sh m4-wifi-ram.sh 4    insmod, stock SSID/channel with encryption off: the Mac should see the beacon
#   sh m4-wifi-ram.sh 5    + the H601 calibration (hwaddr, TX power, xcap, ther, regdomain)
#   sh m4-wifi-ram.sh 6    + WPA2-PSK as stock; asks for the passphrase (paste from `tools/m4_wifi.py psk`), then
#                          waits up to 3 min for a client to associate and take a DHCP lease
#   sh m4-wifi-ram.sh 7    on the OpenWrt RAM image: `wifi up` from /etc/config/wireless (wifi-rtl8192cd)
#   sh m4-wifi-ram.sh all  4, 5 and 6 in one go
# The set_mib lines come from tools/m4_wifi.py mib (calibration first, then the AP settings), with no password.
KO=${KO:-/lib/modules/8192cd.ko}
MIB=${MIB:-/etc/m4-wifi.mib}
IF=wlan0

pass() { echo "PASS step $1: $2"; }
fail() { echo "FAIL step $1: $2"; exit 1; }
mibs() { grep -E "$@" "$MIB" | while IFS= read -r l; do iwpriv $IF set_mib "$l" >/dev/null || echo "set_mib $l failed"; done; }
calib='^(hwaddr|pwr|regdomain|led_type|xcap|ther)='

step4() {
	[ -f "$KO" ] && [ -f "$MIB" ] || fail 4 "need $KO and $MIB"
	id=$(devmem 0xb8b10000 32)
	[ "$id" = 0x818B10EC ] || [ "$id" = 0x818b10ec ] || fail 4 "PCIe ID $id, not 10ec:818b (step 1's stop rule)"
	grep -q '^8192cd ' /proc/modules || insmod "$KO" || fail 4 "insmod"
	dmesg | grep -iE 'realtek wlan|8192|pcie|oops' | tail -n 15
	ip link show $IF >/dev/null 2>&1 || fail 4 "no $IF after insmod"
	ifconfig $IF down
	mibs -v "$calib" 2>&1 | grep -v '^$'
	for l in psk_enable=0 encmode=0 802_1x=0 wpa_cipher=0 wpa2_cipher=0; do iwpriv $IF set_mib $l >/dev/null; done
	ifconfig $IF up || fail 4 "ifconfig up"
	grep -E 'opmode|channel|ssid' /proc/$IF/mib_operation /proc/$IF/mib_rf 2>/dev/null | head -n 8
	pass 4 "$IF is up, open; on the Mac: system_profiler SPAirPortDataType | grep -A3 \"$(sed -n 's/^ssid=//p' "$MIB")\""
}

step5() {
	ifconfig $IF down
	mibs "$calib"
	ifconfig $IF up || fail 5 "ifconfig up"
	cat /proc/$IF/mib_rf
	want=$(sed -n 's/^xcap=//p' "$MIB")
	grep -qiE "xcap[^0-9]*$want\b" /proc/$IF/mib_rf || fail 5 "mib_rf doesn't show xcap $want"
	pass 5 "H601 calibration applied (compare RSSI at 1 m with the stock firmware's)"
}

step6() {
	ifconfig $IF down
	mibs -v "$calib"
	printf 'paste the passphrase line (tools/m4_wifi.py psk), then Enter: '
	stty -echo 2>/dev/null; IFS= read -r line; stty echo 2>/dev/null; echo
	key=${line#passphrase=}
	[ ${#key} -ge 8 ] || fail 6 "passphrase shorter than 8 characters"
	iwpriv $IF set_mib "passphrase=$key" >/dev/null || fail 6 "set_mib passphrase"
	key='' line=''
	ifconfig $IF 192.168.77.1 netmask 255.255.255.0 up || fail 6 "ifconfig up"
	mkdir -p /var/lib/misc && : > /var/lib/misc/udhcpd.leases
	printf 'start 192.168.77.100\nend 192.168.77.120\ninterface %s\nopt router 192.168.77.1\nopt subnet 255.255.255.0\n' $IF > /tmp/udhcpd.conf
	killall udhcpd 2>/dev/null; udhcpd /tmp/udhcpd.conf
	echo "join $(sed -n 's/^ssid=//p' "$MIB") from the Mac now (3 minutes)"
	i=0
	while [ $i -lt 180 ]; do
		if [ -s /var/lib/misc/udhcpd.leases ] && grep -q 'AUTH\|ASOC\|asoc' /proc/$IF/sta_info 2>/dev/null; then
			cat /proc/$IF/sta_info | head -n 20
			pass 6 "a WPA2 client associated and took a DHCP lease; check ping 192.168.77.1 from it"
			return
		fi
		sleep 2; i=$((i + 2))
	done
	cat /proc/$IF/sta_info 2>/dev/null | head -n 20
	fail 6 "no associated client with a lease after 3 minutes"
}

step7() {
	command -v wifi >/dev/null || fail 7 "no wifi-rtl8192cd on this image"
	wifi up
	wifi status | grep -q '^up:' || fail 7 "$(wifi status | head -n 1)"
	iwconfig $IF
	pass 7 "wifi brought $IF up from /etc/config/wireless; rerun step 6's client check with UCI's key"
}

case "${1:-}" in
	4|5|6|7) step$1 ;;
	all) step4 && step5 && step6 ;;
	*) sed -n '2,10p' "$0"; exit 64 ;;
esac
