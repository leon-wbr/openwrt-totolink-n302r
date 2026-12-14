#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# U3b on QEMU malta (MIPS BE, Debian buster's 4.19 4kc-malta kernel with mtdram): the image's own /init, para and
# BusyBox (payload/build-rootfs.sh tools) against mtdram holding flash 0x60000-0x17ffff of FLASH.
#   tests/qemu/para-malta.sh [FLASH]   FLASH: the 4 MiB flash after U4 (default: backup/mtd0.bin, the stock kernel)
# Four boots: arm then disarm after a real ssh pubkey login (byte-identical after), the deadline reboot while armed,
# and a SIGKILL between erase and write in arm and in disarm. Runs through reeve heavy --priority normal.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
VOL=${VOL:-/Volumes/totolink-build}
P=$VOL/para-test
if [ "${1:-}" != --in ]; then
  FLASH=${1:-$(dirname "$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir)")/backup/mtd0.bin}
  python3 -I -c 'import sys; d=open(sys.argv[1],"rb").read()[0x60000:0x180000]; assert d[1:4]==b"r6c", d[:4]; open(sys.argv[2],"wb").write(d)' \
    "$FLASH" "$P/flash-kernel.bin"
  K=$P/dl/k.deb
  [ -s "$K" ] || curl -fsS -o "$K" https://archive.debian.org/debian/pool/main/l/linux/linux-image-4.19.0-21-4kc-malta_4.19.249-2_mips.deb
  printf 'FROM debian:stable-slim\nRUN apt-get update -qq && apt-get install -y -qq --no-install-recommends qemu-system-mips cpio openssh-client netcat-openbsd >/dev/null && rm -rf /var/lib/apt/lists/*\n' |
    docker build -q -t totolink-qemu-para - >/dev/null
  exec reeve heavy --priority normal --label "para-malta" --timeout 30m -- \
    docker run --rm --name totolink-para-malta --cpus 2 -v "$VOL":/w -v "$ROOT":/r totolink-qemu-para nice -n 19 bash /r/tests/qemu/para-malta.sh --in
fi

P=/w/para-test; B=/w/payload-build/rootfs; I=/tmp/initramfs
cd $P && rm -rf k && dpkg-deb -x dl/k.deb k
KV=$(ls k/lib/modules); KM=k/lib/modules/$KV/kernel
rm -rf $I && mkdir -p $I/{bin,sbin,usr/bin,usr/sbin,etc,proc,sys,dev,tmp,root/.ssh,lib/modules/test}
cp $B/busybox $I/bin/ && sed 's|^/||' $B/busybox.links | while read -r l; do [ -e "$I/$l" ] || ln -s /bin/busybox "$I/$l"; done
cp $B/para $I/sbin/ && cp /w/payload-build/dropbear-2025.88/dropbearmulti $I/usr/sbin/ && ln -s dropbearmulti $I/usr/sbin/dropbear
cp $KM/drivers/mtd/mtd.ko $KM/drivers/mtd/devices/mtdram.ko $KM/drivers/net/mii.ko $KM/drivers/net/ethernet/amd/pcnet32.ko $I/lib/modules/test/
cp $KM/net/llc/llc.ko $KM/net/802/stp.ko $KM/net/bridge/bridge.ko $I/lib/modules/
cp /r/payload/rootfs-init.sh $I/init.real && cp /r/tests/qemu/para-init.sh $I/init && chmod 755 $I/init $I/init.real
ln -s /tmp $I/var && ln -s /tmp/dropbear $I/etc/dropbear
printf 'root:x:0:0:root:/root:/bin/sh\n' >$I/etc/passwd && printf 'malta\n' >$I/etc/hostname
cp flash-kernel.bin $I/ && : >$I/etc/wifi.mib && : >$I/etc/wifi.psk
$B/host-dropbearkey -t ed25519 -f $I/etc/dropbear_hostkey >/dev/null && mkdir -p $I/etc/seedrng && head -c 512 /dev/urandom >$I/etc/seedrng/seed.credit
rm -f key key.pub && ssh-keygen -q -t ed25519 -N '' -f key && cp key.pub $I/root/.ssh/authorized_keys
chmod 700 $I/root $I/root/.ssh && chmod 600 $I/root/.ssh/authorized_keys
(cd $I && find . | cpio -o -H newc -R 0:0 --quiet | gzip -1) >initrd.gz

