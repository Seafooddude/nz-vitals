#!/usr/bin/env python3
"""Fetch NZ indicators, validate them, and write data/data.json.

Design rules:
- One fetcher per indicator, each returning [{"date": str, "value": float}, ...].
- A fetcher that is not written yet (NotImplementedError) is skipped quietly and
  that indicator keeps its existing data, flagged "placeholder".
- A fetcher that breaks, or fails validation, keeps the previous data and makes
  the script exit non-zero so the GitHub Action emails you.
- Always overwrite the full series (sources revise past values).

Testing without the network: set NZV_B2_FILE / NZV_B1_FILE to downloaded copies
of hb2-daily-close.xlsx / hb1-monthly.xlsx (NZV_B2M_FILE for hb2-monthly-close.xlsx).
"""
import calendar
import contextlib
import csv
import io
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import statsnz   # Stats NZ public release files (scripts/statsnz.py)
import prerender  # writes a real HTML page per indicator (scripts/prerender.py)
import release_calendar  # upcoming release dates from Stats NZ (scripts/release_calendar.py)
DATA_FILE = ROOT / "data" / "data.json"
# One file per indicator at data/series/<id>.json and .csv. Dataset markup points at these exact paths, so the
# naming must not change. The nightly workflow does not yet git-add this folder (see write_series()).
SERIES_DIR = ROOT / "data" / "series"
SITEMAP_FILE = ROOT / "sitemap.xml"

# RBNZ statistical tables. Licence: free to copy and adapt, with attribution.
RBNZ_BASE = "https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/series/b/"
B2_URL = RBNZ_BASE + "b2/hb2-daily-close.xlsx"   # daily wholesale interest rates
B1_URL = RBNZ_BASE + "b1/hb1-monthly.xlsx"       # monthly exchange rates and TWI
B20_URL = RBNZ_BASE + "b20/hb20.xlsx"            # advertised residential mortgage rates, month end
B2M_URL = RBNZ_BASE + "b2/hb2-monthly-close.xlsx"  # monthly wholesale interest rates (10-year bond)
# Tables M1 (prices) and M9 (labour market) are quarterly. They are republished Stats NZ figures (CPI, Labour Cost Index, Household Labour Force Survey).
M_BASE = "https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/series/m/"
M1_URL = M_BASE + "m1/hm1.xlsx"   # URL is a best guess from the B-table pattern; if it fails the copy in data/raw/ is used
M9_URL = M_BASE + "m9/hm9.xlsx"
M2_URL = M_BASE + "m2/hm2.xlsx"     # consumption: retail sales
M3_URL = M_BASE + "m3/hm3.xlsx"     # investment: residential building consents
M5_URL = M_BASE + "m5/hm5.xlsx"     # GDP, production and expenditure
RETAIL_VALUE_ID = "RTS06.Q.S1G.ns"          # retail trade sales, $m seasonally adjusted
RETAIL_VOLUME_ID = "RTS06.Q.S1G.rs"         # retail trade volumes, real $m seasonally adjusted
CONSENTS_ID = "QBLD.Q.B11N1BZR1.ns"         # residential dwelling consents, number seasonally adjusted
NET_MIGRATION_ID = "ITM.Q.R03M04.ns"        # estimated net migration, number seasonally adjusted
# Expenditure GDP, nominal seasonally adjusted ($m), from table M5
GDE_GDP = "GDE.Q.EY.NS"
GDE_C = ["GDE.Q.EC1.NS"]                                         # private consumption
GDE_G = ["GDE.Q.EG13.NS"]                                        # government consumption
GDE_I = ["GDE.Q.EI24.NS", "GDE.Q.EI25.NS", "GDE.Q.EI23.NS"]      # investment: residential, other fixed assets, inventories
GDE_X, GDE_M = "GDE.Q.EX.NS", "GDE.Q.EM.NS"
CORE_CPI_SERIES_ID = "CPI.Q.ZC43.iay"       # RBNZ sectoral factor model core inflation, y/y %
MORTGAGE_2YR_ID = "MTGE.MBI.T10"                 # two-year fixed, the term most New Zealanders are on
MORTGAGE_FLOAT_ID = "MTGE.MBI.F"
REAL_TWI_SERIES_ID = "EXRT.MR41.NZB17"      # real trade-weighted exchange rate index
NONTRADABLES_SERIES_ID = "CPIN.Q.C.iay"       # non-tradable inflation, y/y %
TRADABLES_SERIES_ID = "CPIT.Q.C.iay"          # tradable inflation, y/y %
LCI_SERIES_ID = "LCI.Q.W1S0T0.iay"            # Labour Cost Index, y/y %
UNEMPLOYMENT_SERIES_ID = "HLFS.Q.L06G001.ns"   # unemployment rate, % seasonally adjusted
PARTICIPATION_SERIES_ID = "HLFS.Q.L05G001.ns"  # labour force participation rate, % seasonally adjusted
EMPLOYED_YY_SERIES_ID = "HLFS.Q.L01G001.nay"   # employed people, y/y %
OCR_SERIES_ID = "INM.DP1.N"      # Official Cash Rate (OCR), %pa
# The OCR did not exist before 17 March 1999, when the Reserve Bank introduced it. Before that it ran a Monetary
# Conditions Index, and the daily market rate of that era is a different instrument. The BIS backup splice in
# rbnz_series() supplies those earlier days, so they must be cut here or the OCR tile shows readings that were
# never the OCR. Every OCR point dated before this is dropped, in fetch_ocr() and again in main() where the series
# is written, so a fallback that reuses last night's published series cannot bring them back.
OCR_START = "1999-03-17"
TWI_SERIES_ID = "EXRT.MS41.NZB17"  # Trade-weighted index (nominal), 17 currency basket, monthly
BOND10_SERIES_ID = "INM.MG110.NZZCF"  # Govt bond yield, 10 year, %pa, monthly


SITE = "https://nzvitals.org/"
MBIE_PAGES = ["rent", "consents", "dwellings", "rent_aff", "mort_aff", "dep_aff", "income_median", "income_mean",
              "underutilisation", "neet", "cp_bhc", "cp_ahc", "cp_hardship", "cp_severe"]


def bump_sitemap(today, indicators=(), regions=()):
    """Rewrite sitemap.xml: home page (lastmod = today), the about page (lastmod kept),
    and one entry per connected indicator's detail page."""
    about_mod = today
    if SITEMAP_FILE.exists():
        m = re.search(r"about\.html</loc>\s*<lastmod>([^<]*)</lastmod>", SITEMAP_FILE.read_text())
        if m:
            about_mod = m.group(1)

    def url(loc, mod, freq, prio):
        return ("  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n    <changefreq>%s</changefreq>\n"
                "    <priority>%s</priority>\n  </url>\n" % (loc, mod, freq, prio))

    # Cloudflare Pages serves the extensionless form and 308-redirects the .html form to it, so the
    # .html URLs this used to publish were all redirects: every sitemap entry became "Page with redirect"
    # in Search Console and the canonical we declared was never the URL that answered 200.
    body = url(SITE, today, "daily", "1.0") + url(SITE + "about", about_mod, "monthly", "0.5")
    body += url(SITE + "briefing", today, "daily", "0.6")
    body += url(SITE + "updates", today, "daily", "0.4")
    for slug in getattr(prerender, "SEC_TITLE", {}):
        body += url(SITE + slug, today, "weekly", "0.8")
    for ind in indicators:
        if ind.get("placeholder") or not ind.get("series"):
            continue
        body += url(SITE + prerender.slug_for(ind["id"]), ind["series"][-1]["date"], "weekly", "0.7")
    # The MBIE/Stats NZ annual series (see M_NATIONAL in js/app.js) are deliberately left out. They live on
    # indicator.html, which is noindex because one file serves every indicator, so listing them here would ask
    # search engines to crawl pages we have told them not to index. Pre-render them if they are ever worth indexing.
    for name in regions:
        body += url(SITE + prerender.region_slug(name), today, "monthly", "0.6")
    SITEMAP_FILE.write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "</urlset>\n")


# ---- where each figure came from ----
# Every loader reports "live" (downloaded this run), "backup" (downloaded from a stand-in source) or "repo_copy" (a
# file in the repository). Only the first two may move last_fetch_ok. A repo copy makes news or logs revisions only if
# it reaches past what is published (someone uploaded a newer file): re-reading an old file teaches nothing new.
_SOURCE_RANK = {"live": 0, "backup": 1, "repo_copy": 2}
_TRACKS = []   # stack of lists; the innermost one collects (kind, file name) from whatever is loading now
_STATSNZ_LIVE = "Stats NZ download"   # marks figures that came with a fresh copy of statsnz_series.csv


@contextlib.contextmanager
def tracking():
    """Collect the sources read inside the block. Nothing passes to an outer block unless the caller says so,
    because history splices and comparison lines must not decide where the latest figure came from."""
    box = []
    _TRACKS.append(box)
    try:
        yield box
    finally:
        _TRACKS.pop()


def used(kind, name=None):
    if _TRACKS:
        _TRACKS[-1].append((kind, name))


def _worst(box):
    """The least fresh of the sources combined. No report at all counts as a repo copy, so that a loader that forgets
    to report can never earn a stamp."""
    return max((k for k, _ in box), key=_SOURCE_RANK.get, default="repo_copy")


def _used_as_backup(box):
    """Pass on what a stand-in source read: a download from it is "backup", a repo file is still "repo_copy"."""
    for kind, name in box:
        used("backup" if kind == "live" else kind, name)


# statsnz.load() falls back to its repo copy with only a printed warning, and records the dataset in _FAILED when it
# does. Wrapping points(), which every statsnz series goes through, reads that without editing statsnz.py.
# tests/ fails if statsnz.py stops keeping that record.
_statsnz_points = statsnz.points
_statsnz_migration = statsnz.migration_annual


def _tracked_points(name):
    try:
        return _statsnz_points(name)
    finally:
        if statsnz.REFS[name][0] in statsnz._FAILED:
            used("repo_copy", "data/raw/statsnz_series.csv")
        else:
            used("live", _STATSNZ_LIVE)


def _tracked_migration(*args, **kwargs):
    out = _statsnz_migration(*args, **kwargs)   # has no repo copy: it downloads or raises
    used("live")
    return out


statsnz.points = _tracked_points
statsnz.migration_annual = _tracked_migration


# ---- refusing a fetch that would take the site backwards ----
# A source that answers with a short, old or wrong file looks like success to everything else. These compare what was
# fetched with what is published. NZV_ACCEPT=gini,terms_of_trade lets a genuine rebasing or deliberate cut through.
LOST_POINTS_MAX = 0.05    # share of the published points that may disappear (a few OCR change points); one point always may
# A value has "moved" only if it shifts by more than this share of the series' own interquartile range. It has to be
# wide: agencies routinely re-estimate a whole seasonally adjusted or composite series, and a guard that refuses that
# would freeze the series for good. At 0.5 every update in the history of data.json is accepted, including GDP moving
# from FRED to Stats NZ (29% moved), while dividing by 100 or flipping the sign is still caught on all 39 series.
MOVED_TOLERANCE = 0.5
MOVED_SHARE_MAX = 0.35    # refuse when more than this share of the shared values have moved
# The authors' own estimates. Their weekly R job may re-estimate every past value, and a change of method is theirs to
# make, so only the dates, the length and the allowed range are checked.
REESTIMATED = {"output_gap", "potential_growth"}
MOVED_FEW = 3             # never refuse over this few values, so one revised year cannot block a short annual series
# Series cut off on purpose. The cut is applied to what is fetched, to what is carried forward and to the published
# side of the comparison, so the guard does not read the cut itself as lost history.
GINI_START = "2010-01-01"   # the owner asked for the Gini chart to start in 2010


def accepted(ind_id):
    return ind_id in {x.strip() for x in os.environ.get("NZV_ACCEPT", "").split(",")}


def trimmed(ind_id, series):
    start = {"ocr": OCR_START, "gini": GINI_START}.get(ind_id, "")   # OCR_START is explained where it is defined
    return [p for p in series if p["date"] >= start]


