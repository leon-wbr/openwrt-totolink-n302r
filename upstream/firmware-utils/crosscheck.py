# SPDX-License-Identifier: GPL-2.0-only
"""Pack synthetic sections with tools/webimg.py and mkrtkweb, compare the outputs, and check both ways.

  python3 -I upstream/firmware-utils/crosscheck.py PATH/TO/mkrtkweb
"""
import os
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import webimg  # noqa: E402

TOOL, WORK = sys.argv[1], tempfile.mkdtemp(prefix="crosscheck-")
rng = random.Random(1214)
MODELS = [webimg.MODEL, b"TEST-BOARD-V1.0.0\n"]
CASES = [
    [("w6cg", 0x10000, 0x10000, 3001), ("cr6c", 0x80500000, 0x60000, 5000), ("r6cr", 0x2d0000, 0x180000, 7001)],
    [("cr6c", 0x80640000, 0x60000, 0x100001), ("r6cr", 0x2d0000, 0x180000, 0x200000)],
    [("cr6c", 0x80500000, 0x60000, 1)],
    [("w6cg", 0x10000, 0x10000, 0), ("r6cr", 0, 0x180000, 2)],
]
ok = 0
for ci, case in enumerate(CASES):
    for model in MODELS:
        webimg.MODEL = model
        secs, args = [], []
        for si, (magic, start, burn, n) in enumerate(case):
            payload = rng.randbytes(n)
            path = f"{WORK}/c{ci}s{si}.bin"
            open(path, "wb").write(payload)
            secs.append((magic, start, burn, payload))
            args += ["-s", f"{magic}:{start:#x}:{burn:#x}:{path}"]
        out = f"{WORK}/c{ci}.web"
        subprocess.run([TOOL, "-m", model.rstrip().decode(), "-o", out] + args, check=True)
        ref = webimg.pack(secs)
        same = open(out, "rb").read() == ref
        chk = subprocess.run([TOOL, "-m", model.rstrip().decode(), "-c", out], capture_output=True, text=True)
        bad = bytearray(ref)
        bad[30] ^= 1
        open(f"{out}.bad", "wb").write(bad)
        rej = subprocess.run([TOOL, "-m", model.rstrip().decode(), "-c", f"{out}.bad"], capture_output=True)
        print(f"case {ci} model {model.rstrip().decode()}: {len(ref)} B, "
              f"{'byte-identical' if same else 'DIFFERENT'}, check {'ok' if chk.returncode == 0 else 'FAILED'}, "
              f"corrupted copy {'rejected' if rej.returncode else 'ACCEPTED'}")
        ok += same and chk.returncode == 0 and rej.returncode != 0
total = len(CASES) * len(MODELS)
print(f"{ok}/{total} identical and checked")
sys.exit(ok != total)
