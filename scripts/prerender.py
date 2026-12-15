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


def describe(ind, notes):
    """One sentence of what the latest reading is, used as the meta description and the page's opening line."""
    s = ind["series"]
    last = s[-1]
    text = f"{ind['name']} was {fmt(last['value'], ind['unit'], ind['id'])} in {period(last)}."
    if len(s) > 1:
        prev = s[-2]
        d = last["value"] - prev["value"]
        way = "up from" if d > 0 else "down from" if d < 0 else "unchanged from"
        text += f" That is {way} {fmt(prev['value'], ind['unit'], ind['id'])} in {period(prev)}."
    return text


def dataset_schema(ind, notes, url):
    """schema.org Dataset. Search engines understand this shape for statistical series."""
    last = ind["series"][-1]
    block = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": ind["name"] + ", New Zealand",
        "description": (notes[0] if notes else describe(ind, notes))[:4000],
        "url": url,
        "inLanguage": "en-NZ",
        "isAccessibleForFree": True,
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "creator": {"@type": "Organization", "name": "NZ Vitals", "url": site_url()},
        "spatialCoverage": {"@type": "Place", "name": "New Zealand"},
        "temporalCoverage": f"{ind['series'][0]['date']}/{last['date']}",
        "variableMeasured": {"@type": "PropertyValue", "name": ind["name"],
                             "unitText": ind["unit"], "value": last["value"]},
        "dateModified": last["date"],
    }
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
      <a class="brand" href="index.html"><svg class="mark" viewBox="0 0 30 21" aria-hidden="true" focusable="false"><path d="M1.5 14h4.6l2.4-9.5 3.9 16 3.4-12 2.3 5.5h10.4"/></svg><span class="brand-name">NZ Vitals</span></a>
      <nav class="nav" aria-label="Main">
        <a href="index.html#key-indicators">Key indicators</a>
        <a href="index.html#questions">Questions</a>
        <a href="index.html#regions">Regions</a>
        <a href="index.html#trends">Trends</a>
        <a href="about.html">About</a>
      </nav>
    </div>
  </header>

  <main id="main" class="wrap detail">
    <!-- Written by scripts/prerender.py so the page has real content without JavaScript.
         app.js replaces this with the interactive version once it loads. -->
    <div id="detail">
      <p class="crumb"><a href="index.html">&#8592; Dashboard</a></p>
      <h1>{name}{own}</h1>
      <p class="lede">{summary}</p>
      <h2>What it measures</h2>
      <p>{measures}</p>
      <h2>Why it matters</h2>
      <p>{matters}</p>
      {table}
      <p class="source">Source: <a href="{src_url}">{src}</a>. Updated {updated}.</p>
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
            <li><a href="index.html#key-indicators">Key indicators</a></li>
            <li><a href="index.html#questions">Four questions</a></li>
            <li><a href="index.html#potential">Output gap</a></li>
            <li><a href="index.html#regions">Regions</a></li>
            <li><a href="index.html#trends">Trends</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="The data">
          <h2>The data</h2>
          <ul>
            <li><a href="about.html#handling">How the data is handled</a></li>
            <li><a href="about.html#sources">Sources and licensing</a></li>
            <li><a href="about.html#indicators">What each indicator means</a></li>
            <li><a href="about.html#data">Using the data</a></li>
            <li><a href="about.html#limitations">Limitations</a></li>
            <li><a href="briefing.html">Printable briefing</a></li>
            <li><a href="updates.html">Updates and feed</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="About">
          <h2>About</h2>
          <ul>
            <li><a href="about.html">About and methodology</a></li>
            <li><a href="about.html#authors">The authors</a></li>
            <li><a href="about.html#output-gap">How the output gap is estimated</a></li>
            <li><a href="https://www.waikato.ac.nz/">University of Waikato</a></li>
          </ul>
        </nav>
      </div>
      <p class="footnote">Figures come from Stats NZ, the Reserve Bank of New Zealand, the OECD, the BIS and MBIE. The site rebuilds itself from the official releases every night. Last refreshed {updated}. This site summarises official data and is not endorsed by any of these organisations. It is general information, not financial advice.</p>
    </div>
  </footer>

  <script src="js/menu.js"></script>
  <script src="js/app.js"></script>
