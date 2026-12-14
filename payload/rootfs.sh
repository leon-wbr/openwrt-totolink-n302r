#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac: U4's rootfs and image. Puts the inputs in out/rootfs-in/ (gitignored), builds the squashfs
# in the toolchain image (payload/build-rootfs.sh) and packs out/n302r-openwrt.web with the trimmed kernel
# (toolchain/kernel/trim.sh final), then runs U4's offline checks against the T3c backup.
#   payload/rootfs.sh KO MIB    KO: wifi-port's 8192cd.ko, MIB: tools/m4_wifi.py mib backup/mtd0.bin's output
# Nothing comes from the Keychain (the maintainer's decision, 13 Dec): /etc/wifi.psk is empty, so wifi-up fails closed (no AP) until a key
# is written there, and root logs in with its key only.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
BACKUP=${BACKUP:-$(dirname "$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir)")/backup}
KO=${1:?usage: $0 8192cd.ko wifi.mib}; MIB=${2:?usage: $0 8192cd.ko wifi.mib}
IN=$ROOT/out/rootfs-in
rm -rf "$IN" && mkdir -p "$IN" && chmod 700 "$IN"
cp "$KO" "$IN/8192cd.ko"
! grep -qi passphrase "$MIB" || { echo "$MIB holds a passphrase line"; exit 1; }
cp "$MIB" "$IN/wifi.mib"
cp "$HOME/.ssh/tt-n302r.pub" "$IN/authorized_keys"
(umask 077 && : > "$IN/wifi.psk")   # rootfs-init.sh filters the flash log with it, so it must exist
echo "root:x:0:0:root:/root:/bin/sh" > "$IN/passwd"
PW=1 reeve heavy --priority normal --label totolink-dropbear-pw -- bash "$ROOT/payload/build-dropbear.sh"
"$ROOT/toolchain/indocker.sh" payload/build-rootfs.sh
python3 -I "$ROOT/tools/webimg.py" --build "$ROOT/out/kernel/vmlinuz.bin" "$(cat "$ROOT/out/kernel/entry")" \
  "$ROOT/out/rootfs.squashfs" "$ROOT/out/n302r-openwrt.web" "$BACKUP/mtd0.bin" "$BACKUP/mtd1.bin"
shasum -a 256 "$ROOT/out/n302r-openwrt.web"
