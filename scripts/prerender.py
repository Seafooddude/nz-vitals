"""Write a real HTML page for each indicator, so the numbers and the explanations exist in the source.

Why this exists: every page on the site is otherwise an empty shell that JavaScript fills in from data/data.json.
Google will run that JavaScript, but only on a second, slower pass, and most other crawlers - including the ones
behind answer engines - do not run it at all. For a site whose whole value is current New Zealand figures and
plain-English explanations of them, that content needs to be in the HTML.

Each page carries the indicator's own title, description, canonical URL and schema.org Dataset record, and the
body holds the latest reading, the explanation from data/notes.json and a table of recent values. The site's
JavaScript then replaces that body with the interactive chart, so a reader gets the full version and a crawler
gets a page worth indexing. The pages sit at the top level (for example unemployment-rate.html) so that every
relative path in the shared markup keeps working.

Run by scripts/update_data.py at the end of each nightly run. Also runnable on its own:
    python scripts/prerender.py
"""
import html
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "data.json"
NOTES_FILE = ROOT / "data" / "notes.json"

# Hand-written so the URLs read well and stay put. An indicator with no entry here keeps its id as the slug.
# Changing one of these changes a live URL, so only do it deliberately.
SLUGS = {
    "gdp": "real-gdp-growth",
    "gdp_annual": "annual-gdp-growth",
    "gdp_per_capita": "real-gdp-per-person",
    "core_cpi": "core-inflation",
    "food_cpi": "food-price-inflation",
    "wages_private": "average-hourly-earnings",
    "real_wages": "real-wage-growth",
    "exports_vol": "export-volumes",
    "imports_vol": "import-volumes",
    "gne": "real-domestic-demand",
    "terms_of_trade": "terms-of-trade",
    "productivity": "labour-productivity",
    "output_gap": "output-gap",
    "potential_growth": "potential-gdp-growth",
    "unemployment": "unemployment-rate",
    "participation": "labour-force-participation-rate",
    "employment": "employment-growth",
    "underutilisation": "underutilisation-rate",
    "neet": "neet-rate",
    "wages": "wage-growth",
    "cpi": "cpi-inflation",
    "nontradables": "non-tradables-inflation",
    "tradables": "tradables-inflation",
    "houses": "house-price-growth",
    "ocr": "official-cash-rate",
    "bond10": "10-year-government-bond-yield",
    "twi": "nz-dollar-twi",
    "migration": "net-migration",
    "consents_q": "building-consents",
    "retail_sales": "retail-sales-value",
    "retail_volume": "retail-sales-volume",
    "current_account": "current-account-balance",
    "consumer_conf": "consumer-confidence",
    "business_conf": "business-confidence",
    "gini": "income-inequality-gini",
    "spend_c": "household-spending-share-of-gdp",
    "spend_i": "investment-share-of-gdp",
    # The series was renamed to "Government consumption (share of GDP)" because that is what it is, but the
    # slug deliberately still says spending: the whole site moved to extensionless URLs on 19 December and
    # Google is part-way through re-consolidating them, so retiring an indexed URL now would cost more than
    # the mismatch does. Worth revisiting once Search Console has settled, with a redirect for the old one.
    "spend_g": "government-spending-share-of-gdp",
    "spend_nx": "net-exports-share-of-gdp",
}

# Pages that already exist in the repo. A slug must never collide with one of them.
RESERVED = {"index", "about", "indicator", "region", "briefing", "updates", "sitemap", "robots", "404"}

E = html.escape


def site_url():
    """The site's address, read from index.html so there is one copy of it (scripts/set_site_url.py rewrites it).
    Deliberately has no default: a guessed domain would put wrong canonical URLs on every page, and failing here
    just leaves the previous pages in place."""
    m = re.search(r'<link rel="canonical" href="(https?://[^"]+)"', (ROOT / "index.html").read_text())
    if not m:
        raise RuntimeError("No canonical tag in index.html, so the site address is unknown.")
    return m.group(1)


def slug_for(ind_id):
    s = SLUGS.get(ind_id, ind_id).strip("-")
    if not s or s in RESERVED:
        s = "indicator-" + ind_id
    return s


# Rates are shown to one decimal, except the two quoted in basis points. Must match dpOf() in js/app.js, or the
# pre-rendered table and the table JavaScript replaces it with disagree about the same number.
DP = {"ocr": 2, "bond10": 2}


def fmt(v, unit, ind_id=None):
    """The same wording the page itself uses, so the pre-rendered text matches what a reader sees."""
    if unit == "%":
        return f"{v:.{DP.get(ind_id, 1)}f}%"
    if unit == "NZ$bn":
        return f"NZ${v:,.2f}bn"
    if unit == "NZ$m":
        return f"${v / 1000:,.1f} billion" if v >= 1000 else f"${round(v):,} million"
    if unit in ("units", "people"):
        return f"{round(v):,}"
    if unit == "Gini":
        return f"{v:.3f}"
    if unit == "index":
        return f"{round(v):,}" if v >= 1000 else f"{v:.1f}"
    return f"{round(v, 2):g}"


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def nice_date(iso):
    """2026-11-02 -> 2 Nov 2026, the format used everywhere else on the site."""
    try:
        d = date.fromisoformat(iso[:10])
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    except ValueError:
        return iso


def period(point):
    return point.get("label") or nice_date(point.get("date", ""))


# How each series is named in a sentence. The indicator names are chart labels ("Real GDP growth (q/q)",
# "Tradables inflation (annual)") that read badly as the subject of a sentence and mostly do not say which country,
# which is what a search result has to say. Every subject here is singular, so the verb after it is always right.
SUBJECTS = {
    "gdp": "New Zealand's quarterly real GDP growth",
    "gdp_annual": "New Zealand's annual average real GDP growth",
    "gdp_per_capita": "New Zealand's annual growth in real GDP per person",
    "wages": "New Zealand's annual wage growth",
    "participation": "New Zealand's labour force participation rate",
    "employment": "New Zealand's annual employment growth",
    "unemployment": "New Zealand's unemployment rate",
    "wages_private": "New Zealand's annual growth in average hourly earnings",
    "real_wages": "New Zealand's annual real wage growth",
    "exports_vol": "New Zealand's annual growth in export volumes",
    "imports_vol": "New Zealand's annual growth in import volumes",
    "gne": "New Zealand's annual growth in real domestic demand",
    "productivity": "New Zealand's annual labour productivity growth",
    "mortgage": "New Zealand's two-year fixed mortgage rate",
    "terms_of_trade": "New Zealand's goods terms of trade index",
    "underutilisation": "New Zealand's underutilisation rate",
    "neet": "New Zealand's NEET rate (young people not in work or study)",
    "output_gap": "New Zealand's output gap",
    "potential_growth": "New Zealand's potential GDP growth",
    "cpi": "New Zealand's annual CPI inflation rate",
    "nontradables": "New Zealand's annual non-tradables inflation rate",
    "tradables": "New Zealand's annual tradables inflation rate",
    "core_cpi": "New Zealand's core inflation rate (sectoral factor model)",
    "food_cpi": "New Zealand's annual food price inflation rate",
    "houses": "New Zealand's annual house price growth",
    "consumer_conf": "New Zealand's consumer confidence index (OECD)",
    "business_conf": "New Zealand's business confidence index (OECD)",
    "current_account": "New Zealand's current account balance",
    "gini": "New Zealand's Gini coefficient of income inequality",
    "retail_sales": "New Zealand's annual growth in retail sales value",
    "retail_volume": "New Zealand's annual growth in retail sales volume",
    "spend_c": "Household spending as a share of New Zealand's GDP",
    "spend_i": "Investment as a share of New Zealand's GDP",
    "spend_g": "Government consumption as a share of New Zealand's GDP",
    "spend_nx": "The net exports and statistical discrepancy share of New Zealand's GDP",
    "consents_q": "New Zealand's quarterly count of new home building consents",
    "migration": "New Zealand's annual net migration",
    "ocr": "New Zealand's Official Cash Rate (OCR)",
    "bond10": "New Zealand's 10-year government bond yield",
    "twi": "The New Zealand dollar trade-weighted index (TWI)",
}


