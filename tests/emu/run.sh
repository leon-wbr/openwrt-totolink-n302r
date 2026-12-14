#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Emulator acceptance tests (docs/emulator.md). One command:
#   tests/emu/run.sh            T-emu-1, T-emu-2, T-emu-3 (t4: real boa/fwd upgrade, t5: U5, t6: M4 Wi-Fi, t8: M2 LAN/WAN split)
#   tests/emu/run.sh t1 t2      a subset
# Needs qemu-system-mips with the rtl8196e machine (emu/build-qemu.sh) and the
# unit's flash backup in the main checkout's backup/. Each run keeps
# console.log, qemu.log and flash.bin in /Volumes/totolink-build/emu/runs/<ts>-<test>/.
set -euo pipefail
cd "$(dirname "$0")/../.."
[ $# -gt 0 ] || set -- t1 t2 t3
exec nice -n 19 python3 -I -m unittest discover -v -s tests/emu -t . -p 'emu_tests.py' \
  $(for t in "$@"; do echo "-k T${t#t}_"; done)
