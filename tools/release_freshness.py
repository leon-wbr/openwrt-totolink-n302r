#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Checks README's security-update goal: a new image within 14 days of each OpenWrt 25.12 point release.

Reads the OpenWrt commit openwrt/build.sh pins (the 25.12 one when there is a BASE=25.12 block, else OWRT=), fetches
the commits (no trees) of the v25.12.N tags and the pins from upstream into a temporary bare repo, and finds the newest
point release each pin contains. Exits 1 when a point release the pin lacks is 14 or more days old. Also lists which
upstream point release each of our release tags (25.12.N-n302r.M, RELEASE.md) contains.

Metrics, from history alone: per point release, the days until the pin on the current branch first contained it
("pinned") and until our first release tag that contains it ("shipped"), and the days beyond the promise. A table on
stdout, also appended to $GITHUB_STEP_SUMMARY when that is set; --json prints the metrics instead of the table.

  python3 -I tools/release_freshness.py [--json] [--upstream URL] [--repo PATH] [--today YYYY-MM-DD]
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

SERIES = "25.12"
DAYS = 14
UPSTREAM = "https://github.com/openwrt/openwrt"
POINT = re.compile(rf"^v{re.escape(SERIES)}\.(\d+)$")
OURS = re.compile(r"^(\d+\.\d+\.\d+)-n302r\.(\d+)$")


def pin(build_sh):
    m = re.search(r"\bOWRT=([0-9a-f]{40}) OWRT_MAIN=", build_sh) or re.search(r"\bOWRT=([0-9a-f]{40})\b", build_sh)
    if not m:
        raise ValueError("no OWRT=<40 hex> in openwrt/build.sh")
    return m.group(1)


def _n(tag):
    return int(POINT.match(tag).group(1))


def point_releases(ls_remote):
    tags = {line.split("refs/tags/", 1)[1] for line in ls_remote.splitlines() if "refs/tags/" in line}
    return sorted((t for t in tags if POINT.match(t)), key=_n)


def our_releases(tags):
    ours = [t for t in tags if OURS.match(t)]
    ours.sort(key=lambda t: (tuple(map(int, OURS.match(t).group(1).split("."))), int(OURS.match(t).group(2))))
    return [(t, "v" + OURS.match(t).group(1)) for t in ours]


def verdict(dates, contained, pinned, today):
    """dates: point release -> its date; contained: the newest one the pin contains, or None."""
    tags = sorted(dates, key=_n)
    have = f"we pin {pinned[:12]} ({contained or f'no {SERIES} point release'})"
    missed = [t for t in tags if contained is None or _n(t) > _n(contained)]
    if not missed:
        return True, f"{have[:-1]}, the newest, released on {dates[contained]})"
    first = missed[0]
    age = (today - dates[first]).days
    msg = f"{first} released on {dates[first]}, {age} days ago; {have}"
    if age >= DAYS:
        return False, f"{msg}. The promise is {DAYS} days: RELEASE.md, \"When release-freshness fails\"."
    return True, f"{msg}. {DAYS - age} days left to ship it."


def adoption(tags, history):
    """history: (date, what, the newest point release it contains or None), oldest first -> tag: (date, what) or None."""
    return {t: next(((d, w) for d, w, has in history if has and _n(has) >= _n(t)), None) for t in tags}


def metrics(dates, adopted, today, start=None):
    """late: the days the check was red over that release, today included while it is still missing, and none before
    start (our first pin)."""
    rows, red = [], set()
    for t in sorted(dates, key=_n):
        when, by = adopted.get(t) or (None, None)
        days = range(max(dates[t] + timedelta(days=DAYS), start or dates[t]).toordinal(),
                     (when or today + timedelta(days=1)).toordinal())
        rows.append({"release": t, "released": dates[t].isoformat(), "adopted": when and when.isoformat(), "by": by,
                     "delay": max(0, ((when or today) - dates[t]).days), "late": len(days)})
        red.update(days)
    longest = max(rows, key=lambda r: r["delay"], default=None)
    now = next((r for r in rows if r["adopted"] is None and r["late"]), None)
    return {"since": start and start.isoformat(), "releases": rows, "totals": {
        "point_releases": len(rows),
        "on_time": sum(r["adopted"] is not None and not r["late"] for r in rows),
        "late": sum(bool(r["late"]) for r in rows),
        "pending": sum(r["adopted"] is None and not r["late"] for r in rows),
        "days_failed": len(red),
        "longest": longest and {"release": longest["release"], "delay": longest["delay"]},
        "median_delay": statistics.median(r["delay"] for r in rows) if rows else None,
        "currently_late": now and {"release": now["release"], "days": now["late"]}}}


