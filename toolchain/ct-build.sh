#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image: jnilo1's repo at /w/src/rtl8196e-linux, the build volume at /w, and the named
# volume totolink-ctng at /b (internal SSD) for the ct-ng tree, saved steps and tarballs.
#   MODE=--full           clean build      MODE=--from STEP=x   ct-ng x+ from the saved state
# Builds mips-lexra-linux-musl into /b/x-tools, then copies it to /w/x-tools for the payload builds.
set -euo pipefail
export HOME=/b/home
REPO=/w/src/rtl8196e-linux/toolchain
X=mips-lexra-linux-musl
mkdir -p "$HOME/src" /b/ct-top /b/x-tools /w/x-tools
[ -d /w/home/src ] && cp -n /w/home/src/* "$HOME/src/" 2>/dev/null || true   # tarballs fetched by earlier runs

rm -rf "$HOME/.crosstool-ng/patches" && mkdir -p "$HOME/.crosstool-ng" && cp -a "$REPO/patches" "$HOME/.crosstool-ng/"
# Ours on top (toolchain/patches): gcc 980 turns off lwl/lwr/swl/swr for every Lexra arch (harmless: the T1b probe
# showed the RLX4181 does run them); musl 910 replaces rdhwr, which it doesn't (SIGILL), for lx4380.
cp -a /w/scripts/patches/. "$HOME/.crosstool-ng/patches/"
cd /b/ct-top
sed -e 's|^CT_PREFIX_DIR=.*|CT_PREFIX_DIR="/b/x-tools/${CT_TARGET}"|' \
    -e 's|^CT_PARALLEL_JOBS=.*|CT_PARALLEL_JOBS=6|' \
    -e 's|^CT_LOCAL_TARBALLS_DIR=.*|CT_LOCAL_TARBALLS_DIR="/b/home/src"|' \
    "$REPO/crosstool-ng.config" > .config
# -g0: host-side gcc binaries without debug info. Saved steps (gzipped) make --from STEP possible.
printf '%s\n' CT_EXPERIMENTAL=y CT_ALLOW_BUILD_AS_ROOT=y CT_ALLOW_BUILD_AS_ROOT_SURE=y CT_SAVE_TARBALLS=y \
  'CT_EXTRA_CFLAGS_FOR_BUILD="-g0"' 'CT_EXTRA_CFLAGS_FOR_HOST="-g0"' \
  CT_DEBUG_CT=y CT_DEBUG_CT_SAVE_STEPS=y CT_DEBUG_CT_SAVE_STEPS_GZIP=y >> .config
# No olddefconfig: the config comes from a newer ct-ng, and 1.28.0's Kconfig would reset binutils 2.45.1 -> 2.45 and
# musl 1.2.6 -> 1.2.5, so jnilo1's Lexra patches (patches/<pkg>/<version>/) would silently not apply.
grep -q '^CT_MUSL_VERSION="1.2.6"' .config && grep -q '^CT_BINUTILS_VERSION="2.45.1"' .config

# ct-ng leaves the prefix read-only; a rebuild replaces it
[ -d /b/x-tools/$X ] && chmod -R u+w /b/x-tools/$X
if [ "$MODE" = --from ]; then
  ct-ng "$STEP+"
else
  rm -rf /b/ct-top/.build /b/x-tools/$X
  retry() { for i in 1 2 3 4 5 6 7 8 9 10; do "$@" && return 0; echo "retry $i: $*"; sleep 60; done; return 1; }
  retry ct-ng source
  "$REPO/verify_sources.sh" "$HOME/src" build.log
  echo CT_FORBID_DOWNLOAD=y >> .config
  ct-ng build
fi
grep -q '900-Lexra.patch' build.log && grep -q '600-Lexra.patch' build.log && grep -q '980-lexra-no-lwl-lwr.patch' build.log \
  && grep -q '910-lexra-lx4380-no-rdhwr.patch' build.log || [ "$MODE" = --from ]
[ -d /w/x-tools/$X ] && chmod -R u+w /w/x-tools/$X && rm -rf /w/x-tools/$X
cp -a /b/x-tools/$X /w/x-tools/
bash /w/scripts/gates.sh
