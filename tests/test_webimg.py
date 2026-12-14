# SPDX-License-Identifier: GPL-2.0-only
"""U1/U2: the stock web upgrade's checks (boa UpgradeByData, stock firmware) as an offline checker and packer."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import webimg  # noqa: E402

VENDOR = Path(os.environ.get("N302R_STOCK_IMAGE", "/nonexistent"))  # the vendor's image, kept outside the repository


class Checker(unittest.TestCase):
    def image(self):
        return webimg.pack([("w6cg", 0x10000, 0x10000, b"web pages" * 100),
                            ("cr6c", 0x80500000, 0x60000, b"kernel" * 1000),
                            ("r6cr", 0x2d0000, 0x180000, b"rootfs" * 1001)])

    def test_packed_image_passes_and_lists_where_each_section_goes(self):
        secs = webimg.check(self.image())
        self.assertEqual([(s.magic, s.device, s.flash_offset) for s in secs],
                         [("w6cg", "/dev/mtdblock0", 0x10000), ("cr6c", "/dev/mtdblock0", 0x60000), ("r6cr", "/dev/mtdblock1", 0)])

    def test_each_of_boas_rejections(self):
        img = self.image()
        cases = {
            "Invalid file format.": b"junk" + img[4:],
            "Image checksum mismatched.": img[:0x500] + bytes([img[0x500] ^ 1]) + img[0x501:],  # inside the kernel
            "Invalid firmware.": img[:-len(webimg.MODEL)],
            "No valid image.": webimg.MODEL,
        }
        for msg, bad in cases.items():
            with self.assertRaisesRegex(webimg.Rejected, msg.replace(".", r"\.")):
                webimg.check(bad)

    def test_too_big_for_the_partition_is_refused_here_though_boa_would_write_it(self):
        img = webimg.pack([("cr6c", 0x80500000, 0x60000, bytes(0x120000))])
        with self.assertRaisesRegex(webimg.Rejected, "mtd0"):
            webimg.check(img)

    @unittest.skipUnless(VENDOR.exists(), "set N302R_STOCK_IMAGE to the vendor's image")
    def test_vendor_file_passes_and_repacks_byte_identical(self):
        data = VENDOR.read_bytes()
        secs = webimg.check(data)
        self.assertEqual([s.magic for s in secs], ["w6cg", "cr6c", "r6cr"])
        repacked = webimg.pack([(s.magic, s.start, s.burn, s.payload[:-webimg.FIX[s.magic]]) for s in secs])
        self.assertEqual(repacked, data)


if __name__ == "__main__":
    unittest.main()


class FromBackup(unittest.TestCase):
    def test_the_units_image_rewrites_exactly_the_bytes_on_flash(self):
        import os
        import struct
        web = webimg.pack([("w6cg", 0x10000, 0x10000, os.urandom(3001))])[:-len(webimg.MODEL)]
        kern = webimg.pack([("cr6c", 0x80500000, 0x60000, os.urandom(5000))])[:-len(webimg.MODEL)]
        mtd0 = bytearray(os.urandom(webimg.MTD0))
        mtd0[0x10000:0x10000 + len(web)], mtd0[0x60000:0x60000 + len(kern)] = web, kern
        sq = bytearray(os.urandom(7001))
        sq[40:48] = struct.pack("<Q", len(sq))
        root = webimg.pack([("r6cr", 0, 0, bytes(sq) + b"\0" * 999)])[16:-len(webimg.MODEL)]  # padded, then the fix
        mtd1 = root + os.urandom(webimg.MTD1 - len(root))
        secs = webimg.check(webimg.from_backup(bytes(mtd0), mtd1))
        self.assertEqual([s.magic for s in secs], ["w6cg", "cr6c", "r6cr"])
        for dev, off, data in webimg.writes(secs):
            self.assertEqual((bytes(mtd0) if dev.endswith("0") else mtd1)[off:off + len(data)], data, dev)
        self.assertEqual(len(secs[2].payload), len(root))
        rec = webimg.check(webimg.from_backup(bytes(mtd0), mtd1, web=False))
        self.assertEqual([(s.magic, s.burn) for s in rec], [("cr6c", 0x60000), ("r6cr", 0x180000)])


class BurnAddresses(unittest.TestCase):
    def test_sections_the_bootloader_would_write_over_itself_are_refused(self):
        for sec in (("cr6c", 0x80500000, 0x0, b"k" * 64), ("w6cg", 0x6000, 0x6000, b"w" * 64), ("r6cr", 0x2d0000, 0, b"r" * 64)):
            with self.assertRaisesRegex(webimg.Rejected, "burn address"):
                webimg.check(webimg.pack([sec]))


class OurImage(unittest.TestCase):
    """U4: the stock bootloader boots a cr6c kernel only with a rootfs whose 16-bit sum checks out (stage 2 at
    0x80407f0c), at 0xe0000/0xf0000/0x130000 or at 0x180000+ in 64 KiB steps. Ours is a 4 KiB v3-style stub at
    0x180000, then OpenWrt's squashfs v4 at 0x181000."""

    def flash(self, kernel=b"k" * 0x1000, squashfs=None):
        import struct
        squashfs = squashfs or b"hsqs" + bytes(24) + struct.pack("<HH", 4, 0) + bytes(0x2000)
        img = webimg.build(kernel, 0x80640000, squashfs)
        mtd0, mtd1 = bytearray(webimg.MTD0), bytearray(webimg.MTD1)
        return img, webimg.compose(webimg.check(img), bytes(mtd0), bytes(mtd1))

    def test_stub_is_4k_hsqs_with_a_zero_sum_over_the_bytes_the_bootloader_reads(self):
        import struct
        stub = webimg.v3_stub()
        self.assertEqual(len(stub), 0x1000)
        self.assertEqual(stub[:4], b"hsqs")
        n = struct.unpack(">I", stub[8:12])[0] + 0x282
        self.assertEqual(webimg.sum16(stub[:n]), 0)

    def test_built_image_passes_and_lands_where_the_bootloader_looks(self):
        img, flash = self.flash()
        self.assertEqual([(s.magic, s.burn) for s in webimg.check(img)], [("cr6c", 0x60000), ("r6cr", 0x180000)])
        self.assertEqual(flash[0x60000:0x60004], b"cr6c")
        self.assertEqual(flash[0x180000:0x181000], webimg.v3_stub())
        self.assertEqual(flash[0x181000:0x181004], b"hsqs")
        webimg.check_layout(flash)

    def test_a_stub_with_a_bad_sum_is_refused(self):
        _, flash = self.flash()
        flash = bytearray(flash)
        flash[0x180100] ^= 1
        with self.assertRaisesRegex(webimg.Rejected, "stub"):
            webimg.check_layout(bytes(flash))

    def test_a_squashfs_magic_at_a_slot_the_bootloader_tries_first_is_refused(self):
        for off in (0xe0000, 0xf0000, 0x130000):
            for magic in (b"hsqs", b"sqsh"):
                kernel = bytearray(b"k" * 0xe0000)
                kernel[off - 0x60010:off - 0x60010 + 4] = magic
                _, flash = self.flash(bytes(kernel))
                with self.assertRaisesRegex(webimg.Rejected, f"{off:#x}"):
                    webimg.check_layout(flash)

    def test_a_kernel_header_at_a_4k_step_after_0x60000_is_refused(self):
        for magic in (b"cr6c", b"cs6c"):
            kernel = bytearray(b"k" * 0x3000)
            kernel[0x2000 - 16:0x2000 - 16 + 4] = magic  # flash 0x62000
            _, flash = self.flash(bytes(kernel))
            with self.assertRaisesRegex(webimg.Rejected, "0x62000"):
                webimg.check_layout(flash)

    def test_a_stale_header_left_on_flash_past_our_kernel_counts_too(self):
        img, _ = self.flash()
        mtd0 = bytearray(webimg.MTD0)
        mtd0[0x170000:0x170004] = b"cr6c"
        with self.assertRaisesRegex(webimg.Rejected, "0x170000"):
            webimg.check_layout(webimg.compose(webimg.check(img), bytes(mtd0), bytes(webimg.MTD1)))

    def test_rootfs_after_the_stub_must_be_squashfs_v4(self):
        _, flash = self.flash(squashfs=b"hsqs" + bytes(0x2000))
        with self.assertRaisesRegex(webimg.Rejected, "v4"):
            webimg.check_layout(flash)

    def test_kernel_too_big_for_the_slot_with_its_margin_is_refused(self):
        with self.assertRaisesRegex(webimg.Rejected, "kernel"):
            webimg.build(bytes(0x118000), 0x80640000, b"hsqs" + bytes(0x100))