</body>
</html>
"""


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
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>

  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="index.html"><svg class="mark" viewBox="0 0 30 21" aria-hidden="true" focusable="false"><path d="M1.5 14h4.6l2.4-9.5 3.9 16 3.4-12 2.3 5.5h10.4"/></svg><span class="brand-name">NZ Vitals</span></a>
      <nav class="nav" aria-label="Main">
        <a href="index.html#key-indicators">Key indicators</a>
        <a href="index.html#questions">Questions</a>
        <a href="index.html#regions">Regions</a>
        <a href="index.html#trends">Trends</a>
        <a href="about.html">About</a>
      </nav>
    </div>
  </header>

  <main id="main" class="wrap detail">
    <!-- Written by scripts/prerender.py; app.js replaces it with the full regional profile once it loads. -->
    <div id="rpage">
      <p class="crumb"><a href="index.html#regions">&#8592; Regions</a></p>
      <h1>{region} economy</h1>
      <p class="lede">{summary}</p>
      {stats}
      <p class="source">Sources: <a href="{src_url}">{src}</a> and Stats NZ. Updated {updated}.</p>
      <p><a href="index.html#regions">Compare every region</a> on the dashboard.</p>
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
            <li><a href="index.html#key-indicators">Key indicators</a></li>
            <li><a href="index.html#questions">Four questions</a></li>
            <li><a href="index.html#potential">Output gap</a></li>
            <li><a href="index.html#regions">Regions</a></li>
            <li><a href="index.html#trends">Trends</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="The data">
          <h2>The data</h2>
          <ul>
            <li><a href="about.html#handling">How the data is handled</a></li>
            <li><a href="about.html#sources">Sources and licensing</a></li>
            <li><a href="about.html#indicators">What each indicator means</a></li>
            <li><a href="about.html#limitations">Limitations</a></li>
            <li><a href="briefing.html">Printable briefing</a></li>
          </ul>
        </nav>
        <nav class="footcol" aria-label="About">
          <h2>About</h2>
          <ul>
            <li><a href="about.html">About and methodology</a></li>
            <li><a href="about.html#authors">The authors</a></li>
            <li><a href="about.html#output-gap">How the output gap is estimated</a></li>
            <li><a href="https://www.waikato.ac.nz/">University of Waikato</a></li>
          </ul>
        </nav>
      </div>
      <p class="footnote">Figures come from Stats NZ, the Reserve Bank of New Zealand, the OECD, the BIS and MBIE. The site rebuilds itself from the official releases every night. Last refreshed {updated}. This site summarises official data and is not endorsed by any of these organisations. It is general information, not financial advice.</p>
    </div>
  </footer>

  <script src="js/menu.js"></script>
  <script src="js/app.js"></script>
</body>
</html>
"""


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def region_slug(name):
    """A URL for a region. Some region names join two councils with a slash, so flatten those to hyphens."""
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "region") + "-economy"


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
            description=E(summary[:300], quote=True),
            region=E(name), url=E(site + slug + ".html"), site=E(site),
            summary=E(summary), stats=stats,
            src=E(prof.get("source", "")), src_url=E(prof.get("url", "")), updated=E(nice_date(updated))))

    if verbose:
        print(f"Pre-rendered {len(slugs)} region pages.")
    return slugs


def build(verbose=True):
    data = json.loads(DATA_FILE.read_text())
    notes_all = json.loads(NOTES_FILE.read_text()) if NOTES_FILE.exists() else {}
    site = site_url()
    written, slugs = [], {}

    for ind in data.get("indicators", []):
        if ind.get("placeholder") or not ind.get("series"):
            continue
        slug = slug_for(ind["id"])
        slugs[ind["id"]] = slug
        notes = notes_all.get(ind["id"]) or []
        summary = describe(ind, notes)
        url = site + slug + ".html"
        page = PAGE.format(
            title=E(ind["name"] + " | NZ Vitals"),
            description=E((summary + " " + (notes[0] if notes else ""))[:300].strip(), quote=True),
            id=E(ind["id"]),
            url=E(url),
            site=E(site),
            schema=dataset_schema(ind, notes, url),
            name=E(ind["name"]),
            # The output gap and potential growth are the authors' own estimates, not a republished official
            # series. The badge says so in the HTML itself, not only once app.js has run.
            own=('<span class="tag own">Authors\u2019 estimate</span>'
                 if ind["id"] in ("output_gap", "potential_growth") else ""),
            summary=E(summary),
            measures=E(notes[0] if notes else summary),
            matters=E(notes[1] if len(notes) > 1 else ""),
            table=table(ind),
            src=E(ind.get("source", "")),
            src_url=E(ind.get("url", "")),
            updated=E(nice_date(data.get("updated", date.today().isoformat()))),
        )
        (ROOT / (slug + ".html")).write_text(page)
        written.append(slug)

    if verbose:
        print(f"Pre-rendered {len(written)} indicator pages.")

    region_slugs = build_regions(site, data.get("updated", date.today().isoformat()), verbose)

    # Remove pages for indicators or regions that have gone, so nothing stale is left to be indexed.
    by_id = {i["id"] for i in data.get("indicators", [])}
    keep = {s + ".html" for s in written} | {s + ".html" for s in region_slugs.values()}
    for old in ROOT.glob("*.html"):
        # A page this script wrote carries an nzv-id. If the indicator still exists but now lives at a different
        # address - a slug was added or changed - the old file is stale too, otherwise it sits there as a second
        # copy of the same page for search engines to find.
        stale = old.stem in SLUGS.values() or old.stem.startswith("indicator-") or old.stem.endswith("-economy")
        if not stale:
            try:
                m = re.search(r'<meta name="nzv-id" content="([^"]+)"', old.read_text(encoding="utf-8"))
            except Exception:
                m = None
            if m and m.group(1) in by_id and slug_for(m.group(1)) != old.stem:
                stale = True
        if old.name not in keep and old.stem not in RESERVED and stale:
            old.unlink()

    return slugs, region_slugs


if __name__ == "__main__":
    build()
