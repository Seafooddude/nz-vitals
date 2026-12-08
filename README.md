# NZ Vitals (draft)

A one-page, minimalist dashboard of New Zealand economic indicators.

## Structure

```
index.html            dashboard page
about.html            methodology and indicator notes
indicator.html        detail page for one indicator (?id=...)
briefing.html         one-page printable briefing of every connected indicator (Print / save as PDF)
region.html           detail page for one region (?r=...)
css/style.css         all styling (Helvetica, white / black / Knicks blue), including the sticky header
js/app.js             renders cards + SVG charts from data/data.json
js/menu.js            hamburger menu for the header on phones
data/data.json        the main data file the site reads
data/releases.json    upcoming release dates shown under "Coming Up" (edited by hand)
data/statsnz_series.json  (no longer used: wage growth and non-tradables now come from RBNZ tables M9 and M1)
data/nz-regions.json  simplified outlines of the 12 regions, for the earnings map (from Natural Earth, public domain)
data/raw/             fallback copies of the source files (RBNZ spreadsheets, Stats NZ earnings and population CSVs)
favicon.svg, og-image.png, sitemap.xml, robots.txt, _headers   site extras
scripts/update_data.py  fetch + validate + write data.json and sitemap.xml
scripts/discover_statsnz.py  lists Stats NZ dataflows so you can fill in statsnz_series.json
.github/workflows/update.yml  daily cron that runs the script and commits
```

## Preview locally

`fetch()` needs a server, so run `python3 -m http.server` in this folder and open http://localhost:8000.

## Deploy

1. Push to a GitHub repo.
2. Cloudflare Pages: connect the repo, no build command, output directory `/`.
3. Every data commit redeploys the site automatically.

## Next steps

Most indicators are connected. Still to do:

1. Wage growth, non-tradables inflation, participation and employment now come from Reserve Bank tables M1 and M9 (see
   "Prices and labour market from Reserve Bank tables M1 and M9" below). The NZX 50, the GDT dairy price and a standalone NZD/USD
   indicator were dropped on purpose: the site is now a longer-term picture of the economy, and the NZ dollar is shown as the TWI.
2. Keep the indicator notes in `about.html` in step with what is actually connected.
3. Review attribution and licence wording for each source.

## Reserve Bank data: backup sources

The Reserve Bank's site often refuses automated downloads. For each Reserve Bank series the script tries, in order:
1. the Reserve Bank download;
2. a backup source: BIS policy rate (OCR), OECD 10-year yield via FRED, monthly (`IRLTLT01NZM156N`). The TWI has no like-for-like backup. The FRED backups need `FRED_API_KEY`;
3. the copy in `data/raw/`.
Whichever of steps 2 and 3 has the newer figure is used. When a backup is used, the tile's source line says so. **The three backup
sources have not been tested against the live services**, and the BIS and FRED series codes are unverified: a failure shows as a WARNING in
the Actions log and the script just moves to the next source, so it is safe, but check the log after the first runs
(look for "NOTE: ... using the backup source"). Backup data is monthly or lagged, so it will look older than the daily Reserve Bank figures.

## If the RBNZ blocks the automatic download

The daily job tries to download the RBNZ spreadsheets. If that fails it falls back to the copies in `data/raw/`
(the script prints a WARNING and carries on, so the run still goes green). To refresh them by hand:

1. Download the **monthly** files `hb2-monthly-close.xlsx` (table B2, 10-year bond) and `hb1-monthly.xlsx` (table B1, TWI) from https://www.rbnz.govt.nz/statistics. `hb2-daily-close.xlsx` stays in `data/raw/` only as a backup for the OCR, which normally comes from the BIS, so it does not need refreshing
2. Keep the file names exactly as above and upload them into `data/raw/` on GitHub (same name = replaces the old file).
3. In GitHub, go to Actions > Update data > Run workflow. The site redeploys with the new figures.


## Header

The header (`.topbar` in `css/style.css`) is sticky, so it stays at the top while scrolling. On screens up to 600px wide it shows the
logo, the "As of" date and a hamburger button; tapping the button drops the nav links down (`js/menu.js` adds the button and handles
open/close). If JavaScript is off, the nav just wraps onto a second row. `html { scroll-padding-top }` (72px, and 64px on phones) keeps
in-page links such as `#regions` from hiding behind the header, so change those values if you change the header's height.

## Context, recession bands, chart images and the briefing