class Cs6c(unittest.TestCase):
    """M5: kernel and squashfs in one cs6c section for the bootloader's TFTP (docs/openwrt.md)."""

    @staticmethod
    def squashfs(n=0x3000):
        import struct
        sq = bytearray(n)
        sq[:4], sq[28:30], sq[40:48] = b"hsqs", struct.pack("<H", 4), struct.pack("<Q", n)
        return bytes(sq)

    def flash(self, kernel=b"k" * 0x2345, squashfs=None):
        img = webimg.build_cs6c(kernel, 0x80640000, squashfs or self.squashfs())
        flash = bytearray(b"\xff" * 0x400000)
        s = webimg.check(img, tftp=True)[0]
        flash[s.burn:s.burn + s.flash_size] = webimg.writes([s])[0][2]
        return img, flash

    def test_one_section_at_0x60000_with_the_squashfs_on_the_next_4k_step(self):
        img, flash = self.flash()
        self.assertEqual([(s.magic, s.start, s.burn) for s in webimg.check(img, tftp=True)], [("cs6c", 0x80640000, 0x60000)])
        self.assertEqual(webimg.check_cs6c(flash)[0], 0x63000)        # 0x60010 + 0x2345 -> 0x63000

    def test_boa_refuses_it(self):
        with self.assertRaisesRegex(webimg.Rejected, "Invalid file format"):
            webimg.check(self.flash()[0])

    def test_must_end_before_the_flash_log(self):
        with self.assertRaisesRegex(webimg.Rejected, "flash log"):
            webimg.build_cs6c(bytes(0x200000), 0x80640000, self.squashfs(webimg.LOG - 0x260000))

    def test_a_kernel_header_at_a_4k_step_is_refused(self):
        kernel = bytearray(b"k" * 0x3000)
        kernel[0x2000 - 16:0x2000 - 12] = b"cr6c"
        with self.assertRaisesRegex(webimg.Rejected, "0x62000"):
            webimg.check_cs6c(self.flash(bytes(kernel))[1])

    def test_a_squashfs_running_past_the_section_is_refused(self):
        _, flash = self.flash()
        flash[0x63000 + 40] = 0xff
        with self.assertRaisesRegex(webimg.Rejected, "squashfs"):
            webimg.check_cs6c(flash)
