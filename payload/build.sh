#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac (through `reeve heavy`): build the T1/T2 payloads with the Lexra toolchain
# and write the paste-in upload scripts to out/.
#   payload/build.sh            hello + xfer, and isa (T1b; it uses lwl on purpose, so no lwl check)
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
VOL=${VOL:-/Volumes/totolink-build}
mkdir -p "$REPO/out"
docker run --rm -v "$VOL":/w -v "$REPO":/r -w /r totolink-lexra-build sh -c '
  set -e
  T=/w/x-tools/mips-lexra-linux-musl/bin/mips-lexra-linux-musl-
  for p in hello xfer; do
    ${T}gcc -static -Os -Wall -o out/$p payload/$p.c
    ${T}strip out/$p
    ! ${T}objdump -d out/$p | grep -E "\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s" || { echo "out/$p has lwl/lwr/swl/swr: Illegal instruction on the RLX4181"; exit 1; }
    file out/$p
  done
  ${T}gcc -static -Os -Wall -o out/isa payload/isa.c && ${T}strip out/isa && file out/isa'
for p in hello xfer isa; do
  python3 -I "$REPO/payload/mk_upload.py" "$REPO/out/$p" "/tmp/$p" > "$REPO/out/upload-$p.sh"
  head -n 1 "$REPO/out/upload-$p.sh"
done