def when(point):
    """'in 2026 Q3' or 'in Nov 2026' for a labelled period, 'on 10 Dec 2026' for a single day."""
    return f"{'in' if point.get('label') else 'on'} {period(point)}"


def rate_in_force(series):
    """For a rate that holds until it is changed: the point where the current value began, and the point before it
    (None if the rate never differed). The stored series repeats the current rate on the latest day, so comparing
    with the previous point would call a rise "unchanged"."""
    i = len(series) - 1
    while i and series[i - 1]["value"] == series[-1]["value"]:
        i -= 1
    return series[i], series[i - 1] if i else None


def describe(ind, notes):
    """What the latest reading is, used in the meta description and as the page's opening line."""
    s = ind["series"]
    last = s[-1]
    subject = SUBJECTS.get(ind["id"], f"{ind['name']} in New Zealand")
    value = fmt(last["value"], ind["unit"], ind["id"])
    if ind["id"] == "ocr":
        start, before = rate_in_force(s)
        # With no earlier rate to compare with, the first day held is not known to be the day it took effect.
        if not before:
            return f"{subject} was {value} {when(last)}."
        way = "raised" if start["value"] > before["value"] else "cut"
        return (f"{subject} is {value}, in effect from {period(start)}. "
                f"It was {way} from {fmt(before['value'], ind['unit'], ind['id'])}.")
    if ind["id"] == "output_gap":
        text = f"{subject} was estimated at {value} of potential GDP {when(last)}."
    elif ind["id"] == "potential_growth":
        text = f"{subject} was estimated at {value} {when(last)}."
    else:
        text = f"{subject} was {value} {when(last)}."
    if len(s) > 1:
        prev = s[-2]
        d = last["value"] - prev["value"]
        way = "up from" if d > 0 else "down from" if d < 0 else "unchanged from"
        text += f" That is {way} {fmt(prev['value'], ind['unit'], ind['id'])} {when(prev)}."
    return text


# Search engines show roughly the first 155 to 160 characters of a meta description and cut the rest, so a longer
# one spends its words on text nobody sees. Whole sentences are kept where they fit: a sentence cut off in the middle
# reads as broken, and the meaning of a reading sits in its first sentence.
META_LIMIT = 160


