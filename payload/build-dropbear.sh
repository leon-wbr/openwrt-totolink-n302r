#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac (through `reeve heavy`), after T0: T2d's static dropbear multi-call (dropbear + dropbearkey)
# for the Lexra target, key-only, no zlib, no forwarding, into out/dropbearmulti.
#   reeve heavy --label totolink-dropbear -- bash payload/build-dropbear.sh
#   PW=1 …: U5's rootfs build with password auth too, left in /w/payload-build/dropbear-2025.88-pw (stock hops stay key-only)
# On the box: /tmp/dropbearmulti dropbear -R -D /var/ttssh -p 22   (-R makes host keys in /etc/dropbear -> /var/dropbear;
# -D: authorized_keys in RAM, in root's home (plan T2d note: / is group-writable, uid 500). No -s: password auth is compiled out, so
# this build rejects the flag, run 20261211-012437)
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
VOL=${VOL:-/Volumes/totolink-build}
mkdir -p "$REPO/out"
docker run --rm -e PW="${PW:-0}" -v "$VOL":/w -v "$REPO":/r totolink-lexra-build bash -c '
  set -euo pipefail
  X=mips-lexra-linux-musl; export PATH=/w/x-tools/$X/bin:$PATH
  S=/w/home/src; B=/w/payload-build; V=dropbear-2025.88; mkdir -p $S $B
  [ -s $S/$V.tar.bz2 ] || wget -q --tries=10 -O $S/$V.tar.bz2 https://matt.ucc.asn.au/dropbear/releases/$V.tar.bz2
  D=$B/$V; [ "$PW" = 1 ] && D=$B/$V-pw
  rm -rf $D && mkdir -p $D && tar -C $D --strip-components=1 -xf $S/$V.tar.bz2 && cd $D
  cat > localoptions.h <<EOF
#define DROPBEAR_X11FWD 0
#define DROPBEAR_SVR_AGENTFWD 0
#define DROPBEAR_CLI_AGENTFWD 0
#define DROPBEAR_SVR_LOCALTCPFWD 0
#define DROPBEAR_SVR_REMOTETCPFWD 0
#define DROPBEAR_SVR_PASSWORD_AUTH $PW
#define DROPBEAR_SVR_PAM_AUTH 0
#define DROPBEAR_SVR_PUBKEY_AUTH 1
#define DROPBEAR_ED25519 1
#define DROPBEAR_DSS 0
#define DROPBEAR_SFTPSERVER 0
#define DO_MOTD 0
#define DROPBEAR_DEFPORT "22"
EOF
  ./configure -q --host=$X --disable-zlib --enable-static --disable-lastlog --disable-utmp --disable-utmpx \
    --disable-wtmp --disable-wtmpx --disable-pututline --disable-pututxline CFLAGS=-Os
  make -s -j4 PROGRAMS="dropbear dropbearkey" MULTI=1 STATIC=1
  $X-strip dropbearmulti
  [ "$PW" = 1 ] && { ls -l $D/dropbearmulti; exit; }  # the rootfs build ISA-gates it
  cp dropbearmulti /r/out/dropbearmulti
  for f in dropbearmulti; do [ -f /r/out/$f ] || continue; ! $X-objdump -d /r/out/$f | grep -qE "\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s" || { echo "$f has lwl/lwr/swl/swr"; exit 1; }; done
  file /r/out/dropbearmulti; ls -l /r/out/dropbearmulti'
