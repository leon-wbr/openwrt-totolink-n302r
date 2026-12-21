#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# rtl8196e-linux's I-MEM build contract (its kernel/imem/README.md) in OpenWrt's kernel build (../Makefile), with its
# tools copied here by openwrt/build.sh. The kernel places nothing in I-MEM without a policy, so a missing one fails.
#   imem.sh reset|apply|ldflags|verify LINUX_DIR POLICY [CROSS]
set -eu
cmd=$1 dir=$2 policy=$3
tools=$(dirname "$0")
stamp=$dir/.imem-policy.sha256
[ -f "$policy" ] || { echo "I-MEM: no policy $(basename "$policy") for this kernel (docs/upstream.md)" >&2; exit 1; }
case $cmd in
reset)  # before make: restore the objects a previous relink moved sections out of
  [ ! -f "$stamp" ] || [ "$(cat "$stamp")" = "$(sha256sum < "$policy")" ] ||
    { echo "I-MEM: the policy changed in a built tree: make target/linux/clean" >&2; exit 1; }
  python3 "$tools/apply_local_holes.py" --policy "$policy" --build-dir "$dir" --reset ;;
apply)
  python3 "$tools/apply_local_holes.py" --policy "$policy" --build-dir "$dir" --report "$dir/.imem-policy-report.json" ;;
ldflags)  # the first link's KBUILD_LDFLAGS plus a root per hole, so --gc-sections keeps the holes
  f=$(sed -n 's/^savedcmd_vmlinux.unstripped := scripts\/link-vmlinux.sh "[^"]*" "\([^"]*\)".*/\1/p' "$dir/.vmlinux.unstripped.cmd")
  [ -n "$f" ] || { echo "I-MEM: no KBUILD_LDFLAGS in $dir/.vmlinux.unstripped.cmd" >&2; exit 1; }
  awk -F '\t' -v f="$f" '!/^#/ && NF == 2 { f = f sprintf(" -u __imem_hole_%04d", n++) } END { print f }' "$policy" ;;
verify)
  python3 "$tools/verify_policy.py" --build-dir "$dir" --policy "$policy" --report "$dir/.imem-policy-report.json" --cross "$4"
  python3 "$tools/scan_dynamic_code.py" --reference "$dir" --config "$dir/.config" --cross "$4" --gate-window
  sha256sum < "$policy" > "$stamp" ;;
*) echo "usage: $0 reset|apply|ldflags|verify LINUX_DIR POLICY [CROSS]" >&2; exit 1 ;;
esac