def meta_description(text, limit=META_LIMIT):
    """Whole sentences up to the limit. If even the first sentence is too long, cut on a word boundary and end with
    an ellipsis. Never cuts mid-word, which the old fixed 300-character slice did on most pages."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        cand = f"{out} {sentence}".strip()
        if len(cand) > limit:
            break
        out = cand
    if out:
        return out
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:") + "\u2026"


def page_title(name):
    """'<indicator> in New Zealand | NZ Vitals'. The same shape as the topic-page titles, and it puts the place in
    the title, which is what a reader types ("New Zealand OCR"). A name that already says New Zealand is left alone."""
    base = re.sub(r"^NZ\b", "New Zealand", name)
    if "new zealand" not in base.lower():
        base = f"{base} in New Zealand"
    return base + " | NZ Vitals"


# The terms each series is published under. They follow the body the figures were taken from, which is not always the
# body that made them: Stats NZ figures read from a Reserve Bank table come under the Reserve Bank's terms. The rule
# reads the source line, so it follows a series to its backup source and back. Checked against each site in December 2026.
CC_BY = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")
RBNZ_TERMS = ("Reserve Bank of New Zealand terms of use", "https://www.rbnz.govt.nz/about-our-site/terms-of-use")
OECD_TERMS = ("OECD terms and conditions", "https://www.oecd.org/en/about/terms-conditions.html")
BIS_TERMS = ("BIS terms of permitted use", "https://data.bis.org/help/legal")


def terms_for(ind):
    """(name, url) of the terms for one indicator, or None when the source line names nobody we know: no label is
    better than a wrong one."""
    if ind["id"] in ("output_gap", "potential_growth"):
        return CC_BY      # the authors' own estimates, made from Stats NZ data
    if ind["id"] == "real_wages":
        # Made from Stats NZ wages (CC BY 4.0) and prices read from the OECD, whose terms ask to be passed on.
        return ("CC BY 4.0 (Stats NZ) and OECD terms", OECD_TERMS[1])
    source = (ind.get("source") or "").lower()
    # The start of the line first: "Bank for International Settlements (Reserve Bank download unavailable)" is BIS data.
    if re.match(r"(bis|bank for international settlements)\b", source):
        return BIS_TERMS
    if source.startswith("oecd"):
        return OECD_TERMS
    if "reserve bank" in source:
        return RBNZ_TERMS
    if source.startswith("stats nz"):
        return CC_BY
    return None


# The two files each series is served as, at the stable per-series endpoints. Google Dataset Search needs a
# distribution with a contentUrl before it will index a Dataset, so both formats are declared here.
SERIES_FILES = [("json", "application/json"), ("csv", "text/csv")]


def distribution(ind_id, site):
    return [{"@type": "DataDownload", "encodingFormat": mime,
             "contentUrl": f"{site}data/series/{quote(ind_id, safe='')}.{ext}"}
            for ext, mime in SERIES_FILES]


# Seasonal adjustment is stated in the notes for some series and not others. It is read back out of the notes
# text rather than kept as a separate flag, so the markup can only say what the authors already wrote down.
# "Not seasonally adjusted" is tested first because it contains the other phrase.
def seasonal_adjustment(notes):
    text = " ".join(notes)
    if re.search(r"\bnot seasonally adjusted\b", text, re.I):
        return "Not seasonally adjusted"
    if re.search(r"\bseasonally adjusted\b", text, re.I):
        return "Seasonally adjusted"
    return None


# The measurement method, copied only when the source line or the notes name it. A method the data does not
# name is left out, so nothing in the markup is inferred from a series' subject alone.
TECHNIQUES = [
    ("Household Labour Force Survey", "Household Labour Force Survey"),
    ("Quarterly Employment Survey", "Quarterly Employment Survey"),
    ("Retail Trade Survey", "Retail Trade Survey"),
    ("national accounts", "National accounts"),
    ("Beveridge-Nelson", "Beveridge-Nelson filter"),
    ("built from household surveys", "Composite index built from household surveys"),
    ("built from business surveys", "Composite index built from business surveys"),
]


def measurement_technique(ind, notes):
    text = " ".join([ind.get("source") or ""] + list(notes[:1]))
    for needle, label in TECHNIQUES:
        if needle.lower() in text.lower():
            return label
    return None


# Who made the figures, as opposed to who republishes them here. Matched against the start of the source line, so
# "Stats NZ national accounts, via the Reserve Bank" credits Stats NZ and not the Reserve Bank.
SOURCE_AGENCIES = [
    (("stats nz",), "Stats NZ", "https://www.stats.govt.nz/"),
    (("reserve bank",), "Reserve Bank of New Zealand", "https://www.rbnz.govt.nz/"),
    (("oecd",), "OECD", "https://www.oecd.org/"),
    (("bis", "bank for international settlements"), "Bank for International Settlements", "https://www.bis.org/"),
    (("mbie",), "Ministry of Business, Innovation and Employment", "https://www.mbie.govt.nz/"),
]
# Where the source line names only the body the figures were fetched from: the CPI and balance of payments are
# Stats NZ statistics taken from the OECD, and the OCR is the Reserve Bank's even when the BIS copy is used.
CREATOR_BY_ID = {"cpi": "stats nz", "current_account": "stats nz", "ocr": "reserve bank"}
# The authors' own estimates, and real wages, which this site calculates from two published series.
OWN_ESTIMATES = ("output_gap", "potential_growth", "real_wages")


def creator_of(ind, publisher):
    """The Organization that made the series, or None if the source line names no agency we know: better no
    creator than a wrong one."""
    if ind["id"] in OWN_ESTIMATES:
        return publisher
    source = CREATOR_BY_ID.get(ind["id"], (ind.get("source") or "").lower())
    for starts, name, home in SOURCE_AGENCIES:
        if any(re.match(re.escape(k) + r"\b", source) for k in starts):
            return {"@type": "Organization", "name": name, "url": home}
    return None


def terms_link(ind):
    terms = terms_for(ind)
    return f' Terms: <a href="{E(terms[1])}">{E(terms[0])}</a>.' if terms else ""


def dataset_schema(ind, notes, url, site, updated):
    """schema.org Dataset. Search engines understand this shape for statistical series."""
    last = ind["series"][-1]
    variable = {"@type": "PropertyValue", "name": ind["name"],
                "unitText": ind["unit"], "value": last["value"]}
    adjustment = seasonal_adjustment(notes)
    if adjustment:
        variable["additionalProperty"] = {"@type": "PropertyValue", "name": "Seasonal adjustment",
                                          "value": adjustment}
    publisher = {"@type": "Organization", "name": "NZ Vitals", "url": site}
    description = notes[0] if notes else describe(ind, notes)
    # The date the current cash rate took effect is the first thing asked about it, so the record carries it too.
    if ind["id"] == "ocr" and notes:
        description = describe(ind, notes) + " " + description
    block = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": ind["name"] + ", New Zealand",
        "description": description[:4000],
        "url": url,
        "inLanguage": "en-NZ",
        "isAccessibleForFree": True,
        "publisher": publisher,
        "spatialCoverage": {"@type": "Place", "name": "New Zealand"},
        "temporalCoverage": f"{ind['series'][0]['date']}/{last['date']}",
        "variableMeasured": variable,
        "distribution": distribution(ind["id"], site),
    }
    terms = terms_for(ind)
    if terms:
        block["license"] = terms[1]
    creator = creator_of(ind, publisher)
    if creator:
        block["creator"] = creator
    technique = measurement_technique(ind, notes)
    if technique:
        block["measurementTechnique"] = technique
    # dateModified is when the record changed, which is the nightly build's timestamp. The date of the latest
    # reading is when the series last moved, not when the page did, so it is not used here.
    if updated:
        block["dateModified"] = updated
    if ind.get("source"):
        block["isBasedOn"] = {"@type": "Dataset", "name": ind["source"], "url": ind.get("url", "")}
    return json.dumps(block, indent=2)


def table(ind, rows=12):
    """The most recent readings as a plain table, so the numbers themselves are in the HTML."""
    out = ['<table class="dtable"><caption>Recent readings</caption><thead><tr><th scope="col">Period</th>'
           f'<th scope="col">{E(ind["name"])}</th></tr></thead><tbody>']
    for p in reversed(ind["series"][-rows:]):
        out.append(f'<tr><td>{E(period(p))}</td><td>{E(fmt(p["value"], ind["unit"], ind["id"]))}</td></tr>')
    out.append("</tbody></table>")
    return "".join(out)


RELEASES_FILE = ROOT / "data" / "releases.json"


def load_releases():
    """The hand-kept release calendar. Optional: a missing or broken file only drops the line that uses it."""
    try:
        return json.loads(RELEASES_FILE.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError, AttributeError):
        return []


def next_release(ind_id, releases, updated):
    """The first scheduled release covering this series after the build date, as a paragraph. It is dated ("as at")
    so it stays true however old the copy being read is. A release dated on the build day itself is left out: the
    nightly run is early the following morning in New Zealand, after that release."""
    due = sorted((r for r in releases if ind_id in (r.get("ids") or []) and r.get("date", "") > updated[:10]),
                 key=lambda r: r["date"])
    if not due:
        return ""
    r = due[0]
    day = (f"{r.get('label') or nice_date(r['date'])} (expected)" if r.get("confirmed") is False
           else nice_date(r["date"]))
    # The authors' estimates are not themselves released by Stats NZ; the data they are built from is.
    what = "Next scheduled release of data behind this estimate" if ind_id in OWN_ESTIMATES \
        else "Next scheduled release"
    body = f", {r['body']}" if r.get("body") else ""
    return (f'<p class="hint">{what}, as at {E(nice_date(updated))}: {E(day)} '
            f'({E(r.get("name", "") + body)}).</p>')


PAGE = """<!DOCTYPE html>
<html lang="en-NZ">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="theme-color" content="#005a9c">
  <meta name="nzv-id" content="{id}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="NZ Vitals">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{url}">
  <meta property="og:locale" content="en_NZ">
  <meta property="og:image" content="{site}og-image.png">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:image" content="{site}og-image.png">
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="alternate" type="application/rss+xml" title="NZ Vitals" href="feed.xml">
  <link rel="stylesheet" href="css/style.css">
  <script type="application/ld+json">
{schema}
  </script>
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>

  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="/"><svg class="mark" viewBox="0 0 30 21" aria-hidden="true" focusable="false"><path d="M1.5 14h4.6l2.4-9.5 3.9 16 3.4-12 2.3 5.5h10.4"/></svg><span class="brand-name">NZ Vitals</span></a>
      <nav class="nav" aria-label="Main">
        <a href="/#key-indicators">Key indicators</a>
        <a href="/#questions">Four questions</a>
        <a href="/#regions">Regions</a>
        <a href="/#trends">Trends</a>
        <a href="/about">About</a>
      </nav>
    </div>
  </header>

  <main id="main" class="wrap detail">
    <!-- Written by scripts/prerender.py so the page has real content without JavaScript.
         app.js replaces this with the interactive version once it loads. -->
    <div id="detail">
      <p class="crumb"><a href="/">&#8592; Dashboard</a>{crumb}</p>
      <h1>{name}{own}</h1>
      <p class="lede">{summary}</p>
      {next_release}
      <h2>What it measures</h2>
      <p>{measures}</p>
      <h2>Why it matters</h2>
      <p>{matters}</p>
      {table}
      <p class="source">Source: <a href="{src_url}">{src}</a>.{terms} Updated {updated}.</p>
    </div>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <div class="footgrid">
        <div class="footbrand">
          <p class="foot-name">NZ Vitals</p>
          <p>The New Zealand economy in official figures, updated as each release is published.</p>
          <p>Michael Cameron, Michael Ryan and Tyler Dunseath<br>University of Waikato</p>
        </div>
        <nav class="footcol" aria-label="Explore">
          <h2>Explore</h2>
          <ul>
            <li><a href="/#key-indicators">Key indicators</a></li>
            <li><a href="/#questions">Four questions</a></li>
            <li><a href="/#potential">Output gap</a></li>
            <li><a href="/#regions">Regions</a></li>
            <li><a href="/#trends">Trends</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="Topics">
          <h2>Topics</h2>
          <ul>
            <li><a href="/new-zealand-inflation">Inflation</a></li>
            <li><a href="/new-zealand-economic-growth">Economic growth</a></li>
            <li><a href="/new-zealand-jobs-and-wages">Jobs and wages</a></li>
            <li><a href="/new-zealand-interest-rates">Interest rates</a></li>
            <li><a href="/new-zealand-housing">Housing</a></li>
            <li><a href="/the-new-zealand-dollar-and-trade">The dollar and trade</a></li>
            <li><a href="/new-zealand-spending-and-confidence">Spending and confidence</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="The data">
          <h2>The data</h2>
          <ul>
            <li><a href="/about#handling">How the data is handled</a></li>
            <li><a href="/about#sources">Sources and licensing</a></li>
            <li><a href="/about#indicators">What each indicator means</a></li>
            <li><a href="/about#data">Using the data</a></li>
            <li><a href="/about#limitations">Limitations</a></li>
            <li><a href="/briefing">Printable briefing</a></li>
            <li><a href="/updates">Updates and feed</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="About">
          <h2>About</h2>
          <ul>
            <li><a href="/about">About and methodology</a></li>
            <li><a href="/about#authors">The authors</a></li>
            <li><a href="/about#contact">Contact and corrections</a></li>
            <li><a href="/about#output-gap">How the output gap is estimated</a></li>
            <li><a href="https://www.waikato.ac.nz/">University of Waikato</a></li>
          </ul>
        </nav>
        {regionnav}
      </div>
      <p class="footnote">Figures come from Stats NZ, the Reserve Bank of New Zealand, the OECD, the BIS and MBIE. The site rebuilds itself from the official releases every night. Last refreshed {updated}. This site summarises official data and is not endorsed by any of these organisations. It is general information, not financial advice.</p>
    </div>
  </footer>

  <script src="js/menu.js"></script>
  <script src="js/app.js"></script>
