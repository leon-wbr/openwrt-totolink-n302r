# SPDX-License-Identifier: GPL-2.0-only
"""Walk a Realtek SDK .web firmware image: list each section header (sig, start, burn addr, len)."""
import struct
import sys

SIGS = {b"w6cg": "web pages", b"w6cb": "web pages", b"cs6c": "linux kernel", b"cr6c": "linux kernel (root)",
        b"r6cr": "root fs", b"hsqs": "squashfs (raw)", b"cs6b": "linux kernel", b"r6br": "root fs",
        b"boot": "bootloader", b"APPS": "apps"}

data = open(sys.argv[1], "rb").read()
print(f"image size {len(data)} (0x{len(data):x})")
off = 0
while off + 16 <= len(data):
    sig = data[off:off + 4]
    if sig not in SIGS:
        nxt = min((data.find(s, off + 1) for s in SIGS if data.find(s, off + 1) != -1), default=-1)
        if nxt == -1:
            print(f"0x{off:08x}: no further header ({len(data) - off} trailing bytes)")
            break
        print(f"0x{off:08x}: unknown {sig!r}, skipping to 0x{nxt:x}")
        off = nxt
        continue
    start, burn, length = struct.unpack(">III", data[off + 4:off + 16])
    payload = data[off + 16:off + 16 + 8]
    print(f"0x{off:08x}: {sig.decode()} ({SIGS[sig]}) start=0x{start:08x} flash_burn_addr=0x{burn:08x} "
          f"len=0x{length:x} ({length}) payload starts {payload[:4]!r}")
    off += 16 + length
