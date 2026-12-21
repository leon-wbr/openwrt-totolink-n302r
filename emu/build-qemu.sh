#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Builds qemu-system-mips with the rtl8196e machine on the build volume ($VOL).
#   emu/build-qemu.sh            clone v11.1.4 + apply rtl8196e-linux's tests/qemu/qemu/*.patch at toolchain/jnilo1.pin
#                                if needed, then build
# Quiet: nice 19, make -j2. Run it through `reeve heavy --priority low`.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VOL=${VOL:-/Volumes/totolink-build}
[ -d "$VOL" ] || IMAGE=${VOL_IMAGE:?$VOL is not mounted: set VOL_IMAGE to the disk image that holds it}
SRC=${SRC:-$VOL/emu/qemu-src}
[ -d "$VOL" ] || hdiutil attach -nobrowse "$IMAGE"
for f in ninja meson pkg-config; do command -v $f >/dev/null || brew install $f; done
brew list libslirp >/dev/null 2>&1 || brew install libslirp
if [ ! -d "$SRC/.git" ]; then
  git clone -q --depth 1 -b v11.1.4 https://gitlab.com/qemu-project/qemu.git "$SRC"
  git -C "$SRC" checkout -q -b rtl8196e
fi
bash "$HERE/../toolchain/platform.sh" "$VOL"
P=$(mktemp -d) && trap 'rm -rf "$P"' EXIT
git -C "$VOL/src/rtl8196e-linux" archive HEAD tests/qemu/qemu | tar -x -C "$P"
for p in "$P"/tests/qemu/qemu/*.patch; do  # also the patches an existing checkout is missing
  ! git -C "$SRC" apply --check "$p" 2>/dev/null || git -C "$SRC" -c user.name=emu -c user.email=emu@localhost am -q "$p"
done
cd "$SRC"
if [ ! -f build/build.ninja ]; then
  nice -n 19 ./configure --target-list=mips-softmmu --enable-slirp --disable-docs \
    --disable-werror --disable-cocoa --disable-sdl --disable-gtk --disable-vnc \
    --disable-tools --disable-guest-agent >/dev/null
fi
nice -n 19 make -C build -j2 qemu-system-mips 2>&1 | grep -E "error|warning: |FAILED|Linking" || true
test -x build/qemu-system-mips && echo "built $SRC/build/qemu-system-mips"