</body>
</html>
"""


# The topic page shares the indicator page's header and footer: deriving it from PAGE rather than copying it
# means a change to the footer reaches both. The assertion makes the surgery fail loudly if PAGE is reshaped.
SECTION_MAIN = """  <main id="main" class="wrap detail">
    <p class="crumb"><a href="/">&#8592; Dashboard</a></p>
    <h1>{h1}</h1>
    <p class="lede">{blurb}</p>
    {intro}
    <h2>The figures</h2>
    <!-- The table is the version a crawler and a reader without JavaScript get. app.js swaps it for the
         interactive charts, the same way it does on an indicator page. -->
    <div id="secgrid" class="grid">{table}</div>
    {extra}
    {also}
    <p class="source">Figures from {agencies}. Updated {updated}. <a href="/about#indicators">What each indicator means</a>.</p>
  </main>
"""

_MAIN_RE = re.compile(r'  <main id="main" class="wrap detail">.*?  </main>\n', re.S)
if not _MAIN_RE.search(PAGE):
    raise RuntimeError("PAGE no longer has the main block the topic-page shell is built from.")
SECTION_PAGE = (_MAIN_RE.sub(lambda m: SECTION_MAIN, PAGE)
                .replace('  <meta name="nzv-id" content="{id}">\n',
                         '  <meta name="nzv-section" content="{ids}">\n')
                .replace('<meta property="og:type" content="article">', '<meta property="og:type" content="website">'))


# ---------------------------------------------------------------------------------------------------------
# Topic pages. An indicator page answers "what is unemployment doing"; the dashboard answers "how is the
# economy doing". Nothing answered "how is the labour market doing", which is the question most readers and
# almost every search actually starts from. These pages sit in that gap: a written read on one part of the
# economy, with every indicator in it and its current reading underneath.
#
# The intro text is written by hand and is the point of the page. A topic page that only lists links is a
# page with nothing on it, which helps nobody and is treated as such by search engines.
SECTIONS = [
    {
        "slug": "new-zealand-inflation",
        "h1": "Inflation in New Zealand",
        "title": "Inflation in New Zealand | NZ Vitals",
        "blurb": "Consumer price inflation, core inflation, and the tradables and non-tradables split, "
                 "with the headline series taken from the OECD, which republishes Stats NZ's figures.",
        "ids": ["cpi", "core_cpi", "nontradables", "tradables", "food_cpi", "houses"],
        "intro": [
            "Inflation is the rate at which prices in general are rising. The headline measure is the "
            "consumers price index, published quarterly by Stats NZ, and the Reserve Bank is required to "
            "keep it between 1 and 3 per cent on average over the medium term. One quarter rarely settles "
            "anything on its own: the headline number moves around with petrol, airfares and food, and the "
            "point of the other measures here is to show what is left once that noise is taken out.",
            "Core inflation is the Reserve Bank's sectoral factor model estimate. It excludes no items; it "
            "picks out the price movement that is common across the CPI's sectors, so a jump confined to one "
            "sector carries little weight. It is one of the measures the Reserve Bank watches when deciding "
            "where to set the Official Cash Rate. "
            "The tradables and non-tradables split asks a different question: where the pressure is coming "
            "from. Tradables prices are set largely offshore and arrive through the exchange rate and import "
            "costs, so they are mostly outside domestic control. Non-tradables prices \u2014 rents, rates, "
            "insurance, construction, services \u2014 are set here, and they are the part that domestic "
            "demand and monetary policy actually reach.",
            "So headline inflation inside the band with non-tradables still running hot is a different "
            "situation from headline inflation inside the band because the dollar has risen, even though "
            "the top-line number looks the same. Reading the two together is usually more informative than "
            "reading either alone.",
        ],
        "also": [("new-zealand-interest-rates", "how the Reserve Bank responds"),
                 ("the-new-zealand-dollar-and-trade", "where imported price pressure comes from")],
    },
    {
        "slug": "new-zealand-economic-growth",
        "h1": "Economic growth in New Zealand",
        "title": "Economic growth in New Zealand | NZ Vitals",
        "blurb": "Real GDP, GDP per person, labour productivity and the output gap, with the latest "
                 "national accounts from Stats NZ.",
        "ids": ["gdp", "gdp_annual", "gdp_per_capita", "gne", "productivity", "output_gap", "potential_growth"],
        "intro": [
            "Gross domestic product measures the value of everything the country produces. Stats NZ "
            "publishes it quarterly, about three months in arrears, and keeps revising past quarters, "
            "sometimes long afterwards, so the first estimate of any quarter should be read as a first draft rather than a verdict.",
            "The quarterly change is the figure that makes headlines, and it is the noisiest one here. The "
            "annual average is steadier and is the better guide to where the economy actually is. GDP per "
            "person matters because New Zealand's population growth swings widely with migration: the "
            "economy can grow in total while the average person is no better off, and in recent years it "
            "repeatedly has. Labour productivity \u2014 output per hour worked \u2014 is the slowest-moving "
            "series on this site and the one that decides living standards over a working life.",
            "The output gap and potential growth are the authors' own estimates rather than official "
            "statistics. They ask whether the economy is running above or below what it can sustain without "
            "generating inflation, which is the question underneath most arguments about interest rates. "
            "How they are estimated is set out in full on the about page.",
        ],
        "also": [("new-zealand-jobs-and-wages", "what growth is doing to employment"),
                 ("new-zealand-inflation", "whether the economy is running hot")],
    },
    {
        "slug": "new-zealand-jobs-and-wages",
        "h1": "Jobs and wages in New Zealand",
        "title": "Jobs and wages in New Zealand | NZ Vitals",
        "blurb": "Unemployment, participation, underutilisation, youth not in work or study, wage growth "
                 "and net migration from Stats NZ, with income inequality from the OECD.",
        "ids": ["unemployment", "participation", "employment", "underutilisation", "neet",
                "wages", "real_wages", "wages_private", "migration", "gini"],
        "intro": [
            "Most of the labour market figures come from the quarterly Household Labour Force Survey, and they "
            "are most useful read as a set. The pay and migration series come from other Stats NZ releases, and the Gini coefficient of income inequality from the OECD, annually and well in arrears. The unemployment rate counts only people who are out of work, "
            "available, and actively looking. That makes it a narrow measure: someone who gives up looking "
            "leaves the count altogether, so unemployment can fall for a bad reason.",
            "That is why participation and underutilisation are here. The participation rate shows how much "
            "of the working-age population is in the labour force at all, and underutilisation is the wider "
            "measure \u2014 it adds people working fewer hours than they want and people who want work but "
            "are not currently searching. In a softening labour market underutilisation usually turns before "
            "unemployment does. The share of young people not in employment, education or training is the "
            "most sensitive of the lot, and the one with the longest shadow, because time out of work early "
            "tends to follow people for years.",
            "On the pay side, the labour cost index measures the price of a fixed quantity and quality of "
            "labour, so it tracks what is happening to wage rates rather than to the composition of who is "
            "employed. Average hourly earnings move with that composition as well, which is why the two "
            "series can diverge and why both are shown. Real wage growth sets wage rates against prices: "
            "when it is below zero, prices are rising faster than pay rates.",
        ],
        "also": [("new-zealand-economic-growth", "the output side of the same economy"),
                 ("new-zealand-inflation", "whether pay is keeping up with prices")],
    },
    {
        "slug": "new-zealand-interest-rates",
        "h1": "Interest rates in New Zealand",
        "title": "Interest rates in New Zealand | NZ Vitals",
        "blurb": "The Official Cash Rate, advertised two-year fixed mortgage rates and the 10-year "
                 "government bond yield, from the Reserve Bank of New Zealand.",
        "ids": ["ocr", "mortgage", "bond10"],
        "intro": [
            "The Official Cash Rate is the one interest rate the Reserve Bank sets directly. It is reviewed "
            "on scheduled dates through the year, and it is the lever used to keep inflation inside the 1 to 3 per cent "
            "target band. Everything else on this page is a market rate that responds to it, with a lag and "
            "never exactly.",
            "The mortgage rate is where the OCR reaches most households. Most New Zealand borrowers are on "
            "fixed terms of two years or less, which means a change in the OCR does not reach them when it "
            "is announced but when their term ends \u2014 so the effect of a tightening or easing cycle "
            "arrives spread over the following couple of years rather than all at once.",
            "The 10-year government bond yield is the long end. It is set by investors rather than by the "
            "Reserve Bank, and it reflects where they think rates and inflation will average over a decade, "
            "plus whatever they demand for holding the risk. It is also the benchmark against which "
            "long-dated borrowing in New Zealand is priced, so it matters well beyond the government's own "
            "books.",
        ],
        "also": [("new-zealand-inflation", "what the OCR is set against"),
                 ("new-zealand-housing", "how rates reach the housing market")],
    },
    {
        "slug": "new-zealand-housing",
        "h1": "Housing in New Zealand",
        "title": "Housing in New Zealand | NZ Vitals",
        "blurb": "House price growth and residential building consents, with regional rents, new dwellings "
                 "and affordability available by region.",
        "ids": ["houses", "consents_q"],
        "intro": [
            "Housing sits across almost every other part of this site. It is a large share of household "
            "wealth and of bank lending, rents feed directly into non-tradables inflation, construction is a "
            "sizeable slice of GDP and of employment, and mortgage rates are how monetary policy reaches "
            "most families. A turn in housing usually shows up somewhere else within a year.",
            "The two national series here work on different timescales. House price growth is the "
            "fastest-moving housing indicator and reflects what buyers are willing and able to pay today. "
            "Building consents are a forward signal on supply: a consent is permission to build, not a "
            "finished house, and the gap between the two is typically a year or more and widens when the "
            "construction sector is under strain. A consent issued this quarter therefore says more about "
            "completions a year or more away than about the stock of homes that exists today.",
            "Housing is also the most local market in the economy, and national figures hide most of what "
            "matters in it. Rents, new dwellings per head of population, and how affordability has shifted "
            "since 2012 are all held by region on this site rather than nationally \u2014 the regions "
            "section is where to look for those.",
        ],
        "also": [("new-zealand-interest-rates", "the mortgage rates behind it"),
                 ("new-zealand-inflation", "how rents feed into inflation")],
        "extra": '<p class="hint">Regional rents, consents, new dwellings per 10,000 people and the change in '
                 'rent, mortgage and deposit affordability since 2012 are on the '
                 '<a href="/#regions">regions section of the dashboard</a>, and on each region\u2019s '
                 'own page.</p>',
    },
    {
        "slug": "the-new-zealand-dollar-and-trade",
        "h1": "The New Zealand dollar and trade",
        "title": "The New Zealand dollar and trade | NZ Vitals",
        "blurb": "The trade-weighted exchange rate, the terms of trade, export and import volumes and the "
                 "current account balance.",
        "ids": ["twi", "terms_of_trade", "exports_vol", "imports_vol", "current_account"],
        "intro": [
            "New Zealand is a small economy that sells a narrow range of goods into a wide range of markets, "
            "which makes the exchange rate and the prices of those goods unusually consequential here. The "
            "trade-weighted index measures the dollar against a basket of trading partners' currencies "
            "rather than against any single one, so it shows what has happened to the dollar in general "
            "rather than to one bilateral rate.",
            "The terms of trade is the ratio of export prices to import prices \u2014 how much the country "
            "can buy with what it sells. A rise means the same volume of exports pays for more imports, "
            "which is a real gain in national income that shows up nowhere in production figures. For an "
            "economy whose exports are concentrated in commodities, this series moves a long way and matters "
            "a great deal.",
            "Export and import volumes strip out prices entirely and count the quantity of goods and "
            "services actually crossing the border. The current account balance is the broadest measure: "
            "trade plus investment income and transfers. It is often quoted as a share of GDP, but the figure "
            "here is in NZ$ billion per quarter. A persistent "
            "deficit means the country is spending more, including on investment, than it earns, and funding the "
            "difference from abroad, which is sustainable at some sizes and not at others.",
        ],
        "also": [("new-zealand-inflation", "how the dollar reaches prices here"),
                 ("new-zealand-economic-growth", "the wider growth picture")],
    },
    {
        "slug": "new-zealand-spending-and-confidence",
        "h1": "Spending and confidence in New Zealand",
        "title": "Spending and confidence in New Zealand | NZ Vitals",
        "blurb": "Retail sales by value and volume, the expenditure shares of GDP, and consumer and "
                 "business confidence.",
        "ids": ["retail_sales", "retail_volume", "spend_c", "spend_i", "spend_g", "spend_nx",
                "consumer_conf", "business_conf"],
        "intro": [
            "Household spending is the largest single component of the economy, so what people are buying "
            "is usually the first place a turn in activity becomes visible. Retail sales are shown twice "
            "here, by value and by volume, and the difference between the two is the whole point: value is "
            "what was spent, volume is what was actually bought. When prices are rising quickly, spending "
            "can climb while the quantity of goods going out the door falls.",
            "The expenditure shares show how the economy divides between household consumption, investment, "
            "government consumption and net exports. They move slowly and are best read over years rather than "
            "quarters, but they say something the growth rate cannot: whether activity is being driven by "
            "consumption now or by investment that pays off later.",
            "Consumer and business confidence are surveys rather than measurements \u2014 they record what "
            "people say they expect, not what they have done. That makes them the least reliable figures on "
            "this site and also the earliest. They tend to turn before the hard data does, and they "
            "sometimes turn when nothing follows, which is why they are worth watching and worth "
            "discounting at the same time.",
        ],
        "also": [("new-zealand-economic-growth", "where this spending lands in GDP"),
                 ("new-zealand-jobs-and-wages", "the incomes behind it")],
    },
]

SECTION_OF = {}
for _s in SECTIONS:
    for _i in _s["ids"]:
        SECTION_OF.setdefault(_i, _s)


def section_rows(ids, data_by_id, site):
    """Every indicator in the section with its current reading, so the figures are in the HTML."""
    rows = []
    for ind_id in ids:
        ind = data_by_id.get(ind_id)
        if not ind or not ind.get("series"):
            continue
        last = ind["series"][-1]
        rows.append(
            '<tr><th scope="row"><a href="/%s">%s</a></th><td>%s</td><td>%s</td></tr>'
            % (E(slug_for(ind_id)), E(ind["name"]), E(fmt(last["value"], ind["unit"], ind_id)), E(period(last))))
    if not rows:
        return ""
    return ('<table class="dtable"><caption>Latest readings</caption><thead><tr>'
            '<th scope="col">Indicator</th><th scope="col">Latest</th><th scope="col">Period</th>'
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


def section_schema(sec, ids, data_by_id, site, url):
    # The parts are listed as pages, not as Datasets. Each indicator already publishes a complete Dataset
    # on its own page - name, description, licence, coverage, the lot. Repeating a name-and-URL stub here
    # would declare the same dataset twice, once incompletely, which Google rejects as invalid and which
    # tells a crawler nothing it cannot get by following the link.
    parts = []
    for ind_id in ids:
        ind = data_by_id.get(ind_id)
        if ind and ind.get("series"):
            parts.append({"@type": "WebPage", "name": ind["name"] + ", New Zealand",
                          "url": site + slug_for(ind_id)})
    return json.dumps({
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": sec["h1"],
        "description": sec["blurb"],
        "url": url,
        "inLanguage": "en-NZ",
        "isPartOf": {"@type": "WebSite", "name": "NZ Vitals", "url": site},
        "hasPart": parts,
    }, indent=2)



# The agencies actually behind one topic page's indicators, named in a fixed order. A blanket "Stats NZ, the
# Reserve Bank, the OECD and MBIE" under every topic page credited bodies that supplied nothing on that page
# and, on the inflation page, failed to credit the BIS, which supplies the house price series shown there.
AGENCIES = [
    ("Stats NZ", ("stats nz",)),
    ("the Reserve Bank of New Zealand", ("reserve bank",)),
    ("the OECD", ("oecd",)),
    ("the BIS", ("bis",)),
    ("MBIE", ("mbie",)),
]


def agencies_for(ids, data_by_id):
    names = []
    blob = " ".join((data_by_id[i].get("source") or "").lower()
                    for i in ids if i in data_by_id and data_by_id[i].get("series"))
    for label, keys in AGENCIES:
        if any(k in blob for k in keys):
            names.append(label)
    if not names:
        return "official statistics"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def build_sections(data, site, updated, verbose=True):
    """One page per topic. Returns the slugs written."""
    by_id = {i["id"]: i for i in data.get("indicators", []) if not i.get("placeholder")}
    written = []
    for sec in SECTIONS:
        rows = section_rows(sec["ids"], by_id, site)
        if not rows:                      # nothing connected yet: better no page than an empty one
            continue
        url = site + sec["slug"]
        body = "".join("<p>%s</p>" % p for p in sec["intro"])
        also = "".join('<li><a href="/%s">%s</a> \u2014 %s.</li>' % (E(s), E(SEC_TITLE[s]), E(why))
                       for s, why in sec.get("also", []) if s in SEC_TITLE)
        page = SECTION_PAGE.format(
            title=E(sec["title"]), description=E(sec["blurb"], quote=True),
            url=E(url), site=E(site), schema=section_schema(sec, sec["ids"], by_id, site, url),
            h1=E(sec["h1"]), blurb=E(sec["blurb"]), intro=body, table=rows,
            ids=E(",".join(i for i in sec["ids"] if i in by_id), quote=True),
            agencies=E(agencies_for(sec["ids"], by_id)),
            extra=sec.get("extra", ""),
            regionnav=region_nav(region_names()),
            also=('<h2>Related</h2><ul class="alsolist">' + also + "</ul>") if also else "",
            updated=E(nice_date(updated)))
        (ROOT / (sec["slug"] + ".html")).write_text(page, encoding="utf-8")
        written.append(sec["slug"])
    if verbose:
        print(f"Pre-rendered {len(written)} topic pages.")
    return written


SEC_TITLE = {s["slug"]: s["h1"] for s in SECTIONS}


REGION_PAGE = """<!DOCTYPE html>
<html lang="en-NZ">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="theme-color" content="#005a9c">
  <meta name="nzv-region" content="{region}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="NZ Vitals">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{url}">
  <meta property="og:locale" content="en_NZ">
  <meta property="og:image" content="{site}og-image.png">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:image" content="{site}og-image.png">
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="alternate" type="application/rss+xml" title="NZ Vitals" href="feed.xml">
  <link rel="stylesheet" href="css/style.css">
  <script type="application/ld+json">
{schema}
  </script>
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>

  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="/"><svg class="mark" viewBox="0 0 30 21" aria-hidden="true" focusable="false"><path d="M1.5 14h4.6l2.4-9.5 3.9 16 3.4-12 2.3 5.5h10.4"/></svg><span class="brand-name">NZ Vitals</span></a>
      <nav class="nav" aria-label="Main">
        <a href="/#key-indicators">Key indicators</a>
        <a href="/#questions">Four questions</a>
        <a href="/#regions">Regions</a>
        <a href="/#trends">Trends</a>
        <a href="/about">About</a>
      </nav>
    </div>
  </header>

  <main id="main" class="wrap detail">
    <!-- Written by scripts/prerender.py; app.js replaces it with the full regional profile once it loads. -->
    <div id="rpage">
      <p class="crumb"><a href="/#regions">&#8592; Regions</a></p>
      <h1>{region} economy</h1>
      <p class="lede">{summary}</p>
      {stats}
      <p class="source">Sources: <a href="{src_url}">{src}</a> and Stats NZ. Updated {updated}.</p>
      <p><a href="/#regions">Compare every region</a> on the dashboard.</p>
    </div>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <div class="footgrid">
        <div class="footbrand">
          <p class="foot-name">NZ Vitals</p>
          <p>The New Zealand economy in official figures, updated as each release is published.</p>
          <p>Michael Cameron, Michael Ryan and Tyler Dunseath<br>University of Waikato</p>
        </div>
        <nav class="footcol" aria-label="Explore">
          <h2>Explore</h2>
          <ul>
            <li><a href="/#key-indicators">Key indicators</a></li>
            <li><a href="/#questions">Four questions</a></li>
            <li><a href="/#potential">Output gap</a></li>
            <li><a href="/#regions">Regions</a></li>
            <li><a href="/#trends">Trends</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="Topics">
          <h2>Topics</h2>
          <ul>
            <li><a href="/new-zealand-inflation">Inflation</a></li>
            <li><a href="/new-zealand-economic-growth">Economic growth</a></li>
            <li><a href="/new-zealand-jobs-and-wages">Jobs and wages</a></li>
            <li><a href="/new-zealand-interest-rates">Interest rates</a></li>
            <li><a href="/new-zealand-housing">Housing</a></li>
            <li><a href="/the-new-zealand-dollar-and-trade">The dollar and trade</a></li>
            <li><a href="/new-zealand-spending-and-confidence">Spending and confidence</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="The data">
          <h2>The data</h2>
          <ul>
            <li><a href="/about#handling">How the data is handled</a></li>
            <li><a href="/about#sources">Sources and licensing</a></li>
            <li><a href="/about#indicators">What each indicator means</a></li>
            <li><a href="/about#limitations">Limitations</a></li>
            <li><a href="/briefing">Printable briefing</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="About">
          <h2>About</h2>
          <ul>
            <li><a href="/about">About and methodology</a></li>
            <li><a href="/about#authors">The authors</a></li>
            <li><a href="/about#contact">Contact and corrections</a></li>
            <li><a href="/about#output-gap">How the output gap is estimated</a></li>
            <li><a href="https://www.waikato.ac.nz/">University of Waikato</a></li>
          </ul>
        </nav>
        {regionnav}
      </div>
      <p class="footnote">Figures come from Stats NZ, the Reserve Bank of New Zealand, the OECD, the BIS and MBIE. The site rebuilds itself from the official releases every night. Last refreshed {updated}. This site summarises official data and is not endorsed by any of these organisations. It is general information, not financial advice.</p>
    </div>
  </footer>

  <script src="js/menu.js"></script>
  <script src="js/app.js"></script>
