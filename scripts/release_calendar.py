"""Keep the upcoming release dates in data/releases.json in step with the Stats NZ release calendar.

Stats NZ publishes the calendar as an iCalendar file (CALENDAR_URL). Only the releases that feed an indicator on the site
(see RELEASES) are copied in; every other title is ignored. Reserve Bank OCR dates have no feed and stay hand-entered.

The file also drives the release-day alarm in update_data.py, so the merge only ever adds or moves dates. If the download
fails or looks wrong, update_releases raises and the file is left exactly as it was.

    python scripts/release_calendar.py                  (live)
    NZV_CALENDAR_FILE=calendar.ics python scripts/release_calendar.py      (a downloaded copy)
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASES_FILE = ROOT / "data" / "releases.json"
CALENDAR_URL = "https://www.stats.govt.nz/release-calendar/calendar-export"
UA = {"User-Agent": "Mozilla/5.0 (compatible; nz-vitals data job; +https://nzvitals.org/)"}
BODY = "Stats NZ"

# Indicators with no scheduled release (market rates): they must never be attached to one.
NEVER = {"bond10", "twi"}

PRICES = ["cpi", "core_cpi", "food_cpi", "nontradables", "tradables"]
LABOUR = ["unemployment", "employment", "participation", "underutilisation", "neet", "wages", "wages_private",
          "real_wages"]
GDP = ["gdp", "gdp_annual", "gdp_per_capita", "spend_c", "spend_g", "spend_i", "spend_nx", "exports_vol",
       "imports_vol", "gne", "output_gap", "potential_growth"]
QUARTER = r".*\bquarter"

# feed title before the colon (lower case) -> (name shown on the site, pattern the period must match, indicator ids).
# The period pattern keeps out releases that cannot move the site's series, such as a monthly CPI for a quarterly
# indicator, which would otherwise look to the alarm like a release that was missed.
RELEASES = {
    "consumers price index": ("Consumers price index", QUARTER, PRICES),
    "labour market statistics": ("Labour market statistics", QUARTER, LABOUR),
    "gross domestic product": ("Gross domestic product", QUARTER, GDP),
    "balance of payments and international investment position": ("Balance of payments", QUARTER, ["current_account"]),
    "retail trade survey": ("Retail trade survey", QUARTER, ["retail_sales", "retail_volume"]),
    "international migration": ("International migration", r"[a-z]+ \d{4}$", ["migration"]),
    "building consents issued": ("Building consents issued", r"(march|june|september|december) \d{4}$", ["consents_q"]),
    "productivity statistics": ("Productivity statistics", r".*\d{4}", ["productivity"]),
    "regional gross domestic product": ("Regional gross domestic product", r"year ended", []),
}


def nz_today():
    """Today's date in New Zealand. The job runs on a server set to UTC, where it is still yesterday for the whole of a New
    Zealand morning, so the site used to say it was refreshed the day before."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Pacific/Auckland")).date()
    except Exception:       # no time zone data on this machine
        return date.today()



def _text(value):
    """Undo iCalendar text escaping (\\, \\; \\n \\\\)."""
    return re.sub(r"\\(.)", lambda m: " " if m.group(1) in "nN" else m.group(1), value)


def _day(params, value):
    """The New Zealand calendar date of a DTSTART, or None if it cannot be read reliably."""
    m = re.fullmatch(r"(\d{8})(?:T(\d{6})(Z?))?", value.strip())
    if not m:
        return None
    try:
        if m.group(3):   # UTC: 10:45 in New Zealand is the previous day in UTC
            from zoneinfo import ZoneInfo   # needs the system (or tzdata) time zone database, so only when needed
            stamp = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            return stamp.astimezone(ZoneInfo("Pacific/Auckland")).date()
        zone = re.search(r"TZID=\"?([^;\":]+)", params)
        if zone and zone.group(1) != "Pacific/Auckland":
            return None
        return datetime.strptime(m.group(1), "%Y%m%d").date()
    except Exception:
        return None