def table(pinned, shipped):
    def cells(r):
        return [r["adopted"] or "-", r["by"] or "-", str(r["delay"]), str(r["late"])]

    def totals(name, t):
        line = (f"{name}: {t['point_releases']} point releases, {t['on_time']} on time, {t['late']} late, "
                f"{t['pending']} pending; {t['days_failed']} days failed")
        if t["longest"]:
            line += f"; longest delay {t['longest']['delay']} days ({t['longest']['release']}), median {t['median_delay']}"
        now = t["currently_late"]
        return line + (f"; late now by {now['days']} days ({now['release']})" if now else "")

    grid = [["release", "released", "pinned", "commit", "days", "late", "shipped", "tag", "days", "late"]]
    grid += [[p["release"], p["released"], *cells(p), *cells(s)]
             for p, s in zip(pinned["releases"], shipped["releases"])]
    widths = [max(len(row[i]) for row in grid) for i in range(len(grid[0]))]
    lines = ["  ".join(c.rjust(w) if i in (4, 5, 8, 9) else c.ljust(w)
                       for i, (c, w) in enumerate(zip(row, widths))).rstrip() for row in grid]
    since = [f"Days failed count from {pinned['since']}, the first pin in openwrt/build.sh."] if pinned["since"] else []
    return lines + ["", *since, totals("Pinned", pinned["totals"]), totals("Shipped", shipped["totals"])]


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _contained(gitdir, tags, commit):
    """The newest of tags (sorted) that is an ancestor of commit, or None."""
    for t in reversed(tags):
        r = subprocess.run(["git", "-C", gitdir, "merge-base", "--is-ancestor", f"{t}^{{commit}}", commit])
        if r.returncode == 0:
            return t
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--upstream", default=UPSTREAM)
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    ap.add_argument("--json", action="store_true", help="print the metrics as JSON instead of the table")
    a = ap.parse_args(argv)

    pinned = pin(Path(a.repo, "openwrt/build.sh").read_text())
    ours = our_releases(_git("-C", a.repo, "tag", "-l").split())
    pins = {t: pin(_git("-C", a.repo, "show", f"{t}:openwrt/build.sh")) for t, _ in ours}
    our_dates = dict(line.split() for line in _git("-C", a.repo, "for-each-ref", "--format=%(refname:strip=2) "
                                                   "%(creatordate:short)", "refs/tags").splitlines())
    history = []
    for line in _git("-C", a.repo, "log", "--first-parent", "--reverse", "--format=%H %cs", "HEAD", "--",
                     "openwrt/build.sh").splitlines():
        commit, day = line.split()
        try:
            history.append((date.fromisoformat(day), commit, pin(_git("-C", a.repo, "show", f"{commit}:openwrt/build.sh"))))
        except ValueError:
            continue
    tags = point_releases(_git("ls-remote", "--tags", a.upstream))
    if not tags:
        print(f"no v{SERIES}.N tag at {a.upstream}")
        return 1

    with tempfile.TemporaryDirectory() as gitdir:
        _git("init", "-q", "--bare", gitdir)
        _git("-C", gitdir, "-c", "uploadpack.allowFilter=true", "fetch", "-q", "--no-tags", "--filter=tree:0",
             a.upstream, *(f"refs/tags/{t}:refs/tags/{t}" for t in tags),
             *sorted({pinned, *pins.values(), *(p for _, _, p in history)}))
        dates = {}
        for line in _git("-C", gitdir, "for-each-ref", "--format=%(refname:strip=2) %(creatordate:short)",
                         "refs/tags").splitlines():
            t, d = line.split()
            dates[t] = date.fromisoformat(d)
        ok, msg = verdict(dates, _contained(gitdir, tags, pinned), pinned, a.today)
        has = {p: _contained(gitdir, tags, p) for p in {*pins.values(), *(p for _, _, p in history)}}
    start = history[0][0] if history else None
    pin_m = metrics(dates, adoption(tags, [(d, c[:12], has[p]) for d, c, p in history]), a.today, start)
    ship_m = metrics(dates, adoption(tags, sorted((date.fromisoformat(our_dates[t]), t, has[pins[t]])
                                                  for t, _ in ours)), a.today, start)
    out = [("OK: " if ok else "LATE: ") + msg, "", *table(pin_m, ship_m), "",
           "Our releases:" if ours else "Our releases: none yet (tags are named like 25.12.0-n302r.1, RELEASE.md)"]
    for t, named in ours:
        got = has[pins[t]] or f"no {SERIES} point release"
        out.append(f"  {t}: {got}" + ("" if got == named else f" (its name says {named})"))
    if a.json:
        print(json.dumps({"today": a.today.isoformat(), "promise_days": DAYS, "ok": ok, "message": msg,
                          "pinned": pin_m, "shipped": ship_m}, indent=2))
    else:
        print("\n".join(out))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("```\n" + "\n".join(out) + "\n```\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
