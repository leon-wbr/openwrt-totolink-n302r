# SPDX-License-Identifier: GPL-2.0-only
"""README's security-update goal: a new image within 14 days of each OpenWrt 25.12 point release."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import release_freshness as rf  # noqa: E402

A, B, C = "a" * 40, "b" * 40, "c" * 40
BUILD_MAIN = f"O=/w/openwrt\nOWRT={A}\nG=/w/src\n"
BUILD_2512 = (f"OWRT={A}\nif [ \"$BASE\" = 25.12 ]; then\n"
              f"  O=/w/openwrt-25.12 SRC=/w/src/openwrt-upstream\n  OWRT={B} OWRT_MAIN={C}\nfi\n")
LS_REMOTE = "\n".join([
    f"{A}\trefs/tags/v25.12.0", f"{B}\trefs/tags/v25.12.0^{{}}",
    f"{A}\trefs/tags/v25.12.0-rc1", f"{A}\trefs/tags/v25.12.10", f"{A}\trefs/tags/v25.12.2",
    f"{A}\trefs/tags/v24.10.5", f"{A}\trefs/tags/v25.12.2^{{}}",
])
DATES = {"v25.12.0": date(2026, 9, 1), "v25.12.1": date(2026, 10, 1), "v25.12.2": date(2026, 11, 20)}


class Parsing(unittest.TestCase):
    def test_pin_on_main(self):
        self.assertEqual(rf.pin(BUILD_MAIN), A)

    def test_pin_prefers_the_2512_base_over_mains(self):
        self.assertEqual(rf.pin(BUILD_2512), B)

    def test_pin_missing(self):
        with self.assertRaises(ValueError):
            rf.pin("echo nothing here\n")

    def test_point_releases_skip_rcs_peeled_refs_and_other_series_and_sort_numerically(self):
        self.assertEqual(rf.point_releases(LS_REMOTE), ["v25.12.0", "v25.12.2", "v25.12.10"])

    def test_our_releases_name_their_upstream_point_release(self):
        tags = ["archive/stock-era", "25.12.0-n302r.1", "25.12.1-n302r.2", "25.12.1-n302r.10", "v1"]
        self.assertEqual(rf.our_releases(tags),
                         [("25.12.0-n302r.1", "v25.12.0"), ("25.12.1-n302r.2", "v25.12.1"),
                          ("25.12.1-n302r.10", "v25.12.1")])


class Verdict(unittest.TestCase):
    def test_on_the_newest_point_release(self):
        ok, msg = rf.verdict(DATES, "v25.12.2", A, date(2026, 12, 14))
        self.assertTrue(ok)
        self.assertIn("v25.12.2, the newest", msg)

    def test_behind_but_inside_14_days(self):
        ok, msg = rf.verdict(DATES, "v25.12.1", A, date(2026, 12, 3))
        self.assertTrue(ok)
        self.assertIn("v25.12.2 released on 2026-11-20, 13 days ago; we pin aaaaaaaaaaaa (v25.12.1)", msg)

    def test_14_days_behind_fails(self):
        ok, msg = rf.verdict(DATES, "v25.12.1", A, date(2026, 12, 4))
        self.assertFalse(ok)
        self.assertIn("v25.12.2 released on 2026-11-20, 14 days ago; we pin aaaaaaaaaaaa (v25.12.1)", msg)

    def test_the_clock_starts_at_the_first_missed_release(self):
        ok, msg = rf.verdict(DATES, "v25.12.0", A, date(2026, 11, 21))
        self.assertFalse(ok)
        self.assertIn("v25.12.1 released on 2026-10-01, 51 days ago", msg)

    def test_a_pin_with_no_point_release(self):
        ok, msg = rf.verdict(DATES, None, A, date(2026, 9, 20))
        self.assertFalse(ok)
        self.assertIn("v25.12.0 released on 2026-09-01, 19 days ago; we pin aaaaaaaaaaaa (no 25.12 point release)", msg)


def d(s):
    return date.fromisoformat(s)


class Metrics(unittest.TestCase):
    def test_adoption_is_the_first_entry_that_contains_the_release(self):
        history = [(d("2026-09-02"), "x", None), (d("2026-09-10"), "y", "v25.12.0"), (d("2026-10-20"), "z", "v25.12.2")]
        self.assertEqual(rf.adoption(["v25.12.0", "v25.12.1", "v25.12.2", "v25.12.3"], history),
                         {"v25.12.0": (d("2026-09-10"), "y"), "v25.12.1": (d("2026-10-20"), "z"),
                          "v25.12.2": (d("2026-10-20"), "z"), "v25.12.3": None})

    def test_on_time(self):
        m = rf.metrics(DATES, {"v25.12.0": (d("2026-09-06"), "x"), "v25.12.1": (d("2026-10-10"), "y"),
                               "v25.12.2": (d("2026-11-23"), "z")}, d("2026-12-14"))
        self.assertEqual([(r["delay"], r["late"]) for r in m["releases"]], [(5, 0), (9, 0), (3, 0)])
        self.assertEqual(m["totals"], {"point_releases": 3, "on_time": 3, "late": 0, "pending": 0, "days_failed": 0,
                                       "longest": {"release": "v25.12.1", "delay": 9}, "median_delay": 5,
                                       "currently_late": None})

    def test_late_then_caught_up(self):
        m = rf.metrics(DATES, {"v25.12.0": (d("2026-09-20"), "x"), "v25.12.1": (d("2026-10-10"), "y"),
                               "v25.12.2": (d("2026-11-23"), "z")}, d("2026-12-14"))
        self.assertEqual(m["releases"][0], {"release": "v25.12.0", "released": "2026-09-01", "adopted": "2026-09-20",
                                            "by": "x", "delay": 19, "late": 5})
        self.assertEqual((m["totals"]["on_time"], m["totals"]["late"], m["totals"]["days_failed"]), (2, 1, 5))
        self.assertIsNone(m["totals"]["currently_late"])

    def test_never_caught_up_counts_today_as_a_failed_day(self):
        m = rf.metrics(DATES, {"v25.12.0": (d("2026-09-06"), "x"), "v25.12.1": None, "v25.12.2": None},
                       d("2026-12-14"))
        self.assertEqual([(r["adopted"], r["delay"], r["late"]) for r in m["releases"][1:]],
                         [(None, 74, 61), (None, 24, 11)])
        t = m["totals"]
        self.assertEqual((t["on_time"], t["late"], t["pending"], t["days_failed"]), (1, 2, 0, 61))
        self.assertEqual(t["currently_late"], {"release": "v25.12.1", "days": 61})
        self.assertEqual(rf.metrics(DATES, {"v25.12.0": None}, d("2026-09-15"))["totals"]["currently_late"],
                         {"release": "v25.12.0", "days": 1})

    def test_several_releases_inside_one_window_count_each_failed_day_once(self):
        dates = {"v25.12.0": d("2026-09-01"), "v25.12.1": d("2026-09-05"), "v25.12.2": d("2026-09-10")}
        both = (d("2026-09-25"), "x")
        m = rf.metrics(dates, {"v25.12.0": both, "v25.12.1": both, "v25.12.2": both}, d("2026-12-14"))
        self.assertEqual([(r["delay"], r["late"]) for r in m["releases"]], [(24, 10), (20, 6), (15, 1)])
        self.assertEqual((m["totals"]["late"], m["totals"]["days_failed"], m["totals"]["median_delay"]), (3, 10, 20))

    def test_days_before_our_first_pin_are_not_failed_days(self):
        m = rf.metrics(DATES, {"v25.12.0": (d("2026-11-10"), "x"), "v25.12.1": None, "v25.12.2": None},
                       d("2026-11-25"), start=d("2026-11-01"))
        self.assertEqual([(r["delay"], r["late"]) for r in m["releases"]], [(70, 9), (55, 25), (5, 0)])
        self.assertEqual((m["since"], m["totals"]["days_failed"], m["totals"]["pending"]), ("2026-11-01", 25, 1))

    def test_a_young_open_release_is_pending(self):
        m = rf.metrics({"v25.12.0": d("2026-12-10")}, {"v25.12.0": None}, d("2026-12-14"))
        self.assertEqual((m["totals"]["on_time"], m["totals"]["late"], m["totals"]["pending"]), (0, 0, 1))

    def test_the_table_has_a_row_per_release_and_the_totals(self):
        dates = {"v25.12.0": d("2026-09-01"), "v25.12.1": d("2026-10-01")}
        pinned = rf.metrics(dates, {"v25.12.0": (d("2026-09-20"), "1234567890ab"), "v25.12.1": None}, d("2026-12-14"))
        shipped = rf.metrics(dates, {"v25.12.0": (d("2026-09-22"), "25.12.0-n302r.1"), "v25.12.1": None},
                             d("2026-12-14"))
        lines = rf.table(pinned, shipped)
        self.assertRegex(lines[1], r"^v25\.12\.0 +2026-09-01 +2026-09-20 +1234567890ab +19 +5 +2026-09-22 +25\.12\.0-n302r\.1 +21 +7$")
        self.assertRegex(lines[2], r"^v25\.12\.1 +2026-10-01 +- +- +74 +61 +- +- +74 +61$")
        self.assertIn("Pinned: 2 point releases, 0 on time, 2 late, 0 pending; 66 days failed; longest delay 74 days "
                      "(v25.12.1), median 46.5; late now by 61 days (v25.12.1)", lines)


def git(cwd, *args, when="2026-01-01T12:00:00+00:00"):
    env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


class EndToEnd(unittest.TestCase):
    """A local repo stands in for github.com/openwrt/openwrt, another for ours."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.up, self.ours = Path(tmp.name, "openwrt"), Path(tmp.name, "ours")
        git(tmp.name, "init", "-q", "-b", "main", str(self.up))
        self.c = {}
        for name, when in [("v25.12.0", "2026-09-01"), ("between", "2026-09-15"), ("v25.12.1", "2026-10-01")]:
            git(self.up, "commit", "-q", "--allow-empty", "-m", name, when=f"{when}T10:00:00+00:00")
            self.c[name] = git(self.up, "rev-parse", "HEAD")
            if name.startswith("v"):  # tagged later than the commit: the tag's own date counts
                git(self.up, "tag", "-a", name, "-m", name, when=f"{when}T20:00:00+00:00")
        git(tmp.name, "init", "-q", "-b", "main", str(self.ours))

    def run_check(self, pinned, today, tag=None, when="2026-10-14", args=()):
        (self.ours / "openwrt").mkdir(exist_ok=True)
        (self.ours / "openwrt/build.sh").write_text(f"OWRT={self.c[pinned]}\n")
        git(self.ours, "add", "-A")
        git(self.ours, "commit", "-q", "-m", pinned, when=f"{when}T12:00:00+00:00")
        if tag:
            git(self.ours, "tag", tag)
        out = io.StringIO()
        with redirect_stdout(out):
            code = rf.main(["--upstream", str(self.up), "--repo", str(self.ours), "--today", today, *args])
        return code, out.getvalue()

    def test_pin_between_releases_is_on_the_older_one_and_late(self):
        code, out = self.run_check("between", "2026-10-15")
        self.assertEqual(code, 1)
        self.assertIn(f"v25.12.1 released on 2026-10-01, 14 days ago; we pin {self.c['between'][:12]} (v25.12.0)", out)

    def test_on_the_newest_with_a_release_of_ours(self):
        self.run_check("v25.12.0", "2026-10-15", tag="25.12.0-n302r.1")
        code, out = self.run_check("v25.12.1", "2026-10-15", tag="25.12.0-n302r.2")
        self.assertEqual(code, 0)
        self.assertIn("v25.12.1, the newest", out)
        self.assertIn("25.12.0-n302r.1: v25.12.0", out)
        self.assertIn("25.12.0-n302r.2: v25.12.1 (its name says v25.12.0)", out)

    def test_json_metrics_from_the_pin_history_and_our_tags(self):
        self.run_check("between", "2026-10-20", when="2026-09-03")
        code, out = self.run_check("v25.12.1", "2026-10-20", tag="25.12.1-n302r.1", when="2026-10-18",
                                   args=["--json"])
        m = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([(r["release"], r["adopted"], r["delay"], r["late"]) for r in m["pinned"]["releases"]],
                         [("v25.12.0", "2026-09-03", 2, 0), ("v25.12.1", "2026-10-18", 17, 3)])
        self.assertEqual([r["by"] for r in m["shipped"]["releases"]], ["25.12.1-n302r.1", "25.12.1-n302r.1"])
        self.assertEqual(m["shipped"]["totals"]["days_failed"], 33)

    def test_the_table_goes_to_the_step_summary(self):
        with tempfile.NamedTemporaryFile("r", suffix=".md") as summary:
            os.environ["GITHUB_STEP_SUMMARY"] = summary.name
            self.addCleanup(os.environ.pop, "GITHUB_STEP_SUMMARY")
            code, out = self.run_check("between", "2026-10-15")
            text = summary.read()
        self.assertEqual(code, 1)
        self.assertTrue(text.startswith("```\n"))
        self.assertIn(out.splitlines()[0], text)
        self.assertIn("Shipped: 2 point releases", text)


if __name__ == "__main__":
    unittest.main()
