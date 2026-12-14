#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# usage: vm.sh DIR NAME -- boots a fresh copy of DIR/base.img as DIR/NAME.img, serial on DIR/NAME.sock, ssh on 127.0.0.1:2222
# EDK2 is the aarch64 UEFI firmware (default: QEMU's own copy), ACCEL is hvf on macOS, kvm on an arm64 Linux host.
set -euo pipefail
D=$1 N=$2
EDK2=${EDK2:-$(dirname "$(command -v qemu-system-aarch64)")/../share/qemu/edk2-aarch64-code.fd}
cp "$D/base.img" "$D/$N.img"
rm -f "$D/$N.sock"
exec qemu-system-aarch64 -M virt -accel "${ACCEL:-hvf}" -cpu host -smp 2 -m 512 \
	-bios "$EDK2" \
	-drive file="$D/$N.img",format=raw,if=virtio \
	-netdev user,id=n0,net=192.168.1.0/24,host=192.168.1.2,hostfwd=tcp:127.0.0.1:2222-192.168.1.1:22 \
	-device virtio-net-pci,netdev=n0 \
	-display none -monitor none \
	-chardev socket,id=s0,path="$D/$N.sock",server=on,wait=off,logfile="$D/$N-console.log" \
	-serial chardev:s0
