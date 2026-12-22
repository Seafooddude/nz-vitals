"""python3 -m unittest discover tests"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import release_calendar as rc   # noqa: E402

TODAY = "2026-12-22"


def ics(*events, end=True):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0"]
    for start, summary in events:
        lines += ["BEGIN:VEVENT", start, "SUMMARY:" + summary, "END:VEVENT"]
    return "\r\n".join(lines + (["END:VCALENDAR"] if end else []))


def nz(day):
    return f"DTSTART;TZID=Pacific/Auckland:{day}T104500"


SAMPLE = ics((nz("20270127"), "Consumers price index: December 2026 quarter"),
             (nz("20270317"), "Balance of payments and international inv\r\n estment position: December 2026 quarter"),
             (nz("20270422"), "Productivity statistics: 1978\u20132026"),
             (nz("20270113"), "Building consents issued: November 2026"),
             (nz("20270202"), "Building consents issued: December 2026"),
             (nz("20270528"), "Consumers price index: April 2027"),
             (nz("20270119"), "Selected price indexes\\, all: December 2026"))


class Parse(unittest.TestCase):
    def test_folding_mapping_and_filtering(self):
        got = {i["name"]: i for i in rc.release_items(SAMPLE)}
        self.assertEqual(sorted(got), ["Balance of payments, December 2026 quarter",
                                       "Building consents issued, December 2026",
                                       "Consumers price index, December 2026 quarter",
                                       "Productivity statistics, 1978-2026"])
        self.assertEqual(got["Balance of payments, December 2026 quarter"]["ids"], ["current_account"])
        self.assertTrue(all(i["confirmed"] for i in got.values()))
        self.assertFalse(any(rc.NEVER & set(i["ids"]) for i in got.values()))

    def test_escapes_and_time_zones(self):
        text = ics(("DTSTART:20270126T214500Z", "A\\, b\\; c"), ("DTSTART;VALUE=DATE:20270301", "D"),
                   ("DTSTART;TZID=Europe/London:20270301T104500", "E"))
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo("Pacific/Auckland")
        except Exception:
            self.skipTest("no time zone database")
        self.assertEqual([(d.isoformat(), t) for d, t in rc.events(text)],
                         [("2027-01-27", "A, b; c"), ("2027-03-01", "D")])


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "releases.json"
        self.items = [
            {"date": "2027-01-26", "name": "Consumers price index, December 2026 quarter", "body": "Stats NZ",
             "ids": ["cpi"], "confirmed": False, "label": "Late Jan 2027"},
            {"date": "2027-02-10", "name": "OCR decision", "body": "Reserve Bank of New Zealand", "ids": ["ocr"],
             "confirmed": True},
            {"date": "2027-08-01", "name": "Something dropped from the feed", "body": "Stats NZ", "ids": [],
             "confirmed": True}]
        self.path.write_text(json.dumps({"updated": "2026-01-01", "calendars": [], "items": self.items}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_adds_and_moves_but_never_drops(self):
        rc.update_releases(self.path, TODAY, SAMPLE)
        items = json.loads(self.path.read_text())["items"]
        names = [i["name"] for i in items]
        self.assertIn("OCR decision", names)
        self.assertIn("Something dropped from the feed", names)
        cpi = [i for i in items if i["name"].startswith("Consumers price index, December")]
        self.assertEqual([(i["date"], i["confirmed"], "label" in i) for i in cpi], [("2027-01-27", True, False)])
        self.assertEqual([i["date"] for i in items], sorted(i["date"] for i in items))
        self.assertEqual(rc.update_releases(self.path, TODAY, SAMPLE), "Release calendar: no change.")

    def test_bad_download_leaves_file_alone(self):
        before = self.path.read_bytes()
        for text in ("", "<html>blocked</html>", ics(end=False), ics(),
                     ics((nz("20270127"), "Renamed release: December 2026 quarter"))):
            with self.assertRaises(RuntimeError):
                rc.update_releases(self.path, TODAY, text)
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