def regression(old, new, reestimated=False):
    """Why series `new` should not replace the published `old`, or None."""
    if not old:
        return None
    if not new:
        return "no figures at all"
    if new[-1]["date"] < old[-1]["date"]:
        return f"ends {new[-1]['date']}, earlier than the published {old[-1]['date']}"
    lost_start = sum(p["date"] < new[0]["date"] for p in old)
    # A capped window (CPI keeps 400 quarters) drops its oldest point with each new one, hence the small allowance.
    if lost_start > max(1, len(old) // 100):
        return f"starts {new[0]['date']}, later than the published {old[0]['date']}"
    if len(new) < len(old) - max(1, len(old) * LOST_POINTS_MAX):
        return f"has {len(new)} points against {len(old)} published"
    if reestimated:
        return None
    before = {p["date"]: p["value"] for p in old}
    shared = [(before[p["date"]], p["value"]) for p in new if p["date"] in before]
    values = sorted(before.values())
    spread = values[(3 * len(values)) // 4] - values[len(values) // 4]
    moved = sum(abs(b - a) > max(MOVED_TOLERANCE * spread, 1e-9) for a, b in shared)
    if moved > max(MOVED_FEW, MOVED_SHARE_MAX * len(shared)):
        return f"{moved} of {len(shared)} published values are materially different (wrong units, or a rebasing?)"
    return None


def _figures(series):
    return [(p["date"], p["value"]) for p in series]


def refusal(ind_id, prev, series, kind, mixed=False):
    """Why the fetched series must not replace the published entry `prev`, or None. `mixed` means part of it was
    downloaded: a series worked out from a live figure and an uploaded one changes when the live figure is revised,
    although the uploaded file has not moved."""
    if accepted(ind_id) or not prev or prev.get("placeholder"):
        return None
    if ind_id == "real_wages":
        return None   # made from two series that have each passed this test, so it must follow them
    old = trimmed(ind_id, prev.get("series") or [])
    reason = regression(old, series, ind_id in REESTIMATED)
    if reason:
        return reason
    # A repo copy can be an older vintage with the same last quarter. It may only replace downloaded figures if it
    # reaches further or says exactly the same.
    if (kind == "repo_copy" and not mixed and prev.get("fetched_from") != "repo_copy" and old
            and series[-1]["date"] <= old[-1]["date"] and _figures(series) != _figures(old)):
        return "the download failed and the repo copy is no newer than what is published, but differs from it"
    return None


Run = namedtuple("Run", "errors notes kept behind")   # what the summary at the end reports
_CURRENT = None          # (id, published entry, Run) of the indicator being fetched, for _newest()
_SUSPECT_STATSNZ = []    # ids whose fresh Stats NZ figures were refused


BROWSER_HEADERS = {
    # Some sites refuse requests that don't look like a normal browser visit.
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.8",
    "Accept-Language": "en-NZ,en;q=0.9",
    "Referer": "https://www.rbnz.govt.nz/statistics",
}


def http_get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or BROWSER_HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


_RAW = {}     # url -> file bytes of a live download (or test file), so B1/B2 are downloaded once even if used twice
_FAILED = {}  # url -> why the download failed, so a blocked site is tried once per run, not once per series
RAW_DIR = ROOT / "data" / "raw"  # fallback copies you upload by hand if downloads are blocked


def get_file(url, env_var, allow_raw=True):
    """Return an RBNZ spreadsheet as bytes: test file, else download, else data/raw copy.

    With allow_raw=False a failed download raises instead of using the repo copy, so the caller can try a backup source first.
    The repo copy is never cached as if it were a download (that would hide the failure from the next series using the same file).
    """
    if url in _RAW:
        used("live")
        return _RAW[url]
    local = os.environ.get(env_var)
    if local:
        _RAW[url] = Path(local).read_bytes()
        used("live")   # a test file stands in for the download
        return _RAW[url]
    try:
        if url in _FAILED:
            raise OSError(_FAILED[url])
        raw = http_get(url)
        if not raw.startswith(b"PK"):  # .xlsx files are zip files
            raise ValueError("response was not an Excel file")
        _RAW[url] = raw
        used("live")
        return raw
    except Exception as exc:
        _FAILED[url] = str(exc)
        fallback = RAW_DIR / url.rsplit("/", 1)[-1]
        if not allow_raw or not fallback.exists():
            raise
        print(f"WARNING: download failed ({exc}); using {fallback.name} from the repo.", file=sys.stderr)
        used("repo_copy", f"data/raw/{fallback.name}")
        return fallback.read_bytes()


def _find_series(raw, series_id, read_only):
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=read_only, data_only=True)
    rows = wb["Data"].iter_rows(values_only=True)
    col = None
    for row in rows:
        if row and row[0] == "Series Id":
            if series_id not in row:
                raise ValueError(f"series {series_id} not found in file")
            col = row.index(series_id)
            break
    if col is None:
        return None
    return [(r[0], float(r[col])) for r in rows
            if isinstance(r[0], datetime) and isinstance(r[col], (int, float))]


def rbnz_points(url, env_var, series_id, allow_raw=True):
    """Return [(datetime, float), ...] for one series in an RBNZ 'Data' sheet.

    The column is found by its Series Id, so a reordered file doesn't break us.
    Some Reserve Bank files (the M tables) have no size header, which makes openpyxl's fast reader see an empty sheet,
    so if the fast reader finds nothing we read the file again in normal mode.
    """
    raw = get_file(url, env_var, allow_raw)
    points = _find_series(raw, series_id, True)
    if points is None:
        points = _find_series(raw, series_id, False)
    if points is None:
        raise ValueError("'Series Id' row not found: file layout has changed")
    if not points:
        raise ValueError(f"no observations found for {series_id}")
    return points


# How much history to keep: everything the sources have. The charts have a 1Y / 3Y / 5Y / 10Y / Show all switch (the site hides
# the buttons that would show the same thing), and these caps are only a safety limit of about a century.
HIST_Q = 400   # quarters
HIST_M = 1200  # months

STATS = "https://www.stats.govt.nz/"
AUTHORS_GAP_SRC = "Authors' calculation using GDP and the unemployment rate from Stats NZ"
AUTHORS_POT_SRC = "Authors' calculation (Beveridge-Nelson decomposition) using GDP from Stats NZ"
AUTHORS_URL = "https://nzvitals.org/about#output-gap"
STATS_GDP = "Stats NZ National Accounts (production GDP)"
STATS_GDP_URL = "https://www.stats.govt.nz/topics/gross-domestic-product"
STATS_LABOUR_URL = "https://www.stats.govt.nz/topics/labour-market"
STATS_CPI_URL = "https://www.stats.govt.nz/topics/consumers-price-index"
RBNZ = "Reserve Bank of New Zealand"


def _ind(id, name, unit, freq, source, url, lo, hi):
    return {"id": id, "name": name, "unit": unit, "frequency": freq,
            "source": source, "url": url, "min": lo, "max": hi}


# Order here = order of the tiles on the page. Only the series is fetched.
REAL_WAGES_SRC = "NZ Vitals calculation from the Stats NZ Labour Cost Index and Consumers Price Index"
INDICATORS = [
    _ind("gdp", "Real GDP growth (q/q)", "%", "Quarterly", STATS_GDP, STATS_GDP_URL, -15, 15),
    _ind("gdp_annual", "Real GDP growth (annual average)", "%", "Quarterly", STATS_GDP, STATS_GDP_URL, -15, 15),
    _ind("gdp_per_capita", "Real GDP per person (annual)", "%", "Quarterly", "Stats NZ National Accounts", STATS_GDP_URL, -20, 25),
    _ind("wages", "Wage growth (annual)", "%", "Quarterly", "Stats NZ Labour Cost Index", STATS_LABOUR_URL, -2, 12),
    _ind("participation", "Labour force participation rate", "%", "Quarterly", "Stats NZ Household Labour Force Survey", STATS_LABOUR_URL, 50, 80),
    _ind("employment", "Employment growth (annual)", "%", "Quarterly", "Stats NZ Household Labour Force Survey", STATS_LABOUR_URL, -10, 12),
    _ind("unemployment", "Unemployment rate", "%", "Quarterly", "Stats NZ Household Labour Force Survey", STATS_LABOUR_URL, 0, 20),
    _ind("wages_private", "Average hourly earnings (annual)", "%", "Quarterly", "Stats NZ Quarterly Employment Survey", STATS_LABOUR_URL, -5, 20),
    # Not downloaded: worked out below from the wage and CPI figures this run publishes, so the three always agree.
    _ind("real_wages", "Real wage growth (annual)", "%", "Quarterly", REAL_WAGES_SRC, STATS_LABOUR_URL, -15, 15),
    _ind("exports_vol", "Export volumes (annual)", "%", "Quarterly", "Stats NZ National Accounts", STATS_GDP_URL, -30, 30),
    _ind("imports_vol", "Import volumes (annual)", "%", "Quarterly", "Stats NZ National Accounts", STATS_GDP_URL, -30, 30),
    _ind("gne", "Real domestic demand (annual)", "%", "Quarterly", "Stats NZ National Accounts", STATS_GDP_URL, -25, 30),
    # What a country earns for what it sells against what it pays for what it buys. For an exporter of food and
    # logs this moves national income more than most things the site tracks, and it is nobody's quarterly growth
    # rate: the level is the story, so it is shown as the index Stats NZ publishes.
    # The long-run New Zealand question. Annual, slow, and the series every argument about living standards
    # eventually comes back to.
    _ind("productivity", "Labour productivity (annual)", "%", "Annual", "Stats NZ Productivity Statistics", "https://www.stats.govt.nz/topics/productivity", -8, 10),
    # The OCR is the rate the Reserve Bank sets; this is the rate people actually pay. The gap between them,
    # and how slowly it closes, is most of how monetary policy reaches households.
    _ind("mortgage", "Mortgage rate (2-year fixed)", "%", "Monthly", "Reserve Bank of New Zealand (table B20)", "https://www.rbnz.govt.nz/statistics/series/exchange-and-interest-rates/new-residential-mortgage-standard-interest-rates", 0.5, 25),
    _ind("terms_of_trade", "Terms of trade (goods)", "index", "Quarterly", "Stats NZ Overseas Trade Indexes", "https://www.stats.govt.nz/information-releases/overseas-trade-indexes-september-2026-quarter-provisional/", 500, 2500),
    _ind("underutilisation", "Underutilisation rate", "%", "Quarterly", "Stats NZ Household Labour Force Survey", STATS_LABOUR_URL, 0, 40),
    _ind("neet", "Young people not in work or study (NEET rate)", "%", "Quarterly", "Stats NZ Household Labour Force Survey", STATS_LABOUR_URL, 0, 40),
    _ind("output_gap", "Output gap (% of potential)", "%", "Quarterly", AUTHORS_GAP_SRC, AUTHORS_URL, -15, 15),
    _ind("potential_growth", "Potential GDP growth (annual average)", "%", "Annual", AUTHORS_POT_SRC, AUTHORS_URL, -5, 10),
    _ind("cpi", "Annual CPI inflation", "%", "Quarterly", "Stats NZ Consumers Price Index", STATS_CPI_URL, -15, 40),
    _ind("nontradables", "Non-tradables inflation (annual)", "%", "Quarterly", "Stats NZ Consumers Price Index", STATS_CPI_URL, -5, 15),
    _ind("tradables", "Tradables inflation (annual)", "%", "Quarterly", "Stats NZ Consumers Price Index", STATS_CPI_URL, -10, 20),
    _ind("core_cpi", "Core inflation (sectoral factor model)", "%", "Quarterly", "Reserve Bank of New Zealand", "https://www.rbnz.govt.nz/statistics/m1", -2, 15),
    _ind("food_cpi", "Food price inflation (annual)", "%", "Quarterly", "Stats NZ Consumers Price Index", STATS_CPI_URL, -25, 40),
    _ind("houses", "House price growth (annual)", "%", "Quarterly", "BIS via FRED", "https://fred.stlouisfed.org/series/QNZN628BIS", -40, 70),
    _ind("consumer_conf", "Consumer confidence (OECD)", "index", "Monthly", "OECD", "https://data-explorer.oecd.org/", 70, 130),
    _ind("business_conf", "Business confidence (OECD)", "index", "Monthly", "OECD", "https://data-explorer.oecd.org/", 70, 130),
    _ind("current_account", "Current account balance", "NZ$bn", "Quarterly", "Stats NZ Balance of Payments", "https://www.stats.govt.nz/topics/balance-of-payments", -20, 15),
    _ind("gini", "Income inequality (Gini coefficient)", "Gini", "Annual", "OECD Income Distribution Database", "https://data-explorer.oecd.org/", 0.1, 0.7),
    _ind("retail_sales", "Retail sales, value (annual)", "%", "Quarterly", "Stats NZ Retail Trade Survey", "https://www.stats.govt.nz/topics/retail-trade", -30, 40),
    _ind("retail_volume", "Retail sales, volume (annual)", "%", "Quarterly", "Stats NZ Retail Trade Survey", "https://www.stats.govt.nz/topics/retail-trade", -30, 40),
    _ind("spend_c", "Household spending (share of GDP)", "%", "Quarterly", "Stats NZ National Accounts (expenditure on GDP)", STATS_GDP_URL, 30, 90),
    _ind("spend_i", "Investment (share of GDP)", "%", "Quarterly", "Stats NZ National Accounts (expenditure on GDP)", STATS_GDP_URL, 5, 50),
    _ind("spend_g", "Government consumption (share of GDP)", "%", "Quarterly", "Stats NZ National Accounts (expenditure on GDP)", STATS_GDP_URL, 5, 40),
    # Net exports is a residual here (GDP less consumption, government and investment), so it carries the statistical
    # discrepancy too. The name says so. The slug and page filename stay as they are: this is a display name only.
    _ind("spend_nx", "Net exports and statistical discrepancy (share of GDP)", "%", "Quarterly", "Stats NZ National Accounts (expenditure on GDP)", STATS_GDP_URL, -20, 20),
    _ind("consents_q", "Building consents for new homes (quarterly)", "units", "Quarterly", "Stats NZ Building Consents", "https://www.stats.govt.nz/topics/building-consents", 500, 40000),
    _ind("migration", "Net migration (annual)", "people", "Monthly", "Stats NZ International Migration", "https://www.stats.govt.nz/topics/migration", -60000, 150000),
    _ind("ocr", "Official Cash Rate", "%", "Per RBNZ review", RBNZ, "https://www.rbnz.govt.nz/statistics/b2", -1, 30),
    _ind("bond10", "10-year government bond yield", "%", "Monthly", RBNZ, "https://www.rbnz.govt.nz/statistics/b2", -1, 30),
    _ind("twi", "NZ dollar (TWI)", "index", "Monthly", RBNZ, "https://www.rbnz.govt.nz/statistics/b1", 30, 130),
]


# Income inequality: the Gini coefficient of household disposable income (0 = everyone has the same, 1 = one household has everything),
# from the OECD Income Distribution Database, current income definition (2012 methodology), all ages. Annual, and published with a
# lag of about two to three years. Earlier years use an older income definition, so they are not mixed in.
OECD_GINI_URL = ("https://sdmx.oecd.org/public/rest/data/OECD.WISE.INE,DSD_WISE_IDD@DF_IDD,1.0/"
                 "NZL.A.INC_DISP_GINI..._T.METH2012.D_CUR.?dimensionAtObservation=AllDimensions&format=csvfilewithlabels")


def _gini_rows(text):
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        y, v = (row.get("TIME_PERIOD") or "").strip(), (row.get("OBS_VALUE") or "").strip()
        if row.get("MEASURE", "INC_DISP_GINI") != "INC_DISP_GINI" or row.get("METHODOLOGY", "METH2012") != "METH2012":
            continue
        if re.fullmatch(r"\d{4}", y) and v not in ("", "NaN"):
            out[int(y)] = float(v)
    return out


def fetch_gini():
    try:
        data = _gini_rows(http_get(OECD_GINI_URL, {"User-Agent": "nz-vitals-data-bot/1.0"}).decode("utf-8-sig"))
        if len(data) < 5:
            raise ValueError("too few rows")
        used("live")
    except Exception as exc:
        print(f"WARNING: OECD Gini download failed ({type(exc).__name__}: {exc}); using data/raw/OECD_Gini_NZL.csv.", file=sys.stderr)
        data = _gini_rows((RAW_DIR / "OECD_Gini_NZL.csv").read_text(encoding="utf-8-sig"))
        used("repo_copy", "data/raw/OECD_Gini_NZL.csv")
    return trimmed("gini", [{"date": f"{y}-12-31", "label": str(y), "value": round(data[y], 3)} for y in sorted(data)])


def fetch_cpi():
    """Annual CPI inflation, worked out from Stats NZ's index and rounded to one decimal, as Stats NZ reports it.

    The OECD republishes the same figures, but the site was still showing the June 2026 quarter from there weeks after
    Stats NZ had published September."""
    return statsnz.change("cpi_all", 4, 1)[-HIST_Q:]


# ---- Backup sources for the Reserve Bank series ----
# The Reserve Bank's site often refuses automated downloads. The order is: the Reserve Bank download, then a backup
# source (below), then the copy in data/raw/. Whichever of the last two has the newer figure wins, and when the backup
# is used the tile's source line says so. None of these backups has been run against the live services yet:
# a failure is logged as a WARNING and the script moves on to the next source.
BIS_URL = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.NZ?format=csv"
SOURCE_NOTES = {}   # indicator id -> (source, url) when a backup source supplied the data
EXTRAS = {}         # indicator id -> extra keys to store alongside the series (a comparison line, a marked quarter)


def _fred_daily_or_monthly(series_id):
    """FRED points as [(datetime, value)]. FRED dates a monthly value by the 1st of the month; we use the month end."""
    out = []
    for d, v in fred_points(series_id, raw=False):
        dt = datetime.strptime(d, "%Y-%m-%d")
        if series_id.endswith("M156N"):
            nxt = date(dt.year + (dt.month == 12), dt.month % 12 + 1, 1)
            dt = datetime.combine(nxt - date.resolution, datetime.min.time())
        out.append((dt, v))
    return out


def alt_bond10():
    return _fred_daily_or_monthly("IRLTLT01NZM156N")   # OECD 10-year bond yield, monthly


def alt_ocr():
    """BIS central bank policy rate for New Zealand (the OCR), daily."""
    rows = csv.DictReader(io.StringIO(http_get(BIS_URL, {"User-Agent": "nz-vitals-data-bot/1.0"}).decode("utf-8-sig")))
    out = []
    for r in rows:
        t, v = (r.get("TIME_PERIOD") or "").strip(), (r.get("OBS_VALUE") or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and v not in ("", "NaN"):
            out.append((datetime.strptime(t, "%Y-%m-%d"), float(v)))
    if len(out) < 100:
        raise ValueError("BIS response had too few rows")
    return sorted(out)


ALT_LABELS = {
    "ocr": ("Bank for International Settlements (Reserve Bank download unavailable)", "https://data.bis.org/topics/CBPOL"),
    "bond10": ("OECD via FRED, monthly (Reserve Bank download unavailable)", "https://fred.stlouisfed.org/series/IRLTLT01NZM156N"),
    "twi": ("Reserve Bank of New Zealand; the most recent months are the BIS narrow effective exchange rate via FRED, rescaled to the TWI (Reserve Bank download unavailable)", "https://fred.stlouisfed.org/series/NNNZBIS"),
}


_ALT = {}   # ind_id -> (backup points or None, where they came from), so a backup source is asked once per run


def _alt_points(ind_id, alt):
    """Backup points. Reading them reports no source; a caller that publishes their latest value calls _alt_used()."""
    if ind_id not in _ALT:
        with tracking() as box:
            try:
                _ALT[ind_id] = (alt(), box)
            except Exception as exc:
                print(f"WARNING: backup source for {ind_id} failed ({type(exc).__name__}: {exc}).", file=sys.stderr)
                _ALT[ind_id] = (None, [])
    return _ALT[ind_id][0]


def _alt_used(ind_id):
    _used_as_backup(_ALT[ind_id][1] or [("live", None)])   # a loader that reports nothing is a download (BIS)


def _same_scale(ind_id, pts, older, tol=0.25):
    """True if the backup's numbers sit on the same scale as the Reserve Bank's, so its older history can go in front.

    The OCR and the 10-year yield are percentages either way, so this passes and the charts run back to the 1970s.
    An index is the trap: the BIS trade-weighted dollar is a different basket on a different base, and pasting its
    1964 reading of 234 in front of a series that lives near 60 would be nonsense. Rather than let that through to
    the range check at the end of the run, which fails the whole job, refuse the splice here and say why.
    """
    by_month = {(t.year, t.month): v for t, v in (older or [])}
    shared = [(v, by_month[(t.year, t.month)]) for t, v in pts if (t.year, t.month) in by_month]
    if shared:
        ratios = sorted(v / a for v, a in shared if a)
        mid = ratios[len(ratios) // 2] if ratios else 0
    else:
        # No shared months - a backup series that was discontinued just as the Reserve Bank's copy starts, which is
        # how the OECD yield behaves. Compare across the join instead: the last backup reading against the first
        # Reserve Bank one. Two measures of the same thing meet near enough; two different indices do not.
        head_vals = [v for t, v in (older or []) if t < pts[0][0] and v]
        if not head_vals:
            print(f"WARNING: {ind_id}: backup history not added (nothing to compare it against).", file=sys.stderr)
            return False
        mid = pts[0][1] / head_vals[-1]
    if not (1 - tol <= mid <= 1 + tol):
        print(f"WARNING: {ind_id}: backup history not added (its numbers are on a different scale, "
              f"about {mid:.2f}x the Reserve Bank's).", file=sys.stderr)
        return False
    return True


def rbnz_series(url, env_var, series_id, ind_id, alt=None):
    """[(datetime, value)] for one Reserve Bank series, with the backup chain described above.

    The Reserve Bank files and the repo copies in data/raw/ start in 2018. Where a backup source goes back further
    (BIS for the OCR, the OECD for the 10-year yield), its older history is put in front, so the charts run as long as possible.
    """
    pts = _rbnz_chain(url, env_var, series_id, ind_id, alt)
    if alt and ind_id not in SOURCE_NOTES:          # the backup was not already used as the main source
        older = _alt_points(ind_id, alt)
        head = [p for p in (older or []) if p[0] < pts[0][0]]
        if head and not _same_scale(ind_id, pts, older):
            head = []
        if head:
            print(f"NOTE: {ind_id}: added earlier history from the backup source ({head[0][0].date()} to {head[-1][0].date()}).", file=sys.stderr)
            pts = head + pts
    return pts


def _rbnz_chain(url, env_var, series_id, ind_id, alt=None):
    try:
        return rbnz_points(url, env_var, series_id, allow_raw=False)
    except Exception as exc:
        print(f"WARNING: Reserve Bank download failed for {ind_id} ({exc}).", file=sys.stderr)
    alt_pts = _alt_points(ind_id, alt) if alt else None
    raw_pts = None
    with tracking() as raw_box:
        try:
            raw_pts = rbnz_points(url, env_var, series_id)   # now allowed to use the data/raw copy
        except Exception as exc:
            print(f"WARNING: no usable repo copy for {ind_id} ({exc}).", file=sys.stderr)
    if raw_pts and (not alt_pts or raw_pts[-1][0] >= alt_pts[-1][0]):
        print(f"NOTE: {ind_id}: using the copy in data/raw/ (latest {raw_pts[-1][0].date()}).", file=sys.stderr)
        for kind, name in raw_box:
            used(kind, name)
        return raw_pts
    if alt_pts:
        print(f"NOTE: {ind_id}: using the backup source (latest {alt_pts[-1][0].date()}).", file=sys.stderr)
        SOURCE_NOTES[ind_id] = ALT_LABELS[ind_id]
        _alt_used(ind_id)
        return alt_pts
    raise ValueError(f"{ind_id}: no source available (Reserve Bank, backup and repo copy all failed)")


OCR_DECISION_FILE = ROOT / "data" / "raw" / "ocr_decision.csv"
OCR_DECISION_SOURCE = ("Reserve Bank of New Zealand announcement (earlier dates: Bank for International Settlements)",
                       "https://www.rbnz.govt.nz/monetary-policy/monetary-policy-decisions")


def announced_ocr(points):
    """A decision typed into data/raw/ocr_decision.csv, as (datetime, rate), or None once the figures have caught up.

    The Reserve Bank announces at 2pm, the rate applies from the next day, and its daily file runs a working day behind
    that. The BIS copy can be later still. So for the first two or three days after a decision there is no file, to
    download or to upload, with the new rate in it. This one line is how it gets on the site the same afternoon."""
    if not OCR_DECISION_FILE.exists():
        return None
    lines = [x.strip() for x in OCR_DECISION_FILE.read_text(encoding="utf-8-sig").splitlines()]
    rows = [x for x in lines if x and not x.lower().startswith("in_effect_from")]
    if not rows:
        return None
    day, rate = (x.strip().strip('"') for x in rows[-1].split(",")[:2])
    for style in ("%Y-%m-%d", "%d/%m/%Y", "%d %b %Y", "%d %B %Y"):   # Excel rewrites dates in New Zealand order
        try:
            when = datetime.strptime(day, style)
            break
        except ValueError:
            when = None
    if when is None:
        raise ValueError(f"the date {day!r} is not one I can read; write it as 2027-02-11")
    rate = float(rate.rstrip("% "))
    last_day, last_rate = points[-1]
    if when <= last_day:
        return None
    if when.date() > release_calendar.nz_today() + timedelta(days=7):
        raise ValueError(f"{when.date()} is more than a week away")
    if abs(rate - last_rate) > 1 or round(rate * 4, 6) % 1:
        raise ValueError(f"{rate} does not look like the next rate after {last_rate}")
    return None if rate == last_rate else (when, rate)


def _published_start(points):
    """Put the published years in front when the source starts later than they do.

    The Reserve Bank's file starts in 2018 and the BIS supplies the years before. On a night when the BIS is down, those
    years are already on the site and cannot have changed, so losing them is no reason to refuse today's rate."""
    published = ((_CURRENT and _CURRENT[1]) or {}).get("series") or []
    first_day, first_rate = points[0]
    head = [(datetime.strptime(p["date"], "%Y-%m-%d"), p["value"]) for p in published if p["date"] < f"{first_day:%Y-%m-%d}"]
    return head + points if head and head[-1][1] == first_rate else points


def _same_decisions(a, b):
    """Whether two versions of the OCR differ only in the latest day held, which is the last point when no rate moved on it."""
    def moves(series):
        return [(p["date"], p["value"]) for i, p in enumerate(series) if i == 0 or p["value"] != series[i - 1]["value"]]
    return bool(a and b) and moves(a) == moves(b)


def fetch_ocr(max_changes=1000):
    """OCR as a short series: each of the last few changes, plus the latest day.

    The RBNZ file is daily, but the OCR only moves a handful of times a year,
    so we keep the change points. That also lets the caption say "unchanged
    since <date of last change>" when the rate has held.
    """
    points = rbnz_series(B2_URL, "NZV_B2_FILE", OCR_SERIES_ID, "ocr", alt_ocr)
    points = _published_start(points)
    try:
        decided = announced_ocr(points)
    except Exception as exc:       # a slip in one typed line must not cost the rest of the series
        decided = None
        if _CURRENT:
            _CURRENT[2].errors.append(f"ocr: data/raw/ocr_decision.csv was not used: {exc}")
    if decided:
        points = points + [decided]
        SOURCE_NOTES["ocr"] = OCR_DECISION_SOURCE
    changes = [points[0]] + [cur for prev, cur in zip(points, points[1:]) if cur[1] != prev[1]]
    chosen = changes[-max_changes:]
    if chosen[-1][0] != points[-1][0]:
        chosen.append(points[-1])  # latest day, so the card shows how current it is
    # Cut after the change points are found, not before. Cutting first would keep the first day on or after OCR_START
    # even when the rate did not move that day, which is a different series from the one the change list describes.
    chosen = [(d, v) for d, v in chosen if d.date().isoformat() >= OCR_START]
    return [{"date": d.date().isoformat(), "value": v} for d, v in chosen]


def month_ends(points, months=HIST_M):
    """Last observation of each of the last `months` months, plus the latest day."""
    last_of_month = {}
    for d, v in points:
        last_of_month[(d.year, d.month)] = (d, v)  # later days overwrite earlier ones
    chosen = list(last_of_month.values())[-months:]
    if chosen[-1][0] != points[-1][0]:
        chosen.append(points[-1])
    return [{"date": d.date().isoformat(), "label": d.strftime("%b %Y"), "value": v} for d, v in chosen]


def rbnz_quarterly(url, env_var, series_id):
    """A quarterly Reserve Bank series as stored points: the live file if it can be downloaded, otherwise the copy in data/raw/."""
    out = []
    for d, v in rbnz_points(url, env_var, series_id):
        out.append({"date": d.date().isoformat(), "label": f"{d.year} Q{(d.month - 1) // 3 + 1}", "value": round(v, 2)})
    return out


def rbnz_share(num_ids, den_id, minus_ids=()):
    """(sum of num_ids - sum of minus_ids) as a % of den_id, quarter by quarter, from table M5."""
    def col(i):
        return {d: v for d, v in rbnz_points(M5_URL, "NZV_M5_FILE", i)}
    den = col(den_id)
    plus = [col(i) for i in num_ids]
    minus = [col(i) for i in minus_ids]
    out = []
    for d in sorted(den):
        if all(d in c for c in plus + minus):
            v = (sum(c[d] for c in plus) - sum(c[d] for c in minus)) / den[d] * 100
            out.append({"date": d.date().isoformat(), "label": f"{d.year} Q{(d.month - 1) // 3 + 1}", "value": round(v, 2)})
    return out


def alt_twi():
    """BIS narrow nominal effective exchange rate for New Zealand, monthly, as a last resort for the TWI.

    Not the same index: the BIS uses its own basket and weights, so the level is on a different scale
    (the 1960s sit above 200) and the moves differ from the Reserve Bank's TWI. It is here only so the chart
    keeps moving if the Reserve Bank file goes stale, and it is used on those terms: never as the whole series,
    never to extend the history backwards, and only after being rescaled onto the TWI at the overlap. See
    _splice_rebased. The source line says when it is being shown."""
    return _fred_daily_or_monthly("NNNZBIS")


def _splice_rebased(ind_id, pts, older, min_overlap=12):
    """Continue pts past its last month with a different index, rescaled to match at the overlap.

    For the TWI. The two indices answer the same question - what is the trade-weighted New Zealand dollar doing -
    but on different baskets and different bases, so the BIS level means nothing next to the Reserve Bank's.
    Multiplying by the ratio of the two over the last shared year puts it on the TWI's scale, which makes the
    recent moves usable and the level roughly right. It is still a different index, so it is only ever a tail
    on the real series and the page says so.
    """
    if not older or not pts:
        return pts
    by_month = {(t.year, t.month): v for t, v in older}
    shared = [(t, v, by_month[(t.year, t.month)]) for t, v in pts
              if (t.year, t.month) in by_month and by_month[(t.year, t.month)]]
    if len(shared) < min_overlap:
        print(f"WARNING: {ind_id}: backup index not used (only {len(shared)} months overlap with the Reserve Bank series).",
              file=sys.stderr)
        return pts
    ratios = sorted(v / alt for _, v, alt in shared[-min_overlap:])
    ratio = ratios[len(ratios) // 2]            # median, so one odd month cannot move the scale
    last = (pts[-1][0].year, pts[-1][0].month)
    tail = [(t, v * ratio) for t, v in older if (t.year, t.month) > last]
    if not tail:
        return pts
    print(f"NOTE: {ind_id}: the last {len(tail)} month(s) come from the backup index, rescaled by {ratio:.4f} "
          f"({tail[0][0].date()} to {tail[-1][0].date()}).", file=sys.stderr)
    SOURCE_NOTES[ind_id] = ALT_LABELS[ind_id]
    return pts + tail


def fetch_twi():
    # The backup is a different index, so it never stands in for the whole series and never extends the history
    # backwards - it only carries the last few months if the Reserve Bank file goes stale.
    with tracking() as box:
        pts = rbnz_series(B1_URL, "NZV_B1_FILE", TWI_SERIES_ID, "twi")
    spliced = _splice_rebased("twi", pts, _alt_points("twi", alt_twi))
    if len(spliced) > len(pts):     # the latest figure is the backup's
        _alt_used("twi")
    else:
        for kind, name in box:
            used(kind, name)
    return month_ends(spliced)


def fetch_bond10():
    return month_ends(rbnz_series(B2M_URL, "NZV_B2M_FILE", BOND10_SERIES_ID, "bond10", alt_bond10))


# ---- GDP growth and unemployment: OECD series distributed by FRED (St. Louis Fed) ----
# Needs a free key from https://fred.stlouisfed.org (set as FRED_API_KEY).
FRED_API = "https://api.stlouisfed.org/fred/series/observations"
QUARTER_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def _fred_csv(text):
    """Parse a FRED CSV download: observation_date,SERIES_ID -> [(date, value)]."""
    rows = list(csv.reader(io.StringIO(text)))[1:]
    return [(r[0], float(r[1])) for r in rows if len(r) > 1 and r[1] not in ("", ".")]


def fred_points(series_id, raw=True):
    """[(date, value)]: test file, else the FRED API (if a key is set), else data/raw copy.

    With raw=False there is no repo copy: if the API cannot be used this raises (used for backup series).
    """
    local = os.environ.get("NZV_FRED_" + series_id)
    if local:
        used("live")
        return _fred_csv(Path(local).read_text(encoding="utf-8-sig"))
    key = os.environ.get("FRED_API_KEY")
    if key:
        try:
            url = f"{FRED_API}?series_id={series_id}&api_key={key}&file_type=json"
            data = json.loads(http_get(url, {"User-Agent": "nz-vitals-data-bot/1.0"}))
            points = [(o["date"], float(o["value"])) for o in data["observations"]
                      if o["value"] not in ("", ".")]
            if not points:
                raise ValueError("no observations returned")
            used("live")
            return points
        except Exception as exc:  # never print the URL: it contains the key
            print(f"WARNING: FRED request for {series_id} failed ({type(exc).__name__} "
                  f"{getattr(exc, 'code', '')}); using data/raw/{series_id}.csv.", file=sys.stderr)
    else:
        if raw:
            print("NOTE: FRED_API_KEY is not set; using the copies in data/raw/.", file=sys.stderr)
    if not raw:
        raise ValueError(f"FRED series {series_id} is not available (no key, or the request failed)")
    used("repo_copy", f"data/raw/{series_id}.csv")
    return _fred_csv((RAW_DIR / f"{series_id}.csv").read_text(encoding="utf-8-sig"))


def quarterly(points, quarters=HIST_Q):
    """Last N quarters. FRED dates are quarter starts; we store quarter ends plus a label."""
    out = []
    for d, v in points[-quarters:]:
        y, q = int(d[:4]), (int(d[5:7]) - 1) // 3 + 1
        out.append({"date": f"{y}-{QUARTER_END[q]}", "label": f"{y} Q{q}", "value": round(v, 2)})
    return out


def fetch_gdp():
    """Production GDP, chain volume, seasonally adjusted (Stats NZ's official measure): quarter-on-quarter % change.
    Falls back to the OECD's copy on FRED if the Stats NZ file cannot be read."""
    try:
        return statsnz.change("gdp", 1, 1)
    except Exception as exc:
        print(f"WARNING: production GDP from Stats NZ failed ({exc}); trying FRED.", file=sys.stderr)
        with tracking() as box:
            pts = quarterly(fred_points("NAEXKP01NZQ657S"))
        _used_as_backup(box)
        SOURCE_NOTES["gdp"] = ("OECD via FRED (Stats NZ production GDP unavailable)", "https://fred.stlouisfed.org/series/NAEXKP01NZQ657S")
        return pts


def fetch_unemployment():
    """Stats NZ's own unemployment rate; the Reserve Bank copy, then the OECD's on FRED, are the fallbacks."""
    try:
        return _newest(lambda: statsnz.level("unemployment", 1), lambda: rbnz_quarterly(M9_URL, "NZV_M9_FILE", UNEMPLOYMENT_SERIES_ID))
    except Exception as exc:
        print(f"WARNING: unemployment from Stats NZ failed ({exc}); trying FRED.", file=sys.stderr)
        with tracking() as box:
            pts = quarterly(fred_points("LRUNTTTTNZQ156S"))
        _used_as_backup(box)
        SOURCE_NOTES["unemployment"] = ("OECD via FRED (Stats NZ unavailable)", "https://fred.stlouisfed.org/series/LRUNTTTTNZQ156S")
        return pts


def fetch_houses(quarters=HIST_Q):
    """Annual % change in the BIS residential property price index for NZ (via FRED), by quarter."""
    pts = quarterly(fred_points("QNZN628BIS"), quarters=quarters + 4)
    level = {p["label"]: p for p in pts}
    out = []
    for p in pts:
        y, q = p["label"].split(" Q")
        prior = level.get(f"{int(y) - 1} Q{q}")
        if prior:
            out.append({"date": p["date"], "label": p["label"],
                        "value": round((p["value"] / prior["value"] - 1) * 100, 1)})
    return out[-quarters:]


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
OECD_CONF_URL = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,4.1/"
                 "NZL.M.BCICP+CCICP......?dimensionAtObservation=AllDimensions&format=csvfilewithlabels")
_conf_cache = {}
_conf_source = []


def _conf_rows(text):
    """Parse either the OECD API CSV or the cleaned data/raw copy -> {code: {'2026-09': 102.9}}."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        code = r.get("MEASURE") or r.get("indicator_code")
        month = r.get("TIME_PERIOD") or r.get("date")
        value = r.get("OBS_VALUE") or r.get("value")
        unit = r.get("UNIT_MEASURE") or r.get("unit_code")
        adj = r.get("ADJUSTMENT")
        if code not in ("BCICP", "CCICP") or not month or value in (None, "", "NaN"):
            continue
        if unit and unit != "IX" or (adj and adj != "AA"):
            continue
        if re.fullmatch(r"\d{4}-\d{2}", month):
            out.setdefault(code, {})[month] = float(value)
    return out


def _confidence():
    if not _conf_cache:
        try:
            rows = _conf_rows(http_get(OECD_CONF_URL, {"User-Agent": "nz-vitals-data-bot/1.0"}).decode("utf-8-sig"))
            if len(rows.get("BCICP", {})) < 24 or len(rows.get("CCICP", {})) < 24:
                raise ValueError("too few rows")
            _conf_source[:] = [("live", None)]
        except Exception as exc:
            print(f"WARNING: OECD confidence download failed ({type(exc).__name__} {getattr(exc, 'code', '')}); "
                  "using data/raw/OECD_confidence_NZL.csv.", file=sys.stderr)
            rows = _conf_rows((RAW_DIR / "OECD_confidence_NZL.csv").read_text(encoding="utf-8-sig"))
            _conf_source[:] = [("repo_copy", "data/raw/OECD_confidence_NZL.csv")]
        _conf_cache.update(rows)
    for kind, name in _conf_source:
        used(kind, name)
    return _conf_cache


def _monthly(data, months=HIST_M):
    out = []
    for m in sorted(data)[-months:]:
        y, mo = int(m[:4]), int(m[5:])
        last = (date(y + (mo == 12), mo % 12 + 1, 1) - date.resolution).day
        out.append({"date": f"{m}-{last:02d}", "label": f"{MONTHS[mo - 1]} {y}", "value": round(data[m], 1)})
    return out


def fetch_consumer_conf():
    return _monthly(_confidence()["CCICP"])


def fetch_business_conf():
    return _monthly(_confidence()["BCICP"])


def fetch_current_account():
    """Quarterly current account balance in NZ$ billion, seasonally adjusted.

    Stats NZ only. The OECD republishes the same series weeks later, so as a second source it would be refused as
    out of date after every release. If the download fails, the copy in data/raw/ is used."""
    return [dict(p, value=round(p["value"] / 1000, 2)) for p in statsnz.level("current_account", 3)]


# ---- Wage growth and non-tradables inflation: Stats NZ Aotearoa Data Explorer ----
# These need the exact dataflow and filters, set in data/statsnz_series.json (see scripts/discover_statsnz.py and the README).
# Until a dataflow is filled in, the indicator stays a "Coming soon" placeholder. The fetcher refuses to guess:
# if the filters leave more than one value for a period it raises an error instead of picking one.
STATSNZ_CFG = ROOT / "data" / "statsnz_series.json"
ADE_DATA = "https://api.data.stats.govt.nz/rest/data/"


def _period(p):
    """'2026-Q3', '2026Q3' or a quarter-end month like '2026-09' -> ((year, quarter), 'YYYY-MM-DD', '2026 Q3')."""
    p = p.strip()
    m = re.fullmatch(r"(\d{4})-?Q([1-4])", p)
    if m:
        y, q = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{4})-(\d{2})", p)
        if not m or int(m.group(2)) not in (3, 6, 9, 12):
            raise ValueError(f"unrecognised period {p!r}")
        y, q = int(m.group(1)), int(m.group(2)) // 3
    return (y, q), f"{y}-{QUARTER_END[q]}", f"{y} Q{q}"


def parse_statsnz_series(text, cfg, quarters=HIST_Q):
    """SDMX-CSV -> [{"date", "label", "value"}] for one quarterly series picked out by cfg["filters"].

    cfg["kind"] is "percent" (use the values as they are) or "index" (turn an index into annual % change).
    """
    reader = csv.DictReader(io.StringIO(text))
    cols = reader.fieldnames or []
    c_per = next((c for c in cols if c.strip().startswith(("TIME_PERIOD", "PERIOD"))), None)
    if c_per is None:
        raise ValueError("no period column in the response (columns: " + ", ".join(cols)[:200] + ")")
    c_val = _find(cols, "OBS_VALUE")
    filt = [(_find(cols, dim), str(code)) for dim, code in (cfg.get("filters") or {}).items()]
    values, info = {}, {}
    for row in reader:
        if any(_code(row[c]) != code for c, code in filt) or not (row[c_val] or "").strip():
            continue
        yq, d, label = _period(row[c_per])
        if yq in values:
            raise ValueError(f"more than one value for {label}: the filters in statsnz_series.json do not pick a single series")
        values[yq], info[yq] = float(row[c_val]), (d, label)
    if len(values) < 8:
        raise ValueError(f"only {len(values)} periods matched the filters")
    out = []
    for yq in sorted(values):
        v = values[yq]
        if cfg.get("kind", "percent") == "index":
            prior = values.get((yq[0] - 1, yq[1]))   # same quarter a year earlier
            if prior is None:
                continue
            v = (v / prior - 1) * 100
        out.append({"date": info[yq][0], "label": info[yq][1], "value": round(v, 1)})
    return out[-quarters:]


def fetch_statsnz(ind_id):
    try:
        cfg = (json.loads(STATSNZ_CFG.read_text()) if STATSNZ_CFG.exists() else {}).get(ind_id) or {}
    except ValueError as exc:
        raise ValueError(f"data/statsnz_series.json is not valid JSON ({exc})")
    if not cfg.get("dataflow"):
        raise NotImplementedError(ind_id)
    url = (f"{ADE_DATA}STATSNZ,{cfg['dataflow']},{cfg.get('version', '1.0')}/{cfg.get('key', 'all')}"
           "?dimensionAtObservation=AllDimensions")
    text = ade_text(url, RAW_DIR / f"statsnz_{ind_id}.csv", "NZV_STATSNZ_" + ind_id.upper())
    return parse_statsnz_series(text, cfg)


def refresh_child_poverty():
    """Pull the yearly child poverty release and rebuild data/child_poverty.json if anything changed.

    Stats NZ publishes this once a year, around February, so most runs find the same figures and do nothing.
    Never fatal: on any failure the committed CSVs and the existing child_poverty.json stand."""
    import build_child_poverty
    with tempfile.TemporaryDirectory() as tmp:
        got = statsnz.child_poverty_files(tmp)
        changed = False
        for kind, src in got.items():
            dst = RAW_DIR / f"child_poverty_{kind}.csv"
            new = Path(src).read_bytes()
            if not dst.exists() or dst.read_bytes() != new:
                dst.write_bytes(new)
                changed = True
    if changed:
        build_child_poverty.main()
        print("NOTE: child poverty figures refreshed from Stats NZ.", file=sys.stderr)
    return changed


def _authors_csv(name):
    path = RAW_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing (the authors' R script writes it; see scripts/r/README_web_charts.txt)")
    return list(csv.DictReader(path.open(encoding="utf-8")))


# The authors' files are their own publication, rewritten by the weekly R job, so they are not a fallback copy of
# anything: while current they count as "live" and can make news. Once the last period is older than these many days
# (two quarters for the gap, over a year for the annual figure) the job has stalled, and they count as a repo copy so
# that the stamp stops moving.
AUTHORS_MAX_AGE = {"nz_output_gap_web.csv": 200, "nz_potential_growth_web.csv": 500}


def _authors_used(name, points):
    old = not points or (release_calendar.nz_today() - date.fromisoformat(points[-1]["date"])).days > AUTHORS_MAX_AGE[name]
    used("repo_copy" if old else "live", f"data/raw/{name}")


def fetch_output_gap():
    """The authors' output gap (% of potential): Beveridge-Nelson gap blended with an unemployment-implied gap at the recent end.
    Read from data/raw/nz_output_gap_web.csv, which the R script scripts/r/run_web_charts.R writes. The latest quarter is blank until GDP is out.

    His chart draws two lines, so this keeps both: the composite (the headline series) and the GDP-only Beveridge-Nelson gap
    (the `gap_bn` column) as a comparison line, plus the quarter where the blend starts, so the site can mark it the way he does.
    The two are identical until the blend begins; only the last few quarters differ."""
    def point(row, col):
        v = (row.get(col) or "").strip()
        if not v:
            return None
        d = date.fromisoformat(row["date"][:10])
        end = {3: 31, 6: 30, 9: 30, 12: 31}[d.month]
        return {"date": date(d.year, d.month, end).isoformat(), "label": f"{d.year} Q{(d.month - 1) // 3 + 1}", "value": round(float(v), 2)}

    rows = _authors_csv("nz_output_gap_web.csv")
    out = [p for p in (point(r, "composite") for r in rows) if p]
    gdp_only = [p for p in (point(r, "gap_bn") for r in rows) if p]

    # Where the blend starts: the last quarter still weighted wholly on the Beveridge-Nelson gap. His chart marks it
    # with a dotted vertical line. Derived from the weights, so it follows if he changes blend_quarters in the R config.
    cutoff, prev = None, None
    for r in rows:
        try:
            w = float((r.get("weight_on_implied") or "0").strip() or 0)
        except ValueError:
            continue
        if w > 0:
            cutoff = prev
            break
        prev = r
    extras = {}
    if gdp_only:
        extras["compare"] = {"name": "GDP only", "series": gdp_only}
    if cutoff:
        p = point(cutoff, "weight_on_implied") or point(cutoff, "gap_bn")
        if p:
            extras["vline"] = {"date": p["date"], "label": "Blend starts"}
    if extras:
        EXTRAS["output_gap"] = extras
    _authors_used("nz_output_gap_web.csv", out)
    return out


def _compare(ind_id, name, maker):
    """Attach a second line to an indicator's chart, if its source can be read. Never fatal."""
    try:
        with tracking():   # a second line does not decide where the headline figure came from
            pts = maker()
        if pts:
            EXTRAS.setdefault(ind_id, {})["compare"] = {"name": name, "series": pts}
    except Exception as exc:
        print(f"NOTE: no comparison line for {ind_id} ({exc}).", file=sys.stderr)


def fetch_wages_private():
    """Average hourly earnings in the private sector, with the public sector as a second line. This is what people
    are actually paid, as opposed to the Labour Cost Index, which holds the job and its quality fixed."""
    _compare("wages_private", "Public sector", lambda: statsnz.change("earnings_public", 4, 1))
    return statsnz.change("earnings_private", 4, 1)


def real_wage_series(wages, cpi):
    """Annual wage growth after inflation: (1 + wage growth) / (1 + CPI inflation) - 1, for quarters that have both.
    Subtracting one rate from the other is the usual shortcut and is slightly off when inflation is high."""
    prices = {p["date"]: p["value"] for p in cpi}
    return [{"date": p["date"], "label": p["label"],
             "value": round(((1 + p["value"] / 100) / (1 + prices[p["date"]] / 100) - 1) * 100, 2)}
            for p in wages if p["date"] in prices]


_PUBLISHED = {}   # id -> entry settled so far in this run, for figures worked out from other figures


def fetch_real_wages():
    parts = [_PUBLISHED[i] for i in ("wages", "cpi")]
    for part in parts:
        # An entry kept from an earlier run still carries the label of that run, so only today's stamp counts as fresh.
        fresh = part.get("last_fetch_ok") == release_calendar.nz_today().isoformat()
        used(part.get("fetched_from", "repo_copy") if fresh else "repo_copy")
    return real_wage_series(*(p["series"] for p in parts))


def fetch_mortgage():
    """The advertised two-year fixed rate, with the floating rate as a second line.

    Almost nobody experiences the OCR. They experience this, and they experience it late: a household rolls onto
    a new rate only when its fixed term ends, so the two lines together show both what is on offer now and how
    much dearer the alternative is."""
    _compare("mortgage", "Floating", lambda: month_ends(rbnz_points(B20_URL, "NZV_B20_FILE", MORTGAGE_FLOAT_ID)))
    return month_ends(rbnz_points(B20_URL, "NZV_B20_FILE", MORTGAGE_2YR_ID))


def fetch_twi_with_real():
    """The nominal trade-weighted index, with the real (inflation-adjusted) one as a second line."""
    _compare("twi", "Real TWI", lambda: month_ends(rbnz_points(B1_URL, "NZV_B1_FILE", REAL_TWI_SERIES_ID)))
    return fetch_twi()


def fetch_potential_growth():
    """The authors' potential GDP growth, annual average % change, complete calendar years (data/raw/nz_potential_growth_web.csv)."""
    out = []
    for row in _authors_csv("nz_potential_growth_web.csv"):
        v = (row.get("potential_growth_bn_annual_avg") or "").strip()
        if v:
            y = int(row["year"])
            out.append({"date": f"{y}-12-31", "label": str(y), "value": round(float(v), 2)})
    _authors_used("nz_potential_growth_web.csv", out)
    return out


def yoy(points, lag=4, nd=2):
    """Annual % change of a quarterly level series held as stored points."""
    return [{"date": points[i]["date"], "label": points[i]["label"],
             "value": round((points[i]["value"] / points[i - lag]["value"] - 1) * 100, nd)}
            for i in range(lag, len(points)) if points[i - lag]["value"]]


def _newest(*makers):
    """Run each maker in turn (a function returning stored points) and keep the one whose latest quarter is newest.
    A maker that fails is skipped; if all fail the first error is raised. Earlier makers win ties.

    A source that main() would refuse is passed over while another is acceptable, so one bad file cannot hold back
    good figures from the other. If none is acceptable the newest is returned, and main() refuses it with the reason."""
    found, err = [], None
    for mk in makers:
        with tracking() as box:
            try:
                pts = mk()
                why = refusal(_CURRENT[0], _CURRENT[1], pts, _worst(box)) if _CURRENT else None
                found.append((pts, box, why))
            except Exception as exc:
                err = err or exc
    if not found:
        raise err or RuntimeError("no source")
    good = [c for c in found if not c[2]]
    pts, box, _ = max(good or found, key=lambda c: c[0][-1]["date"])   # max keeps the first of equals
    if good:
        for _, other, why in found:
            if not why:
                continue
            ind_id, _, run = _CURRENT
            # An older repo copy losing to a download is routine. A download that would take the site backwards is a
            # fault even when another source covers it.
            if _worst(other) != "repo_copy":
                run.errors.append(f"{ind_id}: one source was not used: {why}.")
                if any(n == _STATSNZ_LIVE for _, n in other):
                    _SUSPECT_STATSNZ.append(ind_id)
    for kind, name in box:
        used(kind, name)
    return pts


FETCHERS = {"output_gap": fetch_output_gap, "potential_growth": fetch_potential_growth,
            "core_cpi": lambda: rbnz_quarterly(M1_URL, "NZV_M1_FILE", CORE_CPI_SERIES_ID),
            # These five were read from hand-uploaded Reserve Bank spreadsheets. Stats NZ publishes the same series, so the
            # uploads are no longer needed for them; if a download fails, statsnz.py uses its own saved copy.
            "food_cpi": lambda: statsnz.change("cpi_food", 4, 1)[-HIST_Q:],
            # Stats NZ's own per-person measure. New Zealand's per-capita recession of 2023-25 is invisible on the headline
            # GDP chart, because population growth carried the total while output per person fell.
            "gdp_per_capita": lambda: statsnz.change("gdp_per_person", 4),
            "exports_vol": lambda: statsnz.change("exports_vol", 4),
            "imports_vol": lambda: statsnz.change("imports_vol", 4),
            "gne": lambda: statsnz.change("gne", 4),
            "terms_of_trade": lambda: statsnz.level("terms_of_trade", 1),
            "mortgage": fetch_mortgage,
            "productivity": lambda: statsnz.annual_level("productivity", 1),
            "wages_private": fetch_wages_private,
            "real_wages": fetch_real_wages,
            "wages": lambda: _newest(lambda: statsnz.change("lci", 4), lambda: rbnz_quarterly(M9_URL, "NZV_M9_FILE", LCI_SERIES_ID)),
            "nontradables": lambda: _newest(lambda: statsnz.change("nontradables", 4), lambda: rbnz_quarterly(M1_URL, "NZV_M1_FILE", NONTRADABLES_SERIES_ID)),
            "tradables": lambda: _newest(lambda: statsnz.change("tradables", 4), lambda: rbnz_quarterly(M1_URL, "NZV_M1_FILE", TRADABLES_SERIES_ID)),
            # No second source: averaging the quarters needs eight of them, so it starts later than the published series and
            # would be refused every night, turning the run red and holding back the saved Stats NZ copy.
            "gdp_annual": statsnz.official_annual_average_growth,
            "underutilisation": lambda: statsnz.level("underutilisation", 1),
            "neet": lambda: statsnz.level("neet", 1),
            "gini": fetch_gini,
            # The spending shares come from the same Stats NZ GDP file the job already downloads, so they no
            # longer depend on someone refreshing the Reserve Bank's M5 spreadsheet. M5 stays as the fallback.
            "spend_c": lambda: _newest(lambda: statsnz.share_of_gdp("spend_c"), lambda: rbnz_share(GDE_C, GDE_GDP)),
            "spend_g": lambda: _newest(lambda: statsnz.share_of_gdp("spend_g"), lambda: rbnz_share(GDE_G, GDE_GDP)),
            "spend_i": lambda: _newest(lambda: statsnz.share_of_gdp("spend_i"), lambda: rbnz_share(GDE_I, GDE_GDP)),
            "spend_nx": lambda: _newest(statsnz.net_exports_share, lambda: rbnz_share([GDE_X], GDE_GDP, [GDE_M])),
            "retail_sales": lambda: _newest(lambda: statsnz.change("retail_value", 4, 1), lambda: yoy(rbnz_quarterly(M2_URL, "NZV_M2_FILE", RETAIL_VALUE_ID))),
            "retail_volume": lambda: _newest(lambda: statsnz.change("retail_volume", 4, 1), lambda: yoy(rbnz_quarterly(M2_URL, "NZV_M2_FILE", RETAIL_VOLUME_ID))),
            # Both now come straight from Stats NZ. Consents keeps the Reserve Bank copy as a fallback; migration
            # cannot, because the Stats NZ measure is a rolling year and the Reserve Bank's is a seasonally
            # adjusted quarter, so they are not interchangeable.
            "consents_q": lambda: _newest(lambda: statsnz.level("consents", 0), lambda: rbnz_quarterly(M3_URL, "NZV_M3_FILE", CONSENTS_ID)),
            "migration": statsnz.migration_annual,
            "participation": lambda: _newest(lambda: statsnz.level("participation", 1), lambda: rbnz_quarterly(M9_URL, "NZV_M9_FILE", PARTICIPATION_SERIES_ID)),
            "employment": lambda: _newest(lambda: statsnz.change("employed", 4), lambda: rbnz_quarterly(M9_URL, "NZV_M9_FILE", EMPLOYED_YY_SERIES_ID)),
            "cpi": fetch_cpi, "houses": fetch_houses, "current_account": fetch_current_account, "consumer_conf": fetch_consumer_conf, "business_conf": fetch_business_conf, "gdp": fetch_gdp, "unemployment": fetch_unemployment,
            "ocr": fetch_ocr,
            "twi": fetch_twi_with_real, "bond10": fetch_bond10}


# ---- Earnings by region: Stats NZ Aotearoa Data Explorer (dataflow INC_INC_001) ----
# The query is the one the Explorer's "Developer API" panel gives for: all regions,
# all measures, all years, total ethnic groups / both sexes / all ages.
# Needs a free key from https://portal.apis.stats.govt.nz (set as STATSNZ_API_KEY).
ADE_URL = ("https://api.data.stats.govt.nz/rest/data/STATSNZ,INC_INC_001,1.0/"
           ".98..98.98.?dimensionAtObservation=AllDimensions")
ADE_FALLBACK = RAW_DIR / "INC_INC_001.csv"
REGION_NAMES = {
    "1": "Northland", "2": "Auckland", "3": "Waikato", "4": "Bay of Plenty",
    "5": "Gisborne/Hawke's Bay", "6": "Taranaki", "7": "Manawatū-Whanganui",
    "8": "Wellington", "9": "Nelson/Tasman/Marlborough/West Coast",
    "10": "Canterbury", "11": "Otago", "12": "Southland",
    "98": "New Zealand",
}
MEASURES = {"MED_HOUR_INC": "median_hourly", "MED_WEEK_INC": "median_weekly", "NO_PEOPLE": "people",
            "AV_HOUR_INC": "average_hourly", "AV_WEEK_INC": "average_weekly"}
LIMITS = {"median_hourly": (10, 80), "median_weekly": (300, 4000), "people": (1, 3000),
          "average_hourly": (10, 100), "average_weekly": (300, 5000)}


def sdmx_xml_to_csv(xml_text):
    """Turn an SDMX 2.1 GenericData message (observations keyed by all dimensions) into CSV text."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text.encode("utf-8"))
    rows, cols = [], []
    for obs in root.iter():
        if not obs.tag.endswith("}Obs"):
            continue
        row = {}
        for child in obs:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "ObsKey":
                for v in child:
                    row[v.get("id")] = v.get("value")
            elif tag == "ObsValue":
                row["OBS_VALUE"] = child.get("value")
        for k in row:
            if k not in cols and k != "OBS_VALUE":
                cols.append(k)
        rows.append(row)
    if not rows:
        raise ValueError("SDMX XML contained no observations")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols + ["OBS_VALUE"])
    for r in rows:
        w.writerow([r.get(c, "") for c in cols] + [r.get("OBS_VALUE", "")])
    return out.getvalue()


def ade_text(url=ADE_URL, fallback=ADE_FALLBACK, env_var="NZV_ADE_FILE"):
    """CSV text: test file, else the Stats NZ API (if a key is set), else the data/raw copy."""
    local = os.environ.get(env_var)
    if local:
        used("live")
        return Path(local).read_text(encoding="utf-8-sig")
    key = os.environ.get("STATSNZ_API_KEY")
    if key:
        try:
            headers = {"Ocp-Apim-Subscription-Key": key, "Accept": "application/vnd.sdmx.data+csv",
                       "User-Agent": "nz-vitals-data-bot/1.0"}
            text = http_get(url, headers).decode("utf-8-sig")
            if text.lstrip().startswith("<"):   # some dataflows answer in SDMX XML whatever Accept says
                text = sdmx_xml_to_csv(text)
            if "OBS_VALUE" not in text.split("\n", 1)[0]:
                raise ValueError("response was not SDMX-CSV; it began: " + text[:200].replace("\n", " ").strip())
            used("live")
            return text
        except Exception as exc:
            print(f"WARNING: Stats NZ API request failed ({exc}); using data/raw/{fallback.name}.",
                  file=sys.stderr)
    else:
        print("NOTE: STATSNZ_API_KEY is not set; using the copy in data/raw/.", file=sys.stderr)
    used("repo_copy", f"data/raw/{fallback.name}")
    return fallback.read_text(encoding="utf-8-sig")


def _find(cols, *names):
    """Find a column by id, tolerating 'ID: label' style headers."""
    for n in names:
        for c in cols:
            if c.strip() == n or c.strip().startswith(n + ":"):
                return c
    raise ValueError(f"column {names[0]} not found (columns: {', '.join(cols)[:200]})")


def _code(value):
    """'6' and '6: Taranaki Region' both give '6'."""
    return value.split(":", 1)[0].strip()


def fetch_regions():
    reader = csv.DictReader(io.StringIO(ade_text()))
    cols = reader.fieldnames or []
    c_per = _find(cols, "PERIOD_INC_INC_001", "TIME_PERIOD")
    c_reg = _find(cols, "LGR_INC_INC_001")
    c_mea = _find(cols, "MEASURE_INC_INC_001")
    c_val = _find(cols, "OBS_VALUE")

    cells = {}  # (year, region code, measure) -> value
    for row in reader:
        measure = MEASURES.get(_code(row[c_mea]))
        if measure is None or not (row[c_val] or "").strip():
            continue
        region = _code(row[c_reg])
        if region not in REGION_NAMES:
            raise ValueError(f"unknown region code {region!r}: Stats NZ may have changed the regions")
        cells[(row[c_per].strip()[:4], region, measure)] = float(row[c_val])

    years = sorted({k[0] for k in cells})
    if len(years) < 2:
        raise ValueError("fewer than two years of data")
    latest, previous = years[-1], years[-2]

    items, national = [], None
    for code, name in REGION_NAMES.items():
        cur = {m: cells.get((latest, code, m)) for m in MEASURES.values()}
        if None in cur.values():
            raise ValueError(f"{name}: missing {latest} figures")
        for m, v in cur.items():
            lo, hi = LIMITS[m]
            if not lo <= v <= hi:
                raise ValueError(f"{name} {m} out of range: {v}")
        entry = dict(cur,
                     prev_median_hourly=cells.get((previous, code, "median_hourly")),
                     prev_median_weekly=cells.get((previous, code, "median_weekly")))
        if code == "98":
            national = entry
        else:
            items.append(dict(entry, name=name))
    # Full history for the region pages: one list per measure, oldest year first, for every region and for
    # New Zealand overall. A year missing for one cell is stored as null.
    history = {"years": [int(y) for y in years], "regions": {}}
    for code, name in REGION_NAMES.items():
        history["regions"][name] = {m: [cells.get((y, code, m)) for y in years] for m in MEASURES.values()}
        for m, vals in history["regions"][name].items():
            lo, hi = LIMITS[m]
            if any(v is not None and not lo <= v <= hi for v in vals):
                raise ValueError(f"{name} {m}: a historical value is out of range")
    return {"title": "Earnings by region", "source": "Stats NZ",
            "url": "https://explore.data.stats.govt.nz/", "latest": latest, "previous": previous,
            "periodLabel": f"June {latest}", "national": national, "items": items, "history": history}

# ---- Population by region: Stats NZ subnational population projections (POPPR_SUB_014) ----
# Medium projection, both sexes, all ages, every area and year. The base year is 30 June 2023;
# later years are projections at 5-year steps. Same free API key as the earnings data above.
POP_URL = ("https://api.data.stats.govt.nz/rest/data/STATSNZ,POPPR_SUB_014,1.0/"
           "MEDIUM...SEX3.TOTALALLAGES?dimensionAtObservation=AllDimensions")
POP_FALLBACK = RAW_DIR / "POPPR_SUB_014.csv"
# The 16 regional councils, merged into the same 12 regions as the earnings data and the map.
POP_GROUPS = {
    "Northland": ["01"], "Auckland": ["02"], "Waikato": ["03"], "Bay of Plenty": ["04"],
    "Gisborne/Hawke's Bay": ["05", "06"], "Taranaki": ["07"], "Manawatū-Whanganui": ["08"],
    "Wellington": ["09"], "Nelson/Tasman/Marlborough/West Coast": ["16", "17", "18", "12"],
    "Canterbury": ["13"], "Otago": ["14"], "Southland": ["15"],
}
POP_TOTAL_CODE = "NZRC"   # "Total, New Zealand by region"


def fetch_population():
    reader = csv.DictReader(io.StringIO(ade_text(POP_URL, POP_FALLBACK, "NZV_POP_FILE")))
    cols = reader.fieldnames or []
    c_area = _find(cols, "AREA_POPPR_SUB_014")
    c_year = _find(cols, "YEAR_POPPR_SUB_014")
    c_val = _find(cols, "OBS_VALUE")
    c_proj = next((c for c in cols if c.strip().startswith("PROJECTION_POPPR_SUB_014")), None)
    c_sex = next((c for c in cols if c.strip().startswith("SEX_POPPR_SUB_014")), None)
    c_age = next((c for c in cols if c.strip().startswith("AGE_POPPR_SUB_014")), None)

    cells = {}  # (area code, year) -> people
    for row in reader:
        # The query already narrows these, but check, so a changed query can't mix scenarios.
        if c_proj and _code(row[c_proj]) != "MEDIUM": continue
        if c_sex and _code(row[c_sex]) != "SEX3": continue
        if c_age and _code(row[c_age]) != "TOTALALLAGES": continue
        if not (row[c_val] or "").strip(): continue
        cells[(_code(row[c_area]), int(_code(row[c_year])))] = float(row[c_val])

    years = sorted({y for (_, y) in cells})
    if len(years) < 2:
        raise ValueError("fewer than two years of data")
    items, totals = [], {}
    for y in years:
        total = cells.get((POP_TOTAL_CODE, y))
        if total is None:
            raise ValueError(f"missing national total for {y}")
        if not 3_000_000 <= total <= 12_000_000:
            raise ValueError(f"national total out of range for {y}: {total}")
        totals[str(y)] = int(total)
        # The 16 regions must add up to the national total (a few hundred people live "outside region").
        added = sum(cells[(c, y)] for cs in POP_GROUPS.values() for c in cs if (c, y) in cells)
        if abs(added - total) / total > 0.01:
            raise ValueError(f"regions add up to {added:.0f} but the total is {total:.0f} in {y}")
    for name, codes in POP_GROUPS.items():
        values = {}
        for y in years:
            missing = [c for c in codes if (c, y) not in cells]
            if missing:
                raise ValueError(f"{name}: missing area {missing} in {y}")
            v = sum(cells[(c, y)] for c in codes)
            if v < 20_000:
                raise ValueError(f"{name} population out of range in {y}: {v}")
            values[str(y)] = int(v)
        items.append({"name": name, "values": values})
    return {"title": "Population by region", "source": "Stats NZ",
            "url": "https://explore.data.stats.govt.nz/", "projection": "Medium",
            "baseYear": years[0], "years": years, "national": totals, "items": items}


def validate(meta, series):
    if not series or len(series) < 2:
        raise ValueError("series too short")
    last = ""
    for point in series:
        v = point["value"]
        if not isinstance(v, (int, float)) or not (meta["min"] <= v <= meta["max"]):
            raise ValueError(f"value out of range: {point}")
        if point["date"] <= last:
            raise ValueError(f"dates out of order at {point['date']}")
        last = point["date"]


REVISIONS_FILE = ROOT / "data" / "revisions.json"
REVISIONS_KEEP = 400          # enough for a couple of years of quarterly revisions
REVISIONS_PER_RUN = 12        # one release never revises more than a handful of quarters
REVISIONS_RESHAPE = 0.4       # above this share of the series moving, it is a rebasing, not a revision


# An annual rate answers "what has happened over the past year". It cannot answer "what is happening now", and in
# a turning point those are different questions: the annual figure keeps carrying quarters that are already stale.
# Where the site downloads the underlying index rather than a ready-made growth rate, it can show both. Quarterly
# data makes this a three-column read - the latest quarter at an annual rate, the last two quarters at an annual
# rate, and the year - which is the New Zealand analogue of the 1-, 3- and 6-month annualised columns an American
# dashboard would print.
# Only where the site downloads the index itself.
AT_RISK_FILE = ROOT / "data" / "at_risk.json"
AT_RISK_BASE = ("https://raw.githubusercontent.com/mjryan242/NZvitals/main/"
                "at_risk_modelling/outputs/tables/")


# The columns refresh_at_risk() reads. The source is a personal repository, so a renamed column or a moved file
# must fail here, by name, rather than leave the site on figures that quietly stopped updating.
AT_RISK_COLUMNS = {
    "nz_inflation_at_risk_web.csv": ("origin", "horizon_q", "target_quarter", "p_below_1pct", "p_above_3pct"),
    "nz_fiscal_deficit_debt_risk.csv": ("model", "forecast_year", "threshold_prob"),
}


def _at_risk_rows(name):
    url = AT_RISK_BASE + name
    env = os.environ.get("NZV_AT_RISK_DIR")
    try:
        if env:                      # for testing without the network
            text = (Path(env) / name).read_text(encoding="utf-8-sig")
        else:
            text = http_get(url).decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:   # urllib's HTTPError and URLError are OSError subclasses
        raise RuntimeError(
            f"at-risk source unreachable: {url} ({exc.__class__.__name__}: {exc}). Check that the repository "
            "mjryan242/NZvitals is still public and has not been renamed or moved.") from exc
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    rows = list(reader)
    missing = [c for c in AT_RISK_COLUMNS[name] if c not in header]
    if missing or not rows:
        raise RuntimeError(
            f"at-risk table {name} from {url} does not have the expected shape "
            f"(missing columns: {missing or 'none'}; data rows: {len(rows)}). The table has changed in the source repository.")
    return rows


def _vintage_date(origin):
    """The last day of the quarter the model was run on: "2026Q3" -> "2026-09-30"."""
    m = re.fullmatch(r"(\d{4})Q([1-4])", origin or "")
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2)) * 3
    return date(year, month, calendar.monthrange(year, month)[1]).isoformat()


def refresh_at_risk():
    """Pull the authors' at-risk probabilities from Michael Ryan's repository.

    The models take hours to run and are re-estimated a few times a year, so they are not computed here: the R
    pipeline writes these tables, and this reads whatever is current. GitHub is one of the few hosts a GitHub
    Actions runner can always reach, which is why this works where the Reserve Bank does not. On any failure the
    existing data/at_risk.json stands, so the site keeps the last published figures rather than emptying the
    section.
    """
    infl_rows = _at_risk_rows("nz_inflation_at_risk_web.csv")
    fiscal_rows = _at_risk_rows("nz_fiscal_deficit_debt_risk.csv")
    try:
        inflation = []
        for r in infl_rows:
            inflation.append({
                "horizon": int(r["horizon_q"]),
                "quarter": r["target_quarter"],
                "below": round(float(r["p_below_1pct"]) * 100, 1),
                "above": round(float(r["p_above_3pct"]) * 100, 1),
            })
        inflation.sort(key=lambda x: x["horizon"])
        origin_q = next((r["origin"] for r in infl_rows), "")

        groups, origin_y = {}, ""
        for r in fiscal_rows:
            key = r["model"]
            origin_y = r.get("origin_year") or origin_y
            g = groups.setdefault(key, {"model": key, "label": r.get("threshold_label") or r.get("label"),
                                        "unit": r.get("unit", ""), "items": []})
            g["items"].append({
                "year": int(r["forecast_year"]),
                "prob": round(float(r["threshold_prob"]) * 100, 1),
                "median": round(float(r["median_level"]), 1) if r.get("median_level") else None,
            })
        for g in groups.values():
            g["items"].sort(key=lambda x: x["year"])
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(
            f"at-risk table values do not parse ({exc.__class__.__name__}: {exc}); "
            "the table in mjryan242/NZvitals has changed shape.") from exc

    if not inflation or not groups:
        raise RuntimeError("at-risk tables were empty")

    # "updated" is the model vintage, not the day this ran. The authors re-estimate a few times a year, so the
    # date moves only when the model's data does. Stamping the run date made the file change every night, and a
    # reader was told the model had been updated when only the stamp had. Without a vintage the run is refused,
    # and the published file stands.
    vintage = _vintage_date(origin_q)
    if vintage is None:
        raise RuntimeError(f"no model vintage in the at-risk inflation table (origin {origin_q!r})")
    probabilities = [i[k] for i in inflation for k in ("below", "above")]
    probabilities += [i["prob"] for g in groups.values() for i in g["items"]]
    if not accepted("at_risk"):
        bad = [p for p in probabilities if not 0 <= p <= 100]   # also catches NaN
        if bad:
            raise RuntimeError(f"at-risk probability outside 0-100: {bad[0]} (wrong units?)")
        published = json.loads(AT_RISK_FILE.read_text()) if AT_RISK_FILE.exists() else {}
        for part, origin in (("inflation", origin_q), ("fiscal", origin_y)):
            was = (published.get(part) or {}).get("origin") or ""
            if str(origin) < str(was):
                raise RuntimeError(f"at-risk {part} origin {origin!r} is older than the published {was!r}")

    out = {
        "updated": vintage,
        "inflation": {"origin": origin_q, "items": inflation},
        # Michael Ryan's call, 19 December 2026: publish the deficit model only. The debt model is still
        # estimated and still in the CSV this reads, so restoring it is a matter of adding "debt" back here.
        "fiscal": {"origin": origin_y, "groups": [groups[k] for k in ("deficit",) if k in groups]},
    }
    AT_RISK_FILE.write_text(json.dumps(out, indent=2) + "\n")
    print(f"NOTE: at-risk figures refreshed (inflation origin {origin_q}, fiscal origin {origin_y}).", file=sys.stderr)
    return out


PACE_FROM = {
    "gdp": "gdp", "nontradables": "nontradables", "tradables": "tradables", "wages": "lci",
    "retail_sales": "retail_value", "retail_volume": "retail_volume", "terms_of_trade": "terms_of_trade",
}


def pace(series_name, nd=1):
    """Latest quarter annualised, last two quarters annualised, and the year, from an index series."""
    try:
        pts = statsnz.points(series_name)
    except Exception:
        return None
    if len(pts) < 5:
        return None
    v = [x[1] for x in pts]
    if any(not x for x in v[-5:]):
        return None

    def ann(lag):
        return (pow(v[-1] / v[-1 - lag], 4.0 / lag) - 1) * 100

    out = {"quarter": round(ann(1), nd), "two": round(ann(2), nd), "year": round((v[-1] / v[-5] - 1) * 100, nd)}
    d = pts[-1][0]
    out["label"] = f"{d.year} Q{(d.month - 1) // 3 + 1}"
    return out


FEED_FILE = ROOT / "feed.xml"
FEED_LOG = ROOT / "data" / "feed_items.json"
FEED_KEEP = 60


def _xml(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _rate_moved(series, p):
    """True if point p differs from the point before it in the same series (or is the first point)."""
    i = next(k for k, q in enumerate(series) if q["date"] == p["date"])
    return i == 0 or series[i - 1].get("value") != p.get("value")


def record_feed(old_by_id, out, today):
    """Append an entry for every indicator that gained a new reading, and rewrite feed.xml.

    The site has no way for a reader to hear from it again. A feed is the one subscription that costs nothing to
    run: no mailing list, no third-party script, nothing for the content security policy to object to, and it is
    what newsroom tooling still reads. Only genuinely new observations go in; a revision to an old figure is
    recorded elsewhere, and a run that finds nothing new adds nothing.
    """
    # A log that fails to parse is not treated as empty. Starting again from nothing would rewrite feed.xml without
    # its history, and every subscriber would see the older items vanish. Raising leaves the last good feed in place.
    log = json.loads(FEED_LOG.read_text()).get("items", []) if FEED_LOG.exists() else []
    known = {(i.get("id"), i.get("date")) for i in log}

    for entry in out:
        series = entry.get("series") or []
        if not series:
            continue
        prev = old_by_id.get(entry["id"]) or {}
        had = [p["date"] for p in (prev.get("series") or [])]
        # Only something later than anything already published or announced. A date that is merely absent from
        # yesterday's file can be years old: a longer history, or yesterday's file having been cut short.
        # This is also what lets a newer hand upload make news while an old repo copy cannot.
        newest = max(had + [d for i, d in known if i == entry["id"]], default="")
        fresh = [p for p in series if p["date"] > newest]
        if entry["id"] == "ocr":
            # fetch_ocr() ends the series with the latest day as well as the change points, so a day on which the rate
            # simply held is a new point but not a new reading. Only a move in the rate is news for the feed.
            fresh = [p for p in fresh if _rate_moved(series, p)]
            # Sources date the same decision a day or so apart, so after a hand upload the backup can show it again
            # under a later date. A rate that is already published or already announced is not a new decision.
            told = [i for i in log if i.get("id") == "ocr"]
            seen_rates = [p.get("value") for p in (prev.get("series") or [])[-1:]]
            seen_rates += [max(told, key=lambda i: i["date"]).get("value")] if told else []
            fresh = [p for p in fresh if p.get("value") not in seen_rates]
        if not fresh or not had:        # nothing new, or this is the first run for the indicator
            continue
        p = fresh[-1]                   # one entry per indicator per run: the newest reading
        log.append({"id": entry["id"], "name": entry["name"], "unit": entry.get("unit"),
                    "date": p["date"], "label": p.get("label") or p["date"], "value": p.get("value"),
                    "slug": entry.get("slug") or prerender.slug_for(entry["id"]),
                    "source": entry.get("source", ""), "published": today})

    log.sort(key=lambda i: (i.get("published", ""), i.get("date", "")), reverse=True)
    log = log[:FEED_KEEP]
    FEED_LOG.write_text(json.dumps({"items": log}, indent=2) + "\n")

    def value_text(i):
        v = i.get("value")
        if not isinstance(v, (int, float)):
            return "a new reading"
        shown = ("%.2f" % v).rstrip("0").rstrip(".")
        return shown + ("%" if i.get("unit") == "%" else "")

    items = []
    for i in log:
        link = SITE + (i.get("slug") or "")
        title = "%s: %s (%s)" % (i["name"], value_text(i), i["label"])
        desc = "%s was %s in %s. Source: %s." % (i["name"], value_text(i), i["label"], i.get("source") or "official statistics")
        items.append(
            "    <item>\n      <title>%s</title>\n      <link>%s</link>\n      <guid isPermaLink=\"false\">%s</guid>\n"
            "      <description>%s</description>\n      <pubDate>%s</pubDate>\n    </item>\n"
            % (_xml(title), _xml(link), _xml("%s-%s" % (i["id"], i["date"])), _xml(desc),
               _xml(_rfc822(i.get("published") or today))))

    FEED_FILE.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n    <title>NZ Vitals</title>\n    <link>%s</link>\n"
        '    <atom:link href="%sfeed.xml" rel="self" type="application/rss+xml"/>\n'
        "    <description>New Zealand economic indicators, updated as each official release is published.</description>\n"
        "    <language>en-nz</language>\n    <lastBuildDate>%s</lastBuildDate>\n%s  </channel>\n</rss>\n"
        % (_xml(SITE), _xml(SITE), _xml(_rfc822(today)), "".join(items)))
    return len(items)


def _rfc822(iso):
    d = datetime.strptime(iso[:10], "%Y-%m-%d")
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    mons = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return "%s, %02d %s %d 00:00:00 +0000" % (days[d.weekday()], d.day, mons[d.month - 1], d.year)


def record_revisions(old_by_id, out, today):
    """Note every published figure that changed value since the last run.

    Statistical agencies revise. GDP for a quarter is published three times and the first print is often wrong by
    more than the number everyone argued about. Nobody in New Zealand publishes those changes, and this site is in
    a position to: it already holds yesterday's figures, so the comparison is free. A value that moves for a date
    that was already published is a revision; a new date appearing is just the next release and is not recorded.
    """
    try:
        book = json.loads(REVISIONS_FILE.read_text()) if REVISIONS_FILE.exists() else {}
    except Exception:
        book = {}
    items = [i for i in book.get("items", []) if isinstance(i, dict)]
    seen = {(i.get("id"), i.get("date")) for i in items}
    added = 0

    for entry in out:
        prev = old_by_id.get(entry["id"])
        if not prev or not prev.get("series") or not entry.get("series"):
            continue
        # A repo copy no newer than the published series may be an old vintage, whose differences are not revisions.
        if entry.get("fetched_from") == "repo_copy" and entry["series"][-1]["date"] <= prev["series"][-1]["date"]:
            continue
        before = {p["date"]: p for p in prev["series"] if isinstance(p.get("value"), (int, float))}
        after = [p for p in entry["series"] if isinstance(p.get("value"), (int, float))]
        shared = [p for p in after if p["date"] in before]
        if not shared:
            continue
        # A rate is shown to one decimal, so a change of a hundredth of a point is rounding, not news.
        tiny = 0.015 if entry.get("unit") == "%" else 0.00005
        moved = [p for p in shared if abs(p["value"] - before[p["date"]]["value"]) > tiny]
        if not moved:
            continue
        if len(moved) / len(shared) > REVISIONS_RESHAPE:
            # The whole series shifted: a new base year, a different source, a redefinition. Calling that a
            # revision would bury the real ones, so say it happened and record nothing.
            print(f"NOTE: {entry['id']}: {len(moved)} of {len(shared)} values changed - treated as a rebasing, not revisions.",
                  file=sys.stderr)
            continue
        for p in sorted(moved, key=lambda q: q["date"], reverse=True)[:REVISIONS_PER_RUN]:
            was = before[p["date"]]["value"]
            items.append({
                "id": entry["id"], "name": entry["name"], "unit": entry.get("unit"),
                "date": p["date"], "label": p.get("label") or p["date"],
                "was": was, "now": p["value"], "change": round(p["value"] - was, 6),
                "noticed": today,
            })
            added += 1

    items.sort(key=lambda i: (i.get("noticed", ""), i.get("date", "")), reverse=True)
    # One date can be revised more than once; keep each revision, but never two identical rows from one run.
    unique, stamp = [], set()
    for i in items:
        key = (i.get("id"), i.get("date"), i.get("noticed"), i.get("now"))
        if key in stamp:
            continue
        stamp.add(key)
        unique.append(i)
    REVISIONS_FILE.write_text(json.dumps({"updated": today, "items": unique[:REVISIONS_KEEP]}, indent=2) + "\n")
    if added:
        print(f"NOTE: recorded {added} revision(s) to figures already published.", file=sys.stderr)
    return added


# ---- release-day alarm -------------------------------------------------------------------------
# A nightly job that fails is obvious. A nightly job that succeeds while quietly publishing last
# quarter's figure is not, and that is the failure that matters on a site whose whole claim is that
# the numbers are current. data/releases.json already says what is due and when, so after each run
# this asks the only question worth asking: the release date has passed - did the figure arrive?
#
# A miss fails the run, which is what sends the email. The data still commits: the commit step runs
# with if: always(), so a red run is a warning rather than a lost update.
RELEASES_FILE = ROOT / "data" / "releases.json"
STALE_LOOKBACK_DAYS = 60   # only recent releases are checked, so one dead series cannot nag forever
STALE_GRACE_DAYS = 3       # agencies publish mid-morning NZ time; give the job a few nights to catch up
# How old the newest reading may be, counted back from the release date. The figure in a release is
# always for a period that has already closed: GDP published in mid-December is for the quarter that
# ended 30 September, so an 80-day gap is normal and healthy. Miss that release, though, and the gap
# jumps by another quarter. These sit between the two, close enough to catch one skipped release and
# loose enough that a slow-publishing series never cries wolf.
STALE_MAX_AGE = {"Quarterly": 120, "Monthly": 60, "Weekly": 30, "Daily": 20, "Annual": 450}


def check_releases_landed(out, today):
    """Return a line per indicator that a past release should have refreshed and did not."""
    try:
        cal = json.loads(RELEASES_FILE.read_text()).get("items", [])
    except Exception:
        return []
    now = date.fromisoformat(today[:10])
    by_id = {e["id"]: e for e in out if e.get("series")}
    misses = []
    for item in cal:
        try:
            when = date.fromisoformat(item["date"])
        except Exception:
            continue
        age = (now - when).days
        if age < STALE_GRACE_DAYS or age > STALE_LOOKBACK_DAYS:
            continue
        behind, stuck_at = [], ""
        for ind_id in item.get("ids", []):
            entry = by_id.get(ind_id)
            if not entry:
                continue          # not connected yet: that is a different problem, reported elsewhere
            try:
                newest = date.fromisoformat(entry["series"][-1]["date"])
            except Exception:
                continue
            limit = STALE_MAX_AGE.get(entry.get("frequency"), 120)
            if (when - newest).days > limit:
                behind.append(entry["name"])
                stuck_at = stuck_at or entry["series"][-1].get("label") or newest.isoformat()
        # One release, one line. A GDP release moves eleven series at once, and eleven near-identical
        # complaints about the same missed morning is how a useful warning becomes noise.
        if behind:
            shown = ", ".join(behind[:3])
            if len(behind) > 3:
                shown += f" and {len(behind) - 3} others"
            misses.append(f"{item['name']} ({item['date']}): {len(behind)} indicator"
                          f"{'s' if len(behind) > 1 else ''} still showing {stuck_at} \u2014 {shown}.")
    return misses



def _without_stamp(indicators):
    """The indicator list minus last_fetch_ok and fetched_from, for the "did anything change" test.

    The stamp changes on every successful run. Counting it as a change would move "updated" and the sitemap every
    night, which is the churn the comparison below exists to prevent.
    """
    return [_unstamped(i) for i in indicators]


def _unstamped(block):
    """A block without the notes about this run's fetch, which are not changes to the figures."""
    return {k: v for k, v in block.items() if k not in ("last_fetch_ok", "fetched_from")} if block else block


def label_terms(entry):
    """Say under whose terms the published figures come, following the source line actually in use."""
    terms = prerender.terms_for(entry)
    for key, value in zip(("licence", "licence_url"), terms or (None, None)):
        if value:
            entry[key] = value
        else:
            entry.pop(key, None)


def write_series(indicators):
    """Write data/series/<id>.json and <id>.csv for every indicator, at paths that do not change.

    The workflow commits an explicit list of paths and does not yet include data/series, so these files reach the
    repository only once that list is extended.
    """
    SERIES_DIR.mkdir(parents=True, exist_ok=True)
    fields = ("id", "name", "unit", "frequency", "source", "url", "licence", "licence_url")
    for ind in indicators:
        ind_id = ind["id"]
        if not re.fullmatch(r"[a-z0-9_]+", ind_id):   # ids become filenames; refuse anything that is not a plain name
            raise ValueError(f"indicator id {ind_id!r} is not usable as a filename")
        body = {k: ind.get(k) for k in fields}
        body["series"] = ind.get("series") or []
        (SERIES_DIR / f"{ind_id}.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")   # LF endings, to match the rest of the repository
        w.writerow(["date", "label", "value"])
        for p in body["series"]:
            w.writerow([p["date"], p.get("label", ""), "" if p.get("value") is None else p["value"]])
        (SERIES_DIR / f"{ind_id}.csv").write_text(buf.getvalue(), encoding="utf-8")


def _carry(entry, prev):
    """Keep what is published, with everything that describes it: its source line, extra chart lines and stamps."""
    entry["series"] = prev["series"]
    for key in ("source", "url", "compare", "vline", "slug", "placeholder", "pace", "fetched_from", "last_fetch_ok"):
        if key in prev:
            entry[key] = prev[key]


def _keep_extras(entry, prev, run):
    """The second chart line and marker have their own sources, so they are guarded on their own."""
    old, new = prev.get("compare"), entry.get("compare")
    if old and not accepted(entry["id"]):
        why = regression(old["series"], new["series"], entry["id"] in REESTIMATED) if new else "its source could not be read"
        if why:
            entry["compare"] = old
            (run.errors if new else run.notes).append(f"{entry['id']}: kept the published second line ({why}).")
    if "vline" in prev and "vline" not in entry:
        entry["vline"] = prev["vline"]


# Days since the last reading after which a repo copy is called behind: the normal publication lag plus some slack.
FILE_MAX_AGE = {"Quarterly": 200, "Monthly": 75, "Annual": 800, "Per RBNZ review": 90}


def _note_files(run, meta, prev, box, series):
    """Record which repo files supplied, or would have supplied, a figure that is behind."""
    if _worst(box) != "repo_copy" or not series:
        return
    last = series[-1]["date"]
    published = ((prev or {}).get("series") or [])[-1:]
    age = (release_calendar.nz_today() - date.fromisoformat(last)).days
    if any(p["date"] > last for p in published) or age > FILE_MAX_AGE.get(meta["frequency"], 200):
        for kind, name in box:
            if kind == "repo_copy" and name:
                run.behind.setdefault(name, {})[meta["id"]] = last


def fetch_indicator(meta, prev, run_day, run):
    """The entry to publish for one indicator: the fresh figures if they are sound, else the published ones."""
    global _CURRENT
    ind_id = meta["id"]
    entry = {k: meta[k] for k in ("id", "name", "unit", "frequency", "source", "url")}
    _CURRENT = (ind_id, prev, run)
    with tracking() as box:
        try:
            fetcher = FETCHERS.get(ind_id)
            if fetcher is None:  # no fetcher written yet: keep the placeholder
                raise NotImplementedError(ind_id)
            series = trimmed(ind_id, fetcher())
            validate(meta, series)
            if (ind_id == "ocr" and prev and series[-1]["date"] < prev["series"][-1]["date"]
                    and _same_decisions(series, trimmed(ind_id, prev["series"]))):
                # Nothing is wrong and nothing is lost: the source that ran a day or two further was down tonight.
                run.notes.append("ocr: no newer figures tonight, so the published rate stands.")
                _carry(entry, prev)
                return entry
            _note_files(run, meta, prev, box, series)
            kind = _worst(box)
            why = refusal(ind_id, prev, series, kind, mixed=any(k != "repo_copy" for k, _ in box))
            if why:
                if any(n == _STATSNZ_LIVE for _, n in box):
                    _SUSPECT_STATSNZ.append(ind_id)
                raise ValueError(f"new figures refused: {why}. If they are right, run once with NZV_ACCEPT={ind_id}")
            entry["series"] = series
            if ind_id in SOURCE_NOTES:   # a backup source supplied this series: say so on the page
                entry["source"], entry["url"] = SOURCE_NOTES[ind_id]
            entry.update(EXTRAS.get(ind_id, {}))   # a comparison line, a marked quarter
            entry["slug"] = prerender.slug_for(ind_id)   # the pre-rendered page this indicator lives on
            if prev:
                _keep_extras(entry, prev, run)
            entry["fetched_from"] = kind
            if kind != "repo_copy":
                entry["last_fetch_ok"] = run_day
            elif prev and "last_fetch_ok" in prev:
                # The stamp stays at the last download, so the page can say how old the figures are.
                entry["last_fetch_ok"] = prev["last_fetch_ok"]
        except Exception as exc:  # keep last good data for this indicator
            if not isinstance(exc, NotImplementedError):
                run.errors.append(f"{ind_id}: {exc}")
            if prev is None:
                return None
            _carry(entry, prev)
            run.kept.append(ind_id)
    return entry


def _block_refusal(name, old, new, kind):
    """The same test for the regional earnings and population blocks."""
    if not old or accepted(name):
        return None
    year, span = (("latest", lambda b: len(b["history"]["years"])) if name == "regions"
                  else ("baseYear", lambda b: len(b["years"])))
    if str(new[year]) < str(old[year]) or span(new) < span(old):
        return "it is older or shorter than what is published"
    if (kind == "repo_copy" and old.get("fetched_from") != "repo_copy" and str(new[year]) == str(old[year])
            and _unstamped(new) != _unstamped(old)):
        return "the download failed and the repo copy differs from what is published"
    return None


def fetch_block(name, fetcher, old, run_day, run):
    with tracking() as box:
        try:
            new = fetcher()
            kind = _worst(box)
            why = _block_refusal(name, old, new, kind)
            if why:
                raise ValueError(f"new figures refused: {why}. If they are right, run once with NZV_ACCEPT={name}")
            new["fetched_from"] = kind
            if kind != "repo_copy":
                new["last_fetch_ok"] = run_day
            elif old and "last_fetch_ok" in old:
                new["last_fetch_ok"] = old["last_fetch_ok"]
            return new
        except Exception as exc:  # keep the previous block
            run.errors.append(f"{name}: {exc}")
            run.kept.append(name)
            return old


def summarise(run):
    """A short plain-English account of the run, for the log and the GitHub Actions run page."""
    lines = ["## NZ Vitals data run", "", "### What failed" if run.errors else "Nothing failed."]
    lines += ["- " + e.replace("\n", "\n  ") for e in run.errors]
    if run.kept:
        lines += ["", "### Published figures kept unchanged", ", ".join(run.kept)]
    if run.behind:
        lines += ["", "### Hand-uploaded files that are behind"]
        for name, ids in sorted(run.behind.items()):
            lines.append(f"- {name}: " + ", ".join(f"{i} (to {d})" for i, d in ids.items()))
    if run.notes:
        lines += ["", "### Also worth knowing"] + [f"- {n}" for n in run.notes]
    text = "\n".join(lines) + "\n"
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        except OSError as exc:
            print(f"WARNING: could not write the run summary ({exc}).", file=sys.stderr)


def main():
    old = json.loads(DATA_FILE.read_text()) if DATA_FILE.exists() else {"indicators": []}
    old_by_id = {i["id"]: i for i in old["indicators"]}
    out = []
    run = Run([], [], [], {})
    errors = run.errors
    run_day = release_calendar.nz_today().isoformat()
    # statsnz.py writes its repo copy as soon as a download parses, before anything here has judged it.
    statsnz_copy = statsnz.RAW_COPY.read_bytes() if statsnz.RAW_COPY.exists() else None

    # Real wages go last, because they are worked out from the wage and CPI figures settled before them.
    _PUBLISHED.clear()
    entries = {}
    for meta in sorted(INDICATORS, key=lambda m: m["id"] == "real_wages"):
        entries[meta["id"]] = fetch_indicator(meta, old_by_id.get(meta["id"]), run_day, run)
        if entries[meta["id"]]:
            _PUBLISHED[meta["id"]] = entries[meta["id"]]
    for meta in INDICATORS:
        entry = entries[meta["id"]]
        if entry is None:
            continue
        # Where the underlying index was downloaded, say how fast it is moving now as well as over the year.
        if meta["id"] in PACE_FROM and entry.get("series") and meta["id"] not in run.kept:
            got = pace(PACE_FROM[meta["id"]])
            if got and got["label"] == entry["series"][-1].get("label"):
                entry["pace"] = got
            elif got:
                # The pace is computed from the Stats NZ index; if the published series came from a fallback and
                # has run on to a later quarter, the two would disagree, so say nothing rather than something wrong.
                print(f"NOTE: {meta['id']}: pace not shown ({got['label']} vs {entry['series'][-1].get('label')}).",
                      file=sys.stderr)
        label_terms(entry)
        out.append(entry)

    # The OCR is cut at OCR_START (and the Gini at GINI_START) where it is written, not only where it is fetched.
    # Without this, the fallback above (last good data for a failed or refused fetch) would reuse the published series
    # and put the earlier readings back.
    for entry in out:
        if entry.get("series"):
            entry["series"] = trimmed(entry["id"], entry["series"])

    if _SUSPECT_STATSNZ and statsnz_copy is not None:
        # A refused download must not become tomorrow's fallback. The next good run rewrites the copy.
        statsnz.RAW_COPY.write_bytes(statsnz_copy)

    regions = fetch_block("regions", fetch_regions, old.get("regions"), run_day, run)
    population = fetch_block("population", fetch_population, old.get("population"), run_day, run)

    # Only treat it as an update if the numbers actually changed. This stops
    # a pointless commit and redeploy every day when nothing new was published.
    today = release_calendar.nz_today().isoformat()
    changed = (_without_stamp(out) != _without_stamp(old.get("indicators") or [])
               or _unstamped(regions) != _unstamped(old.get("regions"))
               or _unstamped(population) != _unstamped(old.get("population")))
    result = {"updated": today if changed else old.get("updated", today),
              "placeholder": any(e.get("placeholder") for e in out),
              "indicators": out}
    if regions:
        result["regions"] = regions
    if population:
        result["population"] = population
    # Before the new figures replace the old ones on disk, note what changed.
    try:
        refresh_at_risk()
    except Exception as exc:
        # Recorded as an error, not only printed: the published figures stand, but the run must end red so a
        # frozen at-risk section is seen in GitHub Actions. Nothing else is skipped on account of it.
        errors.append(f"at-risk figures not refreshed, published figures kept: {exc}")

    try:
        record_feed(old_by_id, out, result["updated"][:10])
    except Exception as exc:
        errors.append(f"feed not written: {exc.__class__.__name__}: {exc}")

    try:
        record_revisions(old_by_id, out, result["updated"][:10])
    except Exception as exc:
        errors.append(f"revisions not recorded: {exc.__class__.__name__}: {exc}")

    DATA_FILE.write_text(json.dumps(result, indent=2) + "\n")

    try:
        write_series(result["indicators"])
    except Exception as exc:
        errors.append(f"series files not written: {exc}")

    # The yearly child poverty release. Checked every run because it costs one small download, and missing it
    # would leave the figures a year out of date.
    try:
        refresh_child_poverty()
    except Exception as exc:
        run.notes.append(f"Child poverty refresh skipped ({exc}).")

    # Before the pages are built, because they print the next release date. A calendar problem is only reported: the
    # dates already in data/releases.json stand, and the figures are not at fault.
    try:
        run.notes.append(release_calendar.update_releases(path=RELEASES_FILE))
    except Exception as exc:
        run.notes.append(f"Release dates not refreshed, the existing ones stand ({exc.__class__.__name__}: {exc}).")

    # Real HTML for each indicator, so the figures and explanations are in the source for crawlers and for
    # anyone without JavaScript. Never fatal: a failure here must not cost us the data update.
    try:
        prerender.build()
    except Exception as exc:
        errors.append(f"prerender: {exc}")

    # Rebuilt when a figure moved, and also when the set of pages itself has changed - adding a page without
    # new data (a topic page, the updates page) used to leave it out of the sitemap until the next release.
    region_names = [i["name"] for i in (regions or {}).get("items", [])]
    if not changed:
        try:
            listed = set(re.findall(r"<loc>([^<]+)</loc>", SITEMAP_FILE.read_text()))
            expected = {SITE, SITE + "about", SITE + "briefing", SITE + "updates"}
            expected |= {SITE + slug for slug in getattr(prerender, "SEC_TITLE", {})}
            expected |= {SITE + prerender.slug_for(i["id"]) for i in out
                         if i.get("series") and not i.get("placeholder")}
            expected |= {SITE + prerender.region_slug(n) for n in region_names}
            changed = listed != expected
        except Exception:
            changed = True          # unreadable or missing: rewriting it is the safe move
    if changed:
        bump_sitemap(today, out, region_names)

    # Checked last, against the figures actually written, and after prerender so the pages are built either way.
    try:
        missed = check_releases_landed(out, today)   # today, not the day the figures last changed
    except Exception as exc:
        print(f"WARNING: release check skipped ({exc.__class__.__name__}: {exc}).", file=sys.stderr)
        missed = []
    if missed:
        errors.append("Releases that should have landed and did not:\n  " + "\n  ".join(missed))

    if statsnz._FAILED:
        run.notes.append("Stats NZ downloads that failed, so the saved copy was used: " + ", ".join(sorted(statsnz._FAILED)) + ".")
    summarise(run)
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
