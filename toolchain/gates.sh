#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image after any toolchain build: what the stock RLX4181 must never be handed.
# T1b ISA probe (20261211-004541): SIGILL on rdhwr, tge, teq, mul; lwl/lwr, ll/sc, movn/movz, sync run.
set -euo pipefail
T=/w/x-tools/mips-lexra-linux-musl/bin/mips-lexra-linux-musl-
printf 'struct __attribute__((packed)) w { char c; int i; };\nint f(struct w *p) { return p->i; }\nint g(int a, int b) { return a * b + a / b; }\n' > /tmp/u.c
${T}gcc -O2 -c -o /tmp/u.o /tmp/u.c
! ${T}objdump -d /tmp/u.o | grep -E '\s(lwl|lwr|swl|swr|mul|teq|tne|tge)\s'
! ${T}objdump -d /w/x-tools/mips-lexra-linux-musl/mips-lexra-linux-musl/sysroot/usr/lib/libc.a | grep -E '\srdhwr\s'
${T}gcc --version | head -n 1
echo TOOLCHAIN_OK
