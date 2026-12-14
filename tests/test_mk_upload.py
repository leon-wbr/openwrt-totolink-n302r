# SPDX-License-Identifier: GPL-2.0-only
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payload"))
from mk_upload import script  # noqa: E402


class MkUploadTest(unittest.TestCase):
    def test_round_trip_keeps_bytes_and_exec_bit(self):
        data = bytes(range(256)) * 40 + b"%d %s \\ ' \"\n"
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "x")
            text = script(data, dest).replace("/bin/busybox", "/bin/ls")
            self.assertTrue(all(len(line) < 1024 for line in text.splitlines()))
            out = subprocess.run(["/bin/sh", "-c", text], capture_output=True, text=True).stdout
            self.assertIn("UPLOAD_OK", out)
            self.assertEqual(Path(dest).read_bytes(), data)
            self.assertTrue(os.access(dest, os.X_OK))

    def test_corrupted_paste_fails(self):
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "x")
            text = script(os.urandom(3000), dest).replace("/bin/busybox", "/bin/ls")
            text = text.replace("\\1", "\\2", 1)
            out = subprocess.run(["/bin/sh", "-c", text], capture_output=True, text=True).stdout
            self.assertIn("UPLOAD_FAIL", out)


if __name__ == "__main__":
    unittest.main()