</body>
</html>
"""


def region_schema(name, summary, url, site, updated, source, source_url):
    """schema.org WebPage about a Place. A region is not a series, so a Dataset would describe the wrong thing; the
    page is about a place, and its figures come from the Stats NZ regional profile, which is named as the source."""
    block = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": f"{name} economy",
        "description": meta_description(summary),
        "url": url,
        "inLanguage": "en-NZ",
        "dateModified": updated[:10],
        "isPartOf": {"@type": "WebSite", "name": "NZ Vitals", "url": site},
        "about": {"@type": "Place", "name": name,
                  "containedInPlace": {"@type": "Country", "name": "New Zealand"}},
    }
    if source:
        block["isBasedOn"] = {"@type": "Dataset", "name": source, "url": source_url}
    return json.dumps(block, indent=2)


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def region_slug(name):
    """A URL for a region. Some region names join two councils with a slash, so flatten those to hyphens."""
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "region") + "-economy"


def region_links(names):
    return "".join('<li><a href="/%s">%s</a></li>' % (E(region_slug(n)), E(n)) for n in names)


def region_nav(names):
    """The footer's list of region pages, so they are linked from somewhere without JavaScript."""
    if not names:
        return ""
    return ('<nav class="footcol footregions" aria-label="Regions">\n          <h2>Regions</h2>\n          <ul>\n'
            + "".join(f"            {li}</li>\n" for li in region_links(names).split("</li>") if li)
            + "          </ul>\n        </nav>")


