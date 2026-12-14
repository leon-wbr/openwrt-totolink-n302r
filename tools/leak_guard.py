#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Fails if the maintainer's unit or home network shows up in the repository again (the PR CI's leak guard).

  tools/leak_guard.py        the tracked files of the checkout in the current directory
  tools/leak_guard.py -      text on stdin, e.g. `git log -p --format= BASE..HEAD | tools/leak_guard.py -`

Prints path:line and what was found, never the value: CI logs of a public repository are public.
"""
import hashlib
import os
import re
import subprocess
import sys

# PBKDF2 digests of MACs that must never come back (12 lower-case hex digits), so the list doesn't spell them out
KNOWN = {
    "1d7a63745429cb42face616ae031fae2bed51170d8b46d6530a549dfaa84769a",
    "f3b6f6781abf897f93a5503c68304946027ffcfe99ec13e30418d24b693ddf49",
    "fccf4870453a4f2e4e0c478fefbab5f630cfb905c72d61b3f95dc608e41528a9",
}
UNIT_OUI = "5c925e"  # Zioncom, on the unit: only masked (xx) or test values may follow it
TEST_NIC = {"0000b0"}
MAC = re.compile(r"(?<![0-9a-f:-])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f:-])|(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])", re.I)
RULES = [
    (re.compile(r"(?<![\d.])192\.168\.0\.(?!1(?![\d]))\d{1,3}(?![\d.])"), "an address on the home LAN"),
    (re.compile("/" r"Users/[^/\s]+/"), "a home directory path"),
    (re.compile(r"\benp\d+s\d+f\d+\b"), "a host's interface name"),
    (re.compile(r"V\d+(?:[._]\d+)+[\w%.-]*\.(?:web|bin|img|trx|zip|rar)\b", re.I), "a vendor firmware file name"),
    (re.compile(r"\bV?\d+\.\d+\.\d+[-_]B\d{8}"), "a vendor firmware build stamp"),
    (re.compile(r"https?://\S+\.(?:web|bin|img|trx)\b", re.I), "a firmware download link"),
]
FIRMWARE = re.compile(r"^drivers/rtl8192cd/WlanHAL/Data/8192E/[^/]+\.bin$")
NEVER = re.compile(r"(^|/)backup/|\.(bin|web|dat|img|pcap)$")
_digests = {}


def digest(mac):
    if mac not in _digests:
        _digests[mac] = hashlib.pbkdf2_hmac("sha256", mac.encode(), b"n302r-leak-guard", 20_000).hex()
    return _digests[mac]


def findings(text):
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in MAC.finditer(line):
            mac = re.sub(r"[:-]", "", m.group()).lower()
            if mac.startswith(UNIT_OUI) and mac[6:] not in TEST_NIC:
                out.append((n, "a concrete MAC with the unit's OUI"))
            elif digest(mac) in KNOWN:
                out.append((n, "a listed MAC"))
        out += [(n, what) for rx, what in RULES if rx.search(line)]
    return out


def forbidden(paths):
    return [p for p in paths if NEVER.search(p) and not FIRMWARE.match(p)]


def main(args):
    if args == ["-"]:
        hits = [f"stdin:{n}: {what}" for n, what in findings(sys.stdin.read())]
    else:
        paths = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")[:-1]
        hits = [f"{p}: must never be tracked" for p in forbidden(paths)]
        for p in paths:
            if os.path.isfile(p) and not os.path.islink(p) and not FIRMWARE.match(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    hits += [f"{p}:{n}: {what}" for n, what in findings(f.read())]
    print("\n".join(hits) or "leak guard: clean")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
