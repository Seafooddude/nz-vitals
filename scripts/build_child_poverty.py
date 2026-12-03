#!/usr/bin/env python3
"""Build data/child_poverty.json from the two Stats NZ child poverty CSV files kept in data/raw/.

Stats NZ publishes child poverty statistics once a year (around February), from the Household Economic Survey:
https://www.stats.govt.nz/information-releases/child-poverty-statistics-year-ended-june-2025/
Download the two CSV files from that release page ("national" and "regional, ethnic group and disability"), save them over
data/raw/child_poverty_national.csv and data/raw/child_poverty_regional.csv, then run:

    python scripts/build_child_poverty.py

The output has the same layout as data/regional_metrics.json, so the site draws it with the same code.
"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NATIONAL = ROOT / "data" / "raw" / "child_poverty_national.csv"
REGIONAL = ROOT / "data" / "raw" / "child_poverty_regional.csv"
OUT = ROOT / "data" / "child_poverty.json"

REGIONS = {"REGC01": "Northland", "REGC02": "Auckland", "REGC03": "Waikato", "REGC04": "Bay of Plenty", "REGC05": "Gisborne/Hawke's Bay",
           "REGC06": "Taranaki", "REGC07": "Manawatu-Whanganui", "REGC08": "Wellington", "REGC09": "Nelson/Tasman/Marlborough/West Coast",
           "REGC10": "Canterbury", "REGC11": "Otago", "REGC12": "Southland"}
SOURCE = "Stats NZ, Child poverty statistics (Household Economic Survey)"
URL = "https://www.stats.govt.nz/information-releases/child-poverty-statistics-year-ended-june-2025/"
SURVEY = (" It is a survey estimate with a margin of error, and regional figures for a single year have wide margins (often several points), "
          "so small differences between years or regions are not meaningful. Regional figures are not available for 2022.")

METRICS = [
    dict(id="cp_bhc", code="MEASA", label="Children in low-income households (before housing costs)", short="Low income, before housing",
         note="The share of children living in households with less than 50% of the median equivalised disposable household income before housing costs (the 'BHC50' measure), year to June, from Stats NZ." + SURVEY,
         why="This is one of the Government's three primary child poverty measures. It counts children in households far below a typical income, before rent and mortgage costs."),
    dict(id="cp_ahc", code="MEASB", label="Children in low-income households (after housing costs)", short="Low income, after housing",
         note="The share of children living in households with less than 50% of the median equivalised disposable household income after housing costs, with the income line fixed at its 2018 level (the 'AHC50' base-year measure), year to June, from Stats NZ." + SURVEY,
         why="This is one of the Government's three primary child poverty measures. After housing costs, more children fall below the line, which shows how much housing eats into family budgets."),
    dict(id="cp_hardship", code="MEASC", label="Children in material hardship", short="Material hardship",
         note="The share of children living in households that go without several of the basics, such as a warm home, fresh fruit and vegetables or a car repair, year to June, from Stats NZ. From the year to June 2025 Stats NZ uses a revised 18-item hardship index (MH-18, previously DEP-17), so check Stats NZ's notes before comparing 2025 with earlier years." + SURVEY,
         why="This is one of the Government's three primary child poverty measures. It looks at what families actually go without, not just their income."),
    dict(id="cp_severe", code="MEASI", label="Children in severe material hardship", short="Severe hardship",
         note="The share of children living in households that go without many of the basics (a higher hardship threshold than the main measure), year to June, from Stats NZ." + SURVEY,
         why="It picks out the children in the most difficult circumstances."),
]


def read(path, region):
    nat, reg = {}, {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["EstCode"] != "A_Proportion" or not r["Estimate"].strip():
                continue
            y, v, code = int(r["Year"]), float(r["Estimate"]), r["MsCode"]
            if region:
                if r["DemCode"] in REGIONS:
                    reg.setdefault(code, {}).setdefault(REGIONS[r["DemCode"]], {})[y] = v
            else:
                nat.setdefault(code, {})[y] = v
    return reg if region else nat


def main():
    nat, reg = read(NATIONAL, False), read(REGIONAL, True)
    metrics = {}
    for m in METRICS:
        n, r = nat.get(m["code"]), reg.get(m["code"])
        if not n or not r:
            sys.exit(f"No rows for {m['code']}: are these the Stats NZ child poverty CSV files?")
        years = sorted(n)
        metrics[m["id"]] = {
            "label": m["label"], "short": m["short"], "group": "children", "unit": "%", "agg": "survey", "note": m["note"], "why": m["why"],
            "yearEnd": "June", "years": years, "national": [n.get(y) for y in years],
            "regions": {name: [r.get(name, {}).get(y) for y in years] for name in REGIONS.values()},
        }
    out = {"updated": date.today().isoformat(), "title": "Child poverty", "source": SOURCE, "url": URL, "licence": "CC BY 4.0",
           "groups": [{"id": "children", "title": "Child poverty", "source": SOURCE, "url": URL, "licence": "CC BY 4.0",
                       "blurb": "Children in low-income or material hardship households, by region."}],
           "metrics": metrics}
    OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    last = max(years)
    print(f"Wrote {OUT}: {len(metrics)} measures, {years[0]}-{last}.")


if __name__ == "__main__":
    main()
