#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# /init of the U5/U6 image (PID 1); docs/u5.md and u6.md have the design. Arm the parachute first (the kernel header
# at flash 0x60000 reads xr6c, so a reset lands in the bootloader's TFTP download mode), then the watchdog and the
# deadline, then LAN, dropbear and, last and on its own, Wi-Fi (/sbin/wifi-up, fail-closed). Only an ssh login disarms
# (pubkey, or the web UI user and password from /etc/passwd): a box whose Wi-Fi failed stays on 192.168.1.1 for
# diagnosis. Each stage is logged to flash 0x178000 (`para log`, survives a TFTP recovery) and shown on the front LEDs.
# The reset button (GPIO A5) held HOLD s re-arms and reboots into download mode. The kernel cmdline can set AP,
# PARA_MTD, DEADLINE, WIFI_DELAY, BTN_DOWN, HOLD and PORT_LEDS (0: leave the LAN/WAN LEDs to the switch).
# First, before anything that could fail or kill PID 1 (a parse error in a function below, a missing /tmp): ARM and
# the watchdog. Plain commands, no redirections to paths; para's output goes to the log further down. Not $(watchdog):
# the daemon keeps stdout, and the substitution would wait for it forever.
mount -t proc proc /proc
arm=$(/sbin/para arm $PARA_MTD 2>&1) && armed=1
/sbin/watchdog -T 30 -t 5 /dev/watchdog || wd="no watchdog"

export PATH=/sbin:/usr/sbin:/bin:/usr/bin HOME=/root
AP=${AP:-wlan0}
DEADLINE=${DEADLINE:-900}
WIFI_DELAY=${WIFI_DELAY:-30}
LOG=/tmp/para.log
GPIO=0x1800350c BTN=0x20  # PABCD_DAT; A5 is the reset button
CPU=0x40 PORTS=0x7c00     # LEDs, active low: A6 CPU; B2..B6 = ports 0..4 = WAN, LAN4..LAN1 once PIN_MUX_SEL_2 makes them GPIO
MUX2=0x18000044 PORTMUX=0x36db
BTN_DOWN=${BTN_DOWN:-0}   # A5's level while pressed: 0 = active low
HOLD=${HOLD:-5}
PORT_LEDS=${PORT_LEDS:-1}

mount -t sysfs sysfs /sys
mount -t ramfs ramfs /tmp
mount -t devtmpfs devtmpfs /dev 2>/dev/null

