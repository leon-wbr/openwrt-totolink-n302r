# SPDX-License-Identifier: GPL-2.0-only
"""Turn a binary into a paste-in BusyBox-ash script that rebuilds it in the router's RAM.

The stock box has no wget/nc/tftp/chmod/md5sum/cksum, but ash has a builtin printf and BusyBox has
bunzip2. So the binary goes over bzip2-compressed as printf octal escapes, and bunzip2's block and
stream CRCs are the checksum. It is decompressed into a copy of /bin/busybox, so the executable bit
survives (`>` truncates the file but keeps its mode). Lines stay under ash's 1024-char edit buffer.
Each line appends CHUNK bytes, so a cut-off upload resumes at line `wc -c < DEST.bz2` // CHUNK.

    python3 -I payload/mk_upload.py BINARY /tmp/NAME > upload.sh   # paste by hand, or `tt` sends it

Based on mk_upload.py from the totolink-openwrt-1210 run (plain printf, no compression or CRC).
"""
import bz2
import sys

CHUNK = 64  # -> ~260 chars of escapes per line: the router's pty dropped bytes from 25 back-to-back 800-char lines


class Upload:
    def __init__(self, data: bytes, dest: str):
        self.size, self.dest, self.z = len(data), dest, f"{dest}.bz2"
        self.packed = bz2.compress(data, 9)
        self.lines = [f"printf '{''.join(f'\\{b:03o}' for b in self.packed[i:i + CHUNK])}' >> {self.z}"
                      for i in range(0, len(self.packed), CHUNK)]
        self.finish = (f"cp /bin/busybox {dest} && bunzip2 -c {self.z} > {dest} && rm {self.z} "
                       f'&& [ "$(wc -c < {dest})" -eq {self.size} ] && echo "UPLOAD_OK {dest} {self.size} bytes, CRC good" '
                       f'|| echo "UPLOAD_FAIL {dest}: paste it again"')

    def resume_from(self, have: int) -> int:
        """Line to continue at, given the bytes already in DEST.bz2; -1 means start over."""
        return have // CHUNK if have % CHUNK == 0 and have <= len(self.packed) else -1


def script(data: bytes, dest: str) -> str:
    u = Upload(data, dest)
    out = [f"# {dest}: {u.size} bytes, {len(u.packed)} bzip2 bytes, {len(u.lines)} lines", f": > {u.z}"]
    for n, line in enumerate(u.lines, 1):
        out.append(line)
        if n % 50 == 0:
            out.append(f"echo 'line {n}: {n * CHUNK} bytes so far'")
    return "\n".join(out + [u.finish]) + "\n"


if __name__ == "__main__":
    src, dest = sys.argv[1], sys.argv[2]
    sys.stdout.write(script(open(src, "rb").read(), dest))
