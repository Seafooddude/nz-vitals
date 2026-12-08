===========================================================================
 statsnz_download.R  --  guide for extending it to more Stats NZ series
===========================================================================

WHAT THE SCRIPT DOES
--------------------
A small, self-contained R script that downloads New Zealand economic series
from Stats NZ and saves them as clean, tidy CSVs. Two things to know up front:

* It uses the PUBLIC release CSVs on stats.govt.nz, NOT an API key. Stats NZ's
  keyed "Aotearoa Data Explorer" API does not carry GDP or migration (economic
  series are only slated to move into the API around 2027), so the script finds
  and downloads the published CSV files instead. No key required.

* It auto-finds the LATEST release. Nothing is hard-coded to a month -- each run
  it re-resolves the current file, so it keeps working as Stats NZ publishes new
  quarters/months.

SERIES CURRENTLY INCLUDED (written to outputs/tables/statsnz_*.csv)
------------------------------------------------------------------
* production_gdp        -- real (chain volume), SA, quarterly production GDP.
* net_migration_monthly / _quarterly -- estimated net migration (12/16 rule).
* labour_market         -- unemployment rate, participation rate, employment
                           rate, employed persons (all HLFS, SA); LCI all-sector
                           salary & wage-rate index; QES average ordinary-time
                           hourly earnings. (quarterly, + YoY % columns)
* retail_sales          -- total retail sales, value and volume, SA (+ YoY %).
* cpi_nontradables      -- non-tradables and tradables CPI index (+ YoY inflation).

The labour-market and retail series arrive as release ZIPs (the script downloads
the zip and pulls out just the CSV it needs); everything else is a direct CSV.
The HLFS labour file is large (~430MB unzipped) so that read is the slow step --
the script reads only 4 columns from it to stay light.

The flow, in order:

1. statsnz_resolve()
   Fetches the durable "CSV files for download" index page
   (https://www.stats.govt.nz/large-datasets/csv-files-for-download/), pulls the
   current GDP and migration CSV URLs out of it with a regex, and (as a fallback)
   walks the topic page -> latest release page if the index misses. Returns the
   URLs plus a release label.

2. .statsnz_cache_csv()
   Downloads the raw CSV to data/cache/statsnz/<name>_<date>.csv. If today's file
   already exists it reuses it (unless refresh = TRUE), so you don't re-pull
   ~21 MB every run.

3. statsnz_production_gdp()
   Reads the big GDP CSV, keeps ONE series
   (Series_reference == "SNEQ.SG01RSC00B01" = real / chain-volume, seasonally
   adjusted, total production GDP), parses the Period (YYYY.MM) into
   year/quarter/date, and adds quarterly-annualised and year-on-year growth.

4. statsnz_net_migration()
   Reads the migration CSV, keeps direction == "Net", sex == "TOTAL",
   age == "TOTAL" (latest vintage per month), and returns a monthly series plus a
   complete-quarter aggregate.

5. statsnz_write()
   Writes each tidy series to outputs/tables/statsnz_*.csv and updates
   outputs/tables/statsnz_manifest.csv (source URL, release, pull date, coverage).

6. CLI block
   Rscript R/statsnz_download.R            # pull all series, write tidy CSVs
   Rscript R/statsnz_download.R --refresh  # force re-download (ignore cache)
   Rscript R/statsnz_download.R --list     # just print the resolved source URLs
   You can also source() the file and call the functions directly.

Dependencies: httr2, data.table.


THE ONE CONCEPT YOU NEED TO ADD MORE SERIES
-------------------------------------------
Stats NZ release CSVs come in two shapes, and adding a series means identifying
the exact ROWS to keep:

* Economic "time-series" CSVs (GDP, CPI, trade, etc.) are LONG, with columns:
      Series_reference, Period, Data_value, STATUS, UNITS, MAGNITUDE,
      Subject, Group, Series_title_1 ... Series_title_5
  You pick a series by its Series_reference code (or by filtering Group /
  Series_title_*). Quickest way to find the code: download the CSV once, then
  inspect unique(dt$Group) and unique(dt$Series_title_1) to locate the series and
  read off its Series_reference.

* "Dimensional" CSVs (like migration) have their own columns (e.g. direction,
  sex, age) and you filter on those instead.

Recipe to add a series:
   find its release CSV  ->  identify the Series_reference  ->  add it.

   For a QUARTERLY series that lives in a release already wired up (labour,
   retail, CPI) OR in a new release, the easy path is to add a row to the
   STATSNZ_SERIES table near the top of the script:
       theme / name / dataset / member / ref / yoy
   - ref     = the Series_reference you confirmed in the CSV.
   - dataset = a key in STATSNZ_DATASETS; add a new entry there (with the regex
               that finds the release's .zip or .csv on the index page) if the
               series comes from a release not already listed.
   - member  = regex for the CSV inside the release ZIP, or NA for a direct CSV.
   - yoy     = TRUE to also get a 4-quarter %-change column (levels/indexes),
               FALSE for rates/percentages.
   The generic extractor (.statsnz_extract) reads only Series_reference / Period /
   Data_value / STATUS, so it works the same whether the CSV is the "Series_title"
   shape or the wide "dimensional" shape (like HLFS) -- you only ever need the ref.

   For a non-quarterly or bespoke series (e.g. monthly migration with its own
   dimension columns and vintages), copy a dedicated function like
   statsnz_net_migration() instead.


A PROMPT YOU CAN GIVE AN LLM
----------------------------
Paste the whole script in where indicated, and fill in the series you want.

  I have an R script, statsnz_download.R (pasted below), that downloads NZ series
  from Stats NZ's PUBLIC release CSVs (not the keyed API -- GDP/migration aren't
  in the API yet). It auto-resolves the latest release from the "CSV files for
  download" index page, caches the raw CSV, and writes a tidy series.

  I want to add <SERIES NAME, e.g. the Consumers Price Index, all groups,
  quarterly>.

  Please:
  1. Tell me how to find the right release CSV and the exact Series_reference (or
     dimension filters) for this series -- e.g. a short R snippet that downloads
     the CSV and prints the distinct Group / Series_title_1 / Series_reference
     values so I can pick it.
  2. Add a new fetcher function MIRRORING the existing statsnz_production_gdp()
     pattern (same resolver -> cache -> filter -> tidy-with-dates structure),
     returning a tidy data.table with a date column.
  3. Add a matching resolver regex in statsnz_resolve() and wire it into the CLI
     block and the manifest.

  Keep the style, dependencies (httr2, data.table), and no-API-key approach
  identical. Don't guess the Series_reference -- give me the inspection snippet
  first so I confirm it against the real file.

  [paste the full contents of statsnz_download.R here]

The important instruction is "don't guess the Series_reference -- give me the
inspection snippet first": that's the one step where an LLM will otherwise invent
a plausible-looking code that doesn't actually exist in the file.
