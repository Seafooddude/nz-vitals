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
To look up a series code (read-only, writes nothing):  python scripts/statsnz.py --find --help
Test or work offline by pointing an environment variable at a downloaded file:
  NZV_STATSNZ_GDP_FILE, NZV_STATSNZ_LABOUR_FILE, NZV_STATSNZ_RETAIL_FILE, NZV_STATSNZ_CPI_FILE,
  NZV_STATSNZ_BOP_FILE, NZV_STATSNZ_CPI_INDEX_FILE
"""
import calendar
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
UA = {"User-Agent": "Mozilla/5.0 (compatible; nz-vitals data job; +https://nzvitals.org/)"}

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
    "consents": dict(
        pattern=r"/assets/[^\"']*Building-consents-issued[^\"']*/Download-data/[^\"']*\.zip",
        exclude=(), members=(r"by region \(Quarterly\)\.csv$",), env="NZV_STATSNZ_CONSENTS_FILE"),
    "migration": dict(
        pattern=r"/assets/[^\"']*[Ii]nternational-migration[^\"']*/Download-data/[^\"']*age-and-sex[^\"']*\.csv",
        exclude=(), members=None, env="NZV_STATSNZ_MIGRATION_FILE"),
    "childpoverty": dict(
        pattern=r"/assets/[^\"']*[Cc]hild-poverty-statistics[^\"']*/Download-data/[^\"']*\.zip",
        exclude=(), members=None, env="NZV_STATSNZ_CHILDPOVERTY_FILE"),
    "trade": dict(
        pattern=r"/assets/[^\"']*International-trade[^\"']*/Download-data/[^\"']*overseas-trade-indexes[^\"']*\.csv",
        exclude=("visualisation",), members=None, env="NZV_STATSNZ_TRADE_FILE"),
    "productivity": dict(
        pattern=r"/assets/[^\"']*Productivity-statistics[^\"']*/Download-data/[^\"']*productivity-statistics[^\"']*\.csv",
        exclude=("visualisation",), members=None, env="NZV_STATSNZ_PRODUCTIVITY_FILE"),
    # The release is one zip holding one CSV. The annual release files its own zip under the same folder name.
    "bop": dict(
        pattern=r"/assets/[^\"']*Balance-of-payments[^\"']*/Download-data/[^\"']*balance-of-payments[^\"']*\.zip",
        exclude=("year-ended",), members=None, env="NZV_STATSNZ_BOP_FILE"),
    # The headline and the food group are in a different file from the tradables split below.
    "cpi_index": dict(
        pattern=r"/assets/[^\"']*Consumers-price-index[^\"']*index-numbers\.csv",
        exclude=(), members=None, env="NZV_STATSNZ_CPI_INDEX_FILE"),
    "cpi": dict(
        pattern=r"/assets/[^\"']*Consumers-price-index[^\"']*tradeables-and-non-tradeables\.csv",
        exclude=(), members=None, env="NZV_STATSNZ_CPI_FILE"),
}

# name -> (dataset, Series_reference)
REFS = {
    "gdp": ("gdp", "SNEQ.SG01RSC00B01"),           # production GDP, chain volume, seasonally adjusted, $m
    "terms_of_trade": ("trade", "OTPQ.STTZZ5"),    # goods terms of trade, all countries, June 2002 quarter = 1000
    "productivity": ("productivity", "PRDA.S1LMSZP"),  # annual % change in labour productivity, measured sector
    "gdp_roll_M": ("gdp", "SNEA.SG00RAC00B01M"),   # rolling annual totals of real GDP (unadjusted), years ending Mar / Jun / Sep / Dec:
    "gdp_roll_J": ("gdp", "SNEA.SG00RAC00B01J"),   # the basis of Stats NZ's "annual average % change" in GDP
    "gdp_roll_S": ("gdp", "SNEA.SG00RAC00B01S"),
    "gdp_roll_D": ("gdp", "SNEA.SG00RAC00B01D"),
    # Expenditure on GDP, nominal, seasonally adjusted: the four spending shares. In the same release file as
    # production GDP, so these cost no extra download.
    "gdpe": ("gdp", "SNEQ.SG02NSC00B15"),          # GDP, expenditure measure
    "spend_c": ("gdp", "SNEQ.SG02NSC30P30G"),      # private consumption (households and non-profits)
    "spend_g": ("gdp", "SNEQ.SG02NSC30P30C"),      # general government consumption
    "spend_i": ("gdp", "SNEQ.SG02NSC00P50"),       # gross capital formation (fixed assets plus inventories)
    "exports_vol": ("gdp", "SNEQ.SG06RSC00P60"),   # exports of goods and services, chain volume, SA, $m
    "imports_vol": ("gdp", "SNEQ.SG06RSC00P70"),   # imports of goods and services, chain volume, SA, $m
    "gne": ("gdp", "SNEQ.SG02RSC00B21"),           # gross national expenditure, chain volume, SA, $m
    "gdp_per_person": ("gdp", "SNEQ.SG09RSC00B01NZ"),  # production GDP per person, chain volume, SA, $
    "unemployment": ("labour", "HLFQ.S1F3S"),      # unemployment rate, SA, %
    "participation": ("labour", "HLFQ.S1E3S"),     # participation rate, SA, %
    "employed": ("labour", "HLFQ.S1A3S"),          # employed people, SA, 000s
    "underutilisation": ("labour", "HLFQ.SXJ3UZS"),  # underutilisation rate, SA, %
    "neet": ("labour", "HLFQ.S9J93S"),             # NEET rate, ages 15-24, SA, %
    "lci": ("labour", "LCIQ.SD53Z9"),              # Labour Cost Index, all sectors, salary and wage rates, index
    "earnings_private": ("labour", "QEMQ.SASH9Z"),  # average hourly earnings, private sector, ordinary time plus overtime, $
    "earnings_public": ("labour", "QEMQ.SASG9Z"),  # the same, public sector
    "retail_value": ("retail", "RTTQ.SF91CS"),     # retail sales value, SA, $m   (ids as in the authors' R script)
    "retail_volume": ("retail", "RTTQ.SF91KS"),    # retail sales volume, SA, $m
    "consents": ("consents", "BLDQ.SFTZ1100A1S"),   # new dwellings consented, NZ, number, seasonally adjusted
    "current_account": ("bop", "BOPQ.S06SC300000000D"),  # current account balance, SA, $m
    "cpi_all": ("cpi_index", "CPIQ.SE9A"),         # CPI, all groups, index
    "cpi_food": ("cpi_index", "CPIQ.SE901"),       # CPI, food group, index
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
def _pack(pts, nd=3):
    return [{"date": d.isoformat(), "label": f"{d.year} Q{(d.month - 1) // 3 + 1}", "value": round(v, nd)} for d, v in pts]


def level(name, nd=2):
    return _pack(points(name), nd)


def annual_level(name, nd=1):
    """An annual series, labelled by its year rather than by a quarter.

    Stats NZ writes an annual period as YYYY.03 for the March year, which _pack would render as "Q1" and read
    as a quarterly series three quarters out of date."""
    return [{"date": d.isoformat(), "label": str(d.year), "value": round(v, nd)} for d, v in points(name)]


def change(name, lag, nd=3):   # three, because rounding to two and then to the one shown gives 3.35 -> 3.4
    """% change over `lag` quarters (1 = quarter on quarter, 4 = on a year earlier).

    The food index is filled with zeros for the quarters before it was compiled regularly; those are not prices."""
    p = points(name)
    return _pack([(p[i][0], (p[i][1] / p[i - lag][1] - 1) * 100) for i in range(lag, len(p))
                  if p[i][1] and p[i - lag][1]], nd)


def share_of_gdp(name, nd=2):
    """One spending aggregate as a % of expenditure GDP, quarter by quarter."""
    gdp = {d: v for d, v in points("gdpe")}
    out = [(d, v / gdp[d] * 100) for d, v in points(name) if gdp.get(d)]
    if len(out) < 20:
        raise ValueError(f"too few quarters for {name} as a share of GDP")
    return _pack(out, nd)


def net_exports_share(nd=2):
    """Net exports as a % of expenditure GDP, as the residual once consumption, government and investment are
    taken out. The release file carries exports and imports only split by type of good, not as totals, so this
    also absorbs the statistical discrepancy - under a point of GDP."""
    gdp = {d: v for d, v in points("gdpe")}
    parts = [{d: v for d, v in points(n)} for n in ("spend_c", "spend_g", "spend_i")]
    out = []
    for d, g in sorted(gdp.items()):
        if all(d in p for p in parts):
            out.append((d, (g - sum(p[d] for p in parts)) / g * 100))
    if len(out) < 20:
        raise ValueError("too few quarters for net exports")
    return _pack(out, nd)


def child_poverty_files(dest_dir):
    """Download the yearly child poverty release and write its two CSVs where build_child_poverty.py expects them.

    Returns the paths written, or raises. The release is a zip holding a national file and a regional / ethnic
    group / disability file; they are matched on their contents rather than their names, because the names carry
    the release year and change each February."""
    path = os.environ.get(DATASETS["childpoverty"]["env"])
    tmp = None
    if not path:
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "childpoverty.zip")
        _get(resolve("childpoverty"), path)
    if not zipfile.is_zipfile(path):
        raise RuntimeError("the child poverty download is not a zip file")
    written = {}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.lower().endswith(".csv"):
                continue
            head = z.open(name).readline().decode("utf-8-sig", "replace")
            cols = [c.strip() for c in head.split(",")]
            # The regional file is the one split by demographic group; both share the other columns.
            if "MsCode" not in cols or "EstCode" not in cols:
                continue
            kind = "regional" if "DemCode" in cols else "national"
            if kind in written:
                continue
            out = Path(dest_dir) / f"child_poverty_{kind}.csv"
            with z.open(name) as src, out.open("wb") as dst:
                dst.write(src.read())
            written[kind] = out
    if set(written) != {"national", "regional"}:
        raise RuntimeError(f"expected a national and a regional CSV, found {sorted(written)}")
    return written


def migration_annual(nd=0):
    """Net migration over the latest 12 months, for every month, as Stats NZ reports it.

    The release publishes estimated migration as detailed breakdowns rather than one headline series, so this
    totals the all-ages, both-sexes net figure. Each month appears once per release vintage, revised as more
    departures are confirmed, so only the newest vintage of each month is kept. A rolling year is used because
    the monthly figures are strongly seasonal and the file carries no seasonally adjusted series; it is also the
    basis Stats NZ uses in its own headlines. The most recent months are provisional and will be revised up."""
    path = os.environ.get(DATASETS["migration"]["env"])
    if not path:
        url = resolve("migration")
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "migration.csv")
        _get(url, path)
    best = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("direction") != "Net" or row.get("sex") != "TOTAL" or row.get("age") != "TOTAL":
                continue
            val, ym, rel = row.get("estimate", ""), row.get("year_month", ""), row.get("month_of_release", "")
            if not val or not re.fullmatch(r"\d{4}-\d{2}", ym):
                continue
            if ym not in best or rel > best[ym][0]:
                best[ym] = (rel, float(val))
    months = sorted(best)
    if len(months) < 24:
        raise RuntimeError("too few months of migration data")
    out = []
    for i in range(11, len(months)):
        y, m = (int(x) for x in months[i].split("-"))
        total = sum(best[months[j]][1] for j in range(i - 11, i + 1))
        end = date(y, m, calendar.monthrange(y, m)[1])
        out.append({"date": end.isoformat(), "label": end.strftime("%b %Y"), "value": round(total, nd)})
    return out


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


# ---- looking up series codes (read-only) ----
_NOT_DESCRIPTION = {"Series_reference", "Period", "Data_value", "STATUS", "Suppressed"}


def _scan(fileobj, member, words, found):
    """Add every series whose code, file name or description holds all the words. Keeps the latest 6 periods of each."""
    csv.field_size_limit(1 << 30)
    reader = csv.DictReader(io.TextIOWrapper(fileobj, encoding="utf-8-sig", errors="replace", newline=""))
    if "Series_reference" not in (reader.fieldnames or ()):
        return
    for row in reader:
        ref, per = row.get("Series_reference"), (row.get("Period") or "").strip()
        try:
            val = float(row.get("Data_value") or "")
        except ValueError:
            continue
        if not ref or not re.fullmatch(r"\d{4}\.\d{2}", per):
            continue
        about = " | ".join(v.strip() for k, v in row.items() if k not in _NOT_DESCRIPTION and isinstance(v, str) and v.strip())
        text = f"{ref} {member} {about}".lower()
        if not all(w in text for w in words):
            continue
        hit = found.setdefault(ref, {"member": member, "about": about, "values": {}})
        hit["values"][per] = val
        if len(hit["values"]) > 6:
            del hit["values"][min(hit["values"])]


def find(path, words, value=None, period=None):
    """{ref: {member, about, values}} from a downloaded csv or zip. `value` (text, e.g. "13.8") keeps only series
    showing that figure, to the same number of decimals, in `period` (default: each series' latest)."""
    words = [w.lower() for w in words]
    found = {}
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.lower().endswith(".csv"):
                    with z.open(n) as f:
                        _scan(f, n.rsplit("/", 1)[-1], words, found)
    else:
        with open(path, "rb") as f:
            _scan(f, os.path.basename(path), words, found)
    if value is not None:
        places = len(value.partition(".")[2])
        want = round(float(value), places)
        found = {r: h for r, h in found.items()
                 if round(h["values"].get(period or max(h["values"]), float("nan")), places) == want}
    return found


def _find_main(argv):
    import argparse
    ap = argparse.ArgumentParser(
        prog="python scripts/statsnz.py --find",
        description="Print the Stats NZ series (code, description, latest values) that match some words and/or a "
                    "published figure. Downloads the current release file and changes nothing.",
        epilog="examples:\n  --find underutilisation\n  --find --value 13.8 --period 2026.09\n"
               "  --find hourly private\n  --find --in gdp national expenditure",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--find", nargs="*", default=[], metavar="WORD",
                    help="words that must all appear in the code, file name or description (any case)")
    ap.add_argument("--in", dest="dataset", default="labour", choices=sorted(DATASETS),
                    help="which release file to search (default: labour)")
    ap.add_argument("--file", help="search this already-downloaded csv or zip instead of downloading")
    ap.add_argument("--value", help="only series showing this figure, e.g. 13.8 or 42.66")
    ap.add_argument("--period", help="quarter the figure is for, as YYYY.MM, e.g. 2026.09 (default: latest)")
    ap.add_argument("--limit", type=int, default=40, help="most series to print (default: 40)")
    a = ap.parse_args(argv)
    if not a.find and a.value is None:
        ap.error("give some words, or --value, or both")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # macrons on a Windows console
    with tempfile.TemporaryDirectory() as tmp:
        path = a.file or os.environ.get(DATASETS[a.dataset]["env"])
        if not path:
            url = resolve(a.dataset)
            print("downloading", url, "(the labour file is large; allow a few minutes)", flush=True)
            path = os.path.join(tmp, "download")
            _get(url, path)
        hits = find(path, a.find, a.value, a.period)
    for ref in sorted(hits)[:a.limit]:
        h = hits[ref]
        print(f"\n{ref}   [{h['member']}]\n  {h['about']}\n  " +
              "  ".join(f"{p}={v:g}" for p, v in sorted(h["values"].items())))
    print(f"\n{len(hits)} series matched" + (f"; first {a.limit} shown, add words to narrow" if len(hits) > a.limit else ""))
    return 0 if hits else 1


if __name__ == "__main__":
    if "--find" in sys.argv:
        sys.exit(_find_main(sys.argv[1:]))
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