- **"Highest since..." notes** (tiles, indicator pages, briefing) come from `context()` in `js/app.js`. It finds the last time the series was
  above or below the latest value and reports the longer look-back, or "Highest in N+ years" when the latest reading is the extreme of
  all the history held (everything the sources have, see `HIST_Q` / `HIST_M`). Nothing is shown if the look-back is under a year.
- **Recession bands** (grey) are worked out from the real GDP series in `data.json` by `findRecessions()`: two or more quarters in a row of
  falling real GDP. Nothing is hard-coded, so they update with the data. Region charts do not use them.
- **Chart images:** "Save chart" on each trend card and "Download chart (PNG)" on indicator and region pages call `saveChart()`, which
  saves the chart as currently shown (time range included) with a title, caption and source line. It needs no libraries.
- **Briefing:** `briefing.html` is built by `renderBriefing()`. The "Print or save as PDF" button opens the browser's print dialog, and the
  print rules at the end of `css/style.css` hide the header and footer.
- Tiles and pages show the period of the latest reading and the date the site data was last refreshed. Official release dates are not
  stored, so they are not shown.

## Stats NZ release files (GDP, labour market, prices, retail)

These now come straight from Stats NZ's public release files, with no API key. `scripts/statsnz.py` reads the durable page
https://www.stats.govt.nz/large-datasets/csv-files-for-download/ , finds the current file for each release, streams it and keeps only the
rows for the series ids it needs (`Series_reference`). It is the Python version of the authors' `scripts/r/statsnz_download.R`
(see `scripts/r/README_statsnz.txt`).

| Site series | Stats NZ series id | File |
|---|---|---|
| Real GDP growth q/q, annual average | `SNEQ.SG01RSC00B01` (production GDP, chain volume, seasonally adjusted) | GDP csv |
| Unemployment, participation, employment growth | `HLFQ.S1F3S`, `HLFQ.S1E3S`, `HLFQ.S1A3S` | labour market zip |
| Underutilisation, NEET (national) | `HLFQ.S2I3QZ`, `HLFQ.S8CJQZ9` | labour market zip |
| Wage growth (Labour Cost Index) | `LCIQ.SD53Z9` | labour market zip |
| Retail sales value, volume | `RTTQ.SF91CS`, `RTTQ.SF91KS` | retail trade zip |
| Non-tradables, tradables inflation | `CPIQ.SE9NS6500`, `CPIQ.SE9NS6000` | CPI tradeables/non-tradeables csv |

If the live download fails, the script uses `data/raw/statsnz_series.csv` (a small copy of those rows, rewritten after every successful
download). For retail, CPI, wages, labour and GDP it then also compares the Reserve Bank copies in `data/raw/hm*.xlsx` and keeps whichever has
the newest quarter. GDP also falls back to the OECD on FRED.

**Not yet tested against the live Stats NZ site** (this was built where stats.govt.nz could not be reached): the GDP, labour and wage series
were checked against the real September 2026 files; the retail and CPI series ids come from the authors' R script and have not been
checked against those files. Check the first Actions log for "Stats NZ ... download failed" warnings.

To rebuild `data/raw/statsnz_series.csv` from files you downloaded by hand:
`NZV_STATSNZ_GDP_FILE=gdp.csv NZV_STATSNZ_LABOUR_FILE=labour.zip python scripts/statsnz.py --extract`
(also `NZV_STATSNZ_RETAIL_FILE`, `NZV_STATSNZ_CPI_FILE`).

Still read from Reserve Bank copies (Stats NZ figures, refreshed by hand): building consents (M3), spending shares (M5, GDP expenditure
side) and net migration (M12). These are `data/raw/hm3.xlsx`, `hm5.xlsx` and `hm12.xlsx`.

## Output gap and potential growth

These are the authors' own estimates. **The R script in `scripts/r/` is the source of truth for the method**, not any Python here:
the Beveridge-Nelson filter, the Okun mapping and the blend all live in `run_web_charts.R`, with every setting in the `CFG` block at
the top of that file (sample start, NAIRU lambda, `blend_quarters`, `blend_decay`, colours, titles). Change a setting there and the site
follows; nothing needs porting. See `scripts/r/README_web_charts.txt`.

The site reads the two tables the script writes:
- `data/raw/nz_output_gap_web.csv` — `composite` is the headline series, `gap_bn` is the GDP-only gap drawn as the second line, and
  `weight_on_implied` is used to find the quarter where the blend starts (the dotted line on the chart).
- `data/raw/nz_potential_growth_web.csv` — annual-average % change, complete calendar years, drawn as columns.

