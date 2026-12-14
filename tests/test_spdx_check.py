# SPDX-License-Identifier: GPL-2.0-only
"""tools/spdx_check.py: the licence statements of the tree against LICENSES/."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import spdx_check  # noqa: E402

TAG = "SPDX-License-" "Identifier:"  # split, so the checker doesn't read this file's examples as statements
GPL2 = "Valid-License-Identifier: GPL-2.0-only\nValid-License-Identifier: GPL-2.0+\nLicense-Text:\n\nGPL\n"
TREE = {
    "LICENSES/GPL-2.0": GPL2,
    "LICENSES/MIT": "Valid-License-Identifier: MIT\nLicense-Text:\n\nMIT\n",
    "COPYING": f"\t{TAG} GPL-2.0-only\n",
    "tools/spdx_check.list": "# patches\nopenwrt/patches/*.patch MIT\nopenwrt/feed/*/files/** GPL-2.0-only\n",
    "tools/a.py": f"#!/usr/bin/env python3\n# {TAG} GPL-2.0-only\n",
    "tools/b.c": f"/* {TAG} GPL-2.0+ */\n",
    "openwrt/patches/0001.patch": "--- a\n+++ b\n",
    "openwrt/feed/x/files/init": "#!/bin/sh\necho\n",
    "tests/__init__.py": "",
    "docs/x.md": f"Use `{TAG} GPL-2.0-only` and the like.\n",
    "drivers/rtl8192cd/LICENSING": "LICENSING GPL-2.0-only\nWlanHAL/** GPL-2.0-only\nfoo.c GPL-2.0-only AND MIT\n",
    "drivers/rtl8192cd/foo.c": "/* Copyright Realtek */\n",
    "drivers/rtl8192cd/WlanHAL/fw.bin": b"\x00\xff\xfe",
    "drivers/rtl8192cd/Makefile": f"# {TAG} GPL-2.0-only\n",
}


class Check(unittest.TestCase):
    def run_on(self, **changes):
        tree = {**TREE, **{k.replace("__", "/").replace("_DOT_", "."): v for k, v in changes.items()}}
        with tempfile.TemporaryDirectory() as root:
            for path, body in tree.items():
                if body is None:
                    continue
                os.makedirs(os.path.join(root, os.path.dirname(path)), exist_ok=True)
                with open(os.path.join(root, path), "wb" if isinstance(body, bytes) else "w") as f:
                    f.write(body)
            return spdx_check.check(root, sorted(p for p, b in tree.items() if b is not None))

    def test_the_sample_tree_is_clean(self):
        self.assertEqual(self.run_on(), [])

    def test_a_bad_identifier_fails(self):
        self.assertEqual(self.run_on(tools__c_DOT_py=f"# {TAG} GPL-2.0-onyl\n"),
                         ["tools/c.py:1: GPL-2.0-onyl is not a Valid-License-Identifier in LICENSES/"])
        self.assertEqual(self.run_on(tools__c_DOT_py=f"# {TAG} GPL-2.0-only OR\n"),
                         ["tools/c.py:1: not an SPDX expression: 'GPL-2.0-only OR'"])

    def test_an_unknown_identifier_in_a_patch_or_a_doc_fails(self):
        self.assertEqual(self.run_on(openwrt__patches__0001_DOT_patch=f"+ * {TAG} BSD-3-Clause\n"),
                         ["openwrt/patches/0001.patch:1: BSD-3-Clause is not a Valid-License-Identifier in LICENSES/"])
        self.assertEqual(self.run_on(docs__x_DOT_md=f"`{TAG} GPL-3.0-only`\n"),
                         ["docs/x.md:1: GPL-3.0-only is not a Valid-License-Identifier in LICENSES/"])

    def test_a_source_of_ours_without_a_header_fails(self):
        self.assertEqual(self.run_on(tools__c_DOT_sh="#!/bin/sh\necho\n"),
                         ["tools/c.sh: no SPDX-License-" "Identifier on its first line (or the second, after #!)"])
        self.assertEqual(self.run_on(tools__Makefile=f"all:\n# {TAG} GPL-2.0-only\n"),
                         ["tools/Makefile: no SPDX-License-" "Identifier on its first line (or the second, after #!)"])

    def test_data_and_docs_need_no_header(self):
        self.assertEqual(self.run_on(openwrt__n302r_DOT_config="CONFIG_X=y\n", README_DOT_md="# x\n"), [])

    def test_an_orphan_licence_fails(self):
        self.assertEqual(self.run_on(LICENSES__ISC="Valid-License-Identifier: ISC\nLicense-Text:\n\nISC\n"),
                         ["LICENSES/ISC: used by no file"])

    def test_a_licence_only_mentioned_in_docs_is_still_an_orphan(self):
        tree = {"LICENSES/ISC": "Valid-License-Identifier: ISC\nLicense-Text:\n\nISC\n", "docs/y.md": f"{TAG} ISC\n"}
        self.assertEqual(self.run_on(**{k.replace("/", "__").replace(".", "_DOT_"): v for k, v in tree.items()}),
                         ["LICENSES/ISC: used by no file"])

    def test_a_licence_file_without_preamble_fails(self):
        self.assertEqual(self.run_on(LICENSES__MIT="MIT License\n"),
                         ["LICENSES/MIT: no License-Text: line", "LICENSES/MIT: no Valid-License-Identifier",
                          "tools/spdx_check.list:2: MIT is not a Valid-License-Identifier in LICENSES/",
                          "drivers/rtl8192cd/LICENSING:3: MIT is not a Valid-License-Identifier in LICENSES/"])

    def test_an_uncovered_driver_file_fails(self):
        self.assertEqual(self.run_on(drivers__rtl8192cd__bar_DOT_c="/* Realtek */\n"),
                         ["drivers/rtl8192cd/bar.c: neither an SPDX line nor an entry in drivers/rtl8192cd/LICENSING"])

    def test_a_listing_line_that_matches_nothing_fails(self):
        self.assertEqual(self.run_on(drivers__rtl8192cd__foo_DOT_c=None),
                         ["drivers/rtl8192cd/LICENSING:3: drivers/rtl8192cd/foo.c matches no file"])


class Expressions(unittest.TestCase):
    def test_valid_expressions_give_their_identifiers(self):
        self.assertEqual(spdx_check.ids("GPL-2.0-only"), ["GPL-2.0-only"])
        self.assertEqual(spdx_check.ids("(GPL-2.0+ OR MIT) AND LicenseRef-X"), ["GPL-2.0+", "MIT", "LicenseRef-X"])
        self.assertEqual(spdx_check.ids("GPL-2.0 WITH Linux-syscall-note"), ["GPL-2.0", "Linux-syscall-note"])

    def test_invalid_expressions_give_none(self):
        for expr in ("", "AND MIT", "MIT AND", "(MIT", "MIT)", "MIT MIT", "MIT, GPL-2.0", "MIT WITH", '"MIT"'):
            self.assertIsNone(spdx_check.ids(expr), expr)


if __name__ == "__main__":
    unittest.main()
