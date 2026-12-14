#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac: the OpenWrt image for the N302R (docs/openwrt.md). Puts the image's own files in
# out/openwrt-in/files/ (gitignored): ~/.ssh/tt-n302r.pub as root's key (root is key-only: no login password is
# baked in, the owner sets one with passwd after the first login). Nothing comes from the Keychain: no Wi-Fi key either.
# Then openwrt/build.sh STEP… in the OpenWrt build image.
#   openwrt/image.sh [STEP…]    default: world; out/openwrt/ gets the .web, the manifest and known_hosts
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
F=$ROOT/out/openwrt-in/files
rm -rf "$ROOT/out/openwrt-in" && mkdir -p "$F/etc/dropbear" && chmod 700 "$ROOT/out/openwrt-in"
cp "$HOME/.ssh/tt-n302r.pub" "$F/etc/dropbear/authorized_keys"
docker image inspect totolink-openwrt-build >/dev/null 2>&1 || docker build -q -t totolink-openwrt-build "$ROOT/openwrt"
IMG=totolink-openwrt-build TIMEOUT=${TIMEOUT:-300m} "$ROOT/toolchain/indocker.sh" openwrt/build.sh "$@"
