"""Stats NZ series from the public release files (no API key).

Stats NZ's keyed Aotearoa Data Explorer API does not carry GDP, labour market, CPI or retail yet, but each release is
published as a CSV (or a zip holding CSVs) listed on one durable page:
    https://www.stats.govt.nz/large-datasets/csv-files-for-download/
This module finds the current file for a release, streams it, keeps only the rows for the series ids we need
(Series_reference), and returns them as (quarter-end date, value) points.

It is the Python version of the authors' statsnz_download.R (see scripts/r/README_statsnz.txt).

Fallbacks, in order:
  1. live download from stats.govt.nz
  2. data/raw/statsnz_series.csv   (a small copy of the needed rows, written after every successful live download,
                                    or built by hand with: python scripts/statsnz.py --extract <downloaded files>)
Test or work offline by pointing an environment variable at a downloaded file:
  NZV_STATSNZ_GDP_FILE, NZV_STATSNZ_LABOUR_FILE, NZV_STATSNZ_RETAIL_FILE, NZV_STATSNZ_CPI_FILE
"""
import csv
import html
import io
import os
import re
import sys
import tempfile
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_COPY = ROOT / "data" / "raw" / "statsnz_series.csv"
HOST = "https://www.stats.govt.nz"
INDEX = HOST + "/large-datasets/csv-files-for-download/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; nz-vitals data job; +https://nz-vitals.pages.dev/)"}

# dataset -> how to find it on the index page, which member to read inside a zip, and the env var for a local file.
DATASETS = {
    "gdp": dict(
        pattern=r"/assets/[^\"']*Gross-domestic-product[^\"']*/Download-data/[^\"']*gross-domestic-product[^\"']*\.csv",
        exclude=("visualisation", "regional", "current-price", "supplementary"), members=None, env="NZV_STATSNZ_GDP_FILE"),
    "labour": dict(
        pattern=r"/assets/[^\"']*Labour-market-statistics[^\"']*/Download-data/[^\"']*\.zip",
        exclude=(), members=(r"lms-.*tables\.csv$", r"hlfs-.*\.csv$", r"lci-.*\.csv$"), env="NZV_STATSNZ_LABOUR_FILE"),
    "retail": dict(
        pattern=r"/assets/[^\"']*Retail-trade-survey[^\"']*/Download-data/[^\"']*\.zip",
        exclude=(), members=(r"retail-trade-survey-.*\.csv$",), env="NZV_STATSNZ_RETAIL_FILE"),
    "cpi": dict(
        pattern=r"/assets/[^\"']*Consumers-price-index[^\"']*tradeables-and-non-tradeables\.csv",
        exclude=(), members=None, env="NZV_STATSNZ_CPI_FILE"),
}

# name -> (dataset, Series_reference)
REFS = {
    "gdp": ("gdp", "SNEQ.SG01RSC00B01"),           # production GDP, chain volume, seasonally adjusted, $m
    "gdp_roll_M": ("gdp", "SNEA.SG00RAC00B01M"),   # rolling annual totals of real GDP (unadjusted), years ending Mar / Jun / Sep / Dec:
    "gdp_roll_J": ("gdp", "SNEA.SG00RAC00B01J"),   # the basis of Stats NZ's "annual average % change" in GDP
    "gdp_roll_S": ("gdp", "SNEA.SG00RAC00B01S"),
    "gdp_roll_D": ("gdp", "SNEA.SG00RAC00B01D"),
    "unemployment": ("labour", "HLFQ.S1F3S"),      # unemployment rate, SA, %
    "participation": ("labour", "HLFQ.S1E3S"),     # participation rate, SA, %
    "employed": ("labour", "HLFQ.S1A3S"),          # employed people, SA, 000s
    "underutilisation": ("labour", "HLFQ.S2I3QZ"),  # underutilisation rate, all of NZ, %
    "neet": ("labour", "HLFQ.S8CJQZ9"),            # NEET rate, ages 15-24, all of NZ, %
    "lci": ("labour", "LCIQ.SD53Z9"),              # Labour Cost Index, all sectors, salary and wage rates, index
    "retail_value": ("retail", "RTTQ.SF91CS"),     # retail sales value, SA, $m   (ids as in the authors' R script)
    "retail_volume": ("retail", "RTTQ.SF91KS"),    # retail sales volume, SA, $m
    "nontradables": ("cpi", "CPIQ.SE9NS6500"),     # CPI non-tradables, index
    "tradables": ("cpi", "CPIQ.SE9NS6000"),        # CPI tradables, index
}
WANTED = {ref: name for name, (_, ref) in REFS.items()}