def region_names():
    """The regions that build_regions() writes a page for, in the profile's order."""
    prof_file = ROOT / "data" / "regional_profile.json"
    if not prof_file.exists():
        return []
    return list(json.loads(prof_file.read_text()).get("regions", {}))


# What the home page lists without JavaScript. Must match KEY_TILES in js/app.js, the tiles it stands in for.
KEY_INDICATORS = ["gdp", "unemployment", "wages", "cpi", "nontradables", "houses",
                  "ocr", "migration", "consents_q", "current_account", "consumer_conf", "business_conf"]
_HOME_RE = re.compile(r"(<!-- prerender:home -->).*?([ \t]*<!-- /prerender:home -->)", re.S)


def build_home(page, data):
    """index.html with the block between the prerender:home markers filled with the latest key figures and links
    to the regions. Returned unchanged if the markers are not there. Nothing here depends on the clock, so a run on
    the same data gives the same bytes."""
    if not _HOME_RE.search(page):
        return page
    by_id = {i["id"]: i for i in data.get("indicators", []) if not i.get("placeholder") and i.get("series")}
    rows = []
    for ind_id in KEY_INDICATORS:
        ind = by_id.get(ind_id)
        if not ind:
            continue
        if ind_id == "ocr":
            start, before = rate_in_force(ind["series"])
            point, dated = start, f"in effect from {period(start)}" if before else when(ind["series"][-1])
        else:
            point = ind["series"][-1]
            dated = period(point)
        rows.append('  <li><a href="/%s">%s</a>: %s (%s)</li>'
                    % (E(slug_for(ind_id)), E(ind["name"]), E(fmt(point["value"], ind["unit"], ind_id)), E(dated)))
    block = ['<div id="home-static">']
    if rows:
        block += ['<h2 class="section-title">Latest figures</h2>', '<ul class="alsolist">'] + rows + ["</ul>"]
    names = region_names()
    if names:
        block += ['<h2 class="section-title">Regional economies</h2>',
                  '<ul class="alsolist">' + region_links(names) + "</ul>"]
    block.append("</div>")
    return _HOME_RE.sub(lambda m: m.group(1) + "\n" + "\n".join(block) + "\n" + m.group(2), page)


