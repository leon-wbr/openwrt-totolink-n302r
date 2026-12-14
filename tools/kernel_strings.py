# SPDX-License-Identifier: GPL-2.0-only
"""Find the LZMA payload inside the cr6c kernel section, decompress it, print SoC-relevant strings."""
import lzma
import re
import sys

data = open(sys.argv[1], "rb").read()
kstart, kend = 0x43810, 0x43810 + 0xfc802
kern = data[kstart:kend]

out = None
for m in re.finditer(rb"\x5d\x00\x00", kern):
    try:
        d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
        out = d.decompress(kern[m.start():])
        if len(out) > 1_000_000:
            print(f"LZMA kernel at section offset 0x{m.start():x}, decompressed {len(out)} bytes")
            break
    except lzma.LZMAError:
        continue

if out is None:
    sys.exit("no LZMA payload found")
if len(sys.argv) > 2:
    open(sys.argv[2], "wb").write(out)

pat = re.compile(rb"(Linux version [^\n\x00]+|RTL ?8\d{3}[A-Za-z0-9_\-]*|rtl8\d{3}[a-z0-9_\-]*|RLX[^\x00\n]{0,40}|"
                 rb"Lexra[^\x00\n]{0,40}|m25p80|spi[_ ]flash[^\x00\n]{0,30}|MX25L\w+|W25Q\w+|EN25\w+|GD25\w+|"
                 rb"mtdparts[^\x00\n]*|boot.?cmdline[^\x00\n]*|console=[^\x00\n]*|CONFIG_[A-Z0-9_]+|"
                 rb"Realtek[^\x00\n]{0,60}|vermagic[^\x00\n]*)")
seen = {}
for m in pat.finditer(out):
    s = m.group(0).decode("latin1")
    seen[s] = seen.get(s, 0) + 1
for s in sorted(seen):
    print(s)