def events(text):
    """[(date, title)] from iCalendar text. Raises if the text is not a complete calendar."""
    text = re.sub(r"\r?\n[ \t]", "", text.lstrip("\ufeff"))   # unfold long lines
    lines = [ln.strip("\r") for ln in text.split("\n")]
    if "BEGIN:VCALENDAR" not in lines or "END:VCALENDAR" not in lines:
        raise RuntimeError("the calendar download is not a complete iCalendar file")
    out, event = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            event = {}
        elif line == "END:VEVENT" and event is not None:
            day = _day(*event.get("DTSTART", ("", "")))
            title = " ".join(_text(event.get("SUMMARY", ("", ""))[1]).split())
            if day and title and event.get("STATUS", ("", ""))[1].upper() != "CANCELLED":
                out.append((day, title))
            event = None
        elif event is not None and ":" in line:
            head, value = line.split(":", 1)
            name, _, params = head.partition(";")
            event[name.upper()] = (params, value)
    return out


def release_items(text):
    """The calendar entries the site cares about, in the schema of data/releases.json."""
    items = []
    for day, title in events(text):
        head, sep, period = title.partition(":")
        known = RELEASES.get(head.strip().lower())
        period = period.strip().replace("\u2013", "-")
        if not (sep and known and re.match(known[1], period, re.I)):
            continue
        if period.startswith("Year "):
            period = "y" + period[1:]
        items.append({"date": day.isoformat(), "name": f"{known[0]}, {period}", "body": BODY,
                      "ids": [i for i in known[2] if i not in NEVER], "confirmed": True})
    return items


def merge(existing, found, today):
    """Existing items updated from the feed. Nothing is removed: a release is matched on its body and name, so a
    changed date moves the entry, and one the feed no longer lists is left where it was."""
    def key(item):
        return (item.get("body"), item.get("name", "").lower().replace("\u2013", "-"))

    items = [dict(i) for i in existing]
    at = {key(i): n for n, i in enumerate(items)}
    for new in sorted(found, key=lambda i: i["date"]):
        n = at.get(key(new))
        if n is None:
            at[key(new)] = len(items)
            items.append(new)
        elif items[n]["date"] != new["date"] or not items[n].get("confirmed"):
            # A past entry is history: the feed must not rewrite it.
            if items[n]["date"] >= today:
                items[n].update(date=new["date"], confirmed=True)
                items[n].pop("label", None)   # the wording of an "expected" date no longer applies
    return sorted(items, key=lambda i: i["date"])   # stable, so same-day entries keep their order


def _download():
    local = os.environ.get("NZV_CALENDAR_FILE")
    if local:
        return Path(local).read_text(encoding="utf-8-sig")
    req = urllib.request.Request(CALENDAR_URL, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", "replace")


def update_releases(path=RELEASES_FILE, today=None, text=None):
    """Merge the Stats NZ calendar into data/releases.json and return a one-line summary.

    Raises, without touching the file, if the calendar cannot be fetched or holds no upcoming release we recognise."""
    today = today or nz_today().isoformat()
    found = release_items(_download() if text is None else text)
    # The calendar runs months ahead and several of these releases are monthly or quarterly, so only one or two
    # recognised dates means the titles or the format changed.
    if sum(i["date"] >= today for i in found) < 3:
        raise RuntimeError("the calendar lists fewer than 3 upcoming releases we recognise")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = merge(data["items"], found, today)
    if items == data["items"]:
        return "Release calendar: no change."
    before = {(i.get("name"), i["date"]) for i in data["items"]}
    changed = sum((i.get("name"), i["date"]) not in before for i in items)
    data.update(updated=today, items=items)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)   # never leave a half-written calendar behind
    return f"Release calendar: {changed} date(s) added or moved."


if __name__ == "__main__":
    print(update_releases())
