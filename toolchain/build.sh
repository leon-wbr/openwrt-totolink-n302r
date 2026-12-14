#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac: the Lexra toolchain in Docker (OrbStack) through `reeve heavy`.
#   toolchain/build.sh --full         clean crosstool-ng build (~25 min); saves every step for --from
#   toolchain/build.sh --from STEP    restart ct-ng at STEP from the saved state (`ct-ng list-steps`), e.g. cc_core_pass_1
#   toolchain/build.sh --musl         musl only, rebuilt with our patches into the existing sysroot (a minute or two)
# The ct-ng tree, saved steps and tarballs live in the named Docker volume totolink-ctng (OrbStack's VM disk, on the
# internal SSD, ~5 GB); the finished x-tools are copied to the build volume at $VOL, which payload/*.sh use.
# Waits for swap < 4.5 GB and >= 8 GB free on the internal disk first.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VOL=${VOL:-/Volumes/totolink-build}
[ -d "$VOL" ] || IMAGE=${VOL_IMAGE:?$VOL is not mounted: set VOL_IMAGE to the disk image that holds it}
MODE=${1:---full}
case "$MODE" in --full|--musl) STEP= ;; --from) STEP=${2:?--from needs a ct-ng step}; MODE=--from ;; *) echo "usage: $0 [--full|--musl|--from STEP]"; exit 64 ;; esac
read -r URL COMMIT < "$HERE/jnilo1.pin"

[ -d "$VOL" ] || hdiutil attach -nobrowse "$IMAGE"
SRC=$VOL/src/rtl8196e-gateway
[ -d "$SRC/.git" ] || git clone "$URL" "$SRC"
[ "$(git -C "$SRC" rev-parse HEAD)" = "$COMMIT" ] || { git -C "$SRC" fetch origin && git -C "$SRC" checkout -q "$COMMIT"; }
mkdir -p "$VOL/scripts" && cp "$HERE/ct-build.sh" "$HERE/musl.sh" "$HERE/gates.sh" "$VOL/scripts/" && rm -rf "$VOL/scripts/patches" && cp -R "$HERE/patches" "$VOL/scripts/"
docker volume create totolink-ctng >/dev/null

until
  swap_mb=$(sysctl -n vm.swapusage | sed -E 's/.*used = ([0-9]+).*/\1/')
  free_gb=$(df -g ~ | awk 'NR==2{print $4}')
  echo "$(date '+%T') swap=${swap_mb}MB disk=${free_gb}GB"
  [ "$swap_mb" -lt 4608 ] && [ "$free_gb" -ge 8 ]
do sleep 120; done

SCRIPT=/w/scripts/ct-build.sh
[ "$MODE" = --musl ] && SCRIPT=/w/scripts/musl.sh
# --express 0: earlier runs ended in minutes, so reeve slotted this as "short" and it got SIGTERM at ~2 min
# A stopped run kills only the docker client, so the named container is removed on exit too.
exec reeve heavy --express 0 --label "lexra-toolchain $MODE $STEP (please do not stop)" --timeout 240m -- sh -c "
  trap 'docker rm -f totolink-lexra-ct >/dev/null 2>&1' EXIT INT TERM
  docker rm -f totolink-lexra-ct >/dev/null 2>&1
  docker build -q -t totolink-lexra-build '$HERE' &&
  docker run --rm --name totolink-lexra-ct --cpus 6 -e MODE='$MODE' -e STEP='$STEP' \
    -v '$VOL':/w -v totolink-ctng:/b totolink-lexra-build bash $SCRIPT"