**Refreshing them is automatic.** The `Refresh output gap` workflow (`.github/workflows/output-gap.yml`) runs the R script weekly and
commits the two tables when they change; the nightly data job then picks them up. Run it by hand from the Actions tab after a GDP
release or after changing the R config, instead of waiting for Monday. If Stats NZ cannot be reached the workflow fails and commits
nothing, so the site keeps the last good numbers.

By hand instead: `Rscript scripts/r/run_web_charts.R` (it needs `httr2`, `data.table`, `ggplot2`), then copy the two CSVs from
`scripts/r/outputs/tables/` into `data/raw/`. The script writes its downloads and charts inside `scripts/r/`, which `.gitignore` keeps
out of the repo.

The old Stats NZ Data Explorer route for wages and non-tradables (`data/statsnz_series.json`, `scripts/discover_statsnz.py` and the
"Discover Stats NZ dataflows" action) is no longer used: that API has census, population, income and business tables, but not the
Labour Cost Index, CPI or labour force survey. It is still used for the earnings and population by region.

## Search engines: pre-rendered pages and the site address

Every page used to be an empty shell that `js/app.js` filled in from `data/data.json`. Google runs that JavaScript,
but only on a slower second pass, and most other crawlers - including the ones behind answer engines - do not run it
at all. So the nightly job now writes a real HTML page for each indicator and each region.

`scripts/prerender.py` runs at the end of `scripts/update_data.py` and writes, at the top level of the repo:

- one page per indicator, for example `unemployment-rate.html`, `cpi-inflation.html`, `output-gap.html`
- one page per region, for example `waikato-economy.html`

Each has its own `<title>`, meta description, canonical URL, Open Graph tags and (for indicators) a schema.org
`Dataset` block, and its body holds the latest reading, the explanation from `data/notes.json` and a table of recent
values. `js/app.js` then replaces that body with the interactive chart, so readers get the full page and crawlers get
something worth indexing. The pages sit at the top level so that every relative path in the shared markup still works.

The URLs come from the `SLUGS` map at the top of `scripts/prerender.py`. **Changing an entry changes a live URL**, so
only do it deliberately, and redirect the old one. Each indicator's slug is also written into `data/data.json`, which
is how the front end knows to link to `unemployment-rate.html` rather than `indicator.html?id=unemployment`.

`indicator.html` and `region.html` still work, so links shared before this change are fine. They now carry
`noindex,follow` and set a canonical pointing at the pre-rendered page, because one file serving every indicator
cannot have a single honest canonical tag - previously it claimed all 28 indicator pages were the same page, which
told search engines to drop them.

The MBIE and child-poverty series (`m_rent`, `m_cp_bhc` and so on, listed in `M_NATIONAL` in `js/app.js`) are **not**
pre-rendered and are left out of the sitemap. They are thin annual pages and they live on `indicator.html`, which is
noindex. Pre-render them if they are ever worth indexing.

### Moving to a real domain

The site address appears in canonical tags, Open Graph tags, the schema blocks, `robots.txt`, `sitemap.xml`,
`js/app.js` and the Python scripts. One command changes all of them:

```
python scripts/set_site_url.py https://your-domain.nz/
python scripts/set_site_url.py --show      # print the address in use now
```

Then run `python scripts/update_data.py` so the sitemap and the pre-rendered pages are rebuilt with the new address,
and set up a redirect from the old address to the new one so existing links keep working. The address is read from
the canonical tag in `index.html`, which is the one copy everything else follows.

## Release calendar

`data/releases.json` feeds the "Coming Up" section, the briefing page and the "Next release" line on indicator pages. It is edited by hand.
Reserve Bank dates are confirmed (2 Sep, 28 Oct, 9 Dec 2026 and 17 Feb 2027 are its published OCR dates). Stats NZ dates are
marked `"confirmed": false` and shown as "(expected)" because I could not verify them: replace each one with the real date from the
Stats NZ release calendar and set `"confirmed": true` (then drop the `label`). Past dates drop off automatically. The `ids` list says
which indicator pages show that release as their next one.

## Items marked "Coming soon"

Indicators with `"placeholder": true` in `data/data.json` show as greyed-out boxes with no figures. To connect one,
write its fetcher in `scripts/update_data.py` and add it to the `FETCHERS` list; the flag clears itself.

## Earnings by region (Stats NZ API)

The regions section reads Stats NZ's Aotearoa Data Explorer, dataflow `INC_INC_001`, through its API.

