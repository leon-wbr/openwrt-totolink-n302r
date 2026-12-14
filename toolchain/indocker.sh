#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac: toolchain/indocker.sh SCRIPT [ARGS]  runs SCRIPT (a repo path) in the toolchain image through
# `reeve heavy --priority normal`, quiet: 2 CPUs, nice 19. The repo is /r, the build volume /w, x-tools on PATH.
#   toolchain/indocker.sh toolchain/kernel/build.sh       the shared 6.18 tree at /w/kernel (M3 image, M4 modules)
#   toolchain/indocker.sh drivers/rtl8192cd/build.sh      8192cd.ko against it, with the gates
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VOL=${VOL:-/Volumes/totolink-build}
[ -d "$VOL" ] || IMAGE=${VOL_IMAGE:?$VOL is not mounted: set VOL_IMAGE to the disk image that holds it}
SCRIPT=${1:?usage: $0 SCRIPT [ARGS]}; shift
[ -d "$VOL" ] || hdiutil attach -nobrowse "$IMAGE"
NAME=totolink-$(basename "$(dirname "$SCRIPT")")-$(basename "$SCRIPT" .sh)-$(basename "$ROOT")  # per worktree: docker rm -f below
exec reeve heavy --express 0 --priority normal --label "$NAME $*" --timeout "${TIMEOUT:-90m}" -- sh -c "
  trap 'docker rm -f $NAME >/dev/null 2>&1' EXIT INT TERM
  docker rm -f $NAME >/dev/null 2>&1
  docker run --rm --name $NAME --cpus 2 -e PATH=/w/x-tools/mips-lexra-linux-musl/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    ${DOCKER_ARGS:-} -v '$VOL':/w -v '$ROOT':/r ${IMG:-totolink-lexra-build} nice -n 19 bash /r/$SCRIPT $*"
