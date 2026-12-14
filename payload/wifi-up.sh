#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# wifi-up [br0|eth0] (U6, docs/u6.md): load 8192cd, set the AP's MIBs (/etc/wifi.mib, calibration first) and the key
# (/etc/wifi.psk), then bring wlan0 up into br0, or alone at 192.168.1.1. Fails closed: wlan0 comes up only after
# get_mib reads back the ssid, WPA/WPA2-PSK (psk_enable, encmode, both ciphers) and the key; otherwise it stays down
# and the reason goes to $LOG. The key is compared, never printed. Exit 0 only with wlan0 up.
LOG=${LOG:-/tmp/para.log} MIB=${MIB:-/etc/wifi.mib} PSK=${PSK:-/etc/wifi.psk} KO=${KO:-/lib/modules/8192cd.ko}
LAN=${1:-br0}

fail() { ifconfig wlan0 down 2>/dev/null; echo "wifi: $*, wlan0 stays down" >>"$LOG"; exit 1; }
want() { sed -n "s/^$1=//p" "$MIB" | tail -n 1; }
bytes() { iwpriv wlan0 get_mib "$1" 2>/dev/null | sed -n 's/^.*get_mib://p'; }  # iwpriv prints decimal bytes
text() { o=''; for b in $(bytes "$1"); do [ "$b" = 0 ] && break; o="$o$b "; done; echo "$o"; }  # up to the NUL
num() { v=''; for b in $(bytes "$1"); do v=$(( ${v:-0} * 256 + (b & 255) )); done; echo "$v"; }  # big-endian
dec() { printf %s "$1" | hexdump -v -e '/1 "%u "'; echo; }

n=$(wc -c < "$PSK" 2>/dev/null) && [ "$n" -ge 8 ] && [ "$n" -le 64 ] || fail "no key in $PSK (none baked in since 13 Dec)"
insmod "$KO" 2>>"$LOG" || fail "insmod 8192cd failed"
ifconfig wlan0 down 2>>"$LOG" || fail "no wlan0 after insmod"
calib='^(hwaddr|pwr|regdomain|led_type|xcap|ther)'
{ grep -E "$calib" "$MIB"; grep -vE "$calib" "$MIB"; } | while IFS= read -r l; do
	[ -n "$l" ] && { iwpriv wlan0 set_mib "$l" >/dev/null 2>&1 || echo "wifi: set_mib ${l%%=*} failed" >>"$LOG"; }
done
iwpriv wlan0 set_mib "passphrase=$(cat "$PSK")" >/dev/null 2>&1 || fail "set_mib passphrase failed"

[ -n "$(bytes ssid)" ] || fail "get_mib doesn't answer (private ioctls?)"
[ "$(want encmode)" != 0 ] && [ "$(want psk_enable)" != 0 ] || fail "$MIB asks for an open AP"
for k in ssid encmode psk_enable wpa_cipher wpa2_cipher; do [ -n "$(want "$k")" ] || fail "no $k in $MIB"; done
[ "$(text ssid)" = "$(dec "$(want ssid)")" ] || fail "ssid not read back"
[ "$(text passphrase)" = "$(dec "$(cat "$PSK")")" ] || fail "passphrase not read back"
for k in encmode psk_enable wpa_cipher wpa2_cipher; do
	[ "$(num "$k")" = "$(want "$k")" ] || fail "$k reads back '$(num "$k")', not $(want "$k")"
done

if [ "$LAN" = br0 ]; then
	{ ifconfig wlan0 0.0.0.0 up 2>>"$LOG" && brctl addif br0 wlan0 2>>"$LOG"; } || fail "up or brctl addif failed"
else
	ifconfig wlan0 192.168.1.1 up 2>>"$LOG" || fail "up failed"
fi
mac=$(cat /sys/class/net/wlan0/address 2>/dev/null)
echo "wifi: ssid, WPA/WPA2-PSK and key read back; wlan0 up, MAC $mac (MIB hwaddr $(want hwaddr))" >>"$LOG"