# GPIO set up as the stock kernel does: pin mux 0x18000040 |= 6, PABCD_CNR (0x18003500) GPIO, DIR (0x18003508) A6 and
# B2..B6 out, A5 in. Its reset-button routine (0x800e5094) drives the same six LEDs with PIN_MUX_SEL_2 |= 0x36db.
gpio_ok() { grep -qs rtl8196e /proc/device-tree/compatible; }
reg() { devmem "$1" 32 $(( $(devmem "$1") $2 )); }
now() { read up _ </proc/uptime; t=$(( ${up%.*} * 100 + 1${up#*.} - 100 )); }  # centiseconds ("1" keeps "08" decimal)
bar() { b=$(( PORTS & ~(((1 << $1) - 1) << (15 - $1)) )); }  # $1 (0..5) LEDs lit from LAN1 towards WAN, left to right
mux() {  # $1 = 1: the LAN/WAN LED pads to GPIO; 0: back to the switch's link/activity
	[ "$1" = "$ports" ] && return
	if [ "$1" = 1 ]; then reg $MUX2 "| $PORTMUX"; else reg $MUX2 "& ~$PORTMUX"; fi
	ports=$1 m=$(( CPU | $1 * PORTS ))
}
pattern() {  # $pat: the LED bits of PABCD_DAT for each 200 ms tick of the phase in /tmp/stage (docs/u5.md)
	read n </tmp/stage
	if [ -e /tmp/disarmed ]; then mux 0; else mux "$PORT_LEDS"; fi
	bar "$n"
	lit=$(( b & m )) cur=''                                              # n port LEDs lit, CPU on
	dark=$(( lit | CPU ))
	if [ -z "$armed" ] || [ "$n" = 0 ]; then pat=$lit; return; fi       # ARM failed: CPU solid on
	[ -e /tmp/disarmed ] && { dark=$lit; lit=$(( lit | CPU )); }        # logged in: dark gaps in a lit CPU LED
	pat="$dark $dark $dark $dark $dark $dark $dark $dark $dark $dark" i=0  # 2 s dark first: a new phase starts clean
	while [ $i -lt "$n" ]; do pat="$pat $lit $lit $dark $dark $dark"; i=$((i + 1)); done  # 0.4 s on, 0.6 s off
}
ui() {  # every 200 ms one GPIO read; the LEDs step through $pat, written only on a change. SIGUSR1: phase changed.
	since='' released='' flick=0 ports='' dirty=1
	trap 'dirty=1' USR1
	: >/tmp/ui.ready  # signal only after this, or SIGUSR1's default action would end the loop
	while :; do
		v=$(devmem $GPIO)
		if [ $(( !!(v & BTN) )) != "$BTN_DOWN" ]; then
			[ -n "$since" ] && { now; echo "$up button: released after $(( t - since )) cs" >>$LOG; since='' dirty=1; }
			released=1
		elif [ -z "$released" ]; then
			[ -n "$since" ] || { now; since=$t; echo "$up button: down at boot, ignored until released" >>$LOG; }
		else
			now
			[ -n "$since" ] || { since=$t; echo "$up button: down" >>$LOG; mux "$PORT_LEDS"; }
			if [ $(( t - since )) -ge $(( HOLD * 100 )) ]; then
				devmem $GPIO 32 $(( v | CPU | PORTS ))                    # all dark: let go, rebooting
				echo "$up button: held $HOLD s" >>$LOG; persist
				para arm $PARA_MTD >>$LOG 2>&1 && reboot -f
				echo "button: para arm failed, not rebooting" >>$LOG; persist; since=''
			fi
			flick=$(( !flick )) k=$(( (t - since) / 100 + 1 ))           # CPU flickers, one more port LED per second
			bar $(( k > 5 ? 5 : k ))
			devmem $GPIO 32 $(( (v & ~m) | (flick * CPU | b) & m ))
			usleep 200000
			continue
		fi
		[ -z "$dirty" ] || { dirty=''; pattern; set -- $pat; }
		[ $# -gt 0 ] || set -- $pat
		[ "$1" = "$cur" ] || { devmem $GPIO 32 $(( (v & ~m) | $1 )); cur=$1; }
		shift
		usleep 200000
	done
}
stage() {  # $1: CPU blinks and lit port LEDs (0: CPU solid on); message to the log and its flash copy
	echo "$1" >/tmp/stage.new && mv /tmp/stage.new /tmp/stage
	[ ! -e /tmp/ui.ready ] || kill -USR1 $ui
	echo "$(cut -d' ' -f1 /proc/uptime) stage $1: $2" >>$LOG
	persist
}
persist() {
	{ cat $LOG; echo ---; dmesg | tail -n 200; } | grep -avF -f /etc/wifi.psk >/tmp/flashlog
	para log /tmp/flashlog $PARA_MTD 2>>$LOG
}

tail -c 32768 /dev/mtdblock2 >/tmp/flashlog.prev  # the previous boot's flash log, before persist overwrites it
{ echo "$arm"; [ -n "$armed" ] || echo "ARM FAILED: no parachute"; [ -z "$wd" ] || echo "$wd"; } >$LOG
echo 0 >/tmp/stage  # after ARM, so a GPIO fault still ends in download mode
if gpio_ok; then
	P=$(( PORT_LEDS * PORTS ))
	reg $GPIO "& ~$CPU | $P"; reg 0x18000040 '| 6'; reg 0x18003500 "& ~($BTN | $CPU | $P)"; reg 0x18003508 "& ~$BTN | $CPU | $P"
	ui &
	ui=$!
	echo $ui >/tmp/ui.pid
fi
[ -n "$armed" ] && stage 1 armed
(sleep "$DEADLINE"; para status $PARA_MTD | grep -q xr6c && { echo "deadline: no ssh login, reboot" >>$LOG; persist; reboot -f; }) &

mkdir -p /dev/pts /tmp/dropbear /tmp/lib/misc
cp -a /etc/seedrng /tmp/seedrng && seedrng -d /tmp/seedrng >>$LOG 2>&1
mount -t devpts devpts /dev/pts
hostname -F /etc/hostname
ifconfig lo 127.0.0.1 up

for m in libsha1 ipv6 llc stp bridge; do insmod /lib/modules/$m.ko 2>>$LOG; done
# eth0 takes the stock LAN MAC from H601 (nic0Addr, flash 0x6007), the same on every boot (U6): 6.18's rtl8196e-eth
# has none and makes up a random one per boot
if [ "$(hexdump -s 24576 -n 4 -e '4/1 "%c"' /dev/mtdblock0)" = H601 ]; then
	mac=$(hexdump -s 24583 -n 6 -v -e '5/1 "%02x:" 1/1 "%02x"' /dev/mtdblock0)
	ifconfig eth0 hw ether "$mac" 2>>$LOG || echo "eth0: MAC $mac refused" >>$LOG
else echo "eth0: no H601 at flash 0x6000, random MAC" >>$LOG; fi
ifconfig eth0 0.0.0.0 up
# br0 keeps eth0's MAC (U6): the switch passes only that unicast MAC up to the CPU, and a bridge otherwise takes its
# lowest port MAC, so wlan0 joining would black out the LAN. A set address also stops the bridge from changing it.
if brctl addbr br0 2>>$LOG && brctl addif br0 eth0; then
	LAN=br0
	ifconfig br0 hw ether "$(cat /sys/class/net/eth0/address)" 2>>$LOG
else LAN=eth0; fi
ifconfig $LAN 192.168.1.1 netmask 255.255.255.0 up 2>>$LOG
ifconfig $LAN >>$LOG 2>&1
stage 2 "$LAN up"

printf 'start 192.168.1.100\nend 192.168.1.150\ninterface %s\nopt router 192.168.1.1\nopt subnet 255.255.255.0\nlease_file /tmp/lib/misc/udhcpd.leases\n' $LAN >/tmp/udhcpd.conf
: >/tmp/lib/misc/udhcpd.leases
udhcpd /tmp/udhcpd.conf
dropbear -r /etc/dropbear_hostkey -E -F -p 22 2>>/tmp/dropbear.log &
sleep 1
netstat -ltn >>$LOG 2>&1
stage 3 "dropbear up"

(while :; do
	if grep -q 'auth succeeded' /tmp/dropbear.log; then
		para disarm $PARA_MTD >>$LOG 2>&1 && { : >/tmp/disarmed; [ ! -e /tmp/ui.ready ] || kill -USR1 $ui; echo DISARMED >>$LOG; persist; break; }
	fi
	sleep 5
done) &

(sleep "$WIFI_DELAY"
	echo "wifi: insmod 8192cd" >>$LOG; persist
	up=1
	[ "$AP" != wlan0 ] || LOG=$LOG wifi-up $LAN || up=''
	persist
	sleep 20
	if [ -n "$up" ] && ifconfig "$AP" 2>/dev/null | grep -q RUNNING; then stage 4 "$AP RUNNING"; else echo "wifi: $AP not RUNNING" >>$LOG; persist; fi
) &

while :; do sh </dev/console >/dev/console 2>&1; sleep 1; done