def build_regions(site, updated, verbose=True):
    """A page per region, so "<region> economy" has something to find. The numbers are the headline ones;
    the full profile, maps and charts are drawn by app.js on top."""
    prof_file = ROOT / "data" / "regional_profile.json"
    if not prof_file.exists():
        return {}
    prof = json.loads(prof_file.read_text())
    data = json.loads(DATA_FILE.read_text())
    earn = {i["name"]: i for i in (data.get("regions") or {}).get("items", [])}
    pop = {i["name"]: i for i in (data.get("population") or {}).get("items", [])}
    years, nat = prof["gdpYears"], prof["national"]
    k = len(years) - 1
    slugs = {}

    for name, r in prof.get("regions", {}).items():
        pc, pc_nat = r["gdpPerCapita"][k], nat["gdpPerCapita"][k]
        gap = (pc / pc_nat - 1) * 100
        rank = 1 + sum(1 for o in prof["regions"].values() if o["gdpPerCapita"][k] > pc)
        summary = (f"{name}'s nominal GDP per person was ${round(pc):,} in the {prof['gdpPeriod']}, "
                   f"{abs(gap):.1f}% {'above' if gap >= 0 else 'below'} the New Zealand figure of ${round(pc_nat):,}. "
                   f"That ranks it {ordinal(rank)} of {len(prof['regions'])} regions. "
                   f"These are nominal figures in current prices, not real GDP, so they are not adjusted for inflation.")
        rows = [("GDP per person (nominal)", f"${round(pc):,}"),
                ("Total GDP (nominal)", f"${r['gdp'][k] / 1000:,.1f} billion" if r["gdp"][k] >= 1000 else f"${round(r['gdp'][k]):,} million"),
                ("Business units", f"{round(r['businesses'][-1]):,}")]
        e = earn.get(name)
        if e and e.get("median_hourly"):
            rows.append(("Median hourly earnings", f"${e['median_hourly']:.2f}"))
        p = pop.get(name)
        if p and p.get("base"):
            rows.append(("Population", f"{round(p['base']):,}"))
        stats = ('<table class="dtable"><caption>Key figures</caption><tbody>'
                 + "".join(f"<tr><td>{E(a)}</td><td>{E(b)}</td></tr>" for a, b in rows) + "</tbody></table>")
        slug = region_slug(name)
        slugs[name] = slug
        (ROOT / (slug + ".html")).write_text(REGION_PAGE.format(
            title=E(f"{name} economy | NZ Vitals"),
            description=E(meta_description(summary), quote=True),
            region=E(name), url=E(site + slug), site=E(site),
            summary=E(summary), stats=stats, regionnav=region_nav(list(prof["regions"])),
            schema=region_schema(name, summary, site + slug, site, updated,
                                 prof.get("source", ""), prof.get("url", "")),
            src=E(prof.get("source", "")), src_url=E(prof.get("url", "")), updated=E(nice_date(updated))))

    if verbose:
        print(f"Pre-rendered {len(slugs)} region pages.")
    return slugs