One-off setup:
1. Create an account at https://portal.apis.stats.govt.nz, open Explore APIs > Aotearoa Data Explorer > Subscribe, then copy your key from Profile.
2. In your GitHub repo: Settings > Secrets and variables > Actions > New repository secret. Name it `STATSNZ_API_KEY` and paste the key.
   Never put the key in a file or commit it (this repo is public).

If the key is missing or the API call fails, the script uses `data/raw/INC_INC_001.csv` and prints a NOTE or WARNING in the
Actions log. The figures only change once a year, so that copy is fine until the next release.

## GDP growth (FRED, now only a backup)

GDP growth comes from the OECD's series on FRED (St. Louis Fed). Add a second repo secret named `FRED_API_KEY`
(free key from https://fred.stlouisfed.org > My Account > API Keys). The workflow must pass it to the job (see `update.yml`).
Without it the script uses `data/raw/NAEXKP01NZQ657S.csv` (and `data/raw/LRUNTTTTNZQ156S.csv` if the unemployment fallback is needed).
FRED's NZ CPI series ended in 2023, so CPI is not connected from there.

## CPI inflation (OECD API, automatic)

CPI is fetched from the OECD's public SDMX API (no key needed) and needs no manual work.
If the download fails the script uses `data/raw/OECD_CPI_NZL.csv` and prints a WARNING.

## Consumer and business confidence (OECD API, automatic)

Fetched from the OECD's public API (dataflow DF_CLI, no key). If it fails the script uses
`data/raw/OECD_confidence_NZL.csv` and prints a WARNING.

## Income inequality (OECD API, automatic)

`fetch_gini()` reads the OECD Income Distribution Database (Gini of household disposable income, New Zealand, all ages, current
income definition from 2012) with no key. If the download fails it uses `data/raw/OECD_Gini_NZL.csv`. The data is annual and runs two to
three years behind, so the card is labelled by year. It sits in a new "Households" category in `GROUPS` in `js/app.js`; add other
household measures (such as child poverty, if you find a source) to that group.

## Current account (OECD API, automatic, no fallback file)

Fetched from the OECD balance of payments dataflow (no key). If the download fails the tile keeps its last good data;
the Actions log lists what went wrong.

## Chart history and the range switch

The charts keep everything the sources have and open on **Show all**, with 1Y, 3Y, 5Y and 10Y buttons. A button is hidden when no
chart has that much history (so 10Y only appears once a series is longer than ten years). `HIST_Q` and `HIST_M` near the top of
`scripts/update_data.py` are only a safety cap of about a century.

The Reserve Bank spreadsheets (live download and the copies in `data/raw/`) start in January 2018. For the OCR and the 10-year bond
yield the job fills in the older years from the backup source (BIS and the OECD via FRED), and logs a NOTE when it does. **The TWI has no
backup, so it starts in 2018 unless you add an older Reserve Bank file** (the Reserve Bank's B1 page may offer a historical download; if
it does, `NZV_B1_FILE` can point at it). Target bands and reference lines (CPI 1-3%, confidence 100) are set per indicator in `CFG` in `js/app.js`.

## Regional map

The map outlines come from Natural Earth admin-1 boundaries, merged into the same 12 regions Stats NZ uses and simplified to
about 20 KB. Region names in `data/nz-regions.json` must match the names in `REGION_NAMES` in `scripts/update_data.py`.

## Indicator pages

Every connected indicator tile, trend chart title and "Four Questions" link opens `indicator.html?id=<id>` (for example
`indicator.html?id=cpi`). The page is built in the browser by `renderDetail()` in `js/app.js` from `data/data.json`: a large chart
with the range switch, summary figures, a "what it measures / why it matters" note (the `NOTES` list in `app.js`),
a table of past values and a CSV download. To add text for a new indicator, add an entry to `NOTES`. The update script lists
each page in `sitemap.xml`.

## Population by region

`fetch_population()` in `scripts/update_data.py` reads Stats NZ dataflow `POPPR_SUB_014` (subnational population projections,
medium scenario, both sexes, all ages) through the same API key as the earnings data (`STATSNZ_API_KEY`). Without a key it
reads `data/raw/POPPR_SUB_014.csv`. The 16 regional councils are merged into the 12 map regions (`POP_GROUPS`), and the update
fails loudly if the regions stop adding up to the national total. The base year (2023) is the newest figure in this dataset; later years are
projections at 5-year steps. The section hides itself if `data.json` has no `population` block.

## Region pages

Clicking a region on either map, or in either list, opens `region.html?r=<region name>` (for example `region.html?r=Auckland`).
`renderRegion()` in `js/app.js` builds the page from `data.json`: the region's earnings against New Zealand since 1998 (median
hourly or weekly, with a 5Y / 10Y / Show all switch), the gap to New Zealand over time, the population base year and projections,
ranks among the 12 regions, a table and a CSV download. The history comes from the `history` block that `fetch_regions()` writes
under `regions` in `data.json`. The update script lists every region page in `sitemap.xml`.

