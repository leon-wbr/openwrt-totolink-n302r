#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Checks the licence statements of the tracked files against LICENSES/, as the kernel's scripts/spdxcheck.py does.

  tools/spdx_check.py        the checkout in the current directory

- Every SPDX identifier line is a valid expression whose identifiers are Valid-License-Identifiers in LICENSES/.
- Our own sources carry one on their first line (the second after #!), unless tools/spdx_check.list lists them.
- Every file of drivers/rtl8192cd/ carries one or is listed in drivers/rtl8192cd/LICENSING.
- Every listing line matches a file, and every LICENSES/ file is used.
"""
import os
import re
import subprocess
import sys

TAG = re.compile("SPDX-License-" r"Identifier:\s*(.*?)\s*(?:\*/|-->|`|$)")
TOKEN = re.compile(r"\s*(\(|\)|[A-Za-z0-9.+-]+)")
DRIVER = "drivers/rtl8192cd/"
LISTINGS = {"tools/spdx_check.list": "", DRIVER + "LICENSING": DRIVER}
SOURCE_EXT = (".c", ".h", ".py", ".sh", ".dts", ".dtsi", ".mk", ".yml", ".yaml")
SOURCE_NAMES = {"Makefile", "Kbuild", "Dockerfile"}


def ids(expr):
    """The identifiers of an SPDX expression, or None if it isn't one."""
    toks, pos = [], 0
    while pos < len(expr.rstrip()):
        m = TOKEN.match(expr, pos)
        if not m:
            return None
        toks.append(m.group(1))
        pos = m.end()
    found, i = [], 0

    def term():
        nonlocal i
        if i < len(toks) and toks[i] == "(":
            i += 1
            if not compound() or i >= len(toks) or toks[i] != ")":
                return False
            i += 1
            return True
        if i >= len(toks) or toks[i] in ("(", ")", "AND", "OR", "WITH"):
            return False
        found.append(toks[i])
        i += 1
        if i < len(toks) and toks[i] == "WITH":
            i += 1
            if i >= len(toks) or toks[i] in ("(", ")", "AND", "OR", "WITH"):
                return False
            found.append(toks[i])
            i += 1
        return True

    def compound():
        nonlocal i
        if not term():
            return False
        while i < len(toks) and toks[i] in ("AND", "OR"):
            i += 1
            if not term():
                return False
        return True

    return found if toks and compound() and i == len(toks) else None


def licences(root, paths):
    """Valid-License-Identifier -> LICENSES/ file, and problems with the files."""
    valid, problems = {}, []
    for p in paths:
        if not p.startswith("LICENSES/"):
            continue
        with open(os.path.join(root, p), encoding="utf-8") as f:
            head = f.read().split("\nLicense-Text:\n", 1)
        if len(head) < 2:
            problems.append(f"{p}: no License-Text: line")
        names = re.findall(r"^Valid-License-Identifier:\s*(\S+)\s*$", head[0], re.M)
        if not names:
            problems.append(f"{p}: no Valid-License-Identifier")
        for n in names:
            if n in valid:
                problems.append(f"{p}: {n} is already valid in {valid[n]}")
            valid.setdefault(n, p)
    return valid, problems


def glob(pattern):
    rx = "".join(".*" if part == "**" else "[^/]*" if part == "*" else "[^/]" if part == "?" else re.escape(part)
                 for part in re.split(r"(\*\*|\*|\?)", pattern))
    return re.compile(rx + r"\Z")


def listing(root, path, base):
    """(line number, pattern, expression) of a listing: '<glob> <SPDX expression>', paths relative to base."""
    with open(os.path.join(root, path), encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if line and not line.startswith("#"):
                pattern, _, expr = line.partition(" ")
                yield n, base + pattern, expr.strip()


def is_source(path, first):
    name = os.path.basename(path)
    return name.endswith(SOURCE_EXT) or name in SOURCE_NAMES or first.startswith("#!")


def check(root, paths):
    valid, problems = licences(root, paths)
    used = set()

    def resolve(where, expr, counts=True):
        found = ids(expr)
        if found is None:
            problems.append(f"{where}: not an SPDX expression: {expr!r}")
            return
        for i in found:
            if i in valid:
                if counts:
                    used.add(valid[i])
            else:
                problems.append(f"{where}: {i} is not a Valid-License-Identifier in LICENSES/")

    listed = {}
    for lpath, base in LISTINGS.items():
        if lpath not in paths:
            problems.append(f"{lpath}: missing")
            continue
        for n, pattern, expr in listing(root, lpath, base):
            resolve(f"{lpath}:{n}", expr)
            rx = glob(pattern)
            hits = [p for p in paths if rx.match(p)]
            if not hits:
                problems.append(f"{lpath}:{n}: {pattern} matches no file")
            listed.update(dict.fromkeys(hits, True))

    for p in paths:
        full = os.path.join(root, p)
        if p.startswith("LICENSES/") or os.path.islink(full):
            continue
        try:
            with open(full, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except UnicodeDecodeError:
            lines = []
        tagged = False
        for n, line in enumerate(lines, 1):
            m = TAG.search(line)
            if m:
                tagged = tagged or n == 1 or n == 2 and lines[0].startswith("#!")
                resolve(f"{p}:{n}", m.group(1), counts=not p.endswith(".md"))
        if tagged or p in listed:
            continue
        if p.startswith(DRIVER):
            problems.append(f"{p}: neither an SPDX line nor an entry in {DRIVER}LICENSING")
        elif lines and not p.endswith(".patch") and is_source(p, lines[0]):
            problems.append(f"{p}: no SPDX-License-" "Identifier on its first line (or the second, after #!)")

    problems += [f"{p}: used by no file" for p in sorted(set(valid.values()) - used)]
    return problems


def main(args):
    paths = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")[:-1]
    problems = check(".", paths)
    print("\n".join(problems) or f"spdx check: clean ({len(paths)} files)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
