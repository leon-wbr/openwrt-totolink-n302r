# SPDX-License-Identifier: GPL-2.0-only
"""M4: the RF calibration (H601 at flash 0x6000) is never writable from Linux, in every N302R DTS and kernel config."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
H601 = range(0x6000, 0x7000)
PART = re.compile(r"partition@(\w+)\s*\{(.*?)\};", re.S)
U5_DTSI = re.compile(r'#include "(rtl8196e-[\w-]+)-u5\.dtsi"')   # openwrt/build.sh copies the board DTS in under this name


def partitions(dts, nodes=None):
    """Partition nodes by unit address; a node without reg overrides the included board's node of that address."""
    nodes = {} if nodes is None else nodes
    if m := U5_DTSI.search(dts):
        partitions((ROOT / "toolchain/kernel/dts" / f"{m[1]}.dts").read_text(), nodes)
    for addr, body in PART.findall(dts):
        if reg := re.search(r"reg\s*=\s*<\s*(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s*>", body):
            start, size = (int(x, 16) for x in reg.groups())
            nodes[addr] = [range(start, start + size), "read-only;" in body]
        if "/delete-property/ read-only;" in body:
            nodes[addr][1] = False
    return [tuple(n) for n in nodes.values()]


class H601ReadOnly(unittest.TestCase):
    def test_every_n302r_dts_covers_h601_read_only(self):
        files = [p for p in ROOT.glob("**/*n302r*.dts") if ".claude" not in p.relative_to(ROOT).parts]
        self.assertTrue(files)
        for f in files:
            parts = list(partitions(f.read_text()))
            covering = [ro for r, ro in parts if H601.start in r and H601.stop - 1 in r]
            self.assertEqual(covering, [True], f)
            for r, ro in parts:
                if not ro:
                    self.assertTrue(r.start >= H601.stop or r.stop <= H601.start, f"{f}: writable {r} overlaps H601")

    def test_no_kernel_config_exposes_the_whole_chip(self):
        for f in ROOT.glob("**/*config*"):
            if f.is_file() and ".claude" not in f.relative_to(ROOT).parts and f.suffix not in (".py", ".md"):
                self.assertNotIn("CONFIG_MTD_PARTITIONED_MASTER=y", f.read_text(errors="replace"), f)


if __name__ == "__main__":
    unittest.main()
