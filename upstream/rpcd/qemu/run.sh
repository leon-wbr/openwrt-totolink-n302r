#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# usage: run.sh DIR LOGNAME MODE -- copies repro.sh into the VM on :2222 (ssh key DIR/key), runs it, logs to DIR/LOGNAME.log
set -euo pipefail
D=$1
S="ssh -i $D/key -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
$S 'cat > /tmp/repro.sh' < "$(dirname "$0")/repro.sh"
{ echo "=== $2 mode=$3 $(date -u +%FT%TZ)"; $S "sh /tmp/repro.sh $3"; } 2>&1 | tee "$D/$2.log"
