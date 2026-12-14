# SPDX-License-Identifier: GPL-2.0-only
"""U6: the built 8192cd.ko answers iwpriv on 6.18 (docs/u6.md). The emulator has no radio, so this reads the module
itself: netdev_ops carries ndo_siocdevprivate (set_mib/get_mib are SIOCDEVPRIVATE+1/+2) and the iw_handler_def that
wireless_handlers points at lists privtab (SIOCGIWPRIV). tests/emu T-emu-5n drives the same wiring through the kernel."""
import os
import struct
import unittest
from pathlib import Path

KO = Path(os.environ.get("KO_8192CD", "/Volumes/totolink-build/wifi/build-linux-6.18.66-trim/8192cd.ko"))
R_MIPS_32 = 2


def elf(data):
    """Sections by name: (offset, size, bytes); symbols by name: (section index, value); REL entries per section."""
    shoff, = struct.unpack(">I", data[32:36])
    shentsize, shnum, shstrndx = struct.unpack(">HHH", data[46:52])
    sh = [struct.unpack(">IIIIIIIIII", data[shoff + i * shentsize:shoff + (i + 1) * shentsize]) for i in range(shnum)]
    strtab = lambda i, off: data[sh[i][4] + off:data.index(b"\0", sh[i][4] + off)].decode()
    names = [strtab(shstrndx, s[0]) for s in sh]
    symtab = next(i for i, s in enumerate(sh) if s[1] == 2)
    syms = []
    for off in range(sh[symtab][4], sh[symtab][4] + sh[symtab][5], 16):
        name, value, _, _, _, shndx = struct.unpack(">IIIBBH", data[off:off + 16])
        syms.append((strtab(sh[symtab][6], name), shndx, value))
    rels = {}
    for i, s in enumerate(sh):
        if s[1] == 9:  # SHT_REL
            rels[names[s[7]]] = [(o, info >> 8, info & 0xff) for o, info in
                                 (struct.unpack(">II", data[off:off + 8]) for off in range(s[4], s[4] + s[5], 8))]
    return names, sh, syms, rels


@unittest.skipUnless(KO.exists(), f"needs {KO} (toolchain/indocker.sh drivers/rtl8192cd/build.sh KDIR)")
class Ko(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = KO.read_bytes()
        cls.names, cls.sh, cls.syms, cls.rels = elf(cls.data)
        cls.sym = {n: (i, v) for n, i, v in cls.syms if n}

    def targets(self, name, size):
        """(target symbol or section name, in-place addend) of every R_MIPS_32 inside object `name`."""
        shndx, value = self.sym[name]
        sec = self.names[shndx]
        base = self.sh[shndx][4]
        out = []
        for off, si, typ in self.rels[sec]:
            if typ == R_MIPS_32 and value <= off < value + size:
                n, i, _ = self.syms[si]
                addend, = struct.unpack(">I", self.data[base + off:base + off + 4])
                out.append((n or self.names[i], addend))
        return out

    def test_netdev_ops_has_ndo_siocdevprivate(self):
        shndx, wrapper = self.sym["rtl8192cd_siocdevprivate"]
        self.assertIn((self.names[shndx], wrapper), self.targets("rtl8192cd_netdev_ops", 0x100))

    def test_wireless_handlers_list_privtab(self):
        self.assertIn(("privtab", 0), self.targets("rtl8192cd_priv_handler_def", 0x20))
        users = [o for rels in self.rels.values() for o, si, _ in rels if self.syms[si][0] == "rtl8192cd_priv_handler_def"]
        self.assertTrue(users, "nothing stores rtl8192cd_priv_handler_def (dev->wireless_handlers)")


if __name__ == "__main__":
    unittest.main()
