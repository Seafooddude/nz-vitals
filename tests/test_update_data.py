"""The nightly job must not publish a worse file than the one it started with.

The workflow runs these after the night's fetch, so nothing here may depend on particular figures or dates, or on any
source being up to date. Everything that writes does so in a throwaway copy of the repository, and nothing uses the
network. Run with: python3 -m unittest
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest import mock

import openpyxl

REPO = Path(__file__).resolve().parent.parent
DRIVER = Path(__file__).resolve().parent / "driver.py"
OLD_STAMP = "2000-01-01"
FAR = "2999-12-31"


def nz_today():
    return datetime.now(ZoneInfo("Pacific/Auckland")).date()


def clean_env(**extra):
    keep = {k: v for k, v in os.environ.items()
            if not k.startswith("NZV_") and k not in ("FRED_API_KEY", "STATSNZ_API_KEY", "GITHUB_STEP_SUMMARY")}
    return dict(keep, PYTHONDONTWRITEBYTECODE="1", **extra)


def read(root, name):
    return json.loads((root / name).read_text(encoding="utf-8"))


def write(root, name, value):
    (root / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def by_id(data):
    return {i["id"]: i for i in data["indicators"]}


def make_copy(dest):
    """A copy of the repository with an empty feed and revision log and every stamp set to a date long past."""
    shutil.copytree(REPO, dest, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    data = read(dest, "data/data.json")
    for entry in data["indicators"]:
        entry["last_fetch_ok"], entry["fetched_from"] = OLD_STAMP, "live"
    write(dest, "data/data.json", data)
    write(dest, "data/feed_items.json", {"items": []})
    write(dest, "data/revisions.json", {"items": []})


def calendar_file(folder):
    """A small Stats NZ style calendar with releases that are always in the future."""
    events = []
    for n, title in enumerate(("Consumers price index", "Labour market statistics", "Gross domestic product",
                               "Retail trade survey")):
        day = date.today() + timedelta(days=30 + n)
        events.append(f"BEGIN:VEVENT\nSUMMARY:{title}: Test quarter\nDTSTART;VALUE=DATE:{day:%Y%m%d}\nEND:VEVENT\n")
    path = Path(folder) / "calendar.ics"
    path.write_text("BEGIN:VCALENDAR\n" + "".join(events) + "END:VCALENDAR\n")
    return path


class RunsMain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        make_copy(self.root)
        self.summary = self.tmp / "summary.md"

    def run_main(self, plan=None, **env):
        env.setdefault("NZV_CALENDAR_FILE", str(calendar_file(self.tmp)))
        self.before = read(self.root, "data/data.json")
        done = subprocess.run([sys.executable, str(DRIVER), str(self.root), json.dumps(plan)], cwd=self.tmp,
                              env=clean_env(GITHUB_STEP_SUMMARY=str(self.summary), **env),
                              capture_output=True, text=True)
        self.assertNotIn("Traceback", done.stderr)
        self.after = read(self.root, "data/data.json")
        return done.returncode

    def feed(self):
        return read(self.root, "data/feed_items.json")["items"]

    def revisions(self):
        return read(self.root, "data/revisions.json")["items"]

    def assert_sound(self, shortened=()):
        """Valid, in date order, and no fewer points than before apart from the deliberate cuts."""
        old, new = by_id(self.before), by_id(self.after)
        # Every published series is still there. A newly added indicator may appear, so sets are not compared for equality.
        retired = set(old) - set(new)
        self.assertFalse(retired & {i["id"] for i in _scratch[1].INDICATORS}, retired)
        for ind_id, entry in new.items():
            dates = [p["date"] for p in entry["series"]]
            self.assertEqual(dates, sorted(set(dates)), ind_id)
            self.assertTrue(all(isinstance(p["value"], (int, float)) for p in entry["series"]), ind_id)
            if ind_id in shortened or ind_id not in old:
                continue
            floor = [p for p in old[ind_id]["series"] if ind_id != "gini" or p["date"] >= "2010"]
            # The OCR series ends with a "latest day" point that a later run may drop.
            self.assertGreaterEqual(len(dates), len(floor) - (ind_id == "ocr"), ind_id)
        self.assertGreaterEqual(new["gini"]["series"][0]["date"], "2010")


class TotalOutage(RunsMain):
    def test_publishes_nothing_new_and_claims_nothing(self):
        # Put every published series ahead of anything in the repository, so that the result does not depend on how
        # recently anyone uploaded a file: whatever the job falls back to is now older than what is published.
        data = read(self.root, "data/data.json")
        for entry in data["indicators"]:
            entry["series"].append(dict(entry["series"][-1], date=FAR))
        data["regions"]["latest"] = "2999"
        data["population"]["baseYear"] = 2999
        write(self.root, "data/data.json", data)
        at_risk = (self.root / "data/at_risk.json").read_bytes()
        statsnz_copy = (self.root / "data/raw/statsnz_series.csv").read_bytes()

        self.assertEqual(self.run_main(), 1)

        old, new = by_id(self.before), by_id(self.after)
        for ind_id, entry in new.items():
            expected = [p for p in old[ind_id]["series"] if ind_id != "gini" or p["date"] >= "2010"]
            self.assertEqual(entry["series"], expected, ind_id)
            self.assertEqual(entry["last_fetch_ok"], OLD_STAMP, ind_id)
        self.assertEqual(self.after["regions"]["items"], self.before["regions"]["items"])
        self.assertEqual(self.after["population"]["items"], self.before["population"]["items"])
        self.assertEqual(self.feed(), [])
        self.assertEqual(self.revisions(), [])
        self.assertEqual((self.root / "data/at_risk.json").read_bytes(), at_risk)
        self.assertEqual((self.root / "data/raw/statsnz_series.csv").read_bytes(), statsnz_copy)
        self.assertIn("### What failed", self.summary.read_text())
        self.assert_sound()

    def test_repo_copies_never_take_the_site_backwards_or_make_old_news(self):
        self.run_main()
        old, new = by_id(self.before), by_id(self.after)
        for ind_id, entry in new.items():
            self.assertGreaterEqual(entry["series"][-1]["date"], old[ind_id]["series"][-1]["date"], ind_id)
            if entry["fetched_from"] == "repo_copy":
                self.assertEqual(entry["last_fetch_ok"], OLD_STAMP, ind_id)
        for item in self.feed() + self.revisions():
            ind_id = item["id"]
            if new[ind_id]["fetched_from"] == "repo_copy":   # only a newer upload may say anything
                self.assertGreater(new[ind_id]["series"][-1]["date"], old[ind_id]["series"][-1]["date"], ind_id)
        self.assert_sound()


class MixedNight(RunsMain):
    PLAN = {"gdp": "new_quarter", "cpi": "short", "unemployment": "old", "participation": "times100",
            "houses": "repo_new"}

    def test_good_figures_publish_and_bad_ones_are_kept_back(self):
        self.assertEqual(self.run_main(self.PLAN), 1)
        old, new = by_id(self.before), by_id(self.after)
        today = nz_today().isoformat()

        self.assertEqual(len(new["gdp"]["series"]), len(old["gdp"]["series"]) + 1)
        self.assertEqual((new["gdp"]["fetched_from"], new["gdp"]["last_fetch_ok"]), ("live", today))
        self.assertEqual({i["id"] for i in self.feed()}, {"gdp", "houses"})
        self.assertEqual({i["id"] for i in self.revisions()}, {"gdp"})
        for ind_id in ("cpi", "unemployment", "participation"):
            self.assertEqual(new[ind_id]["series"], old[ind_id]["series"], ind_id)
            self.assertEqual(new[ind_id]["last_fetch_ok"], OLD_STAMP, ind_id)
            self.assertIn(f"- {ind_id}: ", self.summary.read_text())
        # A newer hand upload is published and announced, but is not a fetch.
        self.assertEqual(len(new["houses"]["series"]), len(old["houses"]["series"]) + 1)
        self.assertEqual((new["houses"]["fetched_from"], new["houses"]["last_fetch_ok"]), ("repo_copy", OLD_STAMP))
        self.assertEqual(new["consumer_conf"]["name"], "Consumer confidence (OECD)")
        self.assertEqual(new["business_conf"]["name"], "Business confidence (OECD)")
        self.assert_sound()

    def test_override_accepts_a_deliberate_change(self):
        self.run_main({"cpi": "short"}, NZV_ACCEPT="terms_of_trade, cpi")
        self.assertEqual(len(by_id(self.after)["cpi"]["series"]), 5)
        self.assert_sound(shortened=("cpi",))

    def test_a_broken_calendar_does_not_stop_the_figures(self):
        self.run_main({"gdp": "new_quarter"}, NZV_CALENDAR_FILE=str(self.tmp / "missing.ics"))
        self.assertEqual(len(by_id(self.after)["gdp"]["series"]), len(by_id(self.before)["gdp"]["series"]) + 1)
        if "def update_releases(path" in (self.root / "scripts/release_calendar.py").read_text():
            self.assertIn("Release dates not refreshed", self.summary.read_text())
        self.assertNotIn("- Release dates", self.summary.read_text().split("### Also worth knowing")[0])


_scratch = None   # (the copy's folder, its update_data module); a module can only be imported from one place


def setUpModule():
    global _scratch
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    root = Path(tmp.name) / "repo"
    make_copy(root)
    sys.path.insert(0, str(root / "scripts"))
    unittest.addModuleCleanup(sys.path.remove, str(root / "scripts"))
    import update_data
    _scratch = (root, update_data)


class InProcess(unittest.TestCase):
    """Functions tested directly, imported from a scratch copy so that anything they write lands there."""

    @classmethod
    def setUpClass(cls):
        cls.root, cls.u = _scratch

    def setUp(self):
        patch = mock.patch.dict(os.environ, clean_env(), clear=True)
        patch.start()
        self.addCleanup(patch.stop)


def quarters(n, value=lambda i: 2 + (i % 7) * 0.5):
    return [{"date": (date(1990, 1, 1) + timedelta(days=92 * i)).isoformat(), "value": value(i)} for i in range(n)]


def changed(series, f, last=None):
    start = 0 if last is None else len(series) - last
    return [dict(p, value=f(p["value"])) if i >= start else dict(p) for i, p in enumerate(series)]


class Guard(InProcess):
    def test_ordinary_releases_are_accepted(self):
        old = quarters(80)
        new_quarter = quarters(81)
        for new in (old, new_quarter, changed(new_quarter, lambda v: v + 0.3, last=8),
                    changed(old, lambda v: v + 0.01), new_quarter[1:]):
            self.assertIsNone(self.u.regression(old, new))

    def test_short_old_and_wrong_files_are_refused(self):
        old = quarters(80)
        for name, new in {"short": old[-5:], "old": old[:-2], "holes": old[:10] + old[20:], "empty": [],
                          "a hundredth": changed(old, lambda v: v / 100), "sign": changed(old, lambda v: -v),
                          "rebased": changed(old, lambda v: v * 1.5)}.items():
            self.assertIsNotNone(self.u.regression(old, new), name)

    def test_a_whole_history_may_be_re_estimated(self):
        # OECD confidence, seasonally adjusted GDP and the authors' output gap are all re-estimated from end to end. If
        # that were refused, the published copy would never update again.
        for entry in read(self.root, "data/data.json")["indicators"]:
            old = self.u.trimmed(entry["id"], entry["series"])
            values = sorted(p["value"] for p in old)
            spread = values[3 * len(values) // 4] - values[len(values) // 4]
            shifted = changed(old, lambda v: v + 0.3 * spread)
            self.assertIsNone(self.u.refusal(entry["id"], entry, shifted, "live"), entry["id"])
            if entry["id"] not in self.u.REESTIMATED:
                self.assertIsNotNone(self.u.regression(old, changed(old, lambda v: v / 100)), entry["id"])
                self.assertIsNotNone(self.u.regression(old, changed(old, lambda v: -v)), entry["id"])
        gap = {"series": quarters(80)}
        self.assertIsNone(self.u.refusal("output_gap", gap, changed(gap["series"], lambda v: v + 3), "live"))

    def test_real_wages_follow_wages_and_prices(self):
        wages = [{"date": d, "label": d, "value": v} for d, v in (("a", 4.0), ("b", 2.0), ("c", 3.0))]
        prices = [{"date": d, "label": d, "value": v} for d, v in (("a", 4.0), ("b", 5.0))]
        out = self.u.real_wage_series(wages, prices)
        self.assertEqual([(p["date"], p["value"]) for p in out], [("a", 0.0), ("b", -2.86)])   # no CPI for "c" yet
        data = by_id(read(self.root, "data/data.json"))
        expected = self.u.real_wage_series(data["wages"]["series"], data["cpi"]["series"])
        self.assertEqual(data["real_wages"]["series"], expected)

    def test_rounding_matches_the_page(self):
        fmt = self.u.prerender.fmt
        self.assertEqual([fmt(0.25, "%"), fmt(3.349, "%"), fmt(2.75, "%", "ocr")], ["0.3%", "3.3%", "2.75%"])
        ind = {"id": "x", "name": "X", "unit": "%", "series": [{"date": "2026-06-30", "label": "2026 Q2", "value": 2.08},
                                                                    {"date": "2026-09-30", "label": "2026 Q3", "value": 2.13}]}
        self.assertIn("unchanged from 2.1%", self.u.prerender.describe(ind, {}))

    def test_region_address_survives_the_macron(self):
        self.assertEqual(self.u.prerender.region_slug("Manawat\u016b-Whanganui"), "manawatu-whanganui-economy")

    def test_overdue_check_counts_from_the_day_it_is_given(self):
        calendar = {"items": [{"date": "2030-01-20", "name": "Test release", "ids": ["gdp"]}]}
        (self.root / "data/releases.json").write_text(json.dumps(calendar))
        entry = {"id": "gdp", "name": "GDP", "frequency": "Quarterly", "series": [{"date": "2029-06-30", "value": 1.0}]}
        self.assertEqual(self.u.check_releases_landed([entry], "2030-01-21"), [])
        self.assertEqual(len(self.u.check_releases_landed([entry], "2030-01-25")), 1)

    def test_migration_is_a_rolling_year_for_every_month(self):
        rows = ["direction,sex,age,estimate,year_month,month_of_release"]
        rows += [f"Net,TOTAL,TOTAL,{100 + i},{2028 + i // 12}-{i % 12 + 1:02d},2030-05" for i in range(26)]
        path = self.root / "migration.csv"
        path.write_text("\n".join(rows))
        os.environ[self.u.statsnz.DATASETS["migration"]["env"]] = str(path)
        out = self.u._statsnz_migration()
        self.assertEqual((len(out), out[0]["date"], out[-1]["label"], out[-1]["value"]), (15, "2028-12-31", "Feb 2030", sum(range(114, 126))))

    def ocr_after(self, line, last=(2027, 2, 9), today=date(2027, 2, 10)):
        (self.root / "data/raw/ocr_decision.csv").write_text("in_effect_from,rate\n" + line + "\n")
        run = self.u.Run([], [], [], {})
        points = [(datetime(2026, 9, 3), 2.75), (datetime(2026, 12, 10), 3.0), (datetime(*last), 3.0)]
        with mock.patch.object(self.u, "OCR_DECISION_FILE", self.root / "data/raw/ocr_decision.csv"), \
                mock.patch.object(self.u, "rbnz_series", return_value=points), \
                mock.patch.object(self.u, "_CURRENT", ("ocr", None, run)), \
                mock.patch.object(self.u.release_calendar, "nz_today", return_value=today):
            return [(p["date"], p["value"]) for p in self.u.fetch_ocr()][-1], run.errors

    def test_a_typed_ocr_decision_shows_the_same_afternoon(self):
        for line in ("2027-02-11,3.25", "11/02/2027,3.25%", "11 Feb 2027, 3.25"):
            self.assertEqual(self.ocr_after(line), (("2027-02-11", 3.25), []), line)
        self.assertEqual(self.ocr_after("2027-02-11,3.00")[0], ("2027-02-09", 3.0))      # held: nothing to add
        self.assertEqual(self.ocr_after("2026-12-10,3.00")[0], ("2027-02-09", 3.0))      # the last one, left in place

    def test_the_ocr_keeps_its_early_years_when_the_backup_is_down(self):
        prev = {"series": [{"date": "1999-03-17", "value": 4.5}, {"date": "2016-11-11", "value": 1.75}, {"date": "2026-12-11", "value": 3.0}]}
        points = [(datetime(2018, 1, 3), 1.75), (datetime(2026, 12, 10), 3.0)]
        with mock.patch.object(self.u, "_CURRENT", ("ocr", prev, None)):
            self.assertEqual([p[1] for p in self.u._published_start(points)], [4.5, 1.75, 1.75, 3.0])
            self.assertEqual(self.u._published_start([(datetime(2018, 1, 3), 9.0)]), [(datetime(2018, 1, 3), 9.0)])

    def test_a_mistyped_ocr_decision_is_reported_and_ignored(self):
        for line in ("2027-02-11,32.5", "2027-02-11,3.3", "2028-02-11,3.25", "next week,3.25", "2027-02-11"):
            last, errors = self.ocr_after(line)
            self.assertEqual((last, len(errors)), (("2027-02-09", 3.0), 1), line)

    def test_losing_the_latest_day_of_the_ocr_is_not_a_failure(self):
        point = lambda d, v: {"date": d, "value": v}
        old = [point("2026-09-03", 2.75), point("2026-12-10", 3.0), point("2026-12-11", 3.0)]
        meta = next(m for m in self.u.INDICATORS if m["id"] == "ocr")
        for new, errors, last in ((old[:2], 0, "2026-12-11"), (old[:1] * 1 + [point("2026-12-08", 2.75)], 1, "2026-12-11")):
            run = self.u.Run([], [], [], {})
            with mock.patch.dict(self.u.FETCHERS, {"ocr": lambda new=new: new}):
                entry = self.u.fetch_indicator(meta, {"id": "ocr", "series": old}, "2026-12-26", run)
            self.assertEqual((len(run.errors), entry["series"][-1]["date"]), (errors, last))

    def test_negative_figures_read_properly(self):
        fmt = self.u.prerender.fmt
        self.assertEqual([fmt(-4.5, "NZ$bn"), fmt(-1.55, "%"), fmt(-0.04, "%"), fmt(-12345, "people"), fmt(3.7, "%")],
                         ["\u2212NZ$4.50bn", "\u22121.6%" if f"{1.55:.1f}" == "1.6" else "\u22121.5%", "0.0%", "\u221212,345", "3.7%"])

    def test_terms_follow_the_source_in_use(self):
        terms = self.u.prerender.terms_for
        for source, name in (("Stats NZ Building Consents", "CC BY 4.0"), ("Reserve Bank of New Zealand", "Reserve Bank"),
                             ("Stats NZ national accounts, via the Reserve Bank (table M5)", "Reserve Bank"),
                             ("Bank for International Settlements (Reserve Bank download unavailable)", "BIS"),
                             ("BIS via FRED", "BIS"), ("OECD via FRED", "OECD")):
            self.assertTrue(terms({"id": "x", "source": source})[0].startswith(name), source)
        self.assertIsNone(terms({"id": "x", "source": "Somebody else"}))
        for entry in read(self.root, "data/data.json")["indicators"]:
            self.assertIsNotNone(terms(entry), entry["id"])

    def test_live_figures_combined_with_an_uploaded_file(self):
        prev = {"series": quarters(80), "fetched_from": "live"}
        revised = changed(prev["series"], lambda v: v + 0.2, last=8)
        self.assertIsNone(self.u.refusal("gdp_per_capita", prev, revised, "repo_copy", mixed=True))
        self.assertIsNotNone(self.u.refusal("gdp_per_capita", prev, revised, "repo_copy"))

    def test_short_annual_series(self):
        old = quarters(15, lambda i: 0.3 + (i % 5) * 0.008)
        self.assertIsNone(self.u.regression(old, changed(old, lambda v: v + 0.001)))
        self.assertIsNone(self.u.regression(old, changed(old, lambda v: v + 0.004, last=3)))
        self.assertIsNone(self.u.regression(old, old[1:]))      # an agency may drop its oldest year
        self.assertIsNotNone(self.u.regression(old, old[2:]))
        self.assertIsNotNone(self.u.regression(old, changed(old, lambda v: v / 100)))

    def test_on_every_published_series(self):
        for entry in read(self.root, "data/data.json")["indicators"]:
            old = self.u.trimmed(entry["id"], entry["series"])
            later = old + [dict(old[-1], date=FAR)]
            self.assertIsNone(self.u.regression(old, old), entry["id"])
            self.assertIsNone(self.u.regression(old, later), entry["id"])
            self.assertIsNotNone(self.u.regression(old, old[:-1]), entry["id"])
            self.assertIsNotNone(self.u.regression(old, later[len(old) // 100 + 2:]), entry["id"])

    def test_the_gini_cut_is_not_read_as_lost_history(self):
        published = [{"date": f"{y}-12-31", "value": 0.33} for y in range(2000, 2021)]
        fetched = self.u.trimmed("gini", published)
        self.assertEqual(fetched[0]["date"], "2010-12-31")
        self.assertIsNone(self.u.refusal("gini", {"series": published}, fetched, "live"))


class News(InProcess):
    def announce(self, before, after, kind="live", ind_id="ocr"):
        write(self.root, "data/feed_items.json", {"items": []})
        entry = {"id": ind_id, "name": ind_id, "unit": "%", "series": after, "fetched_from": kind}
        self.u.record_feed({ind_id: {"series": before}}, [entry], "2030-02-01")
        return [i["date"] for i in read(self.root, "data/feed_items.json")["items"]]

    def test_only_later_readings_from_a_download_are_news(self):
        point = lambda d, v: {"date": d, "value": v}
        held = [point("2030-01-01", 3.0), point("2030-01-10", 3.0)]
        moved = held + [point("2030-01-20", 2.75), point("2030-01-25", 2.75)]
        self.assertEqual(self.announce(held, moved), ["2030-01-20"])   # the change, not the later held day
        self.assertEqual(self.announce(held, moved, kind="repo_copy"), ["2030-01-20"])   # a newer upload
        self.assertEqual(self.announce(moved, held, kind="repo_copy"), [])               # an old copy
        self.assertEqual(self.announce(held, [point("2018-01-03", 1.75)] + held), [])
        self.assertEqual(self.announce(held, held[:1], ind_id="gdp"), [])


class HandUpload(InProcess):
    """The Reserve Bank file is uploaded by hand on the day of a decision, while the backup still lags."""

    START = date(2030, 1, 1)

    def day(self, n):
        return datetime.combine(self.START + timedelta(days=n), datetime.min.time())

    def rates(self, last, changed_on=None):
        """Daily (day, rate) up to day `last`; the rate falls from 3.0 to 2.75 on day `changed_on`."""
        return [(self.day(n), 2.75 if changed_on is not None and n >= changed_on else 3.0) for n in range(last + 1)]

    def night(self, prev, upload, backup, refused=False):
        """One run of the OCR with the Reserve Bank blocked, `upload` in data/raw/ and `backup` at the BIS."""
        u = self.u
        book = openpyxl.Workbook()
        book.active.title = "Data"
        book.active.append(["Series Id", u.OCR_SERIES_ID])
        for row in upload:
            book.active.append(list(row))
        book.save(self.root / "data" / "raw" / u.B2_URL.rsplit("/", 1)[-1])
        bis = "TIME_PERIOD,OBS_VALUE\n" + "".join(f"{d.date()},{v}\n" for d, v in backup)

        def download(url, headers=None):
            if url == u.BIS_URL:
                return bis.encode()
            raise OSError("blocked")

        meta = next(m for m in u.INDICATORS if m["id"] == "ocr")
        run = u.Run([], [], [], {})
        with mock.patch.object(u, "http_get", download), mock.patch.dict(u._RAW, clear=True), \
                mock.patch.dict(u._FAILED, clear=True), mock.patch.dict(u._ALT, clear=True), \
                mock.patch.dict(u.SOURCE_NOTES, clear=True), contextlib.redirect_stderr(io.StringIO()):
            entry = u.fetch_indicator(meta, prev, "2030-09-01", run)
        self.assertEqual(bool(run.errors), refused, run.errors)
        u.record_feed({"ocr": prev} if prev else {}, [entry], "2030-09-01")
        u.record_revisions({"ocr": prev} if prev else {}, [entry], "2030-09-01")
        return entry

    def test_a_decision_is_announced_once(self):
        announced = lambda: [(i["date"], i["value"]) for i in read(self.root, "data/feed_items.json")["items"]]
        decision = 200
        date_of = lambda n: self.day(n).date().isoformat()
        for name, backup in {
                "the backup dates it a day later": self.rates(decision + 1, decision + 1),
                "the backup adds a held day": self.rates(decision + 1, decision),
                # The published rate steps back for a night here; what matters is that it is not announced twice.
                "the backup is a day behind on the rate": self.rates(decision + 1)}.items():
            with self.subTest(name):
                write(self.root, "data/feed_items.json", {"items": []})
                before = self.night(None, self.rates(decision - 7), self.rates(decision - 1))
                self.assertEqual(before["fetched_from"], "backup")

                on_the_day = self.night(before, self.rates(decision, decision), self.rates(decision - 1))
                self.assertEqual(on_the_day["fetched_from"], "repo_copy")
                self.assertEqual((on_the_day["series"][-1]["date"], on_the_day["series"][-1]["value"]),
                                 (date_of(decision), 2.75))
                self.assertEqual(announced(), [(date_of(decision), 2.75)])

                after = self.night(on_the_day, self.rates(decision, decision), backup)
                self.assertEqual(after["fetched_from"], "backup")
                again = self.night(after, self.rates(decision, decision), self.rates(decision + 2, decision + 1))
                self.assertEqual(again["series"][-1]["value"], 2.75)
                self.assertEqual(announced(), [(date_of(decision), 2.75)])

    def test_an_old_copy_says_nothing(self):
        write(self.root, "data/feed_items.json", {"items": []})
        write(self.root, "data/revisions.json", {"items": []})
        before = self.night(None, self.rates(100), self.rates(200, 150))
        prev = dict(before, fetched_from="repo_copy")   # even where the published figures were an upload too
        self.night(prev, self.rates(120), self.rates(200, 150))     # an upload that lags the backup
        self.night(prev, self.rates(120), self.rates(100), refused=True)   # the backup cut short too
        self.assertEqual(read(self.root, "data/feed_items.json")["items"], [])
        self.assertEqual(read(self.root, "data/revisions.json")["items"], [])


class Revisions(InProcess):
    def logged(self, before, after):
        write(self.root, "data/revisions.json", {"items": []})
        entry = {"id": "x", "name": "x", "unit": "%", "series": after, "fetched_from": "repo_copy"}
        self.u.record_revisions({"x": {"series": before}}, [entry], "2030-02-01")
        return [i["date"] for i in read(self.root, "data/revisions.json")["items"]]

    def test_a_repo_copy_revises_only_when_it_is_newer(self):
        old = quarters(20)
        revised = [dict(p) for p in old]
        revised[5]["value"] += 0.1
        self.assertEqual(self.logged(old, revised), [])
        self.assertEqual(self.logged(old, revised + quarters(21)[-1:]), [old[5]["date"]])


class AtRisk(InProcess):
    def refresh(self, origin, probability):
        folder = self.root / "at_risk_test"
        folder.mkdir(exist_ok=True)
        (folder / "nz_inflation_at_risk_web.csv").write_text(
            "origin,horizon_q,target_quarter,p_below_1pct,p_above_3pct\n"
            f"{origin},1,2999Q1,{probability},0.1\n")
        (folder / "nz_fiscal_deficit_debt_risk.csv").write_text(
            "model,forecast_year,threshold_prob,origin_year\ndeficit,2999,0.2,2999\n")
        os.environ["NZV_AT_RISK_DIR"] = str(folder)
        return self.u.refresh_at_risk()

    def test_older_or_impossible_figures_are_refused(self):
        write(self.root, "data/at_risk.json", {"inflation": {"origin": "2030Q3"}, "fiscal": {"origin": "2030"}})
        published = (self.root / "data/at_risk.json").read_bytes()
        for origin, probability in (("2030Q2", 0.5), ("2030Q4", 83.4), ("2030Q4", -0.1)):
            with self.assertRaises(RuntimeError):
                self.refresh(origin, probability)
            self.assertEqual((self.root / "data/at_risk.json").read_bytes(), published)
        self.assertEqual(self.refresh("2030Q4", 0.5)["inflation"]["items"][0]["below"], 50.0)


class StatsNzProvenance(InProcess):
    def test_a_fallback_to_the_repo_copy_is_noticed(self):
        # Relies on statsnz.py recording failed datasets in _FAILED. If that changes, this must fail loudly.
        bad = self.root / "not-a-release.csv"
        bad.write_text("Series_reference,Period,Data_value\n")
        os.environ["NZV_STATSNZ_GDP_FILE"] = str(bad)
        with self.u.tracking() as box:
            self.u.statsnz.points("gdp")
        self.assertEqual(self.u._worst(box), "repo_copy")

    def test_current_account_reads_the_release_zip_in_billions(self):
        rows = ["Series_reference,Period,Data_value", "BOPQ.S06SC300000000D,2026.06,-4222",
                "BOPQ.S06SC300000000D,2026.09,-4500", "BOPQ.S06AC300000000D,2026.09,-9999"]
        path = self.root / "bop.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("release-csv-tables.csv", "\n".join(rows))
        sn = self.u.statsnz
        os.environ["NZV_STATSNZ_BOP_FILE"] = str(path)
        with mock.patch.object(sn, "RAW_COPY", self.root / "copy.csv"), mock.patch.object(sn, "_LOADED", set()), \
                mock.patch.object(sn, "_CACHE", {}), self.u.tracking():
            series = self.u.fetch_current_account()
        self.assertEqual([(p["label"], p["value"]) for p in series], [("2026 Q2", -4.22), ("2026 Q3", -4.5)])

    def test_growth_skips_quarters_with_no_index(self):
        # Stats NZ fills the food index with zeros for the years before it was compiled every quarter.
        points = [(date(2000 + i // 4, 3 * (i % 4) + 1, 1), v) for i, v in enumerate([0, 0, 100, 100, 110, 120, 0, 105, 121])]
        with mock.patch.object(self.u.statsnz, "points", return_value=points):
            self.assertEqual([p["value"] for p in self.u.statsnz.change("cpi_food", 4, 1)], [5.0, 10.0])

    def test_annual_growth_raises_no_alarm_when_it_downloads(self):
        # A second source that always started late was reported every night, and stopped the saved copy being updated.
        published = next(e for e in json.loads((self.root / "data" / "data.json").read_text())["indicators"]
                         if e["id"] == "gdp_annual")
        run = self.u.Run([], [], [], [])
        with mock.patch.object(self.u, "_CURRENT", ("gdp_annual", published, run)), \
                mock.patch.object(self.u, "_worst", return_value="live"), self.u.tracking():
            series = self.u.FETCHERS["gdp_annual"]()
        self.assertEqual(run.errors, [])
        self.assertLessEqual(series[0]["date"], published["series"][0]["date"])


if __name__ == "__main__":
    unittest.main()