## Regional economy (GDP per person, business units, industries)

`data/regional_profile.json` feeds the "Regional Economy" section on the home page and the "Economic activity" block on each region page.
It is built by hand, not by the daily job, from the Ministry of Business, Innovation & Employment's Regional Economic Activity download
(`all-data.csv`, about 280 MB, so it is not kept in the repo; everything in it is licensed CC BY 4.0). To refresh it when new regional GDP is
published (around March each year):

1. Download the full data from https://webrear.mbie.govt.nz/ (the "all data" zip) and unzip it.
2. Run `python scripts/build_regional_profile.py path/to/all-data.csv`. It combines the 16 regional councils into the same 12 regions as the
   earnings data and checks that the regions add up to New Zealand.
3. Commit the new `data/regional_profile.json`.

Dollar figures are in current prices. The same file also holds the latest retail sales, new dwelling consents and net migration by region (under `extras`). The home page and region pages still work without the file; the Economy tab is simply hidden.
Infometrics' regional profile site is linked from each region page but its data is not copied (it is a commercial product).

## Home page layout

- **Key Indicators** shows the NZ dollar as the trade-weighted index (TWI). There is no separate NZD/USD indicator, nor NZX 50 or dairy price. If an old `data/data.json` still holds them, the page hides them and the next daily update removes them.
- **Regions** is one section with three tabs: Economy (first), Earnings and Population. Old links such as `index.html#population` open the right tab.
- **Trends** shows one category at a time (Growth and jobs, Prices, Confidence, Interest rates and markets, The NZ dollar and trade) with an All button. Categories are set in `GROUPS` in `js/app.js`.
- Charts open on Show all; ranges are 1Y, 3Y, 5Y, 10Y and Show all (hidden where there is not enough history).

### Regional housing, work, income, visitors and farming (`data/regional_metrics.json`)

`scripts/build_regional_profile.py` writes this second file in the same run as `regional_profile.json`, from the same MBIE `all-data.csv`.
It holds 22 annual series (rent, consents, affordability indices, labour market rates, household income, deprivation, tourism, farming and more) for New Zealand and the 12 regions.
The metric list, units and plain-English notes live in `METRICS` at the top of the script: add a metric there and rebuild, and it appears as a mode on the matching Regions tab and as a chart on each region page.
Add its id to `M_NATIONAL` in `js/app.js` to put the New Zealand series under Trends as well (and to a group in `GROUPS`).
Rules: counts are summed across the councils in a region, rates and averages are population-weighted, and a region is blank for a year if any of its councils has no figure.
The affordability indices are published by the Ministry of Housing and Urban Development: the notes say higher means more affordable, so check that against their definition when you next refresh.

### Reserve Bank tables M2, M3, M5 and M12

`update_data.py` also reads RBNZ tables M2 (retail sales), M3 (building consents), M5 (GDP, expenditure side) and M12 (population and migration). Like M1 and M9 the download URLs are best guesses and the Reserve Bank blocks bots, so keep fresh copies of `hm2.xlsx`, `hm3.xlsx`, `hm5.xlsx` and `hm12.xlsx` in `data/raw/` and replace them each quarter. M5 gives the spending shares of GDP (private consumption, government consumption, investment as residential plus other fixed assets plus inventories, and exports minus imports, each divided by nominal GDP).

### Child poverty (`data/child_poverty.json`)

Download the two CSV files from Stats NZ's yearly "Child poverty statistics" release (national, and regional/ethnic group/disability), save them over `data/raw/child_poverty_national.csv` and `data/raw/child_poverty_regional.csv`, and run `python scripts/build_child_poverty.py`. The ethnic group and disability breakdowns are in the regional file but are not shown yet.

### Accessibility and ease of use

Checked with axe-core (WCAG 2.1 AA and best-practice rules) on every page at desktop and phone widths, with no violations. Features: skip link, keyboard-operable charts (arrow keys) and map, visible focus outlines, buttons and links at least 44px tall on touch screens, no text below 12.8px, a "Find an indicator" search box above the Trends charts, a "Back to top" button, descriptive link names for screen readers ("Full history of ..."), and a data table under each chart on the indicator pages. Not done yet: a dark colour scheme.