boot() {  # $1 log, $2 timeout, rest: cmdline env
  local log=$1 t=$2; shift 2
  timeout "$t" qemu-system-mips -M malta -m 128 -vga none -nographic -no-reboot -kernel k/boot/vmlinux-$KV -initrd initrd.gz \
    -append "console=ttyS0 panic=5 $*" \
    -netdev user,id=n,net=192.168.1.0/24,host=192.168.1.2,hostfwd=tcp:127.0.0.1:2222-192.168.1.1:22 -device pcnet,netdev=n,romfile= >"$log" 2>&1 || true
}
fails=0
ok() { if LC_ALL=C grep -aqE "$2" "$1"; then echo "PASS $3"; else echo "FAIL $3 (no /$2/ in $1)"; fails=$((fails + 1)); fi; }
orig() { awk '/^ORIG/{print $2, $4; exit}' "$1"; }

for E in 4 64; do
  boot kill-arm-$E.log 120 ERASE=$E TEST=kill-arm
  ok kill-arm-$E.log "erase block $((E * 1024))\)" "erase $E KiB: mtdram has $E KiB erase blocks"
  ok kill-arm-$E.log 'arm rc=137' "erase $E KiB: SIGKILL between erase and write in arm"
  ok kill-arm-$E.log 'status rc=1' "erase $E KiB: no cr6c/xr6c left after the kill (bootloader -> download mode)"
  ok kill-arm-$E.log 'non-0xff bytes in the first erase block: 0[[:space:]]*$' "erase $E KiB: the whole first block reads 0xff"
  ok kill-arm-$E.log 'disarm after kill rc=1' "erase $E KiB: disarm refuses a block without cr6c/xr6c"
  boot kill-disarm-$E.log 120 ERASE=$E TEST=kill-disarm
  ok kill-disarm-$E.log 'xr6c written and read back' "erase $E KiB: arm wrote xr6c"
  ok kill-disarm-$E.log 'disarm rc=137' "erase $E KiB: SIGKILL between erase and write in disarm"
  ok kill-disarm-$E.log 'non-0xff bytes in the first erase block: 0[[:space:]]*$' "erase $E KiB: block erased, no valid magic"
done

boot deadline.log 240 ERASE=4 AP=eth0 PARA_MTD=/dev/mtd0 DEADLINE=40
ok deadline.log 'xr6c written and read back' "deadline: /init armed first"
t=$(LC_ALL=C grep -a 'reboot: Restarting system' deadline.log | sed -E 's/^\[ *([0-9]+)\..*/\1/')
ok deadline.log 'xr6c \(erase' "deadline: still armed while waiting"
if [ -n "$t" ] && [ "$t" -ge 40 ] && [ "$t" -le 60 ]; then echo "PASS deadline: reboot at ${t} s, after the 40 s deadline"; else echo "FAIL deadline: reboot at '${t}' s"; fails=$((fails + 1)); fi

(boot disarm.log 300 ERASE=4 AP=eth0 PARA_MTD=/dev/mtd0 DEADLINE=280) &
q=$!
for i in $(seq 120); do nc -z -w 1 127.0.0.1 2222 2>/dev/null && break; sleep 2; done
sleep 5
S="ssh -i key -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=20 root@127.0.0.1"
$S 'echo LOGIN_OK' >ssh1.log 2>&1 || true
sleep 15
$S 'para status /dev/mtd0; dd if=/dev/mtd0 bs=4096 count=280 2>/dev/null | md5sum; dd if=/dev/mtd0 bs=1024 count=4 2>/dev/null | md5sum; ifconfig br0; brctl show' >ssh2.log 2>&1 || true
$S 'poweroff -f' >/dev/null 2>&1 || true
wait $q || true
cat ssh1.log ssh2.log >>disarm.log
read -r whole first < <(orig disarm.log)
ok disarm.log 'xr6c written and read back' "disarm run: /init armed first"
ok disarm.log 'LOGIN_OK' "disarm run: ssh pubkey login over the bridge (192.168.1.1)"
ok disarm.log 'cr6c written and read back' "disarm run: disarm after the login"
ok disarm.log 'DISARMED' "disarm run: /init's watcher finished"
ok disarm.log "^$whole" "disarm run: partition up to the log area (0x118000) byte-identical after arm+disarm ($whole)"
ok disarm.log "^$first" "disarm run: first 4 KiB byte-identical ($first)"
ok disarm.log 'inet addr:192.168.1.1' "disarm run: br0 has 192.168.1.1"
ok disarm.log 'Seeding [0-9]+ bits and crediting' "disarm run: seedrng credited the image's seed"
echo "logs in $P; $fails failed"
[ $fails = 0 ] && echo PARA_MALTA_OK