_CACHE = {}   # ref -> {(year, month): value}
_LOADED = set()   # datasets already read this run
_FAILED = {}  # dataset -> why a live read failed


def _get(url, dest):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)


def resolve(dataset):
    """Absolute URL of the current release file for a dataset, from the index page."""
    cfg = DATASETS[dataset]
    req = urllib.request.Request(INDEX, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as resp:
        page = resp.read().decode("utf-8", "replace")
    page = html.unescape(page).replace("\\/", "/")
    hits = list(dict.fromkeys(re.findall(cfg["pattern"], page)))
    for ex in cfg["exclude"]:
        hits = [h for h in hits if ex not in h.lower()]
    if not hits:
        raise RuntimeError(f"no {dataset} download found on the Stats NZ index page")
    return HOST + hits[0]


def _keep_rows(fileobj, found):
    """Read a Stats NZ long CSV from a binary stream and keep rows whose Series_reference we want.
    Works for both the 'Series_title' layout and the wide HLFS layout, since only four columns are used."""
    csv.field_size_limit(1 << 30)
    reader = csv.DictReader(io.TextIOWrapper(fileobj, encoding="utf-8-sig", newline=""))
    n = 0
    for row in reader:
        ref = row.get("Series_reference")
        if ref in WANTED:
            per, val = row.get("Period", ""), row.get("Data_value", "")
            m = re.fullmatch(r"(\d{4})\.(\d{2})", per.strip())
            if not m or val.strip() in ("", "..", "*"):
                continue
            try:
                found.setdefault(ref, {})[(int(m.group(1)), int(m.group(2)))] = float(val)
                n += 1
            except ValueError:
                pass
    return n


def _read_file(path, dataset, found):
    """Read a downloaded csv or zip. For a zip, try each member pattern until one gives all the series we need."""
    want = {ref for name, (ds, ref) in REFS.items() if ds == dataset}
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            got_all = False
            for pat in DATASETS[dataset]["members"] or (r"\.csv$",):
                for n in names:
                    if re.search(pat, n.rsplit("/", 1)[-1], re.I):
                        with z.open(n) as f:
                            _keep_rows(f, found)
                        if want <= set(found):
                            got_all = True
                            break
                if got_all:
                    break
    else:
        with open(path, "rb") as f:
            _keep_rows(f, found)
    missing = sorted(want - set(found))
    if missing:
        raise RuntimeError(f"series not found in the {dataset} file: {', '.join(missing)}")


def _load_raw_copy():
    out = {}
    if RAW_COPY.exists():
        for row in csv.DictReader(RAW_COPY.open(encoding="utf-8")):
            y, m = row["period"].split(".")
            out.setdefault(row["ref"], {})[(int(y), int(m))] = float(row["value"])
    return out


def _save_raw_copy(found):
    merged = _load_raw_copy()
    for ref, d in found.items():
        merged.setdefault(ref, {}).update(d)
    RAW_COPY.parent.mkdir(parents=True, exist_ok=True)
    with RAW_COPY.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ref", "period", "value", "series"])
        for ref in sorted(merged):
            for (y, m), v in sorted(merged[ref].items()):
                w.writerow([ref, f"{y}.{m:02d}", repr(v), WANTED.get(ref, "")])


def load(dataset):
    """Fill the cache for a dataset: live download (or a local file named by its env var), else the repo copy."""
    if dataset in _LOADED:
        return
    _LOADED.add(dataset)
    found = {}
    try:
        local = os.environ.get(DATASETS[dataset]["env"])
        if local:
            _read_file(local, dataset, found)
        else:
            url = resolve(dataset)
            with tempfile.TemporaryDirectory() as tmp:
                dest = os.path.join(tmp, "download")
                _get(url, dest)
                _read_file(dest, dataset, found)
        _save_raw_copy(found)
        for ref, d in found.items():
            _CACHE[ref] = d
        return
    except Exception as exc:   # blocked site, layout change, missing series ...
        _FAILED[dataset] = str(exc)
        print(f"WARNING: Stats NZ {dataset} download failed ({exc}); using the copy in data/raw/ if there is one.", file=sys.stderr)
    for ref, d in _load_raw_copy().items():
        if ref in WANTED and REFS[WANTED[ref]][0] == dataset:
            _CACHE[ref] = d


def points(name):
    """[(date, value)] for one of the names in REFS, oldest first. Raises if neither the download nor the copy has it."""
    dataset, ref = REFS[name]
    load(dataset)
    d = _CACHE.get(ref)
    if not d:
        raise RuntimeError(f"Stats NZ {name} ({ref}) unavailable: {_FAILED.get(dataset, 'not in the copy in data/raw/')}")
    out = []
    for (y, m), v in sorted(d.items()):
        last = {3: 31, 6: 30, 9: 30, 12: 31}.get(m)
        if last is None:
            continue   # quarterly series only
        out.append((date(y, m, last), v))
    return out


# ---- derived series ----
def _pack(pts, nd=2):
    return [{"date": d.isoformat(), "label": f"{d.year} Q{(d.month - 1) // 3 + 1}", "value": round(v, nd)} for d, v in pts]


def level(name, nd=2):
    return _pack(points(name), nd)


def change(name, lag, nd=2):
    """% change over `lag` quarters (1 = quarter on quarter, 4 = on a year earlier)."""
    p = points(name)
    return _pack([(p[i][0], (p[i][1] / p[i - lag][1] - 1) * 100) for i in range(lag, len(p))], nd)


def official_annual_average_growth(nd=1):
    """Stats NZ's annual-average growth in GDP: each rolling annual total (the year to that quarter) against the year before."""
    roll = {}
    for suffix in "MJSD":
        for d, v in points("gdp_roll_" + suffix):
            roll[(d.year, d.month)] = v
    out = []
    for (y, m) in sorted(roll):
        if (y - 1, m) in roll:
            d = date(y, m, {3: 31, 6: 30, 9: 30, 12: 31}[m])
            out.append((d, (roll[(y, m)] / roll[(y - 1, m)] - 1) * 100))
    return _pack(out, nd)


def annual_average_growth(name, nd=2):
    """Growth of the average of the latest four quarters on the average of the four before (Stats NZ's 'annual average')."""
    p = points(name)
    return _pack([(p[i][0], (sum(v for _, v in p[i - 3:i + 1]) / sum(v for _, v in p[i - 7:i - 3]) - 1) * 100)
                  for i in range(7, len(p))], nd)


if __name__ == "__main__":
    # python scripts/statsnz.py --extract            (live)  or with NZV_STATSNZ_*_FILE set: build data/raw/statsnz_series.csv
    for ds in DATASETS:
        if "--extract" in sys.argv or "--list" in sys.argv:
            if "--list" in sys.argv:
                try:
                    print(ds, resolve(ds))
                except Exception as exc:
                    print(ds, "ERROR", exc)
            elif os.environ.get(DATASETS[ds]["env"]) or "--live" in sys.argv:
                load(ds)
    if "--extract" in sys.argv:
        print("wrote", RAW_COPY, "failures:", _FAILED or "none")