def build(verbose=True):
    data = json.loads(DATA_FILE.read_text())
    notes_all = json.loads(NOTES_FILE.read_text()) if NOTES_FILE.exists() else {}
    site = site_url()
    written, slugs = [], {}
    releases, regionnav = load_releases(), region_nav(region_names())

    for ind in data.get("indicators", []):
        if ind.get("placeholder") or not ind.get("series"):
            continue
        slug = slug_for(ind["id"])
        slugs[ind["id"]] = slug
        notes = notes_all.get(ind["id"]) or []
        summary = describe(ind, notes)
        url = site + slug
        page = PAGE.format(
            title=E(page_title(ind["name"])),
            description=E(meta_description(summary + " " + (notes[0] if notes else "")), quote=True),
            id=E(ind["id"]),
            url=E(url),
            site=E(site),
            schema=dataset_schema(ind, notes, url, site, data.get("updated")),
            name=E(ind["name"]),
            # The output gap and potential growth are the authors' own estimates, not a republished official
            # series. The badge says so in the HTML itself, not only once app.js has run.
            own=(' <span class="tag own">Authors\u2019 estimate</span>'
                 if ind["id"] in ("output_gap", "potential_growth") else ""),
            # Each indicator page links up to the topic it belongs to, so a reader who arrived from a
            # search on one figure can find the rest of that part of the economy.
            crumb=(' <span aria-hidden="true">&#183;</span> <a href="/%s">%s</a>'
                   % (E(SECTION_OF[ind["id"]]["slug"]), E(SECTION_OF[ind["id"]]["h1"]))
                   if ind["id"] in SECTION_OF else ""),
            summary=E(summary),
            measures=E(notes[0] if notes else summary),
            matters=E(notes[1] if len(notes) > 1 else ""),
            table=table(ind),
            next_release=next_release(ind["id"], releases, data.get("updated", date.today().isoformat())),
            regionnav=regionnav,
            src=E(ind.get("source", "")),
            terms=terms_link(ind),
            src_url=E(ind.get("url", "")),
            updated=E(nice_date(data.get("updated", date.today().isoformat()))),
        )
        (ROOT / (slug + ".html")).write_text(page, encoding="utf-8")
        written.append(slug)

    if verbose:
        print(f"Pre-rendered {len(written)} indicator pages.")

    updated = data.get("updated", date.today().isoformat())
    region_slugs = build_regions(site, updated, verbose)
    section_slugs = build_sections(data, site, updated, verbose)

    home_file = ROOT / "index.html"
    home = home_file.read_text(encoding="utf-8")
    filled = build_home(home, data)
    if filled != home:
        home_file.write_text(filled, encoding="utf-8")

    # Remove pages for indicators, regions or topics that have gone, so nothing stale is left to be indexed.
    by_id = {i["id"] for i in data.get("indicators", [])}
    keep = ({s + ".html" for s in written} | {s + ".html" for s in region_slugs.values()}
            | {s + ".html" for s in section_slugs})
    for old in ROOT.glob("*.html"):
        # A page this script wrote carries an nzv-id. If the indicator still exists but now lives at a different
        # address - a slug was added or changed - the old file is stale too, otherwise it sits there as a second
        # copy of the same page for search engines to find.
        stale = (old.stem in SLUGS.values() or old.stem.startswith("indicator-")
                 or old.stem.endswith("-economy") or old.stem in SEC_TITLE)
        if not stale:
            try:
                m = re.search(r'<meta name="nzv-id" content="([^"]+)"', old.read_text(encoding="utf-8"))
            except Exception:
                m = None
            if m and m.group(1) in by_id and slug_for(m.group(1)) != old.stem:
                stale = True
        if old.name not in keep and old.stem not in RESERVED and stale:
            old.unlink()

    return slugs, region_slugs, section_slugs


if __name__ == "__main__":
    build()
